from datetime import datetime, time, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import calendrier
from .fabrique_tests import creer_evenement
from .models import AffectationRessource, Categorie, Ressource


def _dt(jour, heure):
    return timezone.make_aware(datetime.combine(jour, time(heure)))


class CalendrierTests(TestCase):
    def setUp(self):
        self.aujourdhui = timezone.localdate()
        self.demain = self.aujourdhui + timedelta(days=1)
        self.ressource = Ressource.objects.create(
            nom="Projecteurs", categorie=Categorie.TECHNIQUE, quantite_totale=10
        )

    def _affecter(self, titre, jour, h_debut, h_fin, quantite):
        ev = creer_evenement(titre, _dt(jour, h_debut), _dt(jour, h_fin))
        AffectationRessource.objects.create(ressource=self.ressource, evenement=ev, quantite=quantite)
        return ev

    def test_restant_et_rupture_le_jour_ou_tout_est_pris(self):
        self._affecter("Mariage", self.demain, 10, 18, 6)
        self._affecter("Conférence", self.demain, 12, 16, 4)  # 6 + 4 en même temps = 10
        jours = calendrier.occupation(self.ressource, self.aujourdhui, 5)
        self.assertEqual(jours[0]["restant"], 10)           # aujourd'hui : rien
        self.assertEqual(jours[1]["restant"], 0)            # demain : tout est pris
        self.assertEqual(jours[1]["niveau"], "plein")
        s = calendrier.synthese(jours, calendrier.capacite(self.ressource))
        self.assertEqual(s["rupture"]["date"], self.demain)
        self.assertEqual(s["rupture_type"], "epuise")

    def test_evenements_non_simultanes_le_meme_jour(self):
        self._affecter("Matin", self.demain, 8, 10, 6)
        self._affecter("Soir", self.demain, 14, 16, 6)       # jamais en même temps : pic = 6
        jours = calendrier.occupation(self.ressource, self.aujourdhui, 3)
        self.assertEqual(jours[1]["affectee"], 6)
        self.assertEqual(jours[1]["restant"], 4)

    def test_stock_depasse_est_un_conflit(self):
        self._affecter("A", self.demain, 10, 18, 7)
        self._affecter("B", self.demain, 10, 18, 5)           # 12 > 10
        jours = calendrier.occupation(self.ressource, self.aujourdhui, 3)
        self.assertEqual(jours[1]["restant"], -2)
        self.assertEqual(jours[1]["niveau"], "sur")
        s = calendrier.synthese(jours, 10)
        self.assertEqual(s["rupture_type"], "conflit")

    def test_evenement_annule_ignore(self):
        ev = self._affecter("Annulé", self.demain, 10, 18, 10)
        ev.annuler()
        jours = calendrier.occupation(self.ressource, self.aujourdhui, 3)
        self.assertEqual(jours[1]["restant"], 10)

    def test_aucune_rupture_si_rien_d_affecte(self):
        jours = calendrier.occupation(self.ressource, self.aujourdhui, 14)
        s = calendrier.synthese(jours, 10)
        self.assertIsNone(s["rupture"])
        self.assertEqual(s["jours_libres"], 14)

    def test_grille_en_semaines_de_7_cases(self):
        jours = calendrier.occupation(self.ressource, self.aujourdhui, 30)
        for semaine in calendrier.semaines(jours):
            self.assertEqual(len(semaine), 7)

    def test_pages_accessibles(self):
        r = self.client.get(reverse("ressources:calendrier_ressource", args=[self.ressource.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get(reverse("ressources:calendrier")).status_code, 200)
