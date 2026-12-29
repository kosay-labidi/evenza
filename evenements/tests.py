from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from utilisateurs.models import Utilisateur

from .models import Categorie, Evenement, Lieu


class EvenementTests(TestCase):
    def setUp(self):
        self.org = Utilisateur.objects.create_user("org", password="Test12345!", role="ORGANISATEUR")
        self.part = Utilisateur.objects.create_user("part", password="Test12345!", role="PARTICIPANT")
        self.lieu = Lieu.objects.create(nom="Salle", adresse="Rue 1", ville="Tunis", capacite=100)
        self.cat = Categorie.objects.create(nom="Concert")
        d = timezone.now() + timedelta(days=10)
        self.e = Evenement.objects.create(titre="Test", categorie=self.cat, lieu=self.lieu, organisateur=self.org,
                                          date_debut=d, date_fin=d + timedelta(hours=3), capacite=50)

    def test_date_fin_apres_debut(self):
        self.e.date_fin = self.e.date_debut - timedelta(hours=1)
        with self.assertRaises(ValidationError):
            self.e.full_clean()

    def test_capacite_limitee_par_lieu(self):
        self.e.capacite = 500
        with self.assertRaises(ValidationError):
            self.e.full_clean()

    def test_brouillon_absent_du_catalogue(self):
        r = self.client.get(reverse("evenements:liste"))
        self.assertNotContains(r, "Test")
        self.e.publier()
        r = self.client.get(reverse("evenements:liste"))
        self.assertContains(r, "Test")

    def test_participant_ne_peut_pas_creer(self):
        self.client.login(username="part", password="Test12345!")
        r = self.client.get(reverse("evenements:creer"))
        self.assertEqual(r.status_code, 403)

    def test_organisateur_cree(self):
        self.client.login(username="org", password="Test12345!")
        r = self.client.get(reverse("evenements:creer"))
        self.assertEqual(r.status_code, 200)

    def test_gerer_depuis_mes_evenements_ouvre_le_bon_programme(self):
        self.client.force_login(self.org)
        response = self.client.get(reverse("evenements:mes_evenements"))
        gestion_url = reverse("evenements:gestion", args=[self.e.pk])
        # page « programme » : le lien « Gérer » de la fiche est construit à partir de ce gabarit d'URL
        donnees = response.context["programme_json"]
        self.assertEqual(donnees["urls"]["gestion"].replace("/0/", f"/{self.e.pk}/"), gestion_url)
        self.assertIn(self.e.pk, [e["id"] for e in donnees["events"]])
        self.assertNotContains(response, f'{self.e.get_absolute_url()}?sans_programmes=1')
        gestion = self.client.get(gestion_url)
        self.assertEqual(gestion.context["object"].pk, self.e.pk)
        self.assertContains(gestion, 'id="programme-timeline"')
        self.assertContains(gestion, 'id="programme-create"')        # édition du programme : sur la page de gestion
        detail = self.client.get(self.e.get_absolute_url())
        self.assertContains(detail, 'id="programme-timeline"')       # frise en lecture seule
        self.assertNotContains(detail, 'id="programme-create"')
        self.assertNotContains(detail, reverse("evenements:modifier", args=[self.e.pk]))

    def test_menu_accueil_sans_programmes_conserve_les_autres_modules(self):
        self.client.force_login(self.org)
        response = self.client.get(reverse("core:home"))
        self.assertNotContains(response, 'href="/programmes/"')
        for url_name in ("evenements:mes_evenements", "participants:index", "prestataires:liste", "ressources:liste"):
            self.assertContains(response, f'href="{reverse(url_name)}"')


