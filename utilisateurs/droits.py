"""Droits fins par rôle et droits individuels (Tâche 22, « RBAC dynamique »).

Les 5 rôles restent fixes (``Utilisateur.Role``). Ce module ajoute par-dessus :
  - un CATALOGUE de droits déclaré dans le code (chaque droit est vérifié quelque part : on ne peut pas en créer
    depuis l'interface) ;
  - la MATRICE rôles × droits (modèle ``DroitRole`` ; absence de ligne = valeur par défaut du catalogue) ;
  - les ACCORDS individuels, éventuellement temporaires (modèle ``DroitAccorde``).

La règle d'accès elle-même est ``core.permissions.a_droit`` (une seule source de vérité) ; ce module fournit le
catalogue, la lecture (avec cache par requête) et les opérations d'écriture, toutes journalisées.

Garde-fous du catalogue :
  - ``plafond`` : rôles qui PEUVENT recevoir le droit (par la matrice ou individuellement) ; jamais un rôle externe
    pour un droit de gestion ;
  - ``verrouille`` : rôles à qui on ne peut pas retirer le droit dans la matrice ;
  - ``requiert`` : droits sans lesquels celui-ci n'a pas de sens (ex. agir sur un compte suppose de le voir).
"""
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from django.core.checks import Error, register
from django.db import transaction
from django.utils import timezone

from .models import DroitAccorde, DroitRole, JournalAction, Utilisateur

R = Utilisateur.Role
A = JournalAction.Action

TOUS_LES_ROLES = tuple(R.values)
ROLES_INTERNES = (R.ADMIN, R.ORGANISATEUR)          # l'agence ; les autres rôles sont externes
DUREE_MAX_SENSIBLE = 90                              # jours : un droit sensible est toujours temporaire
RACCOURCIS_DUREE = (7, 30, 90)


class DroitInconnu(LookupError):
    """Code absent du catalogue : une faute de frappe ne doit jamais refuser l'accès sans bruit."""


@dataclass(frozen=True)
class Droit:
    code: str                      # identifiant stable « <module>.<action> »
    libelle: str
    description: str
    module: str                    # regroupement à l'écran
    par_defaut: frozenset          # rôles qui ont le droit par défaut (reproduit EXACTEMENT l'accès d'avant)
    plafond: frozenset             # rôles qui peuvent recevoir ce droit
    verrouille: frozenset          # rôles à qui on ne peut pas le retirer
    sensible: bool = False         # avertissement + étape de confirmation ; accord individuel toujours temporaire
    requiert: tuple = ()           # droits indispensables (cochés automatiquement, vérifiés par a_droit)

    def dans_plafond(self, role):
        return role in self.plafond


def _d(code, libelle, description, plafond, sensible, requiert=("utilisateurs.voir",)):
    admin = frozenset({R.ADMIN})
    return Droit(code=code, libelle=libelle, description=description, module="Utilisateurs", par_defaut=admin,
                 plafond=frozenset(plafond), verrouille=admin, sensible=sensible, requiert=requiert)


_DELEGABLE = (R.ADMIN, R.ORGANISATEUR)
_ADMIN = (R.ADMIN,)

