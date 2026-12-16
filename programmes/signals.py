"""Compatibilité avec les bases créées avant la réécriture du module."""
from django.db import connections
from django.db.models.signals import pre_delete
from django.dispatch import receiver

from .models import Seance

ANCIENNE_LIAISON = "programmes_seance_intervenants"


@receiver(pre_delete, sender=Seance)
def retirer_anciens_liens(sender, instance, using, **kwargs):
    """Les anciennes bases gardent une table séance ↔ intervenant sans modèle Django : ses lignes empêchent de
    supprimer la séance (clé étrangère). On retire les liens de la séance supprimée ; les intervenants restent.
    Le signal couvre aussi la suppression en cascade avec l'événement. Sans effet sur une base récente."""
    connexion = connections[using]
    with connexion.cursor() as cursor:
        if ANCIENNE_LIAISON in connexion.introspection.table_names(cursor):
            cursor.execute(f"DELETE FROM {ANCIENNE_LIAISON} WHERE seance_id = %s", [instance.pk])