class RechercheTests(TestCase):
    """Recherche de l'accueil : ville et date, en plus du mot-clé et de la catégorie."""
    def setUp(self):
        org = Utilisateur.objects.create_user("org2", password="Test12345!", role="ORGANISATEUR")
        cat = Categorie.objects.create(nom="Gala")
        tunis = Lieu.objects.create(nom="Théâtre", adresse="Rue 1", ville="Tunis", capacite=500)
        sousse = Lieu.objects.create(nom="Palais", adresse="Rue 2", ville="Sousse", capacite=500)
        d = timezone.now() + timedelta(days=5)
        for titre, lieu, decal in [("Soirée Tunis", tunis, 0), ("Forum Sousse", sousse, 20)]:
            e = Evenement.objects.create(titre=titre, categorie=cat, lieu=lieu, organisateur=org,
                                         date_debut=d + timedelta(days=decal), date_fin=d + timedelta(days=decal, hours=3), capacite=100)
            e.publier()
        self.limite = (d + timedelta(days=10)).date().isoformat()

    def test_filtre_ville(self):
        r = self.client.get(reverse("evenements:liste"), {"ville": "Sousse"})
        self.assertContains(r, "Forum Sousse"); self.assertNotContains(r, "Soirée Tunis")

    def test_filtre_date(self):
        r = self.client.get(reverse("evenements:liste"), {"date": self.limite})
        self.assertContains(r, "Forum Sousse"); self.assertNotContains(r, "Soirée Tunis")

    def test_date_invalide_ignoree(self):
        r = self.client.get(reverse("evenements:liste"), {"date": "pas-une-date"})
        self.assertEqual(r.status_code, 200); self.assertContains(r, "Soirée Tunis")

    def test_accueil_maison_editoriale(self):
        r = self.client.get(reverse("core:home"))
        self.assertContains(r, 'id="mx-titre"')       # titre du hero (cible du focus après l'intro)
        self.assertContains(r, "Des instants précieux")
        self.assertContains(r, 'id="intro"')          # intro présente mais cachée par défaut
        self.assertContains(r, 'name="ville"')
        self.assertEqual(len(r.context["affiche"]), 2)
        # la galerie ne montre que des événements publiés réels, liés à leur page
        self.assertEqual(len(r.context["galerie"]), 2)
        for e in r.context["galerie"]:
            self.assertContains(r, f'href="{e.get_absolute_url()}"')