# Ordre d'affichage = ordre de déclaration. Chaque code correspond à une action qui EXISTE déjà (inventaire Tâche 22).
CATALOGUE = {d.code: d for d in (
    _d("utilisateurs.voir", "Consulter les comptes",
       "Liste des comptes, fiche et panneau de détail, en lecture seule.", _DELEGABLE, False, requiert=()),
    _d("utilisateurs.voir_journal", "Consulter l'historique",
       "Historique des actions sur un compte (journal), sur la fiche, le panneau et la page « Voir tout ».",
       _DELEGABLE, False),
    _d("utilisateurs.inviter", "Inviter un compte",
       "Créer un compte et envoyer l'invitation, renvoyer une invitation. Hors Administrateur : comptes "
       "Participant et Client seulement.", _DELEGABLE, True),
    _d("utilisateurs.reinitialiser", "Envoyer un lien de réinitialisation",
       "Envoyer au titulaire un lien pour choisir un nouveau mot de passe (il ne voit jamais le lien).",
       _DELEGABLE, True),
    _d("utilisateurs.modifier", "Modifier les informations",
       "Nom, e-mail, téléphone, retrait de la photo (hors rôle).", _ADMIN, True),
    _d("utilisateurs.changer_role", "Changer le rôle", "Changer le rôle d'un compte, après confirmation.",
       _ADMIN, True, requiert=("utilisateurs.voir", "utilisateurs.modifier")),
    _d("utilisateurs.desactiver", "Désactiver ou réactiver", "Bloquer ou rétablir la connexion d'un compte.",
       _ADMIN, True),
    _d("utilisateurs.supprimer", "Supprimer un compte",
       "Suppression définitive, refusée si des données d'autres utilisateurs en dépendent.", _ADMIN, True),
    _d("utilisateurs.revoquer_cles", "Révoquer les appareils Face ID",
       "Retirer toutes les clés d'accès d'un compte.", _ADMIN, True),
    _d("utilisateurs.gerer_droits", "Gérer les rôles et les droits",
       "Matrice des rôles et droits individuels. Jamais délégable.", _ADMIN, True),
    # Tâche 23 : actions groupées, export et import CSV
    _d("utilisateurs.actions_groupees", "Actions groupées",
       "Désactiver, réactiver, renvoyer l'invitation ou envoyer un lien de réinitialisation à plusieurs comptes "
       "(100 au plus). Chaque compte reste vérifié avec le droit de l'action individuelle.", _ADMIN, True),
    _d("utilisateurs.exporter", "Exporter la liste (CSV)",
       "Télécharger la liste filtrée des comptes. Jamais de mot de passe, de photo ni de compte anonymisé.",
       _DELEGABLE, True),
    _d("utilisateurs.importer", "Importer des comptes (CSV)",
       "Créer et inviter jusqu'à 200 comptes depuis un fichier, après un aperçu.", _DELEGABLE, True,
       requiert=("utilisateurs.voir", "utilisateurs.inviter")),
    # Tâche 24
    _d("utilisateurs.statistiques", "Voir les statistiques des comptes",
       "Page « Statistiques » (chiffres agrégés, aucune donnée personnelle) et carte de la vue d'ensemble.",
       _DELEGABLE, False, requiert=()),
    # Tâche 26
    _d("utilisateurs.documents_legaux", "Publier les documents légaux",
       "Conditions d'utilisation et politique de confidentialité : nouvelle version que chaque compte devra accepter.",
       _ADMIN, True, requiert=()),
    # Tâche 27 : plafond = rôle Administrateur, qui l'a déjà (verrouillé) → jamais accordable individuellement.
    _d("utilisateurs.voir_en_tant_que", "Voir en tant que",
       "Parcourir Évenza comme le voit un autre compte (non administrateur), en lecture seule, 15 minutes au plus, "
       "avec un motif journalisé. Exige une connexion par double authentification ou Face ID.", _ADMIN, True),
)}

CODE_NON_DELEGABLE = "utilisateurs.gerer_droits"


def droit(code):
    try:
        return CATALOGUE[code]
    except KeyError:
        raise DroitInconnu(f"Droit inconnu : {code!r}. Déclarez-le dans utilisateurs.droits.CATALOGUE.") from None


def modules_du_catalogue():
    """[(module, [Droit, …])] dans l'ordre de déclaration."""
    groupes = {}
    for d in CATALOGUE.values():
        groupes.setdefault(d.module, []).append(d)
    return list(groupes.items())


def erreurs_catalogue(catalogue=None):
    """Incohérences du catalogue (vide si tout va bien) : vérifiées au démarrage (``manage.py check``) et par test."""
    erreurs = []
    for code, d in (catalogue or CATALOGUE).items():
        if code != d.code:
            erreurs.append(f"{code} : clé différente du code {d.code!r}")
        if not d.par_defaut <= d.plafond:
            erreurs.append(f"{code} : par_defaut hors du plafond")
        if not d.verrouille <= d.par_defaut:
            erreurs.append(f"{code} : verrouillé hors de par_defaut")
        if not d.plafond <= set(TOUS_LES_ROLES):
            erreurs.append(f"{code} : rôle inconnu dans le plafond")
        if not d.plafond <= set(ROLES_INTERNES):
            erreurs.append(f"{code} : un droit de gestion ne peut pas être accordé à un rôle externe")
        if code == CODE_NON_DELEGABLE and d.plafond != {R.ADMIN}:
            erreurs.append(f"{code} : réservé à l'Administrateur")
        for dep in d.requiert:
            if dep not in (catalogue or CATALOGUE):
                erreurs.append(f"{code} : requiert un droit inconnu {dep!r}")
            elif not d.plafond <= (catalogue or CATALOGUE)[dep].plafond:
                erreurs.append(f"{code} : son plafond dépasse celui de {dep}")
    return erreurs


