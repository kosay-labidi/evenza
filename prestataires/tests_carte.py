"""Vue Carte + matching : distance, score, raisons, endpoint JSON, lieu enregistré, tri « Meilleur match »."""
from decimal import Decimal

from django.db import connection
from django.test import SimpleTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from . import geo, matching
from .models import (BudgetEvenement, Indisponibilite, LieuEvenement, Prestataire, PrestataireService,
                     Reservation, Tarif)
from .tests import BaseTests
from .vitrine import jours_evenement

AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


class GeoTests(SimpleTestCase):
    def test_haversine(self):
        tunis, sousse = geo.VILLES["tunis"], geo.VILLES["sousse"]
        self.assertEqual(geo.haversine(tunis, tunis), 0)
        d = geo.haversine(tunis, sousse)
        self.assertTrue(110 < d < 125, d)                                   # ≈ 117 km à vol d'oiseau
        self.assertAlmostEqual(d, geo.haversine(sousse, tunis), places=6)
        self.assertAlmostEqual(geo.haversine((0, 0), (0, 1)), 111.19, places=1)   # 1° d'équateur

    def test_villes_sans_accents_et_dans_l_adresse(self):
        self.assertEqual(geo.coord_ville("Béja"), geo.VILLES["beja"])
        self.assertEqual(geo.coord_ville("Sidi Bou Saïd"), geo.VILLES["sidi bou said"])
        self.assertEqual(geo.coord_ville("12 avenue Habib Bourguiba, La Marsa"), geo.VILLES["la marsa"])
        self.assertEqual(geo.coord_ville("El Kef"), geo.VILLES["le kef"])
        self.assertIsNone(geo.coord_ville("Paris"))


class ScoreTests(SimpleTestCase):
    def test_score_parfait_et_poids_redistribues(self):
        self.assertEqual(matching.score_match(0, 80, "libre", 100, 500, 5)["score"], 100)
        self.assertEqual(matching.score_match(0, 80, "libre", None, None, 5)["score"], 100)   # sans budget
        # sans budget ni avis : (35 + 30 + 15 × 0,5) / 80 = 90,6 %
        self.assertEqual(matching.score_match(0, 80, "libre", 100, None, None)["score"], 91)
        # prix au double du budget : critère budget à 0
        self.assertEqual(matching.score_match(0, 80, "libre", 1000, 500, None)["score"], 72)
        # distance : moitié du rayon → 35 × 0,5
        s = matching.score_match(40, 80, "libre", None, None, 5)
        self.assertEqual(s["score"], round((35 * .5 + 30 + 15) / 80 * 100))
        self.assertEqual(matching.score_match(0, 80, "option", None, None, 5)["score"], round((35 + 15 + 15) / 80 * 100))

    def test_plafonds_hors_rayon_et_complet(self):
        hors = matching.score_match(100, 50, "libre", 100, 500, 5)
        self.assertEqual(hors["score"], 35)
        self.assertTrue(hors["hors_rayon"])
        complet = matching.score_match(0, 80, "complet", 100, 500, 5)
        self.assertEqual(complet["score"], 35)
        self.assertTrue(complet["complet"])
        self.assertLessEqual(matching.score_match(0, 80, "complet", None, None, None)["score"], 35)

    def test_raisons(self):
        r = matching.score_match(12.4, 80, "libre", 100, 500, 4.6, "sam. 19 déc.")["raisons"]
        self.assertEqual([x["texte"] for x in r], ["à 12 km", "libre le sam. 19 déc.", "dans ton budget", "★ 4,6"])
        self.assertTrue(all(x["ton"] == "plus" for x in r))
        r = matching.score_match(140, 80, "complet", 900, 500, None, "sam. 19 déc.")["raisons"]
        self.assertEqual([(x["texte"], x["ton"]) for x in r],
                         [("à 140 km · hors rayon", "moins"), ("complet le sam. 19 déc.", "moins"),
                          ("au-dessus du budget", "moins"), ("nouveau", "neutre")])
        self.assertEqual(matching.score_match(None, 80, "option")["raisons"][0]["texte"], "position inconnue")


