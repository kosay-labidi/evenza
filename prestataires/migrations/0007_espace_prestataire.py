"""Espace du prestataire et évaluation.

1. La relation Prestataire–Service devient un modèle intermédiaire ``PrestataireService`` qui RÉUTILISE la table
   existante ``prestataires_prestataire_services`` (SeparateDatabaseAndState) : aucune donnée n'est copiée ni
   perdue. On y ajoute ensuite ``actif`` (True pour les services existants) et ``description``.
2. Nouveaux modèles : Tarif, HistoriqueTarif, Indisponibilite, Avis.
"""
import django.core.validators
import django.db.models.deletion
from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("prestataires", "0006_validation_prestataires"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[],   # la table et ses colonnes (id, prestataire_id, service_id) existent déjà
            state_operations=[
                migrations.CreateModel(
                    name="PrestataireService",
                    fields=[
                        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False,
                                                   verbose_name="ID")),
                        ("prestataire", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                          related_name="offres", to="prestataires.prestataire")),
                        ("service", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                      related_name="offres", to="prestataires.service")),
                    ],
                    options={
                        "verbose_name": "service du prestataire",
                        "verbose_name_plural": "services du prestataire",
                        "db_table": "prestataires_prestataire_services",
                        "ordering": ["service__type", "service__nom"],
                        "unique_together": {("prestataire", "service")},
                    },
                ),
                migrations.AlterField(
                    model_name="prestataire",
                    name="services",
                    field=models.ManyToManyField(related_name="prestataires", through="prestataires.PrestataireService",
                                                 to="prestataires.service"),
                ),
            ],
        ),
        migrations.AddField(
            model_name="prestataireservice",
            name="actif",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="prestataireservice",
            name="description",
            field=models.CharField(blank=True, max_length=160, verbose_name="description courte"),
        ),
        migrations.CreateModel(
            name="Tarif",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("prix_base", models.DecimalField(decimal_places=2, max_digits=10, validators=[
                    django.core.validators.MinValueValidator(Decimal("0.01"))], verbose_name="prix de base")),
                ("unite", models.CharField(choices=[("FORFAIT", "Forfait"), ("PAR_PERSONNE", "Par personne"),
                                                    ("PAR_HEURE", "Par heure")], default="FORFAIT", max_length=12,
                                           verbose_name="unité")),
                ("majoration_weekend", models.PositiveSmallIntegerField(
                    default=0, help_text="Appliquée le vendredi et le samedi, de 0 à 50 %.",
                    validators=[django.core.validators.MinValueValidator(0),
                                django.core.validators.MaxValueValidator(50)],
                    verbose_name="majoration week-end (%)")),
                ("date_modification", models.DateTimeField(auto_now=True, verbose_name="dernière modification")),
                ("prestataire_service", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                                                             related_name="tarif",
                                                             to="prestataires.prestataireservice",
                                                             verbose_name="service")),
            ],
            options={"verbose_name": "tarif"},
        ),
        migrations.CreateModel(
            name="HistoriqueTarif",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("ancien_prix", models.DecimalField(decimal_places=2, max_digits=10)),
                ("nouveau_prix", models.DecimalField(decimal_places=2, max_digits=10)),
                ("date", models.DateTimeField(auto_now_add=True)),
                ("tarif", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="historique",
                                            to="prestataires.tarif")),
            ],
            options={"verbose_name": "historique de tarif", "verbose_name_plural": "historique des tarifs",
                     "ordering": ["-date", "-pk"]},
        ),
        migrations.CreateModel(
            name="Indisponibilite",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("date", models.DateField()),
                ("creneau", models.CharField(choices=[("MATIN", "Matin"), ("APRES_MIDI", "Après-midi"),
                                                      ("SOIR", "Soir")], max_length=10, verbose_name="créneau")),
                ("motif", models.CharField(blank=True, max_length=120)),
                ("prestataire", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                  related_name="indisponibilites", to="prestataires.prestataire")),
            ],
            options={"verbose_name": "indisponibilité", "ordering": ["date", "creneau"]},
        ),
        migrations.AddConstraint(
            model_name="indisponibilite",
            constraint=models.UniqueConstraint(fields=("prestataire", "date", "creneau"),
                                               name="indisponibilite_unique_par_creneau"),
        ),
        migrations.CreateModel(
            name="Avis",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("note_qualite", models.PositiveSmallIntegerField(validators=[
                    django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(5)],
                    verbose_name="qualité")),
                ("note_ponctualite", models.PositiveSmallIntegerField(validators=[
                    django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(5)],
                    verbose_name="ponctualité")),
                ("note_elegance", models.PositiveSmallIntegerField(validators=[
                    django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(5)],
                    verbose_name="élégance")),
                ("commentaire", models.TextField(blank=True, max_length=1500)),
                ("date", models.DateTimeField(auto_now_add=True)),
                ("reservation", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="avis",
                                                     to="prestataires.reservation")),
            ],
            options={"verbose_name": "avis", "verbose_name_plural": "avis", "ordering": ["-date"]},
        ),
    ]
