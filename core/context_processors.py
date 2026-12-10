from django.conf import settings

from .navigation import navigation_pour
from .permissions import peut_acceder_admin_django


def evenza(request):
    """Variables disponibles dans tous les templates."""
    return {"NOM_APP": "Évenza", "CONTACT": getattr(settings, "EVENZA_CONTACT", {})}


def navigation(request):
    """Barre latérale de l'espace professionnel, filtrée selon les permissions de l'utilisateur."""
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {}
    return {"nav_espace": navigation_pour(request),
            "lien_admin_django": peut_acceder_admin_django(request.user)}   # is_staff, pas le rôle ADMIN



# libellé affiché sous « Bienvenue, <prénom> » selon le rôle
LIBELLES_BIENVENUE = {"ORGANISATEUR": "Espace organisateur", "PARTICIPANT": "Vos billets et événements",
                      "PRESTATAIRE": "Espace prestataire", "CLIENT": "Espace client"}
LIBELLES_BIENVENUE.update({"AGENT_ACCUEIL": "Espace accueil", "LOGISTIQUE": "Espace logistique",   # Tâche 16
                           "COMMERCIAL": "Espace clientèle", "COMPTABLE": "Espace comptable"})


def bienvenue(request):
    """Animation de bienvenue juste après la connexion : drapeau posé par ConnexionView.form_valid,
    retiré ici dès la première page affichée (elle ne se rejoue pas au rechargement)."""
    session, user = getattr(request, "session", None), getattr(request, "user", None)
    if session is None or not (user and user.is_authenticated) or not session.pop("bienvenue", False):
        return {}
    libelle = "Espace administrateur" if user.est_admin else LIBELLES_BIENVENUE.get(user.role, "Votre espace")
    return {"bienvenue": {"prenom": user.first_name or user.username, "libelle": libelle}}
