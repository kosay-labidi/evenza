"""Tâche 27 : « Voir en tant que » (consultation en lecture seule de l'espace d'un autre compte).

Principe : l'identité « vue » n'est JAMAIS une connexion. Rien n'est écrit dans la session, le mot de passe,
``last_login`` ou les sessions actives du compte consulté. L'état de la consultation (compte consulté, début, motif,
nombre de pages) vit dans la session de l'ADMINISTRATEUR. ``ConsultationMiddleware``, placé en dernier, remplace
``request.user`` par le compte consulté pour la durée d'une requête GET ou HEAD, et garde l'administrateur dans
``request.utilisateur_reel``. Les middlewares précédents (sessions actives, renforcement, consentements) voient
donc toujours l'administrateur.

Les règles d'accès sont dans ``core.permissions.refus_voir_en_tant_que``.
"""
import re
from datetime import timedelta

from django.contrib import messages
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import Resolver404, resolve, reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .emails import LECTURE_SEULE
from .journal import journaliser
from .models import JournalAction, Utilisateur

SESSION_CLE = "consultation"
DUREE_MAX = timedelta(minutes=15)
MOTIFS = {"ASSISTANCE": "Demande d'assistance", "VERIFICATION": "Vérification des accès", "AUTRE": "Autre"}

# Toujours accessibles pendant la consultation, SANS substitution (l'administrateur agit) :
NOM_FIN = "utilisateurs:consultation_fin"
NOM_DECONNEXION = "utilisateurs:logout"

# Téléchargements de données personnelles : bloqués même en GET.
TELECHARGEMENTS = frozenset({
    "utilisateurs:donnees_telecharger", "utilisateurs:donnees_face_id_options",
    "utilisateurs:donnees_face_id_verifier", "utilisateurs:carte_membre", "utilisateurs:utilisateur_export",
    "utilisateurs:utilisateur_import_modele",
    "participants:billet", "participants:badge", "participants:badge_photo", "participants:badges_evenement",
    "participants:document_telecharger", "participants:inscription_export",
})

MSG_LECTURE_SEULE = ("Vous consultez Évenza en tant qu'un autre compte, en lecture seule : cette action est "
                     "désactivée. Revenez à votre compte pour agir.")
MSG_TELECHARGEMENT = ("Les téléchargements de données personnelles (export, carte de membre, billets, badges, "
                      "documents) sont bloqués pendant une consultation.")
_BODY = re.compile(r"<body[^>]*>", re.IGNORECASE)


# ---------------------------------------------------------------- état
def etat(request):
    session = getattr(request, "session", None)
    return session.get(SESSION_CLE) if session is not None else None


def debut(e):
    return parse_datetime(e["debut"])


