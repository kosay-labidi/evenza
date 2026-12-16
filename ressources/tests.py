from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .fabrique_tests import creer_evenement
from .forms import AffectationForm
from .models import AffectationRessource, Categorie, Etat, Ressource


class RessourceTests(TestCase):
    def setUp(self):
        debut = timezone.now() + timedelta(days=10)
        self.chaises = Ressource.objects.create(
            nom="Chaises", categorie=Categorie.MOBILIER, quantite_totale=200, etat=Etat.BON
        )
        self.ev_a = creer_evenement("Mariage", debut, debut + timedelta(hours=8))
        self.ev_b = creer_evenement("Conférence", debut + timedelta(hours=2), debut + timedelta(hours=6))
        self.ev_c = creer_evenement("Gala", debut + timedelta(days=5), debut + timedelta(days=5, hours=4))
        AffectationRessource.objects.create(ressource=self.chaises, evenement=self.ev_a, quantite=150)

    def test_disponibilite_pendant_chevauchement(self):
        self.assertEqual(
            self.chaises.quantite_disponible(self.ev_b.date_debut, self.ev_b.date_fin), 50
        )

    def test_pas_de_conflit_si_dates_differentes(self):
        self.assertEqual(
            self.chaises.quantite_disponible(self.ev_c.date_debut, self.ev_c.date_fin), 200
        )

    def test_conflit_detecte_avec_solutions(self):
        form = AffectationForm({"evenement": self.ev_b.pk, "quantite": 100}, ressource=self.chaises)
        self.assertFalse(form.is_valid())
        self.assertTrue(form.solutions)

    def test_affectation_valide(self):
        form = AffectationForm({"evenement": self.ev_b.pk, "quantite": 50}, ressource=self.chaises)
        self.assertTrue(form.is_valid())

    def test_evenement_annule_libere_le_stock(self):
        self.ev_a.annuler()
        self.assertEqual(
            self.chaises.quantite_disponible(self.ev_b.date_debut, self.ev_b.date_fin), 200
        )

    def test_suppression_refusee_si_affectee(self):
        self.client.post(reverse("ressources:supprimer", args=[self.chaises.pk]))
        self.assertTrue(Ressource.objects.filter(pk=self.chaises.pk).exists())

    def test_crud_creation(self):
        r = self.client.post(
            reverse("ressources:creer"),
            {"nom": "Kit sono", "categorie": "son_lumiere", "quantite_totale": 2, "etat": "bon"},
        )
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Ressource.objects.filter(nom="Kit sono").exists())
