from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .fabrique_tests import creer_evenement
from .models import AffectationRessource, Categorie, Etat, Ressource


class MaintenanceTests(TestCase):
    def setUp(self):
        debut = timezone.now() + timedelta(days=3)
        self.sono = Ressource.objects.create(
            nom="Sono", categorie=Categorie.SON_LUMIERE, quantite_totale=5, seuil_revision=1
        )
        self.lot = AffectationRessource.objects.create(
            ressource=self.sono,
            evenement=creer_evenement("Gala", debut, debut + timedelta(hours=3)),
            quantite=2,
        )

    def test_blocage_puis_revision(self):
        url = reverse("ressources:lot", args=[self.lot.code_qr])
        self.client.post(url, {"action": "sortie"})
        self.client.post(url, {"action": "retour", "quantite_retournee": 2})
        self.sono.refresh_from_db()
        self.assertEqual(self.sono.etat, Etat.A_REPARER)
        self.assertContains(self.client.get(self.sono.get_absolute_url()), "Révision obligatoire")

        self.client.post(reverse("ressources:revision", args=[self.sono.pk]), {"note": "Câbles"})
        self.sono.refresh_from_db()
        self.assertEqual(self.sono.etat, Etat.BON)
        self.assertEqual(self.sono.sorties_depuis_revision, 0)
