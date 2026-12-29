"""Tâche 16 B : « Centre de sécurité » de l'onglet Sécurité de « Mon profil ».

Uniquement de la présentation : ce module LIT le compte, ses clés d'accès et son journal, et prépare ce que le
gabarit affiche (score, tuiles, cartes d'appareils, dernières activités). Il ne modifie rien et ne contient
aucune règle d'accès : les vues, formulaires et parcours WebAuthn (cles_acces.py) restent inchangés.
"""
import hashlib
import math
import re
from datetime import timedelta

from django.utils import timezone
from django.utils.formats import date_format

from . import journal
from .cles_acces import b64url
from .models import JournalAction

A = JournalAction.Action

# ---------------------------------------------------------------- score (4 protections, Tâche 17)
TOTAL_PROTECTIONS = 4
ANNEAU_RAYON = 74                                   # SVG de 168 px, trait de 12 px


def score(compte, nb_cles):
    """Les 4 protections : mot de passe utilisable, au moins une clé d'accès, adresse e-mail renseignée, double
    authentification. Renvoie le score, le titre (texte puis mots en italique), la phrase et l'anneau SVG."""
    protections = [
        ("mot de passe", compte.has_usable_password()),
        ("Face ID", nb_cles > 0),
        ("alertes e-mail", bool(compte.email)),
        ("double authentification", bool(compte.double_auth_active)),
    ]
    points = sum(1 for _, actif in protections if actif)
    manquantes = [nom for nom, actif in protections if not actif]
    if points >= TOTAL_PROTECTIONS:
        niveau, titre, accent = "complet", "Votre compte est", "bien protégé"
        phrase = ("Mot de passe, Face ID, alertes e-mail et double authentification : toutes vos protections "
                  "sont en place.")
    elif points == TOTAL_PROTECTIONS - 1:
        niveau, titre, accent = "presque", "Votre compte est", "presque protégé"
        phrase = f"Il vous reste une protection à activer : {manquantes[0]}."
    else:
        niveau, titre, accent = "faible", "Renforcez", "votre compte"
        phrase = f"Il manque : {', '.join(manquantes)}. Quelques secondes suffisent pour sécuriser votre compte."
    circonference = 2 * math.pi * ANNEAU_RAYON
    return {
        "points": points, "total": TOTAL_PROTECTIONS, "niveau": niveau,
        "titre": titre, "accent": accent, "phrase": phrase,
        "proposer_face_id": niveau == "faible" and nb_cles == 0,
        "anneau": {"rayon": ANNEAU_RAYON, "circonference": f"{circonference:.2f}",
                   "decalage": f"{circonference * (1 - points / TOTAL_PROTECTIONS):.2f}"},
    }


# ---------------------------------------------------------------- tuile « Alertes e-mail »
def email_masque(email):
    """« emna.b@gmail.com » → « emn…@gmail.com ». Une partie locale courte garde seulement sa 1re lettre."""
    if not email or "@" not in email:
        return ""
    local, domaine = email.rsplit("@", 1)
    debut = local[:3] if len(local) > 4 else local[:1]
    return f"{debut}…@{domaine}"


# ---------------------------------------------------------------- cartes « Vos appareils »
_MOTS_TELEPHONE = re.compile(r"iphone|ipad|android|t[ée]l[ée]phone|phone|mobile|pixel|galaxy|tablette|smartphone",
                             re.IGNORECASE)


def type_appareil(cle):
    """« telephone » ou « ordinateur », pour l'icône : d'après le nom, sinon d'après les transports WebAuthn
    (« hybrid » sans « internal » : clé portée par un téléphone, utilisée à distance)."""
    if _MOTS_TELEPHONE.search(cle.nom_appareil or ""):
        return "telephone"
    transports = set(cle.transports or [])
    if "hybrid" in transports and "internal" not in transports:
        return "telephone"
    return "ordinateur"


def appareils(cles):
    """Les clés du compte, prêtes pour le gabarit. ``ident`` est l'empreinte SHA-256 de l'identifiant de la clé
    (jamais l'identifiant lui-même) : cles_acces.js calcule la même empreinte pour reconnaître « CET APPAREIL »."""
    return [{"cle": c, "type": type_appareil(c), "ident": empreinte_cle(bytes(c.credential_id))} for c in cles]


