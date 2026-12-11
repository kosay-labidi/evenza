from django.apps import AppConfig


class UtilisateursConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "utilisateurs"
    verbose_name = "Utilisateurs"

    def ready(self):
        from . import sessions_actives  # noqa: F401  (Tâche 17 : signaux user_logged_in / user_logged_out)
