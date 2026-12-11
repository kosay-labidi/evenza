"""Navigation du module : parcours organisateur, prestataire et admin (liens, retours, PRG, rôles)."""
import json
from datetime import timedelta
from decimal import Decimal

from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone

from evenements.models import Evenement
from utilisateurs.models import Utilisateur

from .models import Prestataire, PrestataireService, Reservation, Tarif
from .tests import MDP, BaseTests

AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


def suivi(evt):
    return reverse("prestataires:evenement_suivi", args=[evt.pk])


class NavBase(BaseTests):
    def setUp(self):
        super().setUp()
        offre = PrestataireService.objects.get(prestataire=self.p, service=self.traiteur)
        Tarif.objects.create(prestataire_service=offre, prix_base=Decimal("100"))
        self.compte = Utilisateur.objects.create_user("presta", password=MDP, role="PRESTATAIRE")
        Prestataire.objects.filter(pk=self.p.pk).update(compte=self.compte)
        self.p.refresh_from_db()

    def messages(self, r):
        return [str(m) for m in get_messages(r.wsgi_request)]


# ---------------------------------------------------------------------------------------- organisateur
class ParcoursOrganisateurTests(NavBase):
    def setUp(self):
        super().setUp()
        self.login(self.org)

    def test_liste_vers_fiche_et_reservation_garde_l_evenement(self):
        r = self.client.get(reverse("prestataires:liste"), {"evenement": self.evt.pk})
        fiche = self.p.get_absolute_url()
        self.assertContains(r, f'href="{fiche}?evenement={self.evt.pk}"')                       # Voir / nom
        self.assertContains(r, f'{reverse("prestataires:reserver_prestataire", args=[self.p.pk])}?evenement={self.evt.pk}')
        self.assertContains(r, f'{reverse("prestataires:vitrine")}?evenement={self.evt.pk}')
        self.assertContains(r, f'href="{suivi(self.evt)}"')                                     # invitation
        # la fiche garde ?evenement : un seul « Retour », le fil d'Ariane et « Réserver »
        f = self.client.get(fiche, {"evenement": self.evt.pk})
        liste = f'{reverse("prestataires:liste")}?evenement={self.evt.pk}'
        self.assertContains(f, f'href="{liste}">← Retour aux prestataires</a>')
        self.assertContains(f, f'href="{liste}">Prestataires</a>')
        self.assertContains(f, f'{reverse("prestataires:reserver_prestataire", args=[self.p.pk])}?evenement={self.evt.pk}')
        # Réserver avec l'événement : directement au formulaire pré-rempli
        g = self.client.get(reverse("prestataires:reserver_prestataire", args=[self.p.pk]), {"evenement": self.evt.pk})
        self.assertRedirects(g, reverse("prestataires:reserver", args=[self.evt.pk]) + f"?prestataire={self.p.pk}")

    def test_fiche_ignore_l_evenement_d_un_autre(self):
        f = self.client.get(self.p.get_absolute_url(), {"evenement": self.evt_autre.pk})
        self.assertContains(f, f'href="{reverse("prestataires:liste")}">← Retour aux prestataires</a>')

    def test_apres_reservation_redirection_mon_evenement(self):
        url = reverse("prestataires:reserver", args=[self.evt.pk])
        form = self.client.get(url, {"prestataire": self.p.pk})
        self.assertContains(form, f'href="{suivi(self.evt)}">Annuler</a>')
        self.assertContains(form, f'<a href="{suivi(self.evt)}">{self.evt.titre}</a>')
        r = self.client.post(url, {"prestataire": self.p.pk, "service": self.traiteur.pk, "montant": "100"})
        self.assertRedirects(r, suivi(self.evt))
        self.assertIn("Demande de réservation envoyée au prestataire.", self.messages(r))

    def test_deja_reserve_mene_a_mon_evenement(self):
        self.reserver()
        r = self.client.get(reverse("prestataires:liste"), {"evenement": self.evt.pk})
        self.assertContains(r, f'<a class="pl-btn ghost pt" href="{suivi(self.evt)}">Demande envoyée</a>')

    def test_mon_evenement_trouver_et_tous_les_prestataires(self):
        r = self.client.get(suivi(self.evt))
        liste = reverse("prestataires:liste")
        self.assertContains(r, f'href="{liste}?evenement={self.evt.pk}">← Tous les prestataires</a>')
        self.assertContains(r, f'href="{liste}?evenement={self.evt.pk}&amp;service=SON&amp;vue=carte">Trouver</a>')

    def test_vitrine_retour_garde_l_evenement(self):
        r = self.client.get(reverse("prestataires:vitrine"), {"evenement": self.evt.pk})
        self.assertContains(r, f'class="vz-retour" href="{reverse("prestataires:liste")}?evenement={self.evt.pk}"')
        fiches = [i["url"] for s in r.context["maison"]["salles"] for i in s["items"]]
        self.assertIn(f"{self.p.get_absolute_url()}?evenement={self.evt.pk}", fiches)

    def test_kanban_un_seul_retour_et_fiche_avec_evenement(self):
        self.reserver()
        r = self.client.get(reverse("prestataires:reservations_evenement", args=[self.evt.pk]))
        self.assertNotContains(r, "← Événement")
        self.assertContains(r, f'href="{suivi(self.evt)}">← Mon événement</a>')
        self.assertContains(r, f'href="{self.p.get_absolute_url()}?evenement={self.evt.pk}"')

    def test_evaluer_ouvre_l_onglet_apres(self):
        d = timezone.now() - timedelta(days=3)
        passe = Evenement.objects.create(titre="Passé", categorie=self.evt.categorie, lieu=self.evt.lieu,
                                         organisateur=self.org, date_debut=d, date_fin=d + timedelta(hours=2),
                                         capacite=10)
        self.reserver(evenement=passe, statut="CONFIRMEE")
        r = self.client.get(reverse("prestataires:reservations_evenement", args=[passe.pk]))
        self.assertContains(r, f'href="{suivi(passe)}?onglet=apres"')
        self.assertNotContains(r, '/evaluer/?next=')

    def test_annulation_par_l_organisateur_sans_secours(self):
        r = self.reserver()
        self.client.post(reverse("prestataires:reservation_statut", args=[r.pk, "ANNULEE"]))
        r.refresh_from_db()
        self.assertEqual(r.annulee_par, Reservation.AnnuleePar.ORGANISATEUR)
        page = self.client.get(suivi(self.evt))
        ligne = next(l for l in page.context["lignes"] if l["type"] == "TRAITEUR")
        self.assertEqual(ligne["statut"]["code"], "annule")
        self.assertEqual(ligne["secours"], [])
        self.assertNotContains(page, "Remplacer par :")
        self.assertContains(page, f'?evenement={self.evt.pk}&amp;service=TRAITEUR&amp;vue=carte">Trouver</a>')

    def test_creneau_de_la_vitrine_dans_le_planning(self):
        corps = {"evenement": self.evt.pk, "selection": [{"prestataire": self.p.pk, "service": self.traiteur.pk,
                                                          "formule": "tarif", "quantite": 1, "creneau": "Soir"}]}
        j = self.client.post(reverse("prestataires:vitrine_envoyer"), json.dumps(corps),
                             content_type="application/json").json()
        self.assertTrue(j["ok"], j)
        r = Reservation.objects.get(pk=j["crees"][0]["reservation"])
        self.assertEqual(r.creneau, "SOIR")
        fiche = self.client.get(suivi(self.evt)).context["fiches"][r.pk]
        self.assertEqual(fiche["creneau"], "Soir · 18:00")


