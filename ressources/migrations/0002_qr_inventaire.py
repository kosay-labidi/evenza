import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def generer_codes(apps, schema_editor):
    """Donne un code QR différent à chaque affectation déjà existante."""
    Affectation = apps.get_model("ressources", "AffectationRessource")
    for a in Affectation.objects.all():
        a.code_qr = uuid.uuid4()
        a.save(update_fields=["code_qr"])


class Migration(migrations.Migration):

    dependencies = [
        ("ressources", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # 1) colonne sans contrainte, 2) remplissage, 3) unicité
        migrations.AddField(
            model_name="affectationressource",
            name="code_qr",
            field=models.UUIDField(default=uuid.uuid4, editable=False, null=True, verbose_name="code QR"),
        ),
        migrations.RunPython(generer_codes, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="affectationressource",
            name="code_qr",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True, verbose_name="code QR"),
        ),
        migrations.AddField(
            model_name="affectationressource",
            name="sorti_le",
            field=models.DateTimeField(blank=True, null=True, verbose_name="sorti le"),
        ),
        migrations.AddField(
            model_name="affectationressource",
            name="retourne_le",
            field=models.DateTimeField(blank=True, null=True, verbose_name="retourné le"),
        ),
        migrations.AddField(
            model_name="affectationressource",
            name="quantite_retournee",
            field=models.PositiveIntegerField(blank=True, null=True, verbose_name="quantité retournée"),
        ),
        migrations.CreateModel(
            name="Inventaire",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("stock_theorique", models.IntegerField(verbose_name="stock théorique")),
                ("stock_compte", models.PositiveIntegerField(verbose_name="stock compté")),
                ("motif", models.CharField(blank=True, choices=[("perte", "Perte"), ("casse", "Casse"), ("vol", "Vol"), ("erreur", "Erreur de saisie"), ("retrouve", "Matériel retrouvé / non enregistré"), ("autre", "Autre")], max_length=20, verbose_name="motif")),
                ("justification", models.TextField(blank=True, verbose_name="justification")),
                ("compte_le", models.DateTimeField(auto_now_add=True, verbose_name="compté le")),
                ("compte_par", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("ressource", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="inventaires", to="ressources.ressource")),
            ],
            options={"ordering": ["-compte_le", "-pk"]},
        ),
    ]
