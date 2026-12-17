"""Intégration du module dans le projet : fichiers statiques, réglages par défaut, CRUD, permissions et ancienne
base. Aucun appel réel à Groq."""
from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.contrib.staticfiles import finders
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from evenements.models import Categorie, Evenement, Lieu
from utilisateurs.models import Utilisateur

from . import services
from .models import Seance

AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


class StatiquesEtReglagesTests(SimpleTestCase):
    def test_fichiers_statiques_du_module_trouves(self):
        for chemin in ("js/programme-timeline.js", "images/reset.png", "programmes/css/recherche.css"):
            with self.subTest(chemin):
                self.assertIsNotNone(finders.find(chemin))

    def test_le_code_python_du_module_n_est_pas_publie(self):
        for chemin in ("views.py", "services.py", "models.py"):
            with self.subTest(chemin):
                self.assertIsNone(finders.find(chemin))

    def test_limite_par_defaut_sans_reglage_dans_le_projet(self):
        self.assertFalse(hasattr(settings, "GROQ_SEARCH_RATE_LIMIT"))
        with patch.dict("os.environ", clear=True):
            self.assertEqual((services.reglage("GROQ_SEARCH_RATE_LIMIT"), services.reglage("GROQ_SEARCH_RATE_WINDOW")),
                             ("8", "60"))
            self.assertIsNone(services.reglage("GROQ_API_KEY_SEARCH"))

    def test_environnement_puis_reglage_django_prioritaire(self):
        with patch.dict("os.environ", {"GROQ_SEARCH_RATE_LIMIT": "3"}):
            self.assertEqual(services.reglage("GROQ_SEARCH_RATE_LIMIT"), "3")
            with override_settings(GROQ_SEARCH_RATE_LIMIT=2):
                self.assertEqual(services.reglage("GROQ_SEARCH_RATE_LIMIT"), 2)

    def test_sans_cle_aucun_appel_au_fournisseur(self):
        with patch.dict("os.environ", clear=True), patch("groq.Groq") as client:
            with self.assertRaises(services.GroqSearchUnavailable):
                services.find_relevant_sessions("question", [{"id": 1, "titre": "t", "description": ""}])
        client.assert_not_called()


class CrudEtPermissionsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        mk = Utilisateur.objects.create_user
        cls.orga = mk("o1", password="Mdp-12345!", role="ORGANISATEUR")
        cls.autre = mk("o2", password="Mdp-12345!", role="ORGANISATEUR")
        cls.admin = mk("ad", password="Mdp-12345!", role="ADMIN")
        cls.participant = mk("pa", password="Mdp-12345!", role="PARTICIPANT")
        lieu = Lieu.objects.create(nom="L", adresse="a", ville="Tunis", capacite=100)
        cat = Categorie.objects.create(nom="C")
        cls.debut = (timezone.now() + timedelta(days=2)).replace(second=0, microsecond=0)
        cls.e = Evenement.objects.create(titre="Forum", categorie=cat, lieu=lieu, organisateur=cls.orga,
                                         date_debut=cls.debut, date_fin=cls.debut + timedelta(hours=4), capacite=50)

    def donnees(self, titre="Atelier", decalage=1):
        date = timezone.localtime(self.debut + timedelta(hours=decalage))
        return {"titre": titre, "description": "d", "date": date.strftime("%Y-%m-%dT%H:%M")}

    def seance(self):
        return Seance.objects.create(evenement=self.e, titre="Ouverture", date=self.debut)

    def test_creer_modifier_supprimer(self):
        for compte in (self.orga, self.admin):
            with self.subTest(compte.username):
                self.client.force_login(compte)
                r = self.client.post(reverse("programmes:seance_creer", args=[self.e.pk]), self.donnees(), **AJAX)
                self.assertEqual(r.status_code, 201)
                pk = r.json()["seance"]["id"]
                r = self.client.post(reverse("programmes:seance_modifier", args=[pk]), self.donnees("Clôture", 2),
                                     **AJAX)
                self.assertEqual(r.json()["seance"]["titre"], "Clôture")
                r = self.client.post(reverse("programmes:seance_supprimer", args=[pk]), **AJAX)
                self.assertTrue(r.json()["deleted"])
                self.assertFalse(Seance.objects.filter(pk=pk).exists())

    def test_date_hors_evenement_refusee(self):
        self.client.force_login(self.orga)
        r = self.client.post(reverse("programmes:seance_creer", args=[self.e.pk]), self.donnees(decalage=9), **AJAX)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Seance.objects.exists())

    def test_autres_comptes_refuses(self):
        s = self.seance()
        urls = [reverse("programmes:seance_creer", args=[self.e.pk]),
                reverse("programmes:seance_modifier", args=[s.pk]),
                reverse("programmes:seance_supprimer", args=[s.pk])]
        for url in urls:
            self.assertEqual(self.client.post(url, self.donnees()).status_code, 302)      # anonyme
        for compte in (self.autre, self.participant):
            self.client.force_login(compte)
            for url in urls:
                with self.subTest(compte=compte.username, url=url):
                    self.assertEqual(self.client.post(url, self.donnees()).status_code, 403)
        self.assertEqual(list(Seance.objects.values_list("titre", flat=True)), ["Ouverture"])

    def test_pages_du_module_chargent_scripts_et_styles(self):
        self.seance()
        self.client.force_login(self.orga)
        r = self.client.get(reverse("programmes:planning"))
        for attendu in ("js/programme-timeline.js", "programmes/css/recherche.css", "images/reset.png"):
            self.assertContains(r, attendu)
        r = self.client.get(reverse("programmes:recherche"))
        for attendu in ("programmes/js/recherche.js", "programmes/css/recherche.css",
                        reverse("programmes:recherche_intelligente")):
            self.assertContains(r, attendu)


    def test_recherche_d_evenement_ne_gonfle_pas_le_nombre_de_seances(self):
        for titre in ("Ouverture", "Atelier", "Clôture"):
            Seance.objects.create(evenement=self.e, titre=titre, date=self.debut)
        self.client.force_login(self.orga)
        for q in ("", "Forum", "Atelier"):
            with self.subTest(q=q):
                r = self.client.get(reverse("programmes:index"), {"q": q})
                self.assertEqual([(e.pk, e.nb_seances) for e in r.context["evenements"]], [(self.e.pk, 3)])


class AncienneBaseTests(TestCase):
    """Une base née avant la réécriture du module garde une table de liaison que les modèles ignorent : ses lignes
    bloquaient la suppression d'une séance (clé étrangère)."""

    def setUp(self):
        orga = Utilisateur.objects.create_user("o3", password="Mdp-12345!", role="ORGANISATEUR")
        lieu = Lieu.objects.create(nom="L", adresse="a", ville="Tunis", capacite=100)
        d = timezone.now() + timedelta(days=2)
        self.e = Evenement.objects.create(titre="E", categorie=Categorie.objects.create(nom="C"), lieu=lieu,
                                          organisateur=orga, date_debut=d, date_fin=d + timedelta(hours=2), capacite=5)
        self.liee = Seance.objects.create(evenement=self.e, titre="Liée", date=d)
        self.autre = Seance.objects.create(evenement=self.e, titre="Autre", date=d)
        with connection.cursor() as c:                     # annulé avec la transaction du test
            c.execute("CREATE TABLE programmes_seance_intervenants (id integer PRIMARY KEY, seance_id bigint NOT NULL "
                      "REFERENCES programmes_seance (id) DEFERRABLE INITIALLY DEFERRED)")
            c.execute("INSERT INTO programmes_seance_intervenants (seance_id) VALUES (%s), (%s)",
                      [self.liee.pk, self.autre.pk])

    def liens(self):
        with connection.cursor() as c:
            c.execute("SELECT seance_id FROM programmes_seance_intervenants ORDER BY seance_id")
            return [ligne[0] for ligne in c.fetchall()]

    def test_supprimer_une_seance_ne_retire_que_ses_liens(self):
        autre = self.autre.pk
        self.liee.delete()
        connection.check_constraints()
        self.assertEqual(self.liens(), [autre])

    def test_supprimer_l_evenement_supprime_aussi_les_liens_de_ses_seances(self):
        self.e.delete()
        connection.check_constraints()
        self.assertEqual(self.liens(), [])


