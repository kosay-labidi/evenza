"""Tâche 23 : actions groupées sur la liste des comptes, export CSV de la liste filtrée, import CSV (invitations).

Aucune règle n'est recodée : chaque compte passe par la MÊME règle et la MÊME fonction que l'action individuelle
(``core.permissions`` pour l'accès, ``views.appliquer_statut`` / ``renvoyer_invitation`` / ``envoyer_lien_reinitialisation``
/ ``creer_compte_invite`` pour l'exécution). Le droit ``utilisateurs.actions_groupees`` s'ajoute à ces règles.
"""
import csv
import io
import unicodedata
from dataclasses import dataclass
from typing import Callable

from django.contrib import messages
from django.core import signing
from django.db import IntegrityError, OperationalError, transaction
from django.http import HttpResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.views.generic import TemplateView, View

from core.mixins import DroitRequisMixin
from core.permissions import (a_droit, niveau_technique, peut_envoyer_lien_reinitialisation,
                              peut_renvoyer_invitation_compte)

from . import filtres
from .journal import journaliser
from .models import JournalAction, Utilisateur
from .securite import email_anonyme, est_anonymise

A = JournalAction.Action
MAX_COMPTES = 100


# ====================================================================== actions groupées
def raison_generique(acteur, compte):
    """Pourquoi l'acteur ne peut pas agir sur ce compte (droit refusé) : raison lisible, sans recoder la règle."""
    if compte.pk == acteur.pk:
        return "votre propre compte"
    if est_anonymise(compte):
        return "compte anonymisé"
    if niveau_technique(compte) > 0 and not acteur.is_superuser:
        return "compte technique protégé"
    return "droit insuffisant sur ce compte"


def _raison_statut(acteur, compte, activer):
    if not a_droit(acteur, "utilisateurs.desactiver", compte):
        return raison_generique(acteur, compte)
    from .securite import motif_refus_desactivation, motif_refus_reactivation
    if activer:
        return "déjà actif" if compte.is_active else motif_refus_reactivation(compte)
    if compte.pk == acteur.pk:
        return "votre propre compte"
    return "déjà désactivé" if not compte.is_active else motif_refus_desactivation(compte, acteur)


def _raison_renvoyer(acteur, compte):
    if peut_renvoyer_invitation_compte(acteur, compte):
        return None
    if not a_droit(acteur, "utilisateurs.inviter", compte):
        return raison_generique(acteur, compte)
    return "invitation déjà activée"


def _raison_reinitialiser(acteur, compte):
    if peut_envoyer_lien_reinitialisation(acteur, compte):
        return None
    if not a_droit(acteur, "utilisateurs.reinitialiser", compte):
        return raison_generique(acteur, compte)
    if not compte.is_active:
        return "compte désactivé"
    if not compte.email:
        return "aucune adresse e-mail"
    return "compte pas encore activé (renvoyez plutôt l'invitation)"


def _executer_statut(activer):
    def executer(request, compte):
        from .views import appliquer_statut
        return appliquer_statut(request.user, compte, activer)
    return executer


def _executer_renvoyer(request, compte):
    from .views import renvoyer_invitation
    envoi = renvoyer_invitation(request, compte)
    return "envoi impossible" if envoi.echoue else None


def _executer_reinitialiser(request, compte):
    from .views import envoyer_lien_reinitialisation
    envoi = envoyer_lien_reinitialisation(request, compte)
    return "envoi impossible" if envoi is None or envoi.echoue else None


@dataclass(frozen=True)
class ActionGroupee:
    cle: str
    libelle: str            # « Désactiver »
    participe: str          # « désactivé » (message de fin)
    droit: str              # droit de l'action individuelle
    raison: Callable        # (acteur, compte) -> raison d'ignorer, ou None
    executer: Callable      # (request, compte) -> refus, ou None
    verrou: bool = False    # « dernier administrateur actif » : contrôle sous verrou


