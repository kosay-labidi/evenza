"""Tâche 17, partie 0 : les rôles AGENT_ACCUEIL, LOGISTIQUE, COMMERCIAL et COMPTABLE (Tâche 16) sont retirés.
Migration de DONNÉES, avant celle du schéma : tout compte qui aurait encore l'un de ces rôles devient PARTICIPANT
(le rôle par défaut, sans aucun droit de gestion). Le retour arrière ne recrée pas ces rôles."""
from django.db import migrations

ROLES_RETIRES = ("AGENT_ACCUEIL", "LOGISTIQUE", "COMMERCIAL", "COMPTABLE")


def vers_participant(apps, schema_editor):
    Utilisateur = apps.get_model("utilisateurs", "Utilisateur")
    Utilisateur.objects.filter(role__in=ROLES_RETIRES).update(role="PARTICIPANT")


class Migration(migrations.Migration):

    dependencies = [
        ("utilisateurs", "0005_metiers_cles_acces"),
    ]

    operations = [
        migrations.RunPython(vers_participant, migrations.RunPython.noop),
    ]