@register()
def verifier_catalogue(app_configs=None, **kwargs):
    return [Error(e, id="utilisateurs.E022") for e in erreurs_catalogue()]


# ================================================================== lecture (cache par requête)
ATTRIBUT_CACHE = "_droits_cache"


def maintenant():
    return timezone.now()


def accords_actifs(qs=None, moment=None):
    """Accords individuels actifs : non retirés, commencés, sans fin ou fin dans le futur (calculé à la lecture :
    aucune tâche planifiée)."""
    from django.db.models import Q
    moment = moment or maintenant()
    qs = DroitAccorde.objects.all() if qs is None else qs
    return qs.filter(revoque_le__isnull=True, date_debut__lte=moment).filter(
        Q(date_fin__isnull=True) | Q(date_fin__gt=moment))


def lire_matrice():
    """{(role, code): accorde} : seules les cellules modifiées par rapport au catalogue (une requête)."""
    return {(r, c): a for r, c, a in DroitRole.objects.values_list("role", "code", "accorde")}


def _cache(user):
    """Matrice et accords du compte, lus UNE fois par objet ``user`` (donc une fois par requête). Un compte non
    enregistré (compte fictif de ``roles``) n'a pas d'accord individuel : aucune requête pour eux."""
    cache = getattr(user, ATTRIBUT_CACHE, None)
    if cache is None:
        accords = {}
        if user.pk:
            for a in accords_actifs(DroitAccorde.objects.filter(utilisateur_id=user.pk)).select_related("accorde_par"):
                accords[a.code] = a
        cache = {"matrice": None, "accords": accords}
        setattr(user, ATTRIBUT_CACHE, cache)
    if cache["matrice"] is None:
        cache["matrice"] = lire_matrice()
    return cache


def oublier_cache(user):
    """À appeler après une écriture qui concerne ``user`` (matrice ou accords) dans la même requête."""
    if user is not None and hasattr(user, ATTRIBUT_CACHE):
        try:
            delattr(user, ATTRIBUT_CACHE)
        except AttributeError:
            pass


def valeur_role(role, code, matrice):
    """Le rôle a-t-il ce droit (hors accord individuel) ? Verrouillé : toujours ; sinon ligne, sinon défaut."""
    d = droit(code)
    if role not in d.plafond:
        return False
    if role in d.verrouille:
        return True
    return matrice.get((role, code), role in d.par_defaut)


def droit_brut(user, code):
    """Étapes 3 à 5 de ``a_droit`` (sans les contrôles de compte ni la cible). Lit le cache seulement si nécessaire :
    un rôle hors plafond ou verrouillé ne déclenche aucune requête."""
    d = droit(code)
    role = user.role
    if role not in d.plafond:
        return False
    if role in d.verrouille:
        return True
    cache = _cache(user)
    return valeur_role(role, code, cache["matrice"]) or code in cache["accords"]


# ================================================================== droits effectifs (fiche d'un compte)
def libelle_role(role):
    return R(role).label if role in R.values else role


def droits_effectifs(compte):
    """[{droit, source, accord}] des droits que ``compte`` possède, avec leur origine (pour l'affichage).
    Utilise ``a_droit`` : aucune deuxième règle."""
    from core.permissions import a_droit

    resultat = []
    if compte.is_superuser and compte.is_active:
        return [{"droit": d, "source": "Tous les droits (superutilisateur)", "accord": None}
                for d in CATALOGUE.values()]
    accords = _cache(compte)["accords"] if compte.pk else {}
    for d in CATALOGUE.values():
        if not a_droit(compte, d.code):
            continue
        if valeur_role(compte.role, d.code, _cache(compte)["matrice"]):
            source, accord = f"Rôle {libelle_role(compte.role)}", None
        else:
            accord = accords.get(d.code)
            source = source_accord(accord)
        resultat.append({"droit": d, "source": source, "accord": accord})
    return resultat