ACTIONS = {a.cle: a for a in (
    ActionGroupee("desactiver", "Désactiver", "désactivé", "utilisateurs.desactiver",
                  lambda ac, c: _raison_statut(ac, c, False), _executer_statut(False), verrou=True),
    ActionGroupee("reactiver", "Réactiver", "réactivé", "utilisateurs.desactiver",
                  lambda ac, c: _raison_statut(ac, c, True), _executer_statut(True), verrou=True),
    ActionGroupee("renvoyer", "Renvoyer l'invitation", "invité de nouveau", "utilisateurs.inviter",
                  _raison_renvoyer, _executer_renvoyer),
    ActionGroupee("reinitialiser", "Envoyer un lien de réinitialisation", "prévenu (lien envoyé)",
                  "utilisateurs.reinitialiser", _raison_reinitialiser, _executer_reinitialiser),
)}
# Exclues volontairement : changement de rôle et suppression groupés (trop risqués, voir RAPPORT_TACHE_23.md).


def actions_disponibles(acteur):
    """Actions proposées dans le menu : droit « actions groupées » et droit de l'action individuelle."""
    if not a_droit(acteur, "utilisateurs.actions_groupees"):
        return []
    return [a for a in ACTIONS.values() if a_droit(acteur, a.droit)]


def ids_demandes(post):
    """Identifiants envoyés (entiers distincts, dans l'ordre) ; les valeurs invalides sont ignorées."""
    vus = []
    for v in post.getlist("ids"):
        if v.isdigit() and int(v) not in vus:
            vus.append(int(v))
    return vus


def analyser(acteur, action, ids):
    """(à traiter, ignorés [(compte, raison)]) sans rien écrire. Pour une désactivation, la sélection ne peut pas
    retirer le dernier administrateur actif : les derniers sont ignorés avec cette raison."""
    from .securite import admins_actifs, est_admin_actif
    comptes = {c.pk: c for c in Utilisateur.objects.filter(pk__in=ids)}
    a_traiter, ignores = [], []
    for pk in ids:
        c = comptes.get(pk)
        if c is None:
            continue                                  # supprimé entre-temps : rien à faire
        raison = action.raison(acteur, c)
        (ignores.append((c, raison)) if raison else a_traiter.append(c))
    if action.cle == "desactiver":
        restants = admins_actifs().exclude(pk__in=[c.pk for c in a_traiter]).count()
        if not restants:
            garde = next((c for c in a_traiter if est_admin_actif(c)), None)
            if garde is not None:
                a_traiter.remove(garde)
                ignores.append((garde, "dernier administrateur actif"))
    return a_traiter, ignores


class ActionsGroupeesView(DroitRequisMixin, View):
    """POST ``etape=verifier`` (depuis la liste) : étape de confirmation. POST ``etape=confirmer`` : tout est revalidé,
    puis exécuté compte par compte dans une transaction. GET : retour à la liste."""
    droit = "utilisateurs.actions_groupees"
    http_method_names = ["get", "post"]

    def get(self, request):
        return redirect("utilisateurs:utilisateur_liste")

    def post(self, request):
        action = ACTIONS.get(request.POST.get("action", ""))
        if action is None or action not in actions_disponibles(request.user):
            messages.error(request, "Choisissez une action dans la liste.")
            return redirect("utilisateurs:utilisateur_liste")
        ids = ids_demandes(request.POST)
        if not ids:
            messages.error(request, "Sélectionnez au moins un compte.")
            return redirect("utilisateurs:utilisateur_liste")
        if len(ids) > MAX_COMPTES:
            messages.error(request, f"Une action groupée porte sur {MAX_COMPTES} comptes au plus : vous en avez "
                                    f"sélectionné {len(ids)}. Rien n'a été fait.")
            return redirect("utilisateurs:utilisateur_liste")
        a_traiter, ignores = analyser(request.user, action, ids)
        if request.POST.get("etape") != "confirmer":
            from django.template.response import TemplateResponse
            return TemplateResponse(request, "utilisateurs/actions_groupees_confirmer.html", {
                "action": action, "a_traiter": a_traiter, "ignores": ignores, "ids": ids,
                "retour": request.POST.get("retour", "")})
        return self.executer(request, action, ids)

    def executer(self, request, action, ids):
        traites, ignores = [], []
        try:
            with transaction.atomic():
                if action.verrou:
                    from .views import verrouiller_admins
                    verrouiller_admins()
                a_traiter, ignores = analyser(request.user, action, ids)      # revalidé : la sélection a pu changer
                for compte in a_traiter:
                    refus = action.executer(request, compte)                   # même fonction que l'action unitaire
                    (ignores.append((compte, refus)) if refus else traites.append(compte))
                journaliser(request.user, None, A.ACTION_GROUPEE, operation=action.cle, traites=len(traites),
                            ignores=len(ignores))
        except OperationalError:
            from .views import MSG_OPERATION_CONCURRENTE
            messages.error(request, MSG_OPERATION_CONCURRENTE)
            return redirect("utilisateurs:utilisateur_liste")
        n, m = len(traites), len(ignores)
        texte = f"{n} compte{'s' if n > 1 else ''} {action.participe}{'s' if n > 1 and not action.participe.endswith(')') else ''}"
        if m:
            texte += f", {m} ignoré{'s' if m > 1 else ''}"
        (messages.success if n else messages.warning)(request, texte + ".")
        if m:
            detail = " ; ".join(f"{c.get_full_name() or c.username} : {r}" for c, r in ignores[:15])
            messages.info(request, f"Ignorés : {detail}{' ; …' if m > 15 else ''}.")
        retour = request.POST.get("retour", "")
        return redirect(f"{_url_liste()}?{retour}" if retour else _url_liste())


