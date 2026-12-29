"""Tests de l'architecture commune : barre latérale par rôle, accès direct aux six modules,
contrôle des permissions côté serveur, absence du préfixe « Gestion des » dans l'interface."""
import re

from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from evenements.models import Categorie, Evenement, Lieu
from utilisateurs.models import Utilisateur

from .navigation import ORDRE_MODULES, get_module, modules

MDP = "Mdp-12345!"
ENTREES = {m: get_module(m).url_name for m in ORDRE_MODULES}   # page d'entrée de chaque module


class Fixtures(TestCase):
    @classmethod
    def setUpTestData(cls):
        mk = Utilisateur.objects.create_user
        cls.admin = mk("admin", "admin@ex.tn", MDP, role="ADMIN")
        cls.orga = mk("orga", "orga@ex.tn", MDP, role="ORGANISATEUR")
        cls.orga2 = mk("orga2", "orga2@ex.tn", MDP, role="ORGANISATEUR")
        cls.part = mk("part", "part@ex.tn", MDP, role="PARTICIPANT")
        cls.client_ = mk("client", "client@ex.tn", MDP, role="CLIENT")
        cls.presta = mk("presta", "presta@ex.tn", MDP, role="PRESTATAIRE")
        lieu = Lieu.objects.create(nom="Salle", adresse="a", ville="Tunis", capacite=500)
        cat = Categorie.objects.create(nom="Gala")
        d = timezone.now() + timedelta(days=5)
        kw = dict(categorie=cat, lieu=lieu, date_debut=d, date_fin=d + timedelta(hours=3), capacite=100)
        cls.e_orga = Evenement.objects.create(titre="Gala de l'orga", organisateur=cls.orga, **kw)
        cls.e_orga2 = Evenement.objects.create(titre="Soirée d'un autre", organisateur=cls.orga2, **kw)

    def nav(self, user, url_name="core:dashboard"):
        self.client.force_login(user)
        r = self.client.get(reverse(url_name))
        self.assertEqual(r.status_code, 200)
        return r, [m["cle"] for m in r.context["nav_espace"]["principale"]]


class RegistreTests(TestCase):
    def test_six_modules_declares_par_leur_application(self):
        self.assertEqual([m.cle for m in modules()], list(ORDRE_MODULES))
        for m in modules():
            self.assertTrue(m.url_name.startswith(m.namespace + ":"), m)
            reverse(m.url_name)                                  # la page d'entrée existe
            for lien in m.sous_liens:
                reverse(lien.url_name)

    def test_aucun_intitule_gestion_des(self):
        for m in modules():
            self.assertNotIn("gestion", m.label.lower())


class MenuParRoleTests(Fixtures):
    def test_admin_voit_toutes_les_gestions(self):
        _, cles = self.nav(self.admin)
        self.assertEqual(cles, ["apercu", *ORDRE_MODULES])

    def test_organisateur_voit_cinq_gestions_sans_utilisateurs(self):
        _, cles = self.nav(self.orga)
        self.assertEqual(cles, ["apercu", "evenements", "participants", "programmes", "prestataires", "ressources"])

    def test_participant_client_prestataire_ne_voient_que_la_vue_d_ensemble(self):
        # « Mes billets » : billetterie du participant uniquement (ni client ni prestataire)
        attendu = {"PARTICIPANT": ["billets", "profil"], "CLIENT": ["demandes", "profil"],
                   "PRESTATAIRE": ["mes_reservations", "ma_fiche", "profil"]}   # « Mon profil » toujours en dernier
        for u in (self.part, self.client_, self.presta):
            r, cles = self.nav(u)
            self.assertEqual(cles, ["apercu"], u.role)
            perso = [m["cle"] for m in r.context["nav_espace"]["personnelle"]]
            self.assertEqual(perso, attendu[u.role], u.role)

    def test_libelles_de_la_barre_laterale_du_dashboard(self):
        r, _ = self.nav(self.admin)
        for label in ("Vue d'ensemble", "Événements", "Participants", "Prestataires", "Ressources",
                      "Utilisateurs", "Mon profil", "Retour au site", "Déconnexion"):
            self.assertContains(r, escape(label))
        self.assertContains(r, 'data-module="programmes"')
        self.assertNotContains(r, "Gestion des")

    def test_programmes_reste_dans_la_sidebar_hors_dashboard(self):
        r, _ = self.nav(self.admin, "programmes:index")
        self.assertContains(r, "Programmes")

    def test_pages_backoffice_proposent_programmes_dans_la_sidebar(self):
        pages = (
            "core:dashboard", "evenements:mes_evenements", "evenements:creer", "evenements:lieux",
            "prestataires:liste", "ressources:liste", "ressources:affectations",
            "participants:mes_inscriptions", "utilisateurs:profil",
        )
        for page in pages:
            with self.subTest(page=page):
                r, _ = self.nav(self.orga, page)
                self.assertContains(r, 'data-module="programmes"')

    def test_module_actif_et_sous_liens(self):
        r, _ = self.nav(self.orga, "programmes:index")
        actif = r.context["nav_espace"]["actif"]
        self.assertEqual(actif["cle"], "programmes")
        self.assertEqual([l["label"] for l in actif["sous_liens"] if l["actif"]], ["Mes programmes"])
        r, _ = self.nav(self.orga, "participants:mes_inscriptions")
        self.assertEqual(r.context["nav_espace"]["actif"]["cle"], "billets")       # espace personnel
        r, _ = self.nav(self.orga, "utilisateurs:profil")
        self.assertEqual(r.context["nav_espace"]["actif"]["cle"], "profil")