# ---------------------------------------------------------------------------------------- prestataire
class ParcoursPrestataireTests(NavBase):
    def setUp(self):
        super().setUp()
        self.r = self.reserver()
        self.login(self.compte)

    def test_mes_reservations_detail_refus_et_retour_filtre(self):
        liste = self.client.get(reverse("prestataires:mes_reservations"), {"statut": "DEMANDEE"})
        detail_url = reverse("prestataires:reservation_detail", args=[self.r.pk])
        self.assertContains(liste, f'{detail_url}?statut=DEMANDEE')
        d = self.client.get(detail_url, {"statut": "DEMANDEE"})
        retour = f'{reverse("prestataires:mes_reservations")}?statut=DEMANDEE'
        self.assertContains(d, f'href="{retour}">← Mes réservations</a>')
        self.assertContains(d, "Refuser")
        rep = self.client.post(reverse("prestataires:reservation_statut", args=[self.r.pk, "ANNULEE"]),
                               {"next": retour})
        self.assertRedirects(rep, retour)
        self.r.refresh_from_db()
        self.assertEqual((self.r.statut, self.r.annulee_par), ("ANNULEE", Reservation.AnnuleePar.PRESTATAIRE))
        # côté organisateur : « Refusé » avec les secours
        self.login(self.org)
        ligne = next(l for l in self.client.get(suivi(self.evt)).context["lignes"] if l["type"] == "TRAITEUR")
        self.assertEqual(ligne["statut"]["code"], "refuse")

    def test_detail_d_une_reservation_d_un_autre_prestataire_404(self):
        autre = Prestataire.objects.create(nom="Autre", email="autre@ex.tn")
        autre.services.add(self.traiteur)
        r = Reservation.objects.create(evenement=self.evt, prestataire=autre, service=self.traiteur, montant=5)
        self.assertEqual(self.client.get(reverse("prestataires:reservation_detail", args=[r.pk])).status_code, 404)

    def test_aucun_bouton_ni_page_organisateur(self):
        d = self.client.get(reverse("prestataires:reservation_detail", args=[self.r.pk]))
        for texte in ("Vitrine 3D", "Mon événement", "Nouveau prestataire", "Réserver"):
            self.assertNotContains(d, texte)
        for url in (reverse("prestataires:liste"), reverse("prestataires:vitrine"), suivi(self.evt),
                    reverse("prestataires:creer"), reverse("prestataires:reserver_prestataire", args=[self.p.pk])):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_organisateur_n_ouvre_pas_le_detail_prestataire(self):
        self.login(self.org)
        self.assertEqual(self.client.get(reverse("prestataires:reservation_detail", args=[self.r.pk])).status_code,
                         403)