def _url_liste():
    from django.urls import reverse
    return reverse("utilisateurs:utilisateur_liste")


# ====================================================================== export CSV
COLONNES_EXPORT = ("Identifiant", "Prénom", "Nom", "E-mail", "Téléphone", "Rôle", "Statut", "Inscrit le",
                   "Dernière connexion", "Double authentification")
DEBUTS_DANGEREUX = ("=", "+", "-", "@", "\t", "\r")


def cellule_sure(valeur):
    """Neutralise l'injection de formules (Excel, LibreOffice) : apostrophe devant une cellule « active »."""
    texte = "" if valeur is None else str(valeur)
    return "'" + texte if texte.startswith(DEBUTS_DANGEREUX) else texte


def comptes_exportables(valeurs):
    """Liste filtrée et triée comme la page (filtres.py), sans les comptes anonymisés (filtre SQL, une requête)."""
    qs = filtres.filtrer(Utilisateur.objects.all(), valeurs)
    domaine = email_anonyme(0).split("@", 1)[1]                    # adresse réservée aux comptes anonymisés
    return filtres.trier_par_nom(qs.exclude(email__iendswith="@" + domaine))


def _date(moment, avec_heure=False):
    if moment is None:
        return ""
    return timezone.localtime(moment).strftime("%d/%m/%Y %H:%M" if avec_heure else "%d/%m/%Y")


class ExportView(DroitRequisMixin, View):
    """« Exporter » : la liste filtrée actuelle (pas seulement la page), en CSV UTF-8 avec BOM et « ; »."""
    droit = "utilisateurs.exporter"

    def get(self, request):
        valeurs = filtres.FiltresForm(request.GET).valeurs()
        tampon = io.StringIO()
        tampon.write("﻿")                                     # BOM : Excel reconnaît l'UTF-8
        ecrivain = csv.writer(tampon, delimiter=";", lineterminator="\r\n")
        ecrivain.writerow(COLONNES_EXPORT)
        lignes = 0
        for c in comptes_exportables(valeurs).iterator():
            ecrivain.writerow([cellule_sure(v) for v in (
                c.username, c.first_name, c.last_name, c.email, c.telephone, c.get_role_display(),
                "Actif" if c.is_active else "Désactivé", _date(c.date_joined), _date(c.last_login, True),
                "oui" if c.double_auth_active else "non")])
            lignes += 1
        journaliser(request.user, None, A.EXPORT_UTILISATEURS, lignes=lignes,
                    filtres={k: v for k, v in valeurs.items() if v})
        reponse = HttpResponse(tampon.getvalue().encode("utf-8"), content_type="text/csv; charset=utf-8")
        reponse["Content-Disposition"] = (f'attachment; filename="evenza-utilisateurs-'
                                          f'{timezone.localdate():%Y-%m-%d}.csv"')
        reponse["Cache-Control"] = "no-store"
        return reponse


# ====================================================================== import CSV
MAX_LIGNES = 200
MAX_OCTETS = 1024 * 1024
COLONNES_IMPORT = ("prenom", "nom", "email", "telephone", "role")
SEL_IMPORT = "utilisateurs.import_csv"
DUREE_APERCU = 3600                                               # secondes : l'aperçu signé expire après 1 h