class AccesDirectTests(Fixtures):
    def test_admin_ouvre_directement_les_six_modules(self):
        self.client.force_login(self.admin)
        for module, url in ENTREES.items():
            self.assertEqual(self.client.get(reverse(url)).status_code, 200, module)

    def test_organisateur_ouvre_ses_cinq_modules(self):
        self.client.force_login(self.orga)
        for module, url in ENTREES.items():
            attendu = 403 if module == "utilisateurs" else 200
            self.assertEqual(self.client.get(reverse(url)).status_code, attendu, module)

    def test_controle_cote_serveur_pour_les_autres_roles(self):
        for u in (self.part, self.client_, self.presta):
            self.client.force_login(u)
            for module, url in ENTREES.items():
                self.assertEqual(self.client.get(reverse(url)).status_code, 403, f"{u.role} → {module}")

    def test_anonyme_redirige_vers_la_connexion(self):
        for url in ENTREES.values():
            r = self.client.get(reverse(url))
            self.assertEqual(r.status_code, 302)
            self.assertIn(reverse("utilisateurs:login"), r["Location"])

    def test_participants_n_affiche_que_les_evenements_geres(self):
        self.client.force_login(self.orga)
        r = self.client.get(reverse("participants:index"))
        self.assertContains(r, "Gala de l&#x27;orga")
        self.assertNotContains(r, "Soirée d&#x27;un autre")
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("participants:index")), "Soirée d&#x27;un autre")

    def test_vue_d_ensemble_propose_les_modules(self):
        r, _ = self.nav(self.orga)
        self.assertContains(r, 'class="module-card"', count=5)
        cartes = re.findall(r'class="module-card" href="([^"]+)" data-module="(\w+)"', r.content.decode())
        self.assertEqual([c for _, c in cartes], ["evenements", "participants", "programmes", "prestataires", "ressources"])
        self.assertIn((reverse("programmes:index"), "programmes"), cartes)
        for u in (self.part, self.client_, self.presta):
            self.assertNotContains(self.nav(u)[0], 'data-module="programmes"')


class SitePublicTests(TestCase):
    def test_pages_publiques_sans_barre_laterale(self):
        for url in ("core:home", "evenements:liste", "core:a_propos", "core:faq", "core:contact",
                    "utilisateurs:login", "utilisateurs:register"):
            r = self.client.get(reverse(url))
            self.assertEqual(r.status_code, 200, url)
            self.assertNotContains(r, 'id="app-side"')