def source_accord(accord):
    if accord is None:
        return ""
    par = str(accord.accorde_par) if accord.accorde_par_id else "un compte supprimé"
    fin = f" jusqu'au {timezone.localtime(accord.date_fin):%d/%m/%Y}" if accord.date_fin else " sans date de fin"
    return f"Accordé par {par}{fin} · {accord.motif}"


def accords_ouverts(compte):
    """Accords non retirés et non expirés (y compris ceux qui n'ont pas encore commencé)."""
    from django.db.models import Q
    return (DroitAccorde.objects.filter(utilisateur=compte, revoque_le__isnull=True)
            .filter(Q(date_fin__isnull=True) | Q(date_fin__gt=maintenant()))
            .select_related("accorde_par").order_by("date_debut", "pk"))


def accords_termines(compte):
    """Historique : accords retirés ou expirés, les plus récents d'abord."""
    from django.db.models import Q
    return (DroitAccorde.objects.filter(utilisateur=compte)
            .filter(Q(revoque_le__isnull=False) | Q(date_fin__lte=maintenant()))
            .select_related("accorde_par", "revoque_par").order_by("-date_debut", "-pk"))


def codes_accordables(compte):
    """Droits qu'on peut accorder individuellement à ``compte`` : dans le plafond de son rôle, qu'il n'a pas déjà
    (par son rôle ou un accord ouvert). Aucun pour un superutilisateur (il a déjà tout)."""
    from core.permissions import a_droit
    if compte.is_superuser:
        return []
    ouverts = set(accords_ouverts(compte).values_list("code", flat=True))
    return [d for d in CATALOGUE.values()
            if d.dans_plafond(compte.role) and d.code not in ouverts and d.code != CODE_NON_DELEGABLE
            and not a_droit(compte, d.code)]


# ================================================================== matrice : validation et enregistrement
def matrice_effective(matrice=None):
    """{(role, code): bool} pour toutes les cellules dans le plafond."""
    matrice = lire_matrice() if matrice is None else matrice
    return {(r, d.code): valeur_role(r, d.code, matrice) for d in CATALOGUE.values() for r in d.plafond}


def normaliser_matrice(cochees):
    """Valide une matrice envoyée (ensemble de cellules (role, code) cochées).

    Retourne ``(valeurs, erreurs, ajouts)`` :
      - ``valeurs`` : {(role, code): bool} pour toutes les cellules dans le plafond ;
      - ``erreurs`` : refus (cellule hors plafond, droit verrouillé décoché, droit non délégable) ;
      - ``ajouts`` : cellules cochées automatiquement pour respecter ``requiert``.
    """
    erreurs, ajouts = [], []
    for role, code in sorted(cochees):
        d = CATALOGUE.get(code)
        if d is None or role not in TOUS_LES_ROLES:
            erreurs.append("Une case envoyée ne correspond à aucun droit connu.")
        elif code == CODE_NON_DELEGABLE and role != R.ADMIN:
            erreurs.append(f"« {d.libelle} » est réservé à l'Administrateur : il ne peut pas être délégué.")
        elif role not in d.plafond:
            erreurs.append(f"Le rôle {libelle_role(role)} ne peut pas recevoir « {d.libelle} ».")
    valeurs = {}
    for d in CATALOGUE.values():
        for role in d.plafond:
            coche = (role, d.code) in cochees
            if role in d.verrouille and not coche:
                erreurs.append(f"« {d.libelle} » ne peut pas être retiré au rôle {libelle_role(role)} (verrouillé).")
                coche = True
            valeurs[(role, d.code)] = coche
    # dépendances : un droit d'action coche automatiquement les droits qu'il requiert
    change = True
    while change:
        change = False
        for (role, code), coche in list(valeurs.items()):
            if not coche:
                continue
            for dep in droit(code).requiert:
                if not valeurs.get((role, dep)):
                    valeurs[(role, dep)] = True
                    ajouts.append((role, dep, code))
                    change = True
    return valeurs, list(dict.fromkeys(erreurs)), ajouts


def changements_matrice(nouvelles, actuelles=None):
    """[{role, code, droit, accorde}] des cellules qui changent par rapport à la matrice actuelle."""
    actuelles = matrice_effective() if actuelles is None else actuelles
    return [{"role": r, "code": c, "droit": droit(c), "accorde": v}
            for (r, c), v in sorted(nouvelles.items(), key=lambda x: (TOUS_LES_ROLES.index(x[0][0]),
                                                                        list(CATALOGUE).index(x[0][1])))
            if actuelles.get((r, c)) != v]