def _normaliser(texte):
    texte = unicodedata.normalize("NFKD", (texte or "").strip().lower())
    return "".join(ch for ch in texte if not unicodedata.combining(ch))


class ImportInvalide(Exception):
    """Fichier refusé en entier (taille, encodage, colonnes, nombre de lignes)."""


def lire_fichier(fichier):
    """Lignes du fichier : [{prenom, nom, email, telephone, role}] (valeurs brutes). Lève ImportInvalide."""
    if fichier.size > MAX_OCTETS:
        raise ImportInvalide("Le fichier dépasse 1 Mo.")
    brut = fichier.read(MAX_OCTETS + 1)
    try:
        texte = brut.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ImportInvalide("Le fichier doit être encodé en UTF-8 (enregistrez-le en « CSV UTF-8 »).") from None
    return lire_texte(texte)


def lire_texte(texte):
    lignes_texte = texte.splitlines()
    entete = next((l for l in lignes_texte if l.strip()), "")
    separateur = ";" if entete.count(";") >= entete.count(",") else ","
    lecteur = csv.reader(io.StringIO(texte), delimiter=separateur)
    try:
        lignes = [l for l in lecteur if any(v.strip() for v in l)]
    except csv.Error:
        raise ImportInvalide("Le fichier n'est pas un CSV lisible.") from None
    if not lignes:
        raise ImportInvalide("Le fichier est vide.")
    colonnes = [_normaliser(v) for v in lignes[0]]
    manquantes = [c for c in COLONNES_IMPORT if c not in colonnes]
    if manquantes:
        raise ImportInvalide("Colonnes manquantes : " + ", ".join(manquantes) +
                             ". Utilisez le fichier modèle (prenom;nom;email;telephone;role).")
    donnees = lignes[1:]
    if not donnees:
        raise ImportInvalide("Le fichier ne contient aucune ligne de compte.")
    if len(donnees) > MAX_LIGNES:
        raise ImportInvalide(f"Le fichier contient {len(donnees)} lignes : {MAX_LIGNES} au plus par import.")
    index = {c: colonnes.index(c) for c in COLONNES_IMPORT}
    return [{c: (l[i].strip() if i < len(l) else "") for c, i in index.items()} for l in donnees]


def _role(valeur):
    """Code de rôle à partir d'un code (« CLIENT ») ou d'un libellé (« Client »), sinon None."""
    v = _normaliser(valeur)
    for code, libelle in Utilisateur.Role.choices:
        if v in (_normaliser(code), _normaliser(libelle)):
            return code
    return None


def analyser_lignes(request, lignes):
    """Valide chaque ligne avec le formulaire de création individuelle (mêmes règles, même liste de rôles pour
    l'acteur). Retourne [{numero, valeurs, ok, raisons, identifiant, role_libelle, form}] ; rien n'est écrit."""
    from .forms import UtilisateurCreationAdminForm
    from .identifiants import generer_identifiant
    resultat, emails_vus, identifiants = [], set(), []
    for numero, l in enumerate(lignes, start=2):                   # ligne 1 : en-tête
        raisons = []
        role = _role(l["role"])
        if not l["role"]:
            raisons.append("rôle manquant")
        elif role is None:
            raisons.append(f"rôle inconnu « {l['role']} »")
        donnees = {"first_name": l["prenom"], "last_name": l["nom"], "email": l["email"],
                   "telephone": l["telephone"], "role": role or ""}
        form = UtilisateurCreationAdminForm(data=donnees, acteur=request.user)
        valide = form.is_valid()
        if not valide:
            for champ, erreurs in form.errors.items():
                if champ == "role" and role is not None:
                    raisons.append(f"rôle interdit « {Utilisateur.Role(role).label} »")
                elif champ != "role":
                    raisons.extend(f"{_LIBELLES.get(champ, champ)} : {e}" for e in erreurs)
        cle = l["email"].strip().lower()
        if cle and cle in emails_vus:
            raisons.append("e-mail en double dans le fichier")
        emails_vus.add(cle)
        identifiant = ""
        if not raisons:
            identifiant = generer_identifiant(l["prenom"], l["nom"], l["email"], exclus=tuple(identifiants))
            identifiants.append(identifiant)
        resultat.append({"numero": numero, "valeurs": l, "ok": not raisons, "raisons": list(dict.fromkeys(raisons)),
                         "identifiant": identifiant, "role_libelle": Utilisateur.Role(role).label if role else "",
                         "form": form})
    return resultat