# ======================================================================= vue d'ensemble selon le rôle
class DashboardRolesTests(Fixtures):
    """Chaque rôle a sa vue d'ensemble : ni le client ni le prestataire n'ont de compteurs de billets."""

    def dashboard(self, user):
        self.client.force_login(user)
        r = self.client.get(reverse("core:dashboard"))
        self.assertEqual(r.status_code, 200, user.role)
        return r

    def test_pas_de_billets_pour_client_et_prestataire(self):
        for u in (self.client_, self.presta):
            ctx = self.dashboard(u).context
            for cle in ("mes_inscriptions", "nb_billets", "nb_attente", "nb_a_venir"):
                self.assertNotIn(cle, ctx, f"{u.role} : {cle}")
        for u in (self.part, self.orga, self.admin):
            self.assertIn("nb_billets", self.dashboard(u).context, u.role)

    def test_vue_client(self):
        from decimal import Decimal
        from evenements.models import DemandeEvenement
        d = DemandeEvenement.objects.create(client=self.client_, titre="Gala d'entreprise", description="x",
                                            date_souhaitee=timezone.localdate() + timedelta(days=40), nb_invites=50)
        d.prendre_en_charge(self.orga)
        d.proposer_devis(Decimal("8000"))
        r = self.dashboard(self.client_)
        self.assertEqual(list(r.context["devis_en_attente"]), [d])
        self.assertEqual(r.context["nb_demandes_en_cours"], 1)
        self.assertContains(r, "Répondre au devis")
        self.assertContains(r, d.get_absolute_url())

    def test_vue_prestataire(self):
        from decimal import Decimal
        from prestataires.models import Prestataire, Reservation, Service
        service = Service.objects.create(nom="Sono", type="SON")
        fiche = Prestataire.objects.create(nom="Son Pro", compte=self.presta)
        fiche.services.add(service)
        evt = Evenement.objects.filter(organisateur=self.orga).first()
        Reservation.objects.create(evenement=evt, prestataire=fiche, service=service, montant=Decimal("100"))
        ctx = self.dashboard(self.presta).context
        self.assertEqual((ctx["nb_presta_demandees"], ctx["nb_presta_confirmees"]), (1, 0))
        self.assertEqual(len(ctx["prochaines_prestations"]), 1)

    def test_compteur_demandes_pour_l_agence(self):
        from evenements.models import DemandeEvenement
        DemandeEvenement.objects.create(client=self.client_, titre="Mariage", description="x",
                                        date_souhaitee=timezone.localdate() + timedelta(days=40), nb_invites=50)
        for u in (self.orga, self.admin):
            self.assertEqual(self.dashboard(u).context["nb_demandes_a_traiter"], 1, u.role)


class LienAdminDjangoTests(Fixtures):
    """Le lien « Administration Django » suit peut_acceder_admin_django (is_staff), pas le rôle ADMIN."""

    def test_lien_selon_is_staff(self):
        url = reverse("admin:index")
        self.client.force_login(self.admin)   # rôle ADMIN sans is_staff
        self.assertNotContains(self.client.get(reverse("core:dashboard")), f'href="{url}"')
        staff = Utilisateur.objects.create_user("tech", "tech@ex.tn", MDP, role="ORGANISATEUR", is_staff=True)
        self.client.force_login(staff)
        self.assertContains(self.client.get(reverse("core:dashboard")), f'href="{url}"')