def comptes_actifs_par_role(roles):
    """{role: nombre de comptes actifs non superutilisateurs} (une requête)."""
    from django.db.models import Count
    lignes = (Utilisateur.objects.filter(is_active=True, is_superuser=False, role__in=list(roles))
              .order_by().values_list("role").annotate(n=Count("pk")))
    return {r: n for r, n in lignes}


def empreinte_matrice(matrice=None):
    """Signature courte de la matrice actuelle : une confirmation préparée sur un autre état est redemandée."""
    import hashlib
    valeurs = matrice_effective(matrice)
    texte = ";".join(f"{r}:{c}:{int(v)}" for (r, c), v in sorted(valeurs.items()))
    return hashlib.sha256(texte.encode()).hexdigest()[:16]


def enregistrer_matrice(acteur, valeurs):
    """Enregistre la matrice (déjà normalisée) : une ligne seulement pour les cellules différentes du défaut, et UNE
    entrée de journal ``DROITS_ROLE_MODIFIES`` avec la liste des changements. Retourne les changements."""
    from .journal import journaliser
    with transaction.atomic():
        changes = changements_matrice(valeurs)
        if not changes:
            return []
        for ch in changes:
            d = ch["droit"]
            if ch["accorde"] == (ch["role"] in d.par_defaut):
                DroitRole.objects.filter(role=ch["role"], code=ch["code"]).delete()   # retour au défaut
            else:
                DroitRole.objects.update_or_create(role=ch["role"], code=ch["code"],
                                                   defaults={"accorde": ch["accorde"], "modifie_par": acteur})
        journaliser(acteur, None, A.DROITS_ROLE_MODIFIES,
                    changements=[{"role": ch["role"], "code": ch["code"], "accorde": ch["accorde"]}
                                 for ch in changes])
    oublier_cache(acteur)
    return changes


def reinitialiser_matrice(acteur):
    """« Rétablir les valeurs par défaut » : supprime toutes les lignes ``DroitRole`` (journalisé)."""
    from .journal import journaliser
    with transaction.atomic():
        roles_touches = sorted(set(DroitRole.objects.values_list("role", flat=True)))
        nombre, _ = DroitRole.objects.all().delete()
        if nombre:
            journaliser(acteur, None, A.DROITS_REINITIALISES, roles=roles_touches, nombre=nombre)
    oublier_cache(acteur)
    return nombre


# ================================================================== accords individuels
def fin_de_journee(jour):
    """Date de fin saisie (jour inclus) → 23:59:59 heure locale de ce jour."""
    return timezone.make_aware(datetime.combine(jour, time(23, 59, 59)))


def date_fin_max():
    return timezone.localdate() + timedelta(days=DUREE_MAX_SENSIBLE)


def motif_refus_accord(acteur, compte, code, date_fin=None):
    """Garde-fous serveur d'un accord individuel (None : accord possible)."""
    from core.permissions import a_droit
    d = CATALOGUE.get(code)
    if d is None:
        return "Ce droit n'existe pas."
    if not a_droit(acteur, CODE_NON_DELEGABLE, compte):
        return "Vous ne pouvez pas gérer les droits de ce compte."
    if acteur.pk == compte.pk:
        return "Vous ne pouvez pas vous accorder un droit à vous-même."
    if not compte.is_active:
        return "Ce compte est désactivé : réactivez-le avant de lui accorder un droit."
    if code == CODE_NON_DELEGABLE:
        return f"« {d.libelle} » ne s'accorde jamais individuellement."
    if not d.dans_plafond(compte.role):
        return f"Le rôle {libelle_role(compte.role)} ne peut pas recevoir « {d.libelle} »."
    if d.sensible and date_fin is None:
        return f"« {d.libelle} » est un droit sensible : une date de fin est obligatoire."
    if date_fin is not None:
        if date_fin <= maintenant():
            return "La date de fin doit être dans le futur."
        if timezone.localtime(date_fin).date() > date_fin_max():
            return f"La date de fin ne peut pas dépasser {DUREE_MAX_SENSIBLE} jours."
    if d not in codes_accordables(compte):
        return f"Ce compte a déjà « {d.libelle} »."
    return None


