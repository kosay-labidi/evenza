"""URL globales : chaque gestion a son propre fichier urls.py."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from allauth.socialaccount.providers.google.provider import GoogleProvider
from allauth.socialaccount.providers.oauth2.urls import default_urlpatterns

from utilisateurs import google
from utilisateurs.google import proteger

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("core.urls")),
    path("comptes/", include("utilisateurs.urls")),
    # Tâche 17 : dialogue OAuth avec Google (django-allauth) ; 404 tant que Google n'est pas configuré dans .env.
    # Rappel pour la console Google Cloud : http://localhost:8000/accounts/google/login/callback/
    path("accounts/", include(proteger(list(default_urlpatterns(GoogleProvider))))),
    path("accounts/connexion/annulee/", google.connexion_annulee, name="socialaccount_login_cancelled"),
    path("accounts/connexion/erreur/", google.connexion_erreur, name="socialaccount_login_error"),
    path("evenements/", include("evenements.urls")),
    path("programmes/", include("programmes.urls")),
    path("prestataires/", include("prestataires.urls")),
    path("participants/", include("participants.urls")),
    path("ressources/", include("ressources.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

handler403 = "core.views.erreur_403"
handler404 = "core.views.erreur_404"
