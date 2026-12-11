"""« Mon événement » (suivi des prestataires d'un événement, côté organisateur)."""
from datetime import timedelta
from decimal import Decimal

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from evenements.models import Evenement

from . import vitrine
from .models import (Avis, BudgetEvenement, Indisponibilite, NotePrivee, Prestataire, PrestataireMasque,
                     PrestataireService, Reservation, Service, Tarif)
from .tests import BaseTests

AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


class SuiviBase(BaseTests):
    def setUp(self):
        super().setUp()
        self.login(self.org)

    def url(self, nom="prestataires:evenement_suivi", *args, evt=None):
        return reverse(nom, args=[(evt or self.evt).pk, *args])

    def presta(self, nom, service, prix, **kw):
        p = Prestataire.objects.create(nom=nom, email=f"{nom.lower()}@ex.tn", **kw)
        offre = PrestataireService.objects.create(prestataire=p, service=service)
        Tarif.objects.create(prestataire_service=offre, prix_base=Decimal(prix))
        return p

    def resa(self, p, service, statut="DEMANDEE", montant=100, evt=None, il_y_a=None):
        r = Reservation.objects.create(evenement=evt or self.evt, prestataire=p, service=service,
                                       montant=montant, statut=statut)
        if il_y_a is not None:                         # date_demande est auto_now_add : on la recule
            Reservation.objects.filter(pk=r.pk).update(date_demande=timezone.now() - il_y_a)
            r.refresh_from_db()
        return r


class AccesSuiviTests(SuiviBase):
    def test_page_de_l_organisateur(self):
        self.resa(self.p, self.traiteur, "CONFIRMEE")
        r = self.client.get(self.url())
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Mon événement")
        self.assertContains(r, 'J<span class="su-tiret">-</span>5')
        self.assertContains(r, "Prestataires par service")
        self.assertContains(r, "Planning du jour J")
        self.assertContains(r, "Confirmé")
        # service sans prestataire : « Trouver » vers la liste filtrée
        self.assertContains(r, f'?evenement={self.evt.pk}&amp;service=SON&amp;vue=carte')
        self.assertContains(r, "Son</b> à trouver")
        # lien vers la page des réservations, et retour
        self.assertContains(r, reverse("prestataires:reservations_evenement", args=[self.evt.pk]))
        r2 = self.client.get(reverse("prestataires:reservations_evenement", args=[self.evt.pk]))
        self.assertContains(r2, self.url())

    def test_autre_organisateur_404(self):
        self.login(self.autre_org)
        self.assertEqual(self.client.get(self.url()).status_code, 404)
        self.assertEqual(self.client.post(self.url("prestataires:suivi_budget"), {"montant_max": 10}).status_code, 404)
        self.assertFalse(BudgetEvenement.objects.exists())

    def test_admin_404_et_participant_403(self):
        self.login(self.admin)
        self.assertEqual(self.client.get(self.url()).status_code, 404)
        self.login(self.participant)
        self.assertEqual(self.client.get(self.url()).status_code, 403)

    def test_requetes_constantes(self):
        def compter():
            with CaptureQueriesContext(connection) as ctx:
                self.assertEqual(self.client.get(self.url()).status_code, 200)
            return len(ctx.captured_queries)
        self.resa(self.p, self.traiteur, "CONFIRMEE")
        avant = compter()
        for i, (svc, statut) in enumerate([(self.son, "DEMANDEE"), (Service.objects.create(nom="Spots", type="LUMIERE"),
                                                                     "CONFIRMEE")]):
            self.resa(self.presta(f"X{i}", svc, 100), svc, statut)
        self.assertEqual(compter(), avant)


class BudgetTests(SuiviBase):
    def test_budget_depasse(self):
        self.resa(self.p, self.traiteur, "CONFIRMEE", montant=100)
        self.resa(self.presta("Q", self.son, 300), self.son, "DEMANDEE", montant=300)
        j = self.client.post(self.url("prestataires:suivi_budget"), {"montant_max": "250"}, **AJAX).json()
        self.assertTrue(j["ok"])
        self.assertTrue(j["budget"]["depasse"])
        self.assertEqual(j["budget"]["depassement"], "150.00")
        self.assertEqual(BudgetEvenement.objects.get(evenement=self.evt).montant_max, Decimal("250"))
        r = self.client.get(self.url())
        self.assertContains(r, "Dépassement de 150 DT")
        self.assertContains(r, "su-budget su-depasse")
        # assez de budget : plus de dépassement (mise à jour, pas de doublon)
        j = self.client.post(self.url("prestataires:suivi_budget"), {"montant_max": "1000"}, **AJAX).json()
        self.assertFalse(j["budget"]["depasse"])
        self.assertEqual(BudgetEvenement.objects.count(), 1)

    def test_budget_invalide(self):
        r = self.client.post(self.url("prestataires:suivi_budget"), {"montant_max": "-3"}, **AJAX)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(BudgetEvenement.objects.exists())