class NavigationTests(TestCase):
    """Trois sous-menus, leurs états actifs, les droits côté serveur et le choix de l'événement."""
    PAGES = (("programmes:index", "Mes programmes"), ("programmes:planning", "Planning et séances"),
             ("programmes:recherche", "Recherche intelligente"))

    @classmethod
    def setUpTestData(cls):
        def compte(nom, role):
            return Utilisateur.objects.create_user(username=nom, password="x", email=f"{nom}@e.tn", role=role)

        cls.orga = compte("orga_nav", "ORGANISATEUR")
        cls.autre = compte("autre_nav", "ORGANISATEUR")
        cls.admin = compte("admin_nav", "ADMIN")
        cls.refuses = [compte("part_nav", "PARTICIPANT"), compte("client_nav", "CLIENT"), compte("presta_nav", "PRESTATAIRE")]
        debut = timezone.now() + timedelta(days=10)
        lieu = Lieu.objects.create(nom="Salle", adresse="1 rue", ville="Tunis", capacite=50)
        cat = Categorie.objects.create(nom="Conf")
        cls.e = Evenement.objects.create(titre="Forum nav", categorie=cat, lieu=lieu, organisateur=cls.orga,
                                         date_debut=debut, date_fin=debut + timedelta(hours=8), capacite=50)
        Seance.objects.create(evenement=cls.e, titre="Ouverture", date=debut)

    def test_sous_menus_et_etat_actif(self):
        for user in (self.orga, self.admin):
            self.client.force_login(user)
            for nom, libelle in self.PAGES:
                with self.subTest(role=user.role, page=nom):
                    r = self.client.get(reverse(nom))
                    sous = r.context["nav_espace"]["actif"]["sous_liens"]
                    self.assertEqual([s["label"] for s in sous], [l for _, l in self.PAGES])
                    self.assertEqual([s["label"] for s in sous if s["actif"]], [libelle])

    def test_droits_cote_serveur(self):
        for nom, _ in self.PAGES:
            self.client.logout()
            self.assertEqual(self.client.get(reverse(nom)).status_code, 302, nom)
            for user in self.refuses:
                self.client.force_login(user)
                self.assertEqual(self.client.get(reverse(nom)).status_code, 403, f"{user.role} {nom}")

    def test_un_autre_organisateur_ne_voit_pas_l_evenement(self):
        self.client.force_login(self.autre)
        for nom, _ in self.PAGES:
            self.assertNotContains(self.client.get(reverse(nom)), "Forum nav")
        for nom in ("programmes:planning", "programmes:recherche"):
            self.assertEqual(self.client.get(reverse(nom), {"evenement": self.e.pk}).status_code, 404)

    def test_choix_d_evenement_invalide(self):
        self.client.force_login(self.orga)
        for valeur in ("abc", "²", "9" * 30, "999999"):
            self.assertEqual(self.client.get(reverse("programmes:planning"), {"evenement": valeur}).status_code, 404, valeur)

    def test_filtres_de_mes_programmes(self):
        self.client.force_login(self.orga)
        url = reverse("programmes:index")
        for params, attendu in (({"periode": "a_venir"}, 1), ({"periode": "passes"}, 0), ({"contenu": "avec"}, 1),
                                ({"contenu": "sans"}, 0), ({"statut": self.e.statut}, 1), ({"statut": "n'importe"}, 1),
                                ({"q": "ouverture"}, 1), ({"q": "introuvable"}, 0)):
            with self.subTest(params=params):
                self.assertEqual(len(self.client.get(url, params).context["evenements"]), attendu)
