from django.db import migrations, models
from django.db.migrations.state import ProjectState


def reconcile_legacy_seance(apps, schema_editor):
    """Repair databases created before the initial migration was rewritten."""
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        columns = {
            column.name
            for column in connection.introspection.get_table_description(
                cursor, "programmes_seance"
            )
        }
    if columns == {"id", "titre", "description", "date", "evenement_id"}:
        return
    if columns != {"id", "titre", "debut", "fin", "salle", "evenement_id"}:
        raise RuntimeError("Unexpected programmes_seance schema; repair stopped.")

    # Describe the real legacy table locally, without changing migration state.
    state = ProjectState.from_apps(apps)
    seance = state.models["programmes", "seance"]
    del seance.fields["description"]
    del seance.fields["date"]
    seance.fields["titre"] = models.CharField(max_length=150)
    seance.fields["debut"] = models.DateTimeField()
    seance.fields["fin"] = models.DateTimeField()
    seance.fields["salle"] = models.CharField(max_length=80)

    operations = [
        migrations.RenameField("seance", "debut", "date"),
        migrations.RemoveField("seance", "fin"),
        migrations.RemoveField("seance", "salle"),
        migrations.AddField("seance", "description", models.CharField(blank=True)),
        migrations.AlterField("seance", "titre", models.CharField(max_length=30)),
    ]
    for operation in operations:
        previous_state = state.clone()
        operation.state_forwards("programmes", state)
        operation.database_forwards(
            "programmes", schema_editor, previous_state, state
        )


class Migration(migrations.Migration):
    dependencies = [("programmes", "0001_initial")]
    operations = [migrations.RunPython(reconcile_legacy_seance)]
