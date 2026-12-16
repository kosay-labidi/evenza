"""Tâche 17 : ouverture d'une session, commune aux méthodes de connexion ajoutées (code à 6 chiffres, lien magique).

La méthode utilisée est posée sur la requête AVANT ``login()`` : le signal ``user_logged_in`` la lit pour créer la
ligne « Sessions actives » (utilisateurs.sessions_actives). Aucune règle d'accès ici.
"""
from django.conf import settings
from django.contrib.auth import login
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

ATTRIBUT_METHODE = "methode_connexion"
BACKEND_PAR_DEFAUT = "utilisateurs.backends.EmailOuUsernameBackend"


def adresse_suivante(request, url):
    """``next`` seulement s'il reste sur ce site ; sinon la vue d'ensemble (son contenu dépend du rôle)."""
    if url and url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()},
                                               require_https=request.is_secure()):
        return url
    return reverse(settings.LOGIN_REDIRECT_URL)


def ouvrir_session(request, compte, methode, backend=BACKEND_PAR_DEFAUT, souvenir=False):
    """Connecte ``compte`` (nouvelle clé de session), comme la connexion par mot de passe : session fermée avec le
    navigateur sauf « Se souvenir de moi », animation de bienvenue sur la page d'arrivée."""
    setattr(request, ATTRIBUT_METHODE, methode)
    login(request, compte, backend=backend or BACKEND_PAR_DEFAUT)
    if not souvenir:
        request.session.set_expiry(0)
    request.session["bienvenue"] = True
