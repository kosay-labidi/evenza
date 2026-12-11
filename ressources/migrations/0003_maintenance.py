import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("ressources", "0002_qr_inventaire")]

    operations = [
        migrations.AddField(
            model_name="ressource",
            name="seuil_revision",
            field=models.PositiveIntegerField(blank=True, help_text="Vide = pas de suivi.", null=True, verbose_name="réviser toutes les N sorties"),
        ),
        migrations.CreateModel(
            name="Revision",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("note", models.CharField(max_length=200, verbose_name="travaux effectués")),
                ("faite_le", models.DateTimeField(auto_now_add=True, verbose_name="faite le")),
                ("ressource", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="revisions", to="ressources.ressource")),
            ],
            options={"ordering": ["-faite_le"]},
        ),
    ]