class PanneauPublicTests(Fixtures):
    """Pages publiques : le panneau du compte (barre de navigation mobile) liste les pages personnelles
    autorisées pour le rôle (nav_espace.personnelle), jamais un lien « Mes billets » en dur."""

    def accueil(self, user):
        self.client.force_login(user)
        r = self.client.get(reverse("core:home"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("nav_espace", r.context, user.role)   # disponible aussi hors de l'espace professionnel
        return r

    def test_pas_de_mes_billets_pour_client_et_prestataire(self):
        r = self.accueil(self.client_)
        self.assertNotContains(r, "Mes billets")
        self.assertNotContains(r, reverse("participants:mes_inscriptions"))
        self.assertContains(r, reverse("evenements:mes_demandes"))
        r = self.accueil(self.presta)
        self.assertNotContains(r, "Mes billets")
        self.assertNotContains(r, reverse("participants:mes_inscriptions"))
        self.assertContains(r, reverse("prestataires:mes_reservations"))

    def test_mes_billets_pour_le_participant(self):
        self.assertContains(self.accueil(self.part), reverse("participants:mes_inscriptions"))

class BarreLateraleVerreTests(Fixtures):
    """Tâche 9 : plus de bouton « Créer » dans la barre du haut ; animation d'entrée de la barre latérale
    seulement à la première page après la connexion (drapeau de session « bienvenue »)."""
    ENTREE = "app-side--entree"

    @staticmethod
    def barre_du_haut(r):
        html = r.content.decode()
        debut = html.index('<header class="app-top">')
        return html[debut:html.index("</header>", debut)]

    def test_barre_du_haut_sans_lien_de_creation(self):
        creer = reverse("evenements:creer")
        for u in (self.orga, self.admin):
            r, _ = self.nav(u)
            self.assertNotIn(creer, self.barre_du_haut(r), u.role)
            self.assertNotIn("Créer", self.barre_du_haut(r), u.role)
            self.assertContains(r, creer)          # l'action reste dans l'en-tête de la page (« Nouvel événement »)

    def test_entree_seulement_a_la_premiere_page_apres_connexion(self):
        r = self.client.post(reverse("utilisateurs:login"), {"username": "orga", "password": MDP}, follow=True)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, self.ENTREE, count=1)                        # page d'arrivée
        self.assertNotContains(self.client.get(reverse("core:dashboard")), self.ENTREE)          # rechargement
        self.assertNotContains(self.client.get(reverse("evenements:mes_evenements")), self.ENTREE)

    def test_pas_d_entree_sans_connexion_recente(self):
        r, _ = self.nav(self.orga)                                          # session ouverte sans connexion
        self.assertNotContains(r, self.ENTREE)
        self.assertContains(r, 'class="side-scroll"')                       # la liste défile, le pied reste fixe


class DashboardAdminTests(Fixtures):
    """Tableau de bord de l'administrateur « Épinglé au mur » ; les autres rôles gardent l'ancien tableau de bord."""

    def page(self, user):
        self.client.force_login(user)
        r = self.client.get(reverse("core:dashboard"))
        self.assertEqual(r.status_code, 200, user.role)
        return r

    def test_admin_voit_le_mur_et_les_quatre_tuiles(self):
        r = self.page(self.admin)
        self.assertContains(r, "Mon mur de")
        self.assertContains(r, "souvenirs")
        self.assertContains(r, "data-adm-compte", count=4)
        self.assertContains(r, "Espace administrateur")
        for cle in ("adm_nb_a_venir", "adm_nb_demandes", "adm_nb_prestataires", "adm_nb_billets"):
            self.assertIn(cle, r.context)
        self.assertEqual(r.context["adm_nb_a_venir"], 2)

    def test_tuiles_a_traiter_menent_a_la_bonne_page(self):
        from evenements.models import DemandeEvenement
        from prestataires.models import Prestataire
        d = DemandeEvenement.objects.create(client=self.client_, titre="Mariage", description="x",
                                            date_souhaitee=timezone.localdate() + timedelta(days=40), nb_invites=50)
        Prestataire.objects.create(nom="Fleurs", statut_validation=Prestataire.Validation.EN_ATTENTE)
        r = self.page(self.admin)
        self.assertContains(r, f'href="{reverse("evenements:demandes_agence")}"')
        self.assertContains(r, f'href="{reverse("prestataires:a_valider")}"')
        self.assertContains(r, d.get_absolute_url())
        self.assertNotContains(r, "Tout est en ordre")

    def test_organisateur_et_participant_gardent_l_ancien_tableau_de_bord(self):
        for u in (self.orga, self.part):
            r = self.page(u)
            self.assertNotContains(r, "Mon mur de")
            self.assertNotContains(r, "dashboard-admin.css")
            self.assertContains(r, "kpi-grid")

    def test_page_vide_sans_evenement_ni_demande_ni_photo(self):
        Evenement.objects.all().delete()
        self.assertFalse(self.admin.photo)
        r = self.page(self.admin)
        self.assertContains(r, "Aucun événement à venir")
        self.assertContains(r, "Tout est en ordre")
        self.assertContains(r, self.admin.initiales)
