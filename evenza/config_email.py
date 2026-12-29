"""Choix du mode d'envoi des e-mails à partir des variables d'environnement (lu par settings.py).

Aucune valeur secrète ici : les identifiants viennent uniquement de ``.env`` (ignoré par Git) ou de
l'environnement du serveur. Fonction pure, testée sans toucher aux réglages : utilisateurs/tests_emails.py.
"""
SMTP = "django.core.mail.backends.smtp.EmailBackend"
CONSOLE = "django.core.mail.backends.console.EmailBackend"
EXPEDITEUR_PAR_DEFAUT = "Évenza <no-reply@evenza.tn>"


def reglages_email(env):
    """Réglages e-mail (dictionnaire de noms de settings Django) selon ``env`` (os.environ ou un dict).

    1. ``DJANGO_EMAIL_BACKEND``, s'il est défini, reste prioritaire ;
    2. sinon SMTP Gmail si ``EMAIL_HOST_USER`` ET ``EMAIL_HOST_PASSWORD`` sont définis ;
    3. sinon la console (les e-mails s'affichent dans le terminal de runserver).
    Pendant les tests, Django remplace de toute façon le backend par ``locmem`` (mail.outbox).
    """
    utilisateur = (env.get("EMAIL_HOST_USER") or "").strip()
    mot_de_passe = env.get("EMAIL_HOST_PASSWORD") or ""
    expediteur = f"Évenza <{utilisateur}>" if utilisateur else EXPEDITEUR_PAR_DEFAUT
    reglages = {"EMAIL_BACKEND": CONSOLE, "DEFAULT_FROM_EMAIL": expediteur, "SERVER_EMAIL": expediteur}
    if utilisateur and mot_de_passe:
        reglages.update(EMAIL_BACKEND=SMTP, EMAIL_HOST="smtp.gmail.com", EMAIL_PORT=587, EMAIL_USE_TLS=True,
                        EMAIL_TIMEOUT=10, EMAIL_HOST_USER=utilisateur, EMAIL_HOST_PASSWORD=mot_de_passe)
    if env.get("DJANGO_EMAIL_BACKEND"):
        reglages["EMAIL_BACKEND"] = env["DJANGO_EMAIL_BACKEND"]
    return reglages
