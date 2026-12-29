from django.apps import AppConfig


class UtilisateursConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "utilisateurs"
    verbose_name = "Utilisateurs"

    def ready(self):
        from . import sessions_actives  # noqa: F401  (Tâche 17 : signaux user_logged_in / user_logged_out)
        from . import droits  # noqa: F401  (Tâche 22 : vérification du catalogue des droits au démarrage)
        from . import cycle_vie  # noqa: F401  (Tâche 25 : une connexion annule le préavis d'inactivité)
        from . import documents_initiaux  # noqa: F401  (Tâche 26 B : check « aucun document en vigueur »)