def _clore_expires(compte, code):
    """Un accord expiré n'est pas retiré : on le clôt à sa date de fin (sans auteur) pour libérer la contrainte
    « un seul accord ouvert par (utilisateur, code) »."""
    for a in DroitAccorde.objects.filter(utilisateur=compte, code=code, revoque_le__isnull=True,
                                         date_fin__lte=maintenant()):
        a.revoque_le = a.date_fin
        a.save(update_fields=["revoque_le"])


def accorder(acteur, compte, code, motif, date_fin=None, request=None):
    """Accorde ``code`` à ``compte`` (et les droits qu'il requiert, avec la même date de fin, s'il ne les a pas).
    Journalisé (``DROIT_ACCORDE``) ; e-mail informatif après validation. Retourne (accords, refus)."""
    from core.permissions import a_droit

    from .journal import journaliser
    refus = motif_refus_accord(acteur, compte, code, date_fin)
    if refus:
        return [], refus
    crees = []
    with transaction.atomic():
        codes = [dep for dep in droit(code).requiert if not a_droit(compte, dep)] + [code]
        for c in codes:
            _clore_expires(compte, c)
            if DroitAccorde.objects.filter(utilisateur=compte, code=c, revoque_le__isnull=True).exists():
                continue
            a = DroitAccorde.objects.create(utilisateur=compte, code=c, accorde_par=acteur, motif=motif[:200],
                                            date_fin=date_fin)
            journaliser(acteur, compte, A.DROIT_ACCORDE, code=c, motif=a.motif,
                        date_fin=timezone.localtime(date_fin).date().isoformat() if date_fin else None)
            crees.append(a)
            oublier_cache(compte)
        if crees:
            from .notifications import envoyer_acces_modifies
            envoyer_acces_modifies(request, compte, [droit(a.code) for a in crees], accorde=True, date_fin=date_fin)
    return crees, None


def motif_refus_retrait(acteur, accord):
    from core.permissions import a_droit
    if not a_droit(acteur, CODE_NON_DELEGABLE, accord.utilisateur):
        return "Vous ne pouvez pas gérer les droits de ce compte."
    if accord.revoque_le is not None:
        return "Ce droit a déjà été retiré."
    if accord.date_fin is not None and accord.date_fin <= maintenant():
        return "Ce droit a déjà expiré."
    return None


def retirer(acteur, accord, motif="", request=None, envoyer_mail=True):
    """Retire un accord (jamais de suppression : ``revoque_le`` et ``revoque_par`` remplis). Journalisé."""
    from .journal import journaliser
    refus = motif_refus_retrait(acteur, accord)
    if refus:
        return refus
    with transaction.atomic():
        _retirer_sans_controle(acteur, accord, motif)
        if envoyer_mail:
            from .notifications import envoyer_acces_modifies
            envoyer_acces_modifies(request, accord.utilisateur, [droit(accord.code)], accorde=False)
    oublier_cache(accord.utilisateur)
    return None


def _retirer_sans_controle(acteur, accord, motif=""):
    from .journal import journaliser
    accord.revoque_le, accord.revoque_par = maintenant(), acteur
    accord.save(update_fields=["revoque_le", "revoque_par"])
    details = {"code": accord.code, "motif": accord.motif}
    if motif:
        details["raison"] = motif
    journaliser(acteur, accord.utilisateur, A.DROIT_RETIRE, **details)


def accords_hors_plafond(compte, nouveau_role):
    """Accords ouverts de ``compte`` qui sortiront du plafond de ``nouveau_role`` (lecture seule)."""
    return [a for a in accords_ouverts(compte) if not droit(a.code).dans_plafond(nouveau_role)]


def retirer_hors_plafond(acteur, compte, nouveau_role, request=None):
    """Changement de rôle : retire (et journalise) les accords qui sortent du plafond du nouveau rôle. À appeler dans
    la transaction du changement de rôle. Un seul e-mail récapitulatif."""
    retires = accords_hors_plafond(compte, nouveau_role)
    for a in retires:
        _retirer_sans_controle(acteur, a, motif="changement de rôle")
    if retires:
        from .notifications import envoyer_acces_modifies
        envoyer_acces_modifies(request, compte, [droit(a.code) for a in retires], accorde=False)
        oublier_cache(compte)
    return retires