def minutes_restantes(e, maintenant=None):
    reste = debut(e) + DUREE_MAX - (maintenant or timezone.now())
    return max(0, -(-int(reste.total_seconds()) // 60))         # arrondi au-dessus : « reste 1 min » jusqu'au bout


def libelle_motif(details):
    motif = MOTIFS.get(details.get("motif"), "Autre")
    precision = (details.get("precision") or "").strip()
    return f"{motif} ({precision})" if details.get("motif") == "AUTRE" and precision else motif


def demarrer(request, cible, motif, precision=""):
    """Ouvre la consultation (après ``core.permissions.refus_voir_en_tant_que``) et la journalise."""
    precision = (precision or "").strip()[:200] if motif == "AUTRE" else ""
    request.session[SESSION_CLE] = {"cible": cible.pk, "debut": timezone.now().isoformat(), "motif": motif,
                                    "precision": precision, "pages": 0}
    journaliser(request.user, cible, JournalAction.Action.CONSULTATION_DEBUT, motif=motif, precision=precision,
                duree_max=int(DUREE_MAX.total_seconds() // 60))


def terminer(request, raison, acteur=None):
    """Ferme la consultation et journalise sa durée réelle et le nombre de pages vues. ``raison`` : retour,
    expiration, deconnexion ou compte_indisponible. Renvoie l'identifiant du compte consulté (ou None)."""
    e = request.session.pop(SESSION_CLE, None)
    if not e:
        return None
    cible = Utilisateur.objects.filter(pk=e["cible"]).first()
    duree = min(timezone.now() - debut(e), DUREE_MAX)
    journaliser(acteur or request.user, cible, JournalAction.Action.CONSULTATION_FIN, fin=raison,
                duree_min=max(1, -(-int(duree.total_seconds()) // 60)), pages=e.get("pages", 0))
    return e["cible"]


# ---------------------------------------------------------------- middleware
def _nom_url(request):
    try:
        m = resolve(request.path_info)
    except Resolver404:
        return None
    return f"{m.namespace}:{m.url_name}" if m.namespace else m.url_name


def _refus(request, message, cible):
    reponse = render(request, "utilisateurs/consultation_bloquee.html", {"message": message}, status=403)
    return _avec_bandeau(request, reponse, cible)


def _avec_bandeau(request, reponse, cible):
    """Bandeau inséré juste après <body> de chaque page HTML : aucun gabarit d'une autre application n'est modifié."""
    if reponse.streaming or "text/html" not in reponse.get("Content-Type", ""):
        return reponse
    html = reponse.content.decode(reponse.charset or "utf-8")
    trouve = _BODY.search(html)
    if not trouve:
        return reponse
    e = etat(request)
    bandeau = render_to_string("utilisateurs/_bandeau_consultation.html", {
        "cible": cible, "reste": minutes_restantes(e), "fin_iso": (debut(e) + DUREE_MAX).isoformat()},
        request=request)
    reponse.content = (html[:trouve.end()] + bandeau + html[trouve.end():]).encode(reponse.charset or "utf-8")
    if reponse.has_header("Content-Length"):
        reponse["Content-Length"] = str(len(reponse.content))
    return reponse


class ConsultationMiddleware:
    """En DERNIER dans MIDDLEWARE : substitue l'identité vue, en lecture seule, pendant 15 minutes au plus."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        e = etat(request)
        reel = getattr(request, "user", None)
        if not e or reel is None or not reel.is_authenticated:
            return self.get_response(request)
        nom = _nom_url(request)
        if nom == NOM_DECONNEXION:                       # la déconnexion de l'administrateur met fin à la consultation
            terminer(request, "deconnexion")
            return self.get_response(request)
        if nom == NOM_FIN:                               # « Revenir à mon compte » : la vue agit en administrateur
            return self.get_response(request)

        from core.permissions import a_droit
        cible = Utilisateur.objects.filter(pk=e["cible"]).first()
        expire = timezone.now() >= debut(e) + DUREE_MAX
        disponible = (cible is not None and cible.is_active and not cible.est_anonymise and not cible.est_admin
                      and not cible.is_staff and a_droit(reel, "utilisateurs.voir_en_tant_que"))
        if expire or not disponible:
            pk = terminer(request, "expiration" if expire else "compte_indisponible")
            messages.info(request, "La consultation est terminée (15 minutes au plus) : vous êtes revenu à votre "
                                   "compte." if expire else "La consultation est terminée : ce compte n'est plus "
                                                            "consultable.")
            return redirect(reverse("utilisateurs:utilisateur_detail", args=[pk]) if pk and expire
                            else reverse("utilisateurs:utilisateur_liste"))

        if request.method not in ("GET", "HEAD"):
            return _refus(request, MSG_LECTURE_SEULE, cible)
        if nom in TELECHARGEMENTS:
            return _refus(request, MSG_TELECHARGEMENT, cible)

        request.utilisateur_reel = reel
        request.user = cible
        jeton = LECTURE_SEULE.set(True)
        try:
            reponse = self.get_response(request)
        finally:
            LECTURE_SEULE.reset(jeton)
            request.user = reel                            # l'administrateur reste propriétaire de la session
        if "text/html" in reponse.get("Content-Type", "") and reponse.status_code == 200:
            e["pages"] = e.get("pages", 0) + 1
            request.session[SESSION_CLE] = e
        return _avec_bandeau(request, reponse, cible)