# ---------------------------------------------------------------------------------------- admin
class ParcoursAdminTests(NavBase):
    def setUp(self):
        super().setUp()
        self.attente = Prestataire.objects.create(nom="Nouveau", email="n@ex.tn", cree_par=self.org,
                                                  statut_validation=Prestataire.Validation.EN_ATTENTE)
        self.attente.services.add(self.son)
        self.login(self.admin)

    def test_validation_depuis_la_fiche_retourne_aux_demandes(self):
        a_valider = reverse("prestataires:a_valider")
        f = self.client.get(self.attente.get_absolute_url())
        self.assertContains(f, f'href="{a_valider}">← Prestataires à valider</a>')
        self.assertNotContains(f, 'name="next"')
        r = self.client.post(reverse("prestataires:refuser", args=[self.attente.pk]), {"motif": "Doublon"})
        self.assertRedirects(r, a_valider)
        self.attente.refresh_from_db()
        self.assertEqual(self.attente.motif_refus, "Doublon")
        # sans motif : refusé, retour aux demandes avec une erreur
        autre = Prestataire.objects.create(nom="Autre", email="a2@ex.tn",
                                           statut_validation=Prestataire.Validation.EN_ATTENTE)
        r = self.client.post(reverse("prestataires:refuser", args=[autre.pk]), {"motif": ""})
        self.assertRedirects(r, a_valider)
        self.assertTrue(any("motif est obligatoire" in m for m in self.messages(r)))

    def test_admin_ni_vitrine_ni_mon_evenement(self):
        r = self.client.get(reverse("prestataires:liste"), {"evenement": self.evt.pk})
        self.assertContains(r, reverse("prestataires:creer"))                    # « + Nouveau prestataire » gardé
        self.assertNotContains(r, "data-pl-vitrine")
        self.assertNotContains(r, suivi(self.evt))
        k = self.client.get(reverse("prestataires:reservations_evenement", args=[self.evt.pk]))
        self.assertNotContains(k, "Mon événement")

    def test_vitrine_refusee_si_l_admin_n_est_pas_proprietaire(self):
        self.assertEqual(self.client.get(reverse("prestataires:vitrine"), {"evenement": self.evt.pk}).status_code,
                         403)
        self.assertEqual(self.client.get(reverse("prestataires:vitrine_donnees"),
                                         {"evenement": self.evt.pk}).status_code, 403)
        r = self.client.get(reverse("prestataires:vitrine"))                       # sans événement à lui
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.context["evenement"])
        self.assertEqual(self.client.get(reverse("prestataires:vitrine"), {"evenement": 99999}).status_code, 404)
