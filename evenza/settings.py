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
    # --- Tâche 17 : « Continuer avec Google » (django-allauth ; inactif sans GOOGLE_CLIENT_ID / SECRET) ---
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "utilisateurs.sessions_actives.ComptesMiddleware",      # Tâche 17 : sessions actives, renforcement admin
    "utilisateurs.consentements.ConsentementMiddleware",     # Tâche 26 : acceptation des documents légaux
    "allauth.account.middleware.AccountMiddleware",           # Tâche 17 : exigé par django-allauth
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "utilisateurs.consultation.ConsultationMiddleware",       # Tâche 27 : « Voir en tant que » (toujours en dernier)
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
                "utilisateurs.google.contexte",          # Tâche 17 : bouton « Continuer avec Google »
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

# ---- Cycle de vie des comptes (Tâche 25, commande « manage.py cycle_vie_comptes ») ----
EVENZA_INACTIVITE_JOURS = int(os.environ.get("EVENZA_INACTIVITE_JOURS") or 365)
EVENZA_INACTIVITE_PREAVIS_JOURS = int(os.environ.get("EVENZA_INACTIVITE_PREAVIS_JOURS") or 14)
EVENZA_INVITATION_VALIDITE_JOURS = int(os.environ.get("EVENZA_INVITATION_VALIDITE_JOURS") or 14)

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


# ---------------------------------------------------------------- Tâche 17 : connexion avec Google (django-allauth)
# Active seulement si GOOGLE_CLIENT_ID et GOOGLE_CLIENT_SECRET sont définis dans .env (voir README) : sinon aucun
# bouton, et les adresses /accounts/google/… répondent 404. Les décisions (compte existant, administrateur, blocage,
# adresse vérifiée) sont dans utilisateurs.google.AdaptateurGoogle ; allauth ne gère que le dialogue OAuth.
_GOOGLE_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
_GOOGLE_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
SOCIALACCOUNT_PROVIDERS = {
    "google": {
        "APPS": [{"client_id": _GOOGLE_ID, "secret": _GOOGLE_SECRET, "key": ""}] if _GOOGLE_ID and _GOOGLE_SECRET
        else [],
        "SCOPE": ["profile", "email"],
        "AUTH_PARAMS": {"prompt": "select_account"},
        "OAUTH_PKCE_ENABLED": True,
    }
}
SOCIALACCOUNT_ADAPTER = "utilisateurs.google.AdaptateurGoogle"
SOCIALACCOUNT_EMAIL_AUTHENTICATION = False          # jamais de rattachement automatique par adresse e-mail
SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT = False
SOCIALACCOUNT_AUTO_SIGNUP = True
SOCIALACCOUNT_LOGIN_ON_GET = False                  # le bouton envoie un POST (protégé par CSRF)
SOCIALACCOUNT_STORE_TOKENS = False                  # aucun jeton Google gardé en base
ACCOUNT_EMAIL_VERIFICATION = "none"                 # seule une adresse vérifiée par Google est acceptée
ACCOUNT_LOGIN_METHODS = {"username", "email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "username*"]