def empreinte_cle(credential_id):
    """SHA-256 de l'identifiant brut de la clé, en base64url (comme crypto.subtle.digest côté navigateur)."""
    return b64url(hashlib.sha256(credential_id).digest())


# ---------------------------------------------------------------- « Activité de sécurité »
ACTIONS_SECURITE = (A.CONNEXION_CLE, A.CLE_AJOUTEE, A.CLE_RETIREE, A.MOT_DE_PASSE_MODIFIE, A.CONNEXION_BLOQUEE,
                    # Tâche 17
                    A.DOUBLE_AUTH_ACTIVEE, A.DOUBLE_AUTH_DESACTIVEE, A.CODE_ECHOUE, A.SESSION_FERMEE,
                    A.SESSIONS_FERMEES, A.CONNEXION_LIEN, A.CONNEXION_GOOGLE, A.GOOGLE_ASSOCIE, A.GOOGLE_DISSOCIE,
                    A.EXPORT_DONNEES,
                    A.CONSULTATION_DEBUT)                                # Tâche 27 : consultation par un administrateur
NB_ACTIVITES = 5


def libelle_activite(entree):
    """« Face ID · iPhone d'Emna », « Nouvel appareil ajouté · PC Windows », « Mot de passe modifié »…"""
    appareil = (entree.details or {}).get("appareil")
    debut = {A.CONNEXION_CLE: "Face ID", A.CLE_AJOUTEE: "Nouvel appareil ajouté",
             A.CLE_RETIREE: "Appareil retiré"}.get(entree.action)
    if debut:
        return f"{debut} · {appareil}" if appareil else debut
    if entree.action == A.CONSULTATION_DEBUT:                            # Tâche 27
        from .consultation import libelle_motif
        return f"Un administrateur a consulté votre espace pour : {libelle_motif(entree.details or {}).lower()}"
    return journal.phrase(entree)


def date_activite(moment, maintenant=None):
    """« Aujourd'hui à 19:31 », « Hier à 18:42 », sinon « 3 novembre 2026 » (heure locale, Africa/Tunis)."""
    local = timezone.localtime(moment)
    jour = timezone.localtime(maintenant or timezone.now()).date()
    if local.date() == jour:
        return f"Aujourd'hui à {local:%H:%M}"
    if local.date() == jour - timedelta(days=1):
        return f"Hier à {local:%H:%M}"
    return date_format(local, "j F Y")


def dernieres_activites(compte, limite=NB_ACTIVITES):
    """Les ``limite`` dernières actions de sécurité DONT LE COMPTE EST LA CIBLE, plus récentes en premier.
    Une seule requête SQL : le libellé et la date viennent des colonnes de l'entrée, sans clé étrangère."""
    entrees = (JournalAction.objects.filter(cible=compte, action__in=ACTIONS_SECURITE)
               .only("date", "action", "details").order_by("-date", "-pk")[:limite])
    maintenant = timezone.now()
    return [{"libelle": libelle_activite(e), "quand": date_activite(e.date, maintenant), "date": e.date,
             "icone": journal.ICONES.get(e.action, "info")} for e in entrees]


# ---------------------------------------------------------------- tout le contexte de l'onglet
def contexte(compte, cles, request=None):
    """Contexte complet du « Centre de sécurité ». ``cles`` : la liste des clés d'accès du compte.
    ``request`` (Tâche 17) : pour la session courante (« Sessions actives »)."""
    from . import google
    from .securite import motif_refus_desactivation_double_auth, motif_refus_dissociation_google
    from .sessions_actives import lignes

    cles = list(cles)
    google_associe = google.est_associe(compte)
    return {
        "sessions": lignes(request) if request is not None else [],
        "double_auth_motif_refus": (motif_refus_desactivation_double_auth(compte)
                                    if compte.double_auth_active else None),
        "google_active": google.est_active(),
        "google_associe": google_associe,
        "google_motif_refus": motif_refus_dissociation_google(compte) if google_associe else None,
        "securite": score(compte, len(cles)),
        "appareils": appareils(cles),
        "nb_cles": len(cles),
        "email_masque": email_masque(compte.email),
        "mdp_utilisable": compte.has_usable_password(),
        "activites": dernieres_activites(compte),
    }