class CarteBase(BaseTests):
    def setUp(self):
        super().setUp()
        self.login(self.org)

    def presta(self, nom, ville, prix, service=None, **kw):
        p = Prestataire.objects.create(nom=nom, email=f"{nom.lower()}@ex.tn", ville=ville, **kw)
        offre = PrestataireService.objects.create(prestataire=p, service=service or self.son)
        Tarif.objects.create(prestataire_service=offre, prix_base=Decimal(prix))
        return p

    def matching(self, **params):
        return self.client.get(reverse("prestataires:matching"), {"evenement": self.evt.pk, **params})


class EndpointTests(CarteBase):
    def setUp(self):
        super().setUp()
        self.proche = self.presta("Proche", "La Marsa", 300)
        self.loin = self.presta("Loin", "Sfax", 200)
        self.ferme = self.presta("Fermé", "Tunis", 100)
        Indisponibilite.objects.create(prestataire=self.ferme, date=jours_evenement(self.evt)[0], creneau="MATIN")

    def test_classement_et_raisons(self):
        j = self.matching(rayon=80).json()
        noms = [i["nom"] for i in j["items"]]
        self.assertEqual(noms[0], "Proche")                                  # lieu de l'événement : Tunis
        par_nom = {i["nom"]: i for i in j["items"]}
        self.assertTrue(par_nom["Loin"]["pale"])
        self.assertLessEqual(par_nom["Loin"]["score"], 35)                   # hors rayon (Sfax ≈ 230 km)
        self.assertLessEqual(par_nom["Fermé"]["score"], 35)                  # complet ce jour-là
        self.assertIn("libre le", par_nom["Proche"]["raisons"][1]["texte"])
        self.assertEqual(par_nom["Proche"]["url_reserver"],
                         reverse("prestataires:reserver_prestataire", args=[self.proche.pk]) + f"?evenement={self.evt.pk}")
        # rayon élargi : Sfax entre dans le cercle
        self.assertFalse({i["nom"]: i for i in self.matching(rayon=250).json()["items"]}["Loin"]["pale"])

    def test_budget_et_filtres(self):
        BudgetEvenement.objects.create(evenement=self.evt, organisateur=self.org, montant_max=250)
        par_nom = {i["nom"]: i for i in self.matching().json()["items"]}
        self.assertIn("au-dessus du budget", [r["texte"] for r in par_nom["Proche"]["raisons"]])
        self.assertIn("dans ton budget", [r["texte"] for r in par_nom["Loin"]["raisons"]])
        self.assertEqual([i["nom"] for i in self.matching(q="sfax").json()["items"]], ["Loin"])
        traiteurs = self.matching(service="TRAITEUR").json()["items"]          # self.p : sans tarif
        self.assertEqual([(i["nom"], i["prix"]) for i in traiteurs], [("P", None)])
        self.assertEqual([i["nom"] for i in self.matching(favoris=str(self.proche.pk)).json()["items"]], ["Proche"])

    def test_refuse_pour_un_autre_organisateur(self):
        self.login(self.autre_org)
        self.assertEqual(self.matching().status_code, 404)
        self.login(self.participant)
        self.assertEqual(self.matching().status_code, 403)
        self.login(self.admin)
        self.assertEqual(self.matching().status_code, 404)

    def test_requetes_constantes(self):
        def compter():
            with CaptureQueriesContext(connection) as ctx:
                self.assertEqual(self.matching().status_code, 200)
            return len(ctx.captured_queries)
        avant = compter()
        for i in range(4):
            p = self.presta(f"X{i}", "Sousse", 100 + i)
            Reservation.objects.create(evenement=self.evt_autre, prestataire=p, service=self.son, montant=10)
        self.assertEqual(compter(), avant)