class CorrectionsEvenementTests(TestCase):
    def setUp(self):
        self.org = Utilisateur.objects.create_user("org", password="Test12345!", role="ORGANISATEUR")
        self.autre = Utilisateur.objects.create_user("autre", password="Test12345!", role="PARTICIPANT")
        self.lieu = Lieu.objects.create(nom="Salle", adresse="Rue 1", ville="Tunis", capacite=100)
        self.cat = Categorie.objects.create(nom="Concert")
        d = timezone.now() + timedelta(days=10)
        self.e = Evenement.objects.create(titre="Brouillon secret", categorie=self.cat, lieu=self.lieu,
                                          organisateur=self.org, date_debut=d, date_fin=d + timedelta(hours=3),
                                          capacite=50)

    def test_brouillon_invisible_pour_anonyme_et_autres(self):
        url = reverse("evenements:detail", args=[self.e.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.login(username="autre", password="Test12345!")
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_brouillon_visible_pour_son_organisateur(self):
        self.client.login(username="org", password="Test12345!")
        url = reverse("evenements:detail", args=[self.e.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="programme-timeline"')
        response = self.client.get(url, {"sans_programmes": "1"})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'id="programme-timeline"')

        self.assertContains(response, "À propos")

    def test_suppression_refusee_avec_reservations(self):
        from participants.models import Inscription
        self.e.publier()
        Inscription.inscrire(self.e, self.autre)
        self.client.login(username="org", password="Test12345!")
        self.client.post(reverse("evenements:supprimer", args=[self.e.pk]))
        self.assertTrue(Evenement.objects.filter(pk=self.e.pk).exists())

    def test_capacite_pas_sous_les_inscrits(self):
        from participants.models import Inscription
        self.e.publier()
        Inscription.inscrire(self.e, self.autre, quantite=3)
        self.e.capacite = 2
        with self.assertRaises(ValidationError):
            self.e.full_clean()

    def test_date_debut_passee_refusee_a_la_creation(self):
        from .forms import EvenementForm
        d = timezone.localtime() - timedelta(days=1)
        form = EvenementForm(data={"titre": "T", "categorie": self.cat.pk, "lieu": self.lieu.pk,
                                   "date_debut": d.strftime("%Y-%m-%dT%H:%M"),
                                   "date_fin": (d + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M"),
                                   "capacite": 10, "prix": 0})
        self.assertFalse(form.is_valid())
        self.assertIn("date_debut", form.errors)


class ScenePageTests(EvenementTests):
    """Page « Mes événements » (scène 3D) : rendu serveur avec les vraies données."""

    def test_page_organisateur_affiche_evenement_et_chiffres(self):
        from participants.models import Inscription
        self.e.publier()
        Inscription.objects.create(evenement=self.e, participant=self.part, quantite=2, montant=40)
        self.client.login(username="org", password="Test12345!")
        r = self.client.get(reverse("evenements:mes_evenements"))
        self.assertContains(r, 'id="evz-data"')
        ev = next(e for e in r.context["programme_json"]["events"] if e["id"] == self.e.pk)
        self.assertEqual(ev["titre"], self.e.titre)
        nom, billet, places, statut, date, montant, pk = ev["ins"][0]
        self.assertEqual((places, statut, montant), (2, "CONFIRMEE", 40.0))   # inscrits et recettes

    def test_page_sans_evenement(self):
        Evenement.objects.all().delete()
        self.client.login(username="org", password="Test12345!")
        r = self.client.get(reverse("evenements:mes_evenements"))
        self.assertEqual(r.context["programme_json"]["events"], [])   # le JS affiche « Créez le premier »

    def test_participant_refuse(self):
        self.client.login(username="part", password="Test12345!")
        self.assertNotEqual(self.client.get(reverse("evenements:mes_evenements")).status_code, 200)


class GalerieEtGestionTests(TestCase):
    """Page détail « galerie fixe » : photos différentes par événement, outils déplacés sur la page de gestion."""
    def setUp(self):
        self.org = Utilisateur.objects.create_user("orgG", password="Test12345!", role="ORGANISATEUR")
        self.autre = Utilisateur.objects.create_user("partG", password="Test12345!", role="PARTICIPANT")
        cat = Categorie.objects.create(nom="Mariage")
        lieu = Lieu.objects.create(nom="Villa", adresse="Rue 1", ville="Tunis", capacite=500)
        d = timezone.now() + timedelta(days=5)
        self.e1, self.e2 = [Evenement.objects.create(titre=f"Mariage {i}", categorie=cat, lieu=lieu, organisateur=self.org,
                                                     date_debut=d, date_fin=d + timedelta(hours=3), capacite=100,
                                                     statut=Evenement.Statut.PUBLIE) for i in (1, 2)]

    def test_images_differentes_et_galerie_sans_doublon(self):
        self.assertNotEqual(self.e1.image_url, self.e2.image_url)
        self.assertIn("/img/accueil/", self.e1.image_url)
        self.assertEqual(self.e1.galerie[0], self.e1.image_url)
        self.assertEqual(len(self.e1.galerie), len(set(self.e1.galerie)))
        self.assertEqual(len(self.e1.galerie), 3)

    def test_gestion_reservee_a_l_organisateur(self):
        url = reverse("evenements:gestion", args=[self.e1.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.autre)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.org)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_detail_sans_outils_organisateur(self):
        self.client.force_login(self.org)
        r = self.client.get(self.e1.get_absolute_url())
        for url in (reverse("evenements:modifier", args=[self.e1.pk]), reverse("participants:checkin", args=[self.e1.pk]),
                    reverse("evenements:annuler", args=[self.e1.pk])):
            self.assertNotContains(r, url)
        self.assertContains(r, 'id="ed-thumbs"')


# ======================================================================= espace client : demandes d'organisation
from decimal import Decimal  # noqa: E402

from django.contrib.messages import get_messages  # noqa: E402

from .models import DemandeEvenement  # noqa: E402

S = DemandeEvenement.Statut


class DemandesBase(TestCase):
    """Un compte par rôle (deux organisateurs, deux clients) et une demande soumise par le client A."""

    @classmethod
    def setUpTestData(cls):
        mk = Utilisateur.objects.create_user
        cls.admin = mk("admin_d", password="x", role="ADMIN")
        cls.org_a = mk("org_a", password="x", role="ORGANISATEUR")
        cls.org_b = mk("org_b", password="x", role="ORGANISATEUR")
        cls.client_a = mk("client_a", password="x", role="CLIENT")
        cls.client_b = mk("client_b", password="x", role="CLIENT")
        cls.part = mk("part_d", password="x", role="PARTICIPANT")
        cls.presta = mk("presta_d", password="x", role="PRESTATAIRE")
        cls.lieu = Lieu.objects.create(nom="Salle", adresse="Rue 1", ville="Tunis", capacite=300)
        cls.cat = Categorie.objects.create(nom="Mariage")

    def setUp(self):
        self.demande = self.creer_demande()

    def creer_demande(self, client=None, **champs):
        valeurs = {"client": client or self.client_a, "titre": "Mariage Ben Salah", "type_evenement": self.cat,
                   "description": "Réception de 120 personnes", "date_souhaitee": timezone.localdate() + timedelta(days=60),
                   "nb_invites": 120, **champs}
        return DemandeEvenement.objects.create(**valeurs)

    def agir_client(self, user, action, demande=None, **donnees):
        self.client.force_login(user)
        return self.client.post(reverse("evenements:demande_action", args=[(demande or self.demande).pk, action]), donnees)

    def agir_agence(self, user, action, demande=None, **donnees):
        self.client.force_login(user)
        return self.client.post(reverse("evenements:demande_agence_action", args=[(demande or self.demande).pk, action]),
                                donnees)

    def statut(self, demande=None):
        d = demande or self.demande
        d.refresh_from_db()
        return d.statut

    def messages_de(self, reponse):
        return [str(m) for m in get_messages(reponse.wsgi_request)]


class DemandeClientTests(DemandesBase):
    def test_client_cree_une_demande_et_la_voit(self):
        self.client.force_login(self.client_b)
        r = self.client.post(reverse("evenements:demande_creer"), {
            "titre": "Séminaire", "type_evenement": self.cat.pk, "description": "Deux jours", "ville": "Sousse",
            "date_souhaitee": (timezone.localdate() + timedelta(days=30)).isoformat(), "nb_invites": 40,
            "budget_indicatif": "15000"})
        d = DemandeEvenement.objects.get(titre="Séminaire")
        self.assertRedirects(r, d.get_absolute_url())
        self.assertEqual((d.client, d.statut, d.responsable), (self.client_b, S.SOUMISE, None))
        r = self.client.get(reverse("evenements:mes_demandes"))
        self.assertEqual(list(r.context["demandes"]), [d])   # seulement les siennes
        self.assertEqual(self.client.get(d.get_absolute_url()).status_code, 200)

    def test_date_souhaitee_dans_le_futur(self):
        self.client.force_login(self.client_a)
        r = self.client.post(reverse("evenements:demande_creer"), {
            "titre": "Hier", "description": "x", "date_souhaitee": timezone.localdate().isoformat(), "nb_invites": 10})
        self.assertEqual(r.status_code, 200)
        self.assertIn("date_souhaitee", r.context["form"].errors)
        self.assertFalse(DemandeEvenement.objects.filter(titre="Hier").exists())

    def test_autre_client_refuse(self):
        self.client.force_login(self.client_b)
        self.assertEqual(self.client.get(self.demande.get_absolute_url()).status_code, 403)
        self.assertEqual(self.agir_client(self.client_b, "annuler").status_code, 403)
        self.assertEqual(self.statut(), S.SOUMISE)

    def test_mes_demandes_selon_le_role(self):
        url = reverse("evenements:mes_demandes")
        for u in (self.part, self.presta, self.org_a):
            self.client.force_login(u)
            self.assertEqual(self.client.get(url).status_code, 403, u.role)
        self.client.logout()
        r = self.client.get(url)
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("utilisateurs:login"), r["Location"])
        self.client.force_login(self.admin)   # supervision : toutes les demandes
        self.assertIn(self.demande, self.client.get(url).context["demandes"])

    def test_admin_ne_cree_pas_de_demande(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("evenements:demande_creer")).status_code, 403)
        self.assertEqual(self.client.post(reverse("evenements:demande_creer"), {}).status_code, 403)

    def test_admin_supervise_sans_agir_comme_client(self):
        self.demande.prendre_en_charge(self.org_a)
        self.demande.proposer_devis(Decimal("9000"))
        self.assertEqual(self.agir_client(self.admin, "accepter_devis").status_code, 403)
        self.assertEqual(self.statut(), S.DEVIS_PROPOSE)

    def test_annulation_tant_que_pas_de_devis(self):
        self.agir_client(self.client_a, "annuler")
        self.assertEqual(self.statut(), S.ANNULEE)
        d = self.creer_demande()
        d.prendre_en_charge(self.org_a)
        self.agir_client(self.client_a, "annuler", d)
        self.assertEqual(self.statut(d), S.ANNULEE)

    def test_transitions_invalides_refusees(self):
        r = self.agir_client(self.client_a, "accepter_devis")   # demande SOUMISE : pas de devis à accepter
        self.assertEqual(self.statut(), S.SOUMISE)
        self.assertTrue(any("impossible" in m.lower() for m in self.messages_de(r)))
        self.demande.prendre_en_charge(self.org_a)
        self.demande.proposer_devis(Decimal("9000"))
        r = self.agir_client(self.client_a, "annuler")          # devis proposé : plus annulable
        self.assertEqual(self.statut(), S.DEVIS_PROPOSE)
        self.assertTrue(any("impossible" in m.lower() for m in self.messages_de(r)))

    def test_reponse_au_devis(self):
        self.demande.prendre_en_charge(self.org_a)
        self.demande.proposer_devis(Decimal("9000"), "Tout compris")
        self.agir_client(self.client_a, "refuser_devis", motif="")          # motif obligatoire
        self.assertEqual(self.statut(), S.DEVIS_PROPOSE)
        self.agir_client(self.client_a, "refuser_devis", motif="Trop cher")
        self.assertEqual(self.statut(), S.DEVIS_REFUSE)
        self.assertEqual(self.demande.motif_refus, "Trop cher")
        self.agir_agence(self.org_a, "proposer_devis", montant_devis="7500")   # nouvelle proposition
        self.assertEqual(self.statut(), S.DEVIS_PROPOSE)
        self.assertEqual(self.demande.montant_devis, Decimal("7500"))
        self.agir_client(self.client_a, "accepter_devis")
        self.assertEqual(self.statut(), S.ACCEPTEE)

    def test_action_inconnue(self):
        self.assertEqual(self.agir_client(self.client_a, "supprimer").status_code, 404)
        self.assertEqual(self.agir_agence(self.org_a, "supprimer").status_code, 404)


class DemandeAgenceTests(DemandesBase):
    def test_liste_agence_selon_le_role(self):
        prise_par_b = self.creer_demande(titre="Gala B")
        prise_par_b.prendre_en_charge(self.org_b)
        url = reverse("evenements:demandes_agence")
        self.client.force_login(self.org_a)
        self.assertEqual(set(self.client.get(url).context["demandes"]), {self.demande})   # libre, pas celle de B
        self.client.force_login(self.org_b)
        self.assertEqual(set(self.client.get(url).context["demandes"]), {self.demande, prise_par_b})
        r = self.client.get(url + "?onglet=a_prendre")
        self.assertEqual(list(r.context["demandes"]), [self.demande])
        r = self.client.get(url + "?statut=EN_ETUDE")
        self.assertEqual(list(r.context["demandes"]), [prise_par_b])
        self.client.force_login(self.admin)
        self.assertEqual(set(self.client.get(url).context["demandes"]), {self.demande, prise_par_b})
        for u in (self.client_a, self.part, self.presta):
            self.client.force_login(u)
            self.assertEqual(self.client.get(url).status_code, 403, u.role)

    def test_prise_en_charge_reservee_au_responsable(self):
        self.agir_agence(self.org_a, "prendre_en_charge")
        self.demande.refresh_from_db()
        self.assertEqual((self.demande.statut, self.demande.responsable), (S.EN_ETUDE, self.org_a))
        # l'organisateur B ne voit plus la demande et ne peut plus agir
        self.client.force_login(self.org_b)
        self.assertEqual(self.client.get(self.demande.get_absolute_url()).status_code, 403)
        for action, donnees in (("proposer_devis", {"montant_devis": "5000"}), ("refuser", {"motif": "Non"}),
                                ("prendre_en_charge", {})):
            self.assertEqual(self.agir_agence(self.org_b, action, **donnees).status_code, 403, action)
        self.assertEqual(self.statut(), S.EN_ETUDE)
        # l'admin peut toujours agir
        self.agir_agence(self.admin, "proposer_devis", montant_devis="5000", message_devis="Proposition")
        self.assertEqual(self.statut(), S.DEVIS_PROPOSE)
        self.assertEqual(self.demande.responsable, self.org_a)

    def test_client_participant_prestataire_refuses_cote_agence(self):
        for u in (self.client_a, self.part, self.presta):
            self.assertEqual(self.agir_agence(u, "prendre_en_charge").status_code, 403, u.role)
        self.assertEqual(self.statut(), S.SOUMISE)

    def test_refus_motif_obligatoire(self):
        self.agir_agence(self.org_a, "refuser", motif="  ")
        self.assertEqual(self.statut(), S.SOUMISE)
        self.agir_agence(self.org_a, "refuser", motif="Date indisponible")
        self.assertEqual(self.statut(), S.REFUSEE)
        self.assertEqual(self.demande.motif_refus, "Date indisponible")

    def test_devis_montant_positif(self):
        self.demande.prendre_en_charge(self.org_a)
        for montant in ("0", "-10", ""):
            self.agir_agence(self.org_a, "proposer_devis", montant_devis=montant)
            self.assertEqual(self.statut(), S.EN_ETUDE, montant)

    def test_devis_impossible_avant_prise_en_charge(self):
        self.agir_agence(self.admin, "proposer_devis", montant_devis="5000")
        self.assertEqual(self.statut(), S.SOUMISE)


class EvenementDepuisDemandeTests(DemandesBase):
    def accepter(self, responsable=None):
        if responsable:
            self.demande.prendre_en_charge(responsable)
        else:   # demande traitée sans responsable (cas limite, admin)
            self.demande.statut = S.EN_ETUDE
            self.demande.save()
        self.demande.proposer_devis(Decimal("12000"))
        self.demande.accepter_devis()

    def donnees(self):
        debut = timezone.localtime() + timedelta(days=60)
        return {"titre": "Mariage Ben Salah", "description": "Réception", "categorie": self.cat.pk,
                "lieu": self.lieu.pk, "date_debut": debut.strftime("%Y-%m-%dT%H:%M"),
                "date_fin": (debut + timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M"), "capacite": 120, "prix": "0"}

    def test_formulaire_pre_rempli(self):
        self.accepter(self.org_a)
        self.client.force_login(self.org_a)
        r = self.client.get(reverse("evenements:demande_creer_evenement", args=[self.demande.pk]))
        self.assertEqual(r.status_code, 200)
        initial = r.context["form"].initial
        self.assertEqual((initial["titre"], initial["capacite"], initial["categorie"]),
                         ("Mariage Ben Salah", 120, self.cat))
        self.assertEqual(timezone.localtime(initial["date_debut"]).date(), self.demande.date_souhaitee)

    def test_creation_de_l_evenement(self):
        self.accepter(self.org_a)
        self.client.force_login(self.org_a)
        r = self.client.post(reverse("evenements:demande_creer_evenement", args=[self.demande.pk]), self.donnees())
        self.demande.refresh_from_db()
        e = self.demande.evenement
        self.assertIsNotNone(e)
        self.assertRedirects(r, reverse("evenements:gestion", args=[e.pk]))
        self.assertEqual((e.client, e.organisateur, e.statut), (self.client_a, self.org_a, Evenement.Statut.BROUILLON))
        self.assertEqual(self.demande.statut, S.EN_ORGANISATION)
        # une seconde création est refusée (demande déjà en organisation)
        r = self.client.post(reverse("evenements:demande_creer_evenement", args=[self.demande.pk]), self.donnees())
        self.assertRedirects(r, self.demande.get_absolute_url())
        self.assertEqual(Evenement.objects.filter(client=self.client_a).count(), 1)

    def test_admin_cree_pour_le_responsable_ou_pour_lui_meme(self):
        self.accepter(self.org_a)
        self.client.force_login(self.admin)
        self.client.post(reverse("evenements:demande_creer_evenement", args=[self.demande.pk]), self.donnees())
        self.demande.refresh_from_db()
        self.assertEqual(self.demande.evenement.organisateur, self.org_a)   # le responsable de la demande
        autre = self.creer_demande(titre="Sans responsable")
        self.demande = autre
        self.accepter(None)
        self.client.post(reverse("evenements:demande_creer_evenement", args=[autre.pk]), self.donnees())
        autre.refresh_from_db()
        self.assertEqual(autre.evenement.organisateur, self.admin)          # l'admin, faute de responsable

    def test_seulement_si_accepte_et_par_le_responsable(self):
        url = reverse("evenements:demande_creer_evenement", args=[self.demande.pk])
        self.client.force_login(self.org_a)
        self.assertRedirects(self.client.get(url), self.demande.get_absolute_url())   # demande SOUMISE
        self.accepter(self.org_a)
        for u in (self.org_b, self.client_a, self.part):
            self.client.force_login(u)
            self.assertEqual(self.client.get(url).status_code, 403, u.role)
            self.assertEqual(self.client.post(url, self.donnees()).status_code, 403, u.role)
        self.assertEqual(self.statut(), S.ACCEPTEE)


class SuiviEvenementTests(DemandesBase):
    def setUp(self):
        super().setUp()
        d = timezone.now() + timedelta(days=40)
        self.evt = Evenement.objects.create(titre="Mariage A", categorie=self.cat, lieu=self.lieu, organisateur=self.org_a,
                                            client=self.client_a, date_debut=d, date_fin=d + timedelta(hours=5),
                                            capacite=120)   # BROUILLON
        self.evt_b = Evenement.objects.create(titre="Gala B", categorie=self.cat, lieu=self.lieu, organisateur=self.org_b,
                                              client=self.client_b, date_debut=d, date_fin=d + timedelta(hours=5),
                                              capacite=80)

    def test_client_suit_son_evenement_meme_en_brouillon(self):
        self.client.force_login(self.client_a)
        r = self.client.get(reverse("evenements:suivi", args=[self.evt.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Programme")
        self.assertNotContains(r, reverse("evenements:modifier", args=[self.evt.pk]))
        r = self.client.get(self.evt.get_absolute_url())   # page publique de son brouillon
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Suivre mon événement")
        self.assertNotContains(r, "Réserver mes billets")

    def test_client_refuse_ailleurs(self):
        self.client.force_login(self.client_a)
        self.assertEqual(self.client.get(reverse("evenements:suivi", args=[self.evt_b.pk])).status_code, 403)
        self.assertEqual(self.client.get(self.evt_b.get_absolute_url()).status_code, 404)   # brouillon d'autrui
        for nom in ("evenements:modifier", "evenements:gestion"):
            self.assertEqual(self.client.get(reverse(nom, args=[self.evt.pk])).status_code, 403, nom)

    def test_suivi_selon_le_role(self):
        url = reverse("evenements:suivi", args=[self.evt.pk])
        for u, code in ((self.org_a, 200), (self.admin, 200), (self.org_b, 403), (self.part, 403),
                        (self.presta, 403), (self.client_b, 403)):
            self.client.force_login(u)
            self.assertEqual(self.client.get(url).status_code, code, u.username)

    def test_montants_des_prestations_non_affiches(self):
        from prestataires.models import Prestataire, Reservation, Service
        service = Service.objects.create(nom="Buffet", type="TRAITEUR")
        p = Prestataire.objects.create(nom="Traiteur Royal")
        p.services.add(service)
        Reservation.objects.create(evenement=self.evt, prestataire=p, service=service, montant=Decimal("4321.00"))
        self.client.force_login(self.client_a)
        r = self.client.get(reverse("evenements:suivi", args=[self.evt.pk]))
        self.assertContains(r, "Traiteur Royal")
        self.assertNotContains(r, "4321")


class DemandeModeleTests(DemandesBase):
    def test_cycle_complet(self):
        d = self.demande
        d.prendre_en_charge(self.org_a)
        d.proposer_devis(Decimal("100"), "msg")
        d.refuser_devis("cher")
        d.proposer_devis(Decimal("80"))
        self.assertEqual(d.motif_refus, "")   # nouvelle proposition : ancien motif effacé
        d.accepter_devis()
        e = Evenement.objects.create(titre="X", categorie=self.cat, lieu=self.lieu, organisateur=self.org_a,
                                     date_debut=timezone.now() + timedelta(days=5),
                                     date_fin=timezone.now() + timedelta(days=5, hours=2), capacite=10)
        d.lier_evenement(e)
        d.refresh_from_db()
        self.assertEqual((d.statut, d.evenement, d.est_close), (S.EN_ORGANISATION, e, True))

    def test_etats_finaux(self):
        for prepa, action in ((lambda d: d.annuler(), lambda d: d.prendre_en_charge(self.org_a)),
                              (lambda d: d.refuser("non"), lambda d: d.annuler())):
            d = self.creer_demande()
            prepa(d)
            with self.assertRaises(ValidationError):
                action(d)

    def test_frise(self):
        self.assertEqual([e["etat"] for e in self.demande.etapes], ["courant", "a_venir", "a_venir", "a_venir", "a_venir"])
        self.demande.prendre_en_charge(self.org_a)
        self.demande.proposer_devis(Decimal("10"))
        self.assertEqual([e["etat"] for e in self.demande.etapes], ["fait", "fait", "courant", "a_venir", "a_venir"])

    def test_permissions_demandes(self):
        from core import permissions as p
        self.assertTrue(p.peut_voir_demande(self.client_a, self.demande))
        self.assertFalse(p.peut_voir_demande(self.client_b, self.demande))
        self.assertTrue(p.peut_voir_demande(self.org_b, self.demande))   # demande libre
        self.assertFalse(p.peut_voir_demande(self.part, self.demande))
        self.demande.prendre_en_charge(self.org_a)
        self.assertFalse(p.peut_voir_demande(self.org_b, self.demande))
        self.assertFalse(p.peut_gerer_demande(self.org_b, self.demande))
        self.assertTrue(p.peut_gerer_demande(self.admin, self.demande))
        self.assertFalse(p.peut_gerer_demande(self.client_a, self.demande))
        self.assertEqual(list(p.demandes_visibles(self.client_b)), [])
        self.assertEqual(list(p.demandes_visibles(self.presta)), [])

    def test_demande_libre_visible_seulement_si_soumise(self):
        """Une demande sans responsable n'est visible d'un organisateur que tant qu'elle est SOUMISE
        (même règle pour le détail et pour la liste « Demandes clients »)."""
        from core import permissions as p
        annulee = self.creer_demande(titre="Annulée sans responsable")
        annulee.annuler()
        refusee = self.creer_demande(titre="Refusée sans responsable")
        refusee.refuser("Hors périmètre")
        for d in (annulee, refusee):
            self.assertIsNone(d.responsable_id)
            for org in (self.org_a, self.org_b):
                self.assertFalse(p.peut_voir_demande(org, d), (d.statut, org.username))
                self.assertNotIn(d, p.demandes_visibles(org))
                self.client.force_login(org)
                self.assertEqual(self.client.get(d.get_absolute_url()).status_code, 403)
            self.assertTrue(p.peut_voir_demande(self.admin, d))
            self.assertTrue(p.peut_voir_demande(self.client_a, d))
        self.assertTrue(p.peut_voir_demande(self.org_a, self.demande))   # SOUMISE, libre : visible
