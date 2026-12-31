"""Tâche 26 B : publie la version 1.0 des documents légaux manquants (idempotent, ne remplace jamais rien)."""
from django.core.management.base import BaseCommand

from utilisateurs.documents_initiaux import publier_documents_initiaux


class Command(BaseCommand):
    help = ("Crée la version 1.0 (modèle à faire relire) de chaque document légal qui n'a encore aucune version. "
            "Relancée, elle ne crée rien ; elle ne remplace jamais une version publiée.")

    def handle(self, *args, **options):
        crees = publier_documents_initiaux()
        if not crees:
            self.stdout.write("Rien à faire : chaque document légal a déjà au moins une version.")
        for d in crees:
            self.stdout.write(self.style.SUCCESS(f"Publié : {d.titre}, version {d.version} (modèle à faire relire)."))