class RelanceTests(SuiviBase):
    def test_relance_limitee_a_24h(self):
        r = self.resa(self.p, self.traiteur, il_y_a=timedelta(days=3))
        page = self.client.get(self.url())
        self.assertContains(page, "Sans réponse · 3 j")
        self.assertContains(page, "1 sans réponse depuis plus de 48 h")
        url = self.url("prestataires:suivi_relancer", r.pk)
        self.assertTrue(self.client.post(url, **AJAX).json()["ok"])
        r.refresh_from_db()
        self.assertIsNotNone(r.date_relance)
        premiere = r.date_relance
        refus = self.client.post(url, **AJAX)                       # 2e relance dans les 24 h : refusée
        self.assertEqual(refus.status_code, 429)
        self.assertFalse(refus.json()["ok"])
        r.refresh_from_db()
        self.assertEqual(r.date_relance, premiere)
        Reservation.objects.filter(pk=r.pk).update(date_relance=timezone.now() - timedelta(hours=25))
        self.assertTrue(self.client.post(url, **AJAX).json()["ok"])  # 24 h plus tard : possible

    def test_pas_de_relance_avant_48h_ni_apres_reponse(self):
        r = self.resa(self.p, self.traiteur, il_y_a=timedelta(hours=10))
        self.assertFalse(self.client.post(self.url("prestataires:suivi_relancer", r.pk), **AJAX).json()["ok"])
        c = self.resa(self.presta("Q", self.son, 100), self.son, "CONFIRMEE", il_y_a=timedelta(days=4))
        self.assertFalse(self.client.post(self.url("prestataires:suivi_relancer", c.pk), **AJAX).json()["ok"])
        self.assertIsNone(Reservation.objects.get(pk=r.pk).date_relance)

    def test_relance_d_une_reservation_d_un_autre_evenement_404(self):
        r = self.resa(self.p, self.traiteur, evt=self.evt_autre, il_y_a=timedelta(days=3))
        self.assertEqual(self.client.post(self.url("prestataires:suivi_relancer", r.pk)).status_code, 404)


class SecoursTests(SuiviBase):
    def setUp(self):
        super().setUp()
        refus = self.resa(self.p, self.traiteur, "ANNULEE")              # refusé par le prestataire
        Reservation.objects.filter(pk=refus.pk).update(annulee_par=Reservation.AnnuleePar.PRESTATAIRE)
        jour = vitrine.jours_evenement(self.evt)[0]
        self.pris = self.presta("Pris", self.traiteur, 50)                # le moins cher, mais déjà CONFIRMÉ ce jour
        self.resa(self.pris, self.traiteur, "CONFIRMEE", evt=self.evt_autre)
        self.ferme = self.presta("Fermé", self.traiteur, 60)              # indisponibilité déclarée
        Indisponibilite.objects.create(prestataire=self.ferme, date=jour, creneau="MATIN")
        self.masque = self.presta("Masqué", self.traiteur, 70)
        PrestataireMasque.objects.create(organisateur=self.org, prestataire=self.masque)
        self.attente = self.presta("Attente", self.traiteur, 75, statut_validation=Prestataire.Validation.EN_ATTENTE)
        self.a = self.presta("Alpha", self.traiteur, 90)
        self.b = self.presta("Beta", self.traiteur, 80)
        self.c = self.presta("Gamma", self.traiteur, 200)
        self.autre_type = self.presta("Sono pas chère", self.son, 10)

    def test_secours_exclut_les_pris_les_moins_chers_d_abord(self):
        r = self.client.get(self.url())
        self.assertContains(r, "Refusé")
        self.assertContains(r, "Remplacer par :")
        ligne = next(l for l in r.context["lignes"] if l["type"] == "TRAITEUR")
        noms = [s["prestataire"].nom for s in ligne["secours"]]
        self.assertEqual(noms, ["Beta", "Alpha"])                        # 2, du moins cher au plus cher

    def test_remplacer_cree_une_demande(self):
        url = self.url("prestataires:suivi_remplacer")
        j = self.client.post(url, {"prestataire": self.b.pk, "service": self.traiteur.pk}, **AJAX).json()
        self.assertTrue(j["ok"], j)
        nouvelle = Reservation.objects.get(pk=j["reservation"])
        self.assertEqual((nouvelle.prestataire, nouvelle.statut, nouvelle.montant),
                         (self.b, "DEMANDEE", Decimal("80.00")))
        # un prestataire pris ou masqué ne peut pas être choisi, même en forçant le formulaire
        for p in (self.pris, self.masque, self.ferme):
            r = self.client.post(url, {"prestataire": p.pk, "service": self.traiteur.pk}, **AJAX)
            self.assertEqual(r.status_code, 400)
        self.assertFalse(Reservation.objects.filter(evenement=self.evt, prestataire__in=[self.pris, self.masque,
                                                                                          self.ferme]).exists())


