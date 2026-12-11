"""Configuration du projet Évenza (architecture MVT de Django)."""
from pathlib import Path
import os
import sys

from dotenv import load_dotenv

from .config_email import reglages_email

BASE_DIR = Path(__file__).resolve().parent.parent

# Variables locales lues dans .env (ignoré par Git ; modèle : .env.example). Une variable déjà définie dans
# l'environnement du serveur garde sa valeur (override=False). Pas pendant « manage.py test » : les tests ne
# dépendent pas du poste (adresse publique, identifiants Gmail…).
if sys.argv[1:2] != ["test"]:
    load_dotenv(BASE_DIR / ".env", override=False)

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-evenza-cle-a-changer-en-production")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = ["*"] if DEBUG else os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",")
# Adresses https autorisées pour les formulaires (ex. tunnel cloudflared), séparées par des virgules dans .env
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # --- applications Évenza (une app par gestion) ---
    "core",
    "utilisateurs",
    "evenements",
    "programmes",
    "prestataires",
    "participants",
    "ressources",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "evenza.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],          # templates globaux (base.html, partials)
        "APP_DIRS": True,                          # + templates/ de chaque app
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.evenza",
                "core.context_processors.navigation",
                "core.context_processors.bienvenue",
            ],
        },
    },
]

WSGI_APPLICATION = "evenza.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

AUTH_USER_MODEL = "utilisateurs.Utilisateur"
AUTHENTICATION_BACKENDS = ["utilisateurs.backends.EmailOuUsernameBackend"]   # nom d'utilisateur ou e-mail

# E-mails : SMTP Gmail si EMAIL_HOST_USER et EMAIL_HOST_PASSWORD sont définis dans .env, sinon la console
# (terminal de runserver). DJANGO_EMAIL_BACKEND reste prioritaire. Détail : evenza/config_email.py.
globals().update(reglages_email(os.environ))

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
    {"NAME": "utilisateurs.validateurs.MajusculeEtChiffreValidator"},   # au moins une majuscule et un chiffre
]

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Africa/Tunis"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

LOGIN_URL = "utilisateurs:login"
LOGIN_REDIRECT_URL = "core:dashboard"
LOGOUT_REDIRECT_URL = "core:home"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Coordonnées de l'agence affichées dans le pied de page et la page Contact.
# Réseaux sociaux : ajoutez des paires (nom, url), ex. ("Instagram", "https://instagram.com/…").
# Seuls les réseaux renseignés ici sont affichés.
EVENZA_CONTACT = {
    "email": "contact@evenza.tn",
    "telephone": "+216 70 000 000",
    "adresse": "ESPRIT, Pôle technologique El Ghazala, Ariana",
    "horaires": "Lundi – vendredi · 9 h – 18 h",
    "reseaux": [],
}

# ---- Clés d'accès WebAuthn : Face ID, Touch ID, empreinte, Windows Hello (Tâche 16) ----
# Aucune donnée biométrique n'arrive au serveur : il ne stocke qu'une clé publique (utilisateurs.CleAcces).
# L'identifiant du site (RP ID) et l'origine attendue sont déduits de EVENZA_URL_PUBLIQUE. WebAuthn refuse une
# adresse IP comme identifiant de site : en local, ouvrez http://localhost:8000 (pas 127.0.0.1) ou un tunnel HTTPS.
def _webauthn_depuis_url(url):
    from urllib.parse import urlsplit
    morceaux = urlsplit(url or "http://localhost:8000")
    hote = morceaux.hostname or "localhost"
    if hote.replace(".", "").isdigit() or hote.startswith("["):     # adresse IP : non admise par WebAuthn
        hote, netloc = "localhost", f"localhost:{morceaux.port}" if morceaux.port else "localhost"
    else:
        netloc = morceaux.netloc
    return hote, f"{morceaux.scheme or 'http'}://{netloc}"


WEBAUTHN_RP_ID, WEBAUTHN_ORIGINE = _webauthn_depuis_url(os.environ.get("EVENZA_URL_PUBLIQUE", ""))
WEBAUTHN_RP_NAME = "Évenza"
WEBAUTHN_DUREE_DEFI = 5 * 60          # secondes : un défi (challenge) expire au bout de 5 minutes
