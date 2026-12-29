"""Journal des actions sur les comptes : écriture (``journaliser``) et présentation (phrases, icônes, dates).

``journaliser`` est appelée dans chaque vue et service qui agit sur un compte, dans la MÊME transaction que
l'action (une action annulée ne laisse pas de trace). Elle n'enregistre jamais de mot de passe, de jeton ni de
donnée sensible : les clés suspectes de ``details`` sont écartées.
"""
from datetime import timedelta

from django.utils import timezone

from .models import JournalAction, Utilisateur

A = JournalAction.Action
CLES_INTERDITES = ("password", "mot_de_passe", "mdp", "token", "jeton", "secret", "uid", "lien", "otp")
LIBELLES_CHAMPS = {"username": "identifiant", "first_name": "prénom", "last_name": "nom", "email": "e-mail",
                   "telephone": "téléphone", "photo": "photo", "role": "rôle", "is_active": "statut",
                   "is_staff": "accès à l'administration", "is_superuser": "superutilisateur",
                   "groups": "groupes", "user_permissions": "permissions"}


def libelle(compte):
    return str(compte)[:160] if compte is not None else ""


def _details_surs(details):
    """Écarte toute clé qui pourrait porter un secret (défense en profondeur : les appelants n'en passent pas)."""
    return {k: v for k, v in details.items() if not any(mot in k.lower() for mot in CLES_INTERDITES)}


def journaliser(acteur, cible, action, **details):
    """Ajoute une entrée au journal. ``acteur`` : compte connecté qui agit (None : le système)."""
    acteur = acteur if getattr(acteur, "is_authenticated", False) else None
    return JournalAction.objects.create(
        acteur=acteur, acteur_libelle=libelle(acteur), cible=cible, cible_libelle=libelle(cible),
        action=action, details=_details_surs(details))


def champs_modifies(form):
    """Noms des champs modifiés d'un formulaire de compte (jamais leurs valeurs)."""
    return [c for c in form.changed_data if c in LIBELLES_CHAMPS and c != "role"]   # « retirer_photo » : à part


# ---------------------------------------------------------------- présentation
ICONES = {A.CREATION: "plus", A.INVITATION: "document", A.INVITATION_RENVOYEE: "document",
          A.MODIFICATION: "modifier", A.CHANGEMENT_ROLE: "profil", A.DESACTIVATION: "fermer",
          A.REACTIVATION: "coche", A.SUPPRESSION: "supprimer", A.LIEN_REINITIALISATION: "bouclier",
          A.MOT_DE_PASSE_MODIFIE: "bouclier", A.CONNEXION_BLOQUEE: "alerte", A.ANONYMISATION: "supprimer",
          # Tâche 16 : clés d'accès (Face ID, WebAuthn)
          A.CLE_AJOUTEE: "empreinte", A.CLE_RETIREE: "fermer", A.CLES_REVOQUEES: "bouclier",
          A.CONNEXION_CLE: "empreinte",
          # Tâche 17 : fonctionnalités de compte
          A.DOUBLE_AUTH_ACTIVEE: "bouclier", A.DOUBLE_AUTH_DESACTIVEE: "fermer", A.CODE_ECHOUE: "alerte",
          A.SESSION_FERMEE: "deconnexion", A.SESSIONS_FERMEES: "deconnexion", A.CONNEXION_LIEN: "enveloppe",
          A.EXPORT_DONNEES: "document", A.GOOGLE_ASSOCIE: "coche", A.GOOGLE_DISSOCIE: "fermer",
          A.CONNEXION_GOOGLE: "profil",
          A.CARTE_VERIFIEE: "coche",                                          # Tâche 19
          # Tâche 22 : droits fins
          A.DROITS_ROLE_MODIFIES: "cadenas", A.DROIT_ACCORDE: "cadenas", A.DROIT_RETIRE: "fermer",
          A.DROITS_REINITIALISES: "cadenas",
          # Tâche 23
          A.ACTION_GROUPEE: "utilisateurs", A.EXPORT_UTILISATEURS: "document", A.IMPORT_COMPTES: "plus",
          A.PREAVIS_INACTIVITE: "alerte",                                     # Tâche 25
          A.DOCUMENT_PUBLIE: "document",                                      # Tâche 26
          A.CONSULTATION_DEBUT: "voir", A.CONSULTATION_FIN: "voir"}           # Tâche 27


def _role(valeur):
    return Utilisateur.Role(valeur).label if valeur in Utilisateur.Role.values else valeur