class NoteMasqueTests(SuiviBase):
    def test_note_privee_invisible_pour_les_autres(self):
        self.resa(self.p, self.traiteur)
        j = self.client.post(self.url("prestataires:suivi_note", self.p.pk), {"texte": "Secret : négocier -10 %"},
                             **AJAX).json()
        self.assertTrue(j["ok"])
        fiches = self.client.get(self.url()).context["fiches"]
        self.assertEqual([f["note"] for f in fiches.values()], ["Secret : négocier -10 %"])
        # l'autre organisateur, avec le même prestataire sur son propre événement, ne la voit pas
        self.resa(self.p, self.traiteur, evt=self.evt_autre)
        self.login(self.autre_org)
        r = self.client.get(self.url(evt=self.evt_autre))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Secret")
        self.assertEqual([f["note"] for f in r.context["fiches"].values()], [""])
        self.assertEqual(self.client.post(self.url("prestataires:suivi_note", self.p.pk), {"texte": "x"}).status_code,
                         404)
        self.client.post(self.url("prestataires:suivi_note", self.p.pk, evt=self.evt_autre), {"texte": "À moi"}, **AJAX)
        self.assertEqual(NotePrivee.objects.get(organisateur=self.org).texte, "Secret : négocier -10 %")
        self.assertEqual(NotePrivee.objects.get(organisateur=self.autre_org).texte, "À moi")

    def test_prestataire_masque_absent_de_la_liste_et_de_la_vitrine(self):
        self.resa(self.p, self.traiteur)
        liste = reverse("prestataires:liste")
        self.assertIn(self.p, self.client.get(liste).context["object_list"])
        j = self.client.post(self.url("prestataires:suivi_masquer", self.p.pk), {"raison": "En retard"}, **AJAX).json()
        self.assertTrue(j["ok"])
        self.assertEqual(PrestataireMasque.objects.get(organisateur=self.org, prestataire=self.p).raison, "En retard")
        self.assertNotIn(self.p, self.client.get(liste).context["object_list"])
        noms = [i["nom"] for s in vitrine.donnees_maison(self.evt, self.org)["salles"] for i in s["items"]]
        self.assertNotIn("P", noms)
        self.assertContains(self.client.get(self.url()), "Masqués :")
        # pour un autre organisateur, il reste visible
        self.login(self.autre_org)
        self.assertIn(self.p, self.client.get(liste).context["object_list"])
        # réafficher
        self.login(self.org)
        self.client.post(self.url("prestataires:suivi_reafficher", self.p.pk), **AJAX)
        self.assertIn(self.p, self.client.get(liste).context["object_list"])


class AvisApresTests(SuiviBase):
    def setUp(self):
        super().setUp()
        d = timezone.now() - timedelta(days=3)
        self.passe = Evenement.objects.create(titre="Passé", categorie=self.evt.categorie, lieu=self.evt.lieu,
                                              organisateur=self.org, date_debut=d, date_fin=d + timedelta(hours=3),
                                              capacite=10)
        self.r = self.resa(self.p, self.traiteur, "CONFIRMEE", evt=self.passe)

    def test_avis_unique_apres_l_evenement(self):
        page = self.client.get(self.url(evt=self.passe), {"onglet": "apres"})
        self.assertContains(page, "Après l'événement <span")
        self.assertContains(page, "Publier")
        url = self.url("prestataires:suivi_avis", self.r.pk, evt=self.passe)
        j = self.client.post(url, {"note": 4, "commentaire": "Parfait"}, **AJAX).json()
        self.assertTrue(j["ok"], j)
        a = Avis.objects.get(reservation=self.r)
        self.assertEqual((a.note_qualite, a.note_ponctualite, a.note_elegance, a.commentaire), (4, 4, 4, "Parfait"))
        deux = self.client.post(url, {"note": 1}, **AJAX)
        self.assertEqual(deux.status_code, 400)
        self.assertEqual(Avis.objects.count(), 1)
        self.assertContains(self.client.get(self.url(evt=self.passe), {"onglet": "apres"}), "Merci, avis publié.")

    def test_pas_d_avis_avant_la_fin_ni_sans_note(self):
        futur = self.resa(self.p, self.traiteur, "CONFIRMEE")
        r = self.client.post(self.url("prestataires:suivi_avis", futur.pk), {"note": 5}, **AJAX)
        self.assertEqual(r.status_code, 400)
        self.assertNotContains(self.client.get(self.url()), 'id="su-apres"')    # onglet fermé avant la date
        r = self.client.post(self.url("prestataires:suivi_avis", self.r.pk, evt=self.passe), {"note": 9}, **AJAX)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Avis.objects.exists())

    def test_devis_pdf(self):
        r = self.client.get(self.url("prestataires:suivi_devis", self.r.pk, evt=self.passe))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r.content.startswith(b"%PDF"))
