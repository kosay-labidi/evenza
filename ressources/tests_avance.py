from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import services
from .fabrique_tests import creer_evenement
from .models import AffectationRessource, Categorie, Etat, Ressource


class MetiersAvancesTests(TestCase):
    def setUp(self):
        debut = timezone.now() + timedelta(days=10)
        self.ev_a = creer_evenement("Mariage", debut, debut + timedelta(hours=8))
        self.ev_b = creer_evenement("Conférence", debut + timedelta(hours=2), debut + timedelta(hours=6))
        self.gros = Ressource.objects.create(
            nom="Chaises grand stock", categorie=Categorie.MOBILIER, quantite_totale=200
        )
        self.petit = Ressource.objects.create(
            nom="Chaises pliantes", categorie=Categorie.MOBILIER, quantite_totale=60
        )

    # ---- affectation automatique
    def test_plan_une_seule_ressource_ajustement_serre(self):
        lignes, manque = services.proposer_plan(self.ev_a, Categorie.MOBILIER, 50)
        self.assertEqual(manque, 0)
        self.assertEqual(len(lignes), 1)
        self.assertEqual(lignes[0]["ressource"], self.petit)  # 60 >= 50, le plus juste

    def test_plan_reparti_sur_plusieurs_ressources(self):
        lignes, manque = services.proposer_plan(self.ev_a, Categorie.MOBILIER, 250)
        self.assertEqual(manque, 0)
        self.assertEqual(sum(l["quantite"] for l in lignes), 250)
        self.assertEqual(len(lignes), 2)

    def test_plan_avec_manque(self):
        lignes, manque = services.proposer_plan(self.ev_a, Categorie.MOBILIER, 300)
        self.assertEqual(manque, 40)

    # ---- disponibilités
    def test_disponibilites_tient_compte_des_affectations(self):
        AffectationRessource.objects.create(ressource=self.gros, evenement=self.ev_a, quantite=150)
        lignes = services.disponibilites(self.ev_b.date_debut, self.ev_b.date_fin)
        dispo = {l["ressource"].nom: l["disponible"] for l in lignes}
        self.assertEqual(dispo["Chaises grand stock"], 50)
        self.assertEqual(dispo["Chaises pliantes"], 60)

    # ---- conflits
    def test_aucun_conflit_au_depart(self):
        AffectationRessource.objects.create(ressource=self.gros, evenement=self.ev_a, quantite=150)
        self.assertEqual(services.detecter_conflits(), [])

    def test_conflit_de_quantite_detecte(self):
        AffectationRessource.objects.create(ressource=self.gros, evenement=self.ev_a, quantite=150)
        AffectationRessource.objects.create(ressource=self.gros, evenement=self.ev_b, quantite=100)
        conflits = services.detecter_conflits()
        self.assertEqual(len(conflits), 1)
        self.assertEqual(conflits[0]["type"], "quantite")
        self.assertEqual(conflits[0]["manque"], 50)

    def test_conflit_disparait_si_un_evenement_est_annule(self):
        AffectationRessource.objects.create(ressource=self.gros, evenement=self.ev_a, quantite=150)
        AffectationRessource.objects.create(ressource=self.gros, evenement=self.ev_b, quantite=100)
        self.ev_b.annuler()
        self.assertEqual(services.detecter_conflits(), [])

    def test_conflit_detecte_si_ressource_passe_en_reparation(self):
        AffectationRessource.objects.create(ressource=self.gros, evenement=self.ev_a, quantite=100)
        self.gros.etat = Etat.A_REPARER
        self.gros.save()
        types = [c["type"] for c in services.detecter_conflits()]
        self.assertIn("etat", types)

    # ---- pages
    def test_pages_accessibles(self):
        for nom in ("disponibilites", "conflits", "auto_affectation"):
            self.assertEqual(self.client.get(reverse(f"ressources:{nom}")).status_code, 200)

    def test_confirmation_cree_les_affectations(self):
        reponse = self.client.post(
            reverse("ressources:auto_affectation"),
            {"evenement": self.ev_a.pk, "categorie": Categorie.MOBILIER, "quantite": 50,
             "action": "confirmer"},
        )
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(AffectationRessource.objects.filter(evenement=self.ev_a).count(), 1)