def phrase(entree):
    """Phrase en français décrivant l'entrée (ex. « Rôle changé : Participant → Organisateur »)."""
    d = entree.details or {}
    action = entree.action
    if action == A.CREATION:
        return "Compte créé lors de l'inscription" if d.get("origine") == "inscription" else "Compte créé"
    if action == A.CHANGEMENT_ROLE:
        return f"Rôle changé : {_role(d.get('ancien', '?'))} → {_role(d.get('nouveau', '?'))}"
    if action == A.MODIFICATION:
        champs = [LIBELLES_CHAMPS.get(c, c) for c in d.get("champs", [])]
        if d.get("photo") == "retirée":                                              # Tâche 21
            champs.append("photo retirée")
        return f"Compte modifié : {', '.join(champs)}" if champs else "Compte modifié"
    if action == A.DESACTIVATION and d.get("motif") == "inactivite":                 # Tâche 25
        return "Compte désactivé automatiquement (inactivité)"
    if action == A.DESACTIVATION and d.get("motif"):
        return f"Compte désactivé ({d['motif']})"
    if action == A.DOCUMENT_PUBLIE:                                                 # Tâche 26
        from .models import DocumentLegal
        types = dict(DocumentLegal.Type.choices)
        return f"{types.get(d.get('document'), 'Document légal')} : version {d.get('version', '?')} publiée"
    if action == A.CONSULTATION_DEBUT:                                              # Tâche 27
        from .consultation import libelle_motif
        return f"Espace consulté en lecture seule (« Voir en tant que ») · motif : {libelle_motif(d).lower()}"
    if action == A.CONSULTATION_FIN:
        fin = {"retour": "retour au compte", "expiration": "15 minutes écoulées", "deconnexion": "déconnexion",
               "compte_indisponible": "compte plus consultable"}.get(d.get("fin"), "terminée")
        return (f"Fin de la consultation ({fin}) · {d.get('duree_min', '?')} min, "
                f"{d.get('pages', 0)} page{'s' if d.get('pages', 0) > 1 else ''} vue{'s' if d.get('pages', 0) > 1 else ''}")
    if action == A.PREAVIS_INACTIVITE:
        return (f"Préavis d'inactivité envoyé (désactivation prévue le {_date_fr(d['echeance'])})"
                if d.get("echeance") else "Préavis d'inactivité envoyé")
    if action in (A.CLE_AJOUTEE, A.CLE_RETIREE, A.CONNEXION_CLE):                  # Tâche 16 : nom de l'appareil
        debut = {A.CLE_AJOUTEE: "Face ID activé", A.CLE_RETIREE: "Appareil retiré",
                 A.CONNEXION_CLE: "Connexion avec Face ID"}[action]
        return f"{debut} : {d['appareil']}" if d.get("appareil") else debut
    if action == A.CLES_REVOQUEES:
        n = d.get("nombre")
        return f"Appareils révoqués ({n})" if n else "Appareils révoqués"
    if action == A.CARTE_VERIFIEE:                                                 # Tâche 19
        return ("Carte de membre vérifiée : compte actif" if d.get("resultat") == "valide"
                else "Carte de membre vérifiée : carte non valide")
    if action in (A.DROIT_ACCORDE, A.DROIT_RETIRE):                                # Tâche 22
        return _phrase_droit(action, d)
    if action == A.DROITS_ROLE_MODIFIES:
        n = len(d.get("changements", []))
        return f"Droits des rôles modifiés ({n} changement{'s' if n > 1 else ''})" if n else "Droits des rôles modifiés"
    if action == A.DROITS_REINITIALISES:
        return "Droits des rôles rétablis aux valeurs par défaut"
    if action == A.ACTION_GROUPEE:                                                 # Tâche 23
        from .actions_groupees import ACTIONS
        nom = ACTIONS[d["operation"]].libelle.lower() if d.get("operation") in ACTIONS else d.get("operation", "?")
        return f"Action groupée « {nom} » : {d.get('traites', 0)} traité(s), {d.get('ignores', 0)} ignoré(s)"
    if action == A.EXPORT_UTILISATEURS:
        return f"Liste des comptes exportée ({d.get('lignes', 0)} ligne(s))"
    if action == A.IMPORT_COMPTES:
        return f"Import de comptes : {d.get('crees', 0)} créé(s), {d.get('erreurs', 0)} ligne(s) en erreur"
    if action == A.SESSION_FERMEE:                                                 # Tâche 17
        return f"Session fermée : {d['appareil']}" if d.get("appareil") else "Session fermée"
    if action == A.SESSIONS_FERMEES:
        n = d.get("nombre")
        debut = ("Autres sessions fermées après le changement de mot de passe" if d.get("origine") == "mot_de_passe"
                 else "Autres sessions fermées")
        return f"{debut} ({n})" if n else debut
    if action == A.CODE_ECHOUE:
        return ("Code d'activation incorrect" if d.get("objet") == "activation"
                else "Code de connexion incorrect")
    if action == A.MOT_DE_PASSE_MODIFIE and d.get("origine") == "activation":
        return "Compte activé : mot de passe choisi"
    if action == A.MOT_DE_PASSE_MODIFIE and d.get("origine") == "oubli":
        return "Mot de passe modifié (mot de passe oublié)"
    return {A.INVITATION: "Invitation envoyée", A.INVITATION_RENVOYEE: "Invitation renvoyée",
            A.DESACTIVATION: "Compte désactivé", A.REACTIVATION: "Compte réactivé",
            A.SUPPRESSION: "Compte supprimé", A.LIEN_REINITIALISATION: "Lien de réinitialisation envoyé",
            A.MOT_DE_PASSE_MODIFIE: "Mot de passe modifié",
            A.CONNEXION_BLOQUEE: "Connexion bloquée après plusieurs échecs",
            A.ANONYMISATION: "Compte supprimé par son titulaire (données anonymisées)",
            # Tâche 17
            A.DOUBLE_AUTH_ACTIVEE: "Double authentification activée",
            A.DOUBLE_AUTH_DESACTIVEE: "Double authentification désactivée",
            A.CONNEXION_LIEN: "Connexion par lien e-mail", A.EXPORT_DONNEES: "Données du compte téléchargées",
            A.GOOGLE_ASSOCIE: "Compte Google associé", A.GOOGLE_DISSOCIE: "Compte Google dissocié",
            A.CONNEXION_GOOGLE: "Connexion avec Google"}.get(action, entree.get_action_display())


