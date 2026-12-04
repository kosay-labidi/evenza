"""Tâche 13 B : suppression avec « Annuler » (core.mixins.SuppressionDiffereeMixin).

La suppression est différée dans le navigateur : « verifier=1 » contrôle tout sans rien supprimer, le vrai POST
(en JSON) refait les contrôles. Sans en-tête JSON, les vues gardent leur comportement habituel."""
from datetime import timedelta
from decimal import Decimal

from django.contrib.messages import get_messages
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from evenements.models import Categorie, Evenement, Lieu
from participants.models import Inscription
from prestataires.models import Prestataire, Reservation, Service
from ressources.models import Affectation, Ressource
from utilisateurs.models import Utilisateur

MDP = "Mdp-12345!"
JSON = {"HTTP_ACCEPT": "application/json", "HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


class SuppressionDiffereeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        mk = Utilisateur.objects.create_user
        cls.admin = mk("chef", "chef@ex.tn", MDP, role="ADMIN", first_name="Hela", last_name="Chef")
        cls.orga = mk("orga", "orga@ex.tn", MDP, role="ORGANISATEUR")
        cls.part = mk("part", "part@ex.tn", MDP, role="PARTICIPANT")
        cls.nour = mk("nour", "nour@ex.tn", MDP, role="CLIENT", first_name="Nour", last_name="Ben Ali")
        lieu = Lieu.objects.create(nom="L", adresse="a", ville="Tunis", capacite=50)
        d = timezone.now() + timedelta(days=5)
        cls.debut = d
        evt = lambda titre: Evenement.objects.create(
            titre=titre, categorie=Categorie.objects.get_or_create(nom="C")[0], lieu=lieu, organisateur=cls.orga,
            date_debut=d, date_fin=d + timedelta(hours=2), capacite=10, statut=Evenement.Statut.PUBLIE)
        cls.evt_libre, cls.evt_reserve = evt("Atelier"), evt("Gala")
        Inscription.objects.create(evenement=cls.evt_reserve, participant=cls.part)        # données d'autrui
        service = Service.objects.create(nom="Sono", type="SON")
        cls.fiche_libre = Prestataire.objects.create(nom="Nour Traiteur")
        cls.fiche_reservee = Prestataire.objects.create(nom="Son Pro")
        Reservation.objects.create(evenement=cls.evt_libre, prestataire=cls.fiche_reservee, service=service,
                                   montant=Decimal("100"))                                 # PROTECT
        compte_presta = mk("presta", "presta@ex.tn", MDP, role="PRESTATAIRE")
        cls.fiche_compte = Prestataire.objects.create(nom="Lumière", compte=compte_presta)
        cls.ressource_libre = Ressource.objects.create(nom="Écran", type="MATERIEL", quantite=2)
        cls.ressource_affectee = Ressource.objects.create(nom="Projecteur", type="MATERIEL", quantite=2)
        cls.affectation = Affectation.objects.create(ressource=cls.ressource_affectee, evenement=cls.evt_libre,
                                                     debut=d, fin=d + timedelta(hours=2), quantite=1)

    def setUp(self):
        self.client.force_login(self.admin)

    def url(self, nom, objet):
        return reverse(nom, args=[objet.pk])

    def supprimables(self):
        return [("utilisateurs:utilisateur_supprimer", self.nour, "Nour Ben Ali"),
                ("prestataires:supprimer", self.fiche_libre, "Nour Traiteur"),
                ("ressources:supprimer", self.ressource_libre, str(self.ressource_libre)),
                ("ressources:affectation_supprimer", self.affectation, str(self.affectation)),
                ("evenements:supprimer", self.evt_libre, "Atelier")]

    def existe(self, objet):
        return type(objet).objects.filter(pk=objet.pk).exists()

    # ------------------------------------------------------------------ vérification
    def test_verifier_ne_supprime_jamais(self):
        for nom, objet, libelle in self.supprimables():
            r = self.client.post(self.url(nom, objet), {"verifier": "1"}, **JSON)
            self.assertEqual(r.status_code, 200, nom)
            self.assertEqual(r.json()["ok"], True, nom)
            self.assertEqual(r.json()["libelle"], libelle, nom)
            self.assertTrue(self.existe(objet), nom)
            # même sans en-tête JSON, « verifier=1 » ne supprime rien
            self.client.post(self.url(nom, objet), {"verifier": "1"})
            self.assertTrue(self.existe(objet), nom)
        r = self.client.post(self.url("prestataires:supprimer", self.fiche_libre), {"verifier": "1"}, **JSON)
        self.assertEqual(r.json()["redirection"], reverse("prestataires:liste"))

    def test_verifier_respecte_les_permissions(self):
        cas = [(self.orga, "utilisateurs:utilisateur_supprimer", self.nour),
               (self.orga, "prestataires:supprimer", self.fiche_libre),
               (self.part, "ressources:supprimer", self.ressource_libre),
               (self.part, "evenements:supprimer", self.evt_libre),
               (self.nour, "ressources:affectation_supprimer", self.affectation)]
        for acteur, nom, objet in cas:
            c = Client()
            c.force_login(acteur)
            self.assertEqual(c.post(self.url(nom, objet), {"verifier": "1"}, **JSON).status_code, 403, nom)
            self.assertEqual(c.post(self.url(nom, objet), **JSON).status_code, 403, nom)
            self.assertTrue(self.existe(objet), nom)

    def test_verifier_renvoie_la_page_de_confirmation(self):
        cas = [("prestataires:supprimer", self.fiche_reservee),          # objet protégé (réservations)
               ("prestataires:supprimer", self.fiche_compte),            # compte rattaché désactivé : à confirmer
               ("ressources:supprimer", self.ressource_affectee),        # objet protégé (affectations)
               ("evenements:supprimer", self.evt_reserve),               # réservations actives
               ("utilisateurs:utilisateur_supprimer", self.orga),        # données d'autres utilisateurs
               ("utilisateurs:utilisateur_supprimer", self.admin)]       # son propre compte
        for nom, objet in cas:
            url = self.url(nom, objet)
            r = self.client.post(url, {"verifier": "1"}, **JSON)
            self.assertEqual(r.json(), {"ok": False, "confirmation": url}, nom)
            self.assertTrue(self.existe(objet), nom)
            self.assertEqual(self.client.get(url).status_code, 200, nom)   # la page de confirmation existe

    def test_verifier_dernier_administrateur(self):
        from utilisateurs.views import UtilisateurDeleteView
        adjoint = Utilisateur.objects.create_user("adj", "adj@ex.tn", MDP, role="ADMIN")
        # L'acteur a été désactivé entre-temps (session encore ouverte) : adj est le dernier admin actif.
        Utilisateur.objects.filter(pk=self.admin.pk).update(is_active=False)
        requete = RequestFactory().post("/", {"verifier": "1"}, **JSON)
        requete.user = self.admin                                                # état en mémoire : actif
        r = UtilisateurDeleteView.as_view()(requete, pk=adjoint.pk)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(__import__("json").loads(r.content)["ok"])
        self.assertTrue(Utilisateur.objects.filter(pk=adjoint.pk).exists())

    # ------------------------------------------------------------------ vrai POST en JSON
    def test_vrai_post_json_supprime_ou_refuse(self):
        # Refus d'abord (l'événement supprimé plus bas emporterait la réservation qui protège la fiche).
        r = self.client.post(self.url("prestataires:supprimer", self.fiche_reservee), **JSON)
        self.assertFalse(r.json()["ok"])
        self.assertIn("réservations", r.json()["message"])
        self.assertTrue(self.existe(self.fiche_reservee))
        r = self.client.post(self.url("evenements:supprimer", self.evt_reserve), **JSON)
        self.assertFalse(r.json()["ok"])
        self.assertIn("réservation(s) active(s)", r.json()["message"])
        r = self.client.post(self.url("utilisateurs:utilisateur_supprimer", self.admin), **JSON)
        self.assertEqual(r.json(), {"ok": False, "message": "Vous ne pouvez pas supprimer votre propre compte."})
        self.assertTrue(self.existe(self.admin))
        for nom, objet, _ in self.supprimables():
            r = self.client.post(self.url(nom, objet), **JSON)
            self.assertEqual(r.json(), {"ok": True}, nom)
            self.assertFalse(self.existe(objet), nom)
        suivante = self.client.get(reverse("ressources:liste"))                # aucun message à la page suivante
        self.assertEqual(list(suivante.context["messages"]), [])

    def test_sans_en_tete_json_comportement_inchange(self):
        r = self.client.post(self.url("ressources:supprimer", self.ressource_libre))
        self.assertRedirects(r, reverse("ressources:liste"), fetch_redirect_response=False)
        self.assertIn(f"« {self.ressource_libre} » a été supprimé.", [str(m) for m in get_messages(r.wsgi_request)])
        r = self.client.post(self.url("ressources:supprimer", self.ressource_affectee))
        self.assertRedirects(r, reverse("ressources:detail", args=[self.ressource_affectee.pk]),
                             fetch_redirect_response=False)
        self.assertTrue(self.existe(self.ressource_affectee))
        r = self.client.post(self.url("evenements:supprimer", self.evt_libre))
        self.assertRedirects(r, reverse("evenements:mes_evenements"), fetch_redirect_response=False)
        self.assertIn("Événement supprimé.", [str(m) for m in get_messages(r.wsgi_request)])

    def test_jeton_csrf_exige(self):
        c = Client(enforce_csrf_checks=True)
        c.force_login(self.admin)
        url = self.url("utilisateurs:utilisateur_supprimer", self.nour)
        self.assertEqual(c.post(url, {"verifier": "1"}, **JSON).status_code, 403)
        self.assertEqual(c.post(url, **JSON).status_code, 403)
        self.assertTrue(self.existe(self.nour))

    def test_boutons_actives_dans_les_pages(self):
        url = self.url("utilisateurs:utilisateur_supprimer", self.nour)
        r = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.nour.pk]))
        self.assertContains(r, f'href="{url}" data-suppression-url="{url}"')        # sans JS : page de confirmation
        self.assertContains(r, "data-suppression-zone")
        self.assertContains(r, "js/suppression.js")
        url = self.url("ressources:supprimer", self.ressource_libre)
        r = self.client.get(reverse("ressources:liste"))
        self.assertContains(r, f'data-suppression-url="{url}" data-suppression-cible="#ressource-{self.ressource_libre.pk}"')
        self.assertContains(r, f'id="ressource-{self.ressource_libre.pk}"')
