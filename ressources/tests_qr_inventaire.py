from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .fabrique_tests import creer_evenement
from .models import AffectationRessource, Categorie, Inventaire, Ressource


class QrEtInventaireTests(TestCase):
    def setUp(self):
        debut = timezone.now() + timedelta(days=3)
        self.chaises = Ressource.objects.create(
            nom="Chaises", categorie=Categorie.MOBILIER, quantite_totale=200
        )
        self.lot = AffectationRessource.objects.create(
            ressource=self.chaises,
            evenement=creer_evenement("Mariage", debut, debut + timedelta(hours=5)),
            quantite=150,
        )
        self.url = reverse("ressources:lot", args=[self.lot.code_qr])
        self.compter = reverse("ressources:inventaire_compter", args=[self.chaises.pk])

    def test_ouvrir_la_page_ne_modifie_rien(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.lot.refresh_from_db()
        self.assertIsNone(self.lot.sorti_le)

    def test_sortie_puis_retour_incomplet(self):
        self.client.post(self.url, {"action": "sortie"})
        self.assertEqual(self.chaises.stock_theorique, 50)
        self.client.post(self.url, {"action": "retour", "quantite_retournee": 148})
        self.lot.refresh_from_db()
        self.assertEqual(self.lot.manquants, 2)
        self.assertEqual(self.chaises.stock_theorique, 200)

    def test_retour_sans_sortie_refuse(self):
        self.client.post(self.url, {"action": "retour", "quantite_retournee": 150})
        self.lot.refresh_from_db()
        self.assertIsNone(self.lot.retourne_le)

    def test_lot_sorti_non_annulable(self):
        self.client.post(self.url, {"action": "sortie"})
        self.client.post(reverse("ressources:annuler_affectation", args=[self.lot.pk]))
        self.assertTrue(AffectationRessource.objects.filter(pk=self.lot.pk).exists())

    def test_image_qr(self):
        r = self.client.get(reverse("ressources:lot_qr", args=[self.lot.code_qr]))
        self.assertEqual(r["Content-Type"], "image/svg+xml")

    def test_comptage_conforme(self):
        self.client.post(self.compter, {"stock_compte": 200})
        self.assertEqual(Inventaire.objects.get().ecart, 0)

    def test_ecart_exige_une_justification(self):
        r = self.client.post(self.compter, {"stock_compte": 198})
        self.assertContains(r, "Justifiez-le")
        r = self.client.post(self.compter, {"stock_compte": 198, "theorique_vu": 200})
        self.assertContains(r, "obligatoire")
        self.assertFalse(Inventaire.objects.exists())
        self.client.post(
            self.compter,
            {"stock_compte": 198, "theorique_vu": 200, "motif": "perte", "justification": "2 perdues"},
        )
        self.chaises.refresh_from_db()
        self.assertEqual(self.chaises.quantite_totale, 198)
        self.assertEqual(Inventaire.objects.get().ecart, -2)

    def test_stock_modifie_entre_temps(self):
        self.client.post(self.url, {"action": "sortie"})
        self.client.post(
            self.compter,
            {"stock_compte": 198, "theorique_vu": 200, "motif": "perte", "justification": "x"},
        )
        self.assertFalse(Inventaire.objects.exists())

    def test_pages(self):
        for nom in ("inventaire", "scanner"):
            self.assertEqual(self.client.get(reverse("ressources:" + nom)).status_code, 200)
        r = self.client.get(reverse("ressources:lot_etiquette", args=[self.lot.code_qr]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(self.client.get(self.chaises.get_absolute_url()), "QR code")