class LieuTests(CarteBase):
    def test_lieu_enregistre_et_reutilise(self):
        url = reverse("prestataires:lieu_evenement", args=[self.evt.pk])
        j = self.client.post(url, {"lat": "35.8256", "lng": "10.6411", "rayon": "120", "nom": "Salle Sousse"},
                             **AJAX).json()
        self.assertTrue(j["ok"])
        lieu = LieuEvenement.objects.get(evenement=self.evt)
        self.assertEqual((lieu.latitude, lieu.longitude, lieu.rayon_km, lieu.nom),
                         (Decimal("35.825600"), Decimal("10.641100"), 120, "Salle Sousse"))
        self.client.post(url, {"lat": "36.8", "lng": "10.18", "rayon": "999"}, **AJAX)   # rayon borné, pas de doublon
        self.assertEqual(LieuEvenement.objects.count(), 1)
        self.assertEqual(LieuEvenement.objects.get().rayon_km, 250)
        pos = geo.position_evenement(self.evt)
        self.assertEqual((pos["lat"], pos["rayon"], pos["enregistre"]), (36.8, 250, True))

    def test_lieu_invalide_et_autre_organisateur(self):
        url = reverse("prestataires:lieu_evenement", args=[self.evt.pk])
        self.assertEqual(self.client.post(url, {"lat": "abc", "lng": "10"}, **AJAX).status_code, 400)
        self.assertEqual(self.client.post(url, {"lat": "95", "lng": "10"}, **AJAX).status_code, 400)
        self.login(self.autre_org)
        self.assertEqual(self.client.post(url, {"lat": "36", "lng": "10"}, **AJAX).status_code, 404)
        self.assertFalse(LieuEvenement.objects.exists())

    def test_position_de_depart_ville_du_lieu(self):
        pos = geo.position_evenement(self.evt)                               # lieu de l'événement : Tunis
        self.assertEqual((pos["lat"], pos["lng"], pos["rayon"], pos["enregistre"]),
                         (*geo.VILLES["tunis"], 80, False))


class ListeCarteTests(CarteBase):
    def test_tri_meilleur_match_dans_la_grille(self):
        self.presta("Loin", "Sfax", 100)
        self.presta("Proche", "La Marsa", 100)
        r = self.client.get(reverse("prestataires:liste"), {"evenement": self.evt.pk, "tri": "match"})
        self.assertContains(r, '<option value="match" selected>Meilleur match</option>')
        noms = [p.nom for p in r.context["object_list"]]
        self.assertLess(noms.index("Proche"), noms.index("Loin"))
        scores = {p.nom: p.score_match for p in r.context["object_list"]}
        self.assertGreater(scores["Proche"], scores["Loin"])

    def test_bouton_segmente_et_vue_carte(self):
        r = self.client.get(reverse("prestataires:liste"), {"evenement": self.evt.pk, "service": "SON"})
        self.assertContains(r, f'href="?evenement={self.evt.pk}&amp;service=SON&amp;vue=carte"')
        self.assertNotContains(r, "data-cm-carte")
        c = self.client.get(reverse("prestataires:liste"), {"evenement": self.evt.pk, "service": "SON", "vue": "carte"})
        self.assertContains(c, "data-cm-carte")
        self.assertContains(c, "lib/leaflet/leaflet.js")
        self.assertNotContains(c, "unpkg.com")
        config = c.context["carte"]
        self.assertTrue(config["disponible"])
        self.assertEqual((config["service"], config["lieu"]["rayon"]), ("SON", 80))
        # la pile garde la vue carte quand l'événement change
        self.assertContains(c, "vue=carte")

    def test_carte_indisponible_pour_l_admin(self):
        self.login(self.admin)
        c = self.client.get(reverse("prestataires:liste"), {"vue": "carte"})
        self.assertFalse(c.context["carte"]["disponible"])
        self.assertNotContains(c, "data-cm-carte")