def _phrase_droit(action, d):
    from .droits import CATALOGUE
    droit = CATALOGUE.get(d.get("code", ""))
    nom = f"« {droit.libelle} »" if droit else d.get("code", "?")
    if action == A.DROIT_RETIRE:
        return f"Droit retiré : {nom}" + (f" ({d['raison']})" if d.get("raison") else "")
    fin = d.get("date_fin")
    if fin:
        annee, mois, jour = fin.split("-")
        return f"Droit accordé : {nom} jusqu'au {jour}/{mois}/{annee}"
    return f"Droit accordé : {nom}"


def auteur(entree):
    """Qui a agi : « Système », « l'utilisateur lui-même » ou le libellé de l'acteur au moment de l'action."""
    if not entree.acteur_id and not entree.acteur_libelle:
        return "Système"
    if (entree.acteur_id and entree.acteur_id == entree.cible_id) or entree.details.get("soi_meme"):
        return "l'utilisateur lui-même"
    return entree.acteur_libelle or "Compte supprimé"


def date_relative(moment, maintenant=None):
    ecart = (maintenant or timezone.now()) - moment
    if ecart < timedelta(minutes=1):
        return "À l'instant"
    if ecart < timedelta(hours=1):
        return f"Il y a {int(ecart.total_seconds() // 60)} min"
    if ecart < timedelta(days=1):
        return f"Il y a {int(ecart.total_seconds() // 3600)} h"
    if ecart < timedelta(days=30):
        return f"Il y a {ecart.days} j"
    return timezone.localtime(moment).strftime("%d/%m/%Y")


def preparer(entrees):
    """Ajoute phrase, icône, auteur et date relative à chaque entrée (aucune requête : champs copiés)."""
    maintenant = timezone.now()
    for e in entrees:
        e.phrase, e.icone, e.auteur = phrase(e), ICONES.get(e.action, "info"), auteur(e)
        e.quand = date_relative(e.date, maintenant)
    return entrees


def historique(compte, limite=None):
    """Actions concernant ce compte, les plus récentes d'abord (une seule requête)."""
    qs = JournalAction.objects.filter(cible=compte).only(
        "date", "acteur_id", "acteur_libelle", "cible_id", "cible_libelle", "action", "details")
    return preparer(list(qs[:limite] if limite else qs))


def _date_fr(iso):
    """« 2026-03-14 » → « 14/03/2026 » (valeur stockée dans details, Tâche 25)."""
    try:
        a, m, j = iso.split("-")
        return f"{j}/{m}/{a}"
    except (AttributeError, ValueError):
        return str(iso)