_LIBELLES = {"first_name": "prénom", "last_name": "nom", "email": "e-mail", "telephone": "téléphone",
             "__all__": "ligne"}


class ImportView(DroitRequisMixin, TemplateView):
    """« Importer des comptes » : étape 1 (fichier → aperçu, aucune écriture, lignes signées), étape 2 (confirmation :
    lignes revalidées, seules les valides sont créées et invitées). Le fichier n'est jamais conservé."""
    droit = "utilisateurs.importer"
    template_name = "utilisateurs/import_comptes.html"

    def get_context_data(self, **kwargs):
        from .forms import ImportComptesForm
        kwargs.setdefault("form", ImportComptesForm())
        # Tâche 29 : colonnes aussi en liste (pastilles et tableau d'exemple de la carte « Format attendu »)
        return super().get_context_data(max_lignes=MAX_LIGNES, colonnes=";".join(COLONNES_IMPORT),
                                        liste_colonnes=COLONNES_IMPORT, **kwargs)

    def post(self, request, *args, **kwargs):
        from .forms import ImportComptesForm
        if request.POST.get("etape") == "confirmer":
            return self.confirmer(request)
        form = ImportComptesForm(request.POST, request.FILES)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        try:
            lignes = lire_fichier(form.cleaned_data["fichier"])
        except ImportInvalide as e:
            form.add_error("fichier", str(e))
            return self.render_to_response(self.get_context_data(form=form))
        apercu = analyser_lignes(request, lignes)
        return self.render_to_response(self.get_context_data(
            form=form, apercu=apercu, nb_ok=sum(1 for l in apercu if l["ok"]),
            nb_erreurs=sum(1 for l in apercu if not l["ok"]),
            jeton=signing.dumps(lignes, salt=SEL_IMPORT, compress=True)))

    def confirmer(self, request):
        try:
            lignes = signing.loads(request.POST.get("jeton", ""), salt=SEL_IMPORT, max_age=DUREE_APERCU)
        except signing.BadSignature:
            messages.error(request, "L'aperçu a expiré ou a été modifié : envoyez de nouveau le fichier.")
            return redirect("utilisateurs:utilisateur_import")
        if not isinstance(lignes, list) or len(lignes) > MAX_LIGNES:
            messages.error(request, "Aperçu invalide : envoyez de nouveau le fichier.")
            return redirect("utilisateurs:utilisateur_import")
        from .views import creer_compte_invite
        crees, erreurs, echecs_envoi = [], 0, 0
        for ligne in analyser_lignes(request, lignes):                    # revalidé : la base a pu changer
            if not ligne["ok"]:
                erreurs += 1
                continue
            try:
                with transaction.atomic():
                    compte, envoi = creer_compte_invite(request, ligne["form"])
                crees.append((compte, envoi))
            except IntegrityError:                                       # e-mail pris au même instant
                erreurs += 1
        journaliser(request.user, None, A.IMPORT_COMPTES, crees=len(crees), erreurs=erreurs)
        n = len(crees)
        if n:
            messages.success(request, f"{n} compte{'s' if n > 1 else ''} créé{'s' if n > 1 else ''} : "
                                      f"{'les invitations partent' if n > 1 else 'l’invitation part'} par e-mail.")
        if erreurs:
            messages.warning(request, f"{erreurs} ligne{'s' if erreurs > 1 else ''} ignorée{'s' if erreurs > 1 else ''} "
                                      "(erreur à l'aperçu ou données changées entre-temps).")
        if not n and not erreurs:
            messages.info(request, "Aucun compte à créer.")
        return redirect("utilisateurs:utilisateur_liste")


class ModeleImportView(DroitRequisMixin, View):
    """Fichier modèle à remplir (en-tête et une ligne d'exemple)."""
    droit = "utilisateurs.importer"

    def get(self, request):
        contenu = "﻿" + ";".join(COLONNES_IMPORT) + "\r\n" + "Nour;Ben Salah;nour@exemple.tn;;Participant\r\n"
        reponse = HttpResponse(contenu.encode("utf-8"), content_type="text/csv; charset=utf-8")
        reponse["Content-Disposition"] = 'attachment; filename="evenza-modele-import.csv"'
        return reponse
