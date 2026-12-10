"""Tâche 16 : les quatre métiers de l'agence (agent d'accueil, responsable logistique, chargé de clientèle,
comptable). Pour chaque rôle : une page autorisée (200) et une page interdite (403), plus les règles propres
(affectation de l'agent, lecture seule du comptable, export CSV, inscription publique refusée)."""
import csv
import io
from datetime import timedelta
from decimal import Decimal

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from evenements.models import Categorie, DemandeEvenement, Evenement, Lieu
from participants.models import Inscription
from prestataires.models import Prestataire, Reservation, Service
from ressources.models import Affectation, Ressource
from utilisateurs.models import JournalAction, Utilisateur

from . import permissions
from .navigation import navigation_pour

MDP = "Mdp-12345!"


class MetiersFixtures(TestCase):
    @classmethod
    def setUpTestData(cls):
        mk = Utilisateur.objects.create_user
        cls.admin = mk("admin", "admin@ex.tn", MDP, role="ADMIN")
        cls.orga = mk("orga", "orga@ex.tn", MDP, role="ORGANISATEUR")
        cls.part = mk("part", "part@ex.tn", MDP, role="PARTICIPANT", first_name="Sara", last_name="Ben Ali")
        cls.client_ = mk("client", "client@ex.tn", MDP, role="CLIENT", first_name="Mehdi", last_name="Ben Salah")
        cls.agent = mk("agent", "agent@ex.tn", MDP, role="AGENT_ACCUEIL")
        cls.logi = mk("logi", "logi@ex.tn", MDP, role="LOGISTIQUE")
        cls.comm = mk("comm", "comm@ex.tn", MDP, role="COMMERCIAL")
        cls.compta = mk("compta", "compta@ex.tn", MDP, role="COMPTABLE")
        lieu = Lieu.objects.create(nom="Salle", adresse="a", ville="Tunis", capacite=500)
        cat = Categorie.objects.create(nom="Gala")
        maintenant = timezone.now()
        kw = dict(categorie=cat, lieu=lieu, capacite=100, organisateur=cls.orga, statut="PUBLIE")
        # événement d'aujourd'hui (dans la fenêtre de l'agent) et événement lointain
        cls.e_jour = Evenement.objects.create(titre="Gala du jour", date_debut=maintenant + timedelta(hours=2),
                                              date_fin=maintenant + timedelta(hours=5), **kw)
        cls.e_loin = Evenement.objects.create(titre="Gala lointain", date_debut=maintenant + timedelta(days=30),
                                              date_fin=maintenant + timedelta(days=30, hours=3), **kw)
        cls.e_autre = Evenement.objects.create(titre="Gala sans agent", date_debut=maintenant + timedelta(hours=3),
                                               date_fin=maintenant + timedelta(hours=6), **kw)
        cls.e_jour.agents_accueil.add(cls.agent)
        cls.e_loin.agents_accueil.add(cls.agent)
        cls.insc = Inscription.objects.create(evenement=cls.e_jour, participant=cls.part, quantite=2,
                                              montant=Decimal("90.00"))
        cls.demande = DemandeEvenement.objects.create(
            client=cls.client_, titre="Mariage", description="x", nb_invites=80,
            date_souhaitee=timezone.localdate() + timedelta(days=60))
        cls.ressource = Ressource.objects.create(nom="Écran LED", type="MATERIEL", quantite=2)

    def get(self, user, url_name, *args, **params):
        self.client.force_login(user)
        return self.client.get(reverse(url_name, args=args), params)


class AgentAccueilTests(MetiersFixtures):
    def test_page_autorisee_et_page_interdite(self):
        self.assertEqual(self.get(self.agent, "participants:accueil").status_code, 200)
        self.assertEqual(self.get(self.agent, "participants:checkin", self.e_jour.pk).status_code, 200)
        self.assertEqual(self.get(self.agent, "participants:accueil_liste", self.e_jour.pk).status_code, 200)
        self.assertEqual(self.get(self.agent, "evenements:modifier", self.e_jour.pk).status_code, 403)
        self.assertEqual(self.get(self.agent, "participants:index").status_code, 403)
        self.assertEqual(self.get(self.agent, "utilisateurs:utilisateur_liste").status_code, 403)

    def test_evenement_non_affecte_refuse(self):
        self.assertEqual(self.get(self.agent, "participants:checkin", self.e_autre.pk).status_code, 403)
        self.assertEqual(self.get(self.agent, "participants:accueil_liste", self.e_autre.pk).status_code, 403)

    def test_hors_fenetre_refuse(self):
        """Affecté, mais l'événement a lieu dans 30 jours : pas encore de contrôle d'entrée."""
        self.assertEqual(self.get(self.agent, "participants:checkin", self.e_loin.pk).status_code, 403)
        r = self.get(self.agent, "participants:accueil")
        self.assertEqual([e.pk for e in r.context["evenements"]], [self.e_jour.pk])

    def test_checkin_par_l_agent(self):
        self.client.force_login(self.agent)
        r = self.client.post(reverse("participants:checkin", args=[self.e_jour.pk]), {"code": self.insc.code_court},
                             HTTP_ACCEPT="application/json")
        self.assertEqual(r.json()["resultat"], "valide")
        self.insc.refresh_from_db()
        self.assertTrue(self.insc.present)

    def test_liste_sans_montants(self):
        r = self.get(self.agent, "participants:accueil_liste", self.e_jour.pk)
        self.assertContains(r, "Sara Ben Ali")
        self.assertNotContains(r, "90,00")
        self.assertNotContains(r, "part@ex.tn")

    def test_vue_ensemble(self):
        r = self.get(self.agent, "core:dashboard")
        self.assertTrue(r.context["vue_accueil"])
        self.assertContains(r, "Entrées du jour")
        cles = [m["cle"] for m in r.context["nav_espace"]["principale"]]
        self.assertEqual(cles, ["apercu"])                     # aucun module de gestion


class LogistiqueTests(MetiersFixtures):
    def test_page_autorisee_et_page_interdite(self):
        for nom in ("ressources:liste", "ressources:affectations", "ressources:planning", "ressources:creer"):
            self.assertEqual(self.get(self.logi, nom).status_code, 200, nom)
        self.assertEqual(self.get(self.logi, "participants:typebillet_liste").status_code, 403)
        self.assertEqual(self.get(self.logi, "evenements:demandes_agence").status_code, 403)
        self.assertEqual(self.get(self.logi, "evenements:modifier", self.e_jour.pk).status_code, 403)
        self.assertEqual(self.get(self.logi, "utilisateurs:utilisateur_liste").status_code, 403)

    def test_affecte_sur_tous_les_evenements(self):
        self.client.force_login(self.logi)
        debut = self.e_jour.date_debut
        r = self.client.post(reverse("ressources:affecter", args=[self.e_jour.pk]),
                             {"ressource": self.ressource.pk, "debut": debut.strftime("%Y-%m-%dT%H:%M"),
                              "fin": (debut + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"), "quantite": 1})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Affectation.objects.filter(evenement=self.e_jour, ressource=self.ressource).exists())

    def test_conflit_detecte(self):
        """Quantité réduite après coup : la surréservation apparaît dans les conflits à venir."""
        Affectation.objects.create(ressource=self.ressource, evenement=self.e_jour, debut=self.e_jour.date_debut,
                                   fin=self.e_jour.date_fin, quantite=2)
        Ressource.objects.filter(pk=self.ressource.pk).update(quantite=1)
        r = self.get(self.logi, "core:dashboard")
        self.assertEqual(r.context["nb_conflits"], 1)
        self.assertContains(self.get(self.logi, "ressources:planning"), "Surréservation")

    def test_menu(self):
        r = self.get(self.logi, "core:dashboard")
        self.assertEqual([m["cle"] for m in r.context["nav_espace"]["principale"]], ["apercu", "ressources"])


class CommercialTests(MetiersFixtures):
    def test_page_autorisee_et_page_interdite(self):
        self.assertEqual(self.get(self.comm, "evenements:demandes_agence").status_code, 200)
        self.assertEqual(self.get(self.comm, "prestataires:catalogue").status_code, 200)
        self.assertEqual(self.get(self.comm, "utilisateurs:inviter_client").status_code, 200)
        self.assertEqual(self.get(self.comm, "evenements:supprimer", self.e_jour.pk).status_code, 403)
        self.assertEqual(self.get(self.comm, "ressources:liste").status_code, 403)
        self.assertEqual(self.get(self.comm, "prestataires:liste").status_code, 403)
        self.assertEqual(self.get(self.comm, "utilisateurs:utilisateur_creer").status_code, 403)

    def test_memes_transitions_que_l_agence(self):
        self.client.force_login(self.comm)
        url = lambda action: reverse("evenements:demande_agence_action", args=[self.demande.pk, action])
        self.client.post(url("prendre_en_charge"))
        self.demande.refresh_from_db()
        self.assertEqual((self.demande.statut, self.demande.responsable), ("EN_ETUDE", self.comm))
        self.client.post(url("proposer_devis"), {"montant_devis": "9000", "message_devis": "Tout compris"})
        self.demande.refresh_from_db()
        self.assertEqual(self.demande.statut, "DEVIS_PROPOSE")
        self.assertEqual(self.get(self.comm, "evenements:demande_detail", self.demande.pk).status_code, 200)

    def test_organisateur_cree_l_evenement_d_un_devis_accepte_par_le_commercial(self):
        self.demande.prendre_en_charge(self.comm)
        self.demande.proposer_devis(Decimal("9000"))
        self.demande.accepter_devis()
        # le chargé de clientèle ne crée pas d'événement…
        self.assertEqual(self.get(self.comm, "evenements:demande_creer_evenement", self.demande.pk).status_code, 403)
        # … l'organisateur voit la demande et peut le faire
        r = self.get(self.orga, "evenements:demandes_agence")
        self.assertIn(self.demande, list(r.context["demandes"]))
        self.assertEqual(self.get(self.orga, "evenements:demande_creer_evenement", self.demande.pk).status_code, 200)

    @override_settings(EVENZA_URL_PUBLIQUE="http://localhost:8000")
    def test_inviter_un_client(self):
        self.client.force_login(self.comm)
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(reverse("utilisateurs:inviter_client"), {
                "username": "nouveau", "first_name": "Nour", "last_name": "Client", "email": "nouveau@ex.tn",
                "telephone": "", "role": "ADMIN"})                          # rôle forcé : ignoré
        self.assertEqual(r.status_code, 302)
        compte = Utilisateur.objects.get(username="nouveau")
        self.assertEqual(compte.role, "CLIENT")
        self.assertFalse(compte.has_usable_password())
        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(JournalAction.objects.filter(cible=compte, action="INVITATION", acteur=self.comm).exists())

    def test_catalogue_en_lecture_seule(self):
        Prestataire.objects.create(nom="Son Pro", statut_validation="APPROUVE")
        r = self.get(self.comm, "prestataires:catalogue")
        self.assertContains(r, "Son Pro")
        self.assertNotContains(r, "Réserver")


class ComptableTests(MetiersFixtures):
    def test_page_autorisee_et_page_interdite(self):
        self.assertEqual(self.get(self.compta, "core:comptabilite").status_code, 200)
        self.assertEqual(self.get(self.compta, "ressources:liste").status_code, 403)
        self.assertEqual(self.get(self.compta, "evenements:demandes_agence").status_code, 403)
        self.assertEqual(self.get(self.compta, "utilisateurs:utilisateur_liste").status_code, 403)

    def test_403_sur_tout_post_de_modification(self):
        self.client.force_login(self.compta)
        posts = [
            reverse("evenements:modifier", args=[self.e_jour.pk]),
            reverse("evenements:supprimer", args=[self.e_jour.pk]),
            reverse("evenements:publier", args=[self.e_jour.pk]),
            reverse("evenements:creer"),
            reverse("ressources:creer"),
            reverse("ressources:modifier", args=[self.ressource.pk]),
            reverse("ressources:affecter", args=[self.e_jour.pk]),
            reverse("participants:checkin", args=[self.e_jour.pk]),
            reverse("participants:inscription_annuler", args=[self.insc.pk]),
            reverse("evenements:demande_agence_action", args=[self.demande.pk, "prendre_en_charge"]),
            reverse("utilisateurs:inviter_client"),
            reverse("utilisateurs:utilisateur_creer"),
            reverse("utilisateurs:utilisateur_desactiver", args=[self.part.pk]),
            reverse("prestataires:creer"),
        ]
        for url in posts:
            self.assertEqual(self.client.post(url, {"x": "1"}).status_code, 403, url)
        # les pages de la comptabilité elles-mêmes n'acceptent pas d'écriture
        self.assertEqual(self.client.post(reverse("core:comptabilite")).status_code, 405)
        self.demande.refresh_from_db()
        self.assertEqual(self.demande.statut, "SOUMISE")

    def test_export_csv_montants(self):
        service = Service.objects.create(nom="Sono", type="SON")
        fiche = Prestataire.objects.create(nom="Son Pro")
        Reservation.objects.create(evenement=self.e_jour, prestataire=fiche, service=service,
                                   montant=Decimal("1200.50"), statut="CONFIRMEE")
        Reservation.objects.create(evenement=self.e_jour, prestataire=fiche, service=service,
                                   montant=Decimal("999"), statut="DEMANDEE")          # non comptée
        self.demande.prendre_en_charge(self.orga)
        self.demande.proposer_devis(Decimal("9000"))
        self.demande.accepter_devis()
        r = self.get(self.compta, "core:comptabilite_csv")
        self.assertEqual(r.status_code, 200)
        contenu = r.content.decode("utf-8-sig")
        lignes = list(csv.reader(io.StringIO(contenu), delimiter=";"))
        self.assertEqual(lignes[0][-1], "Montant (DT)")
        par_type = {}
        for l in lignes[1:]:
            if l and l[0] in ("Billet", "Réservation prestataire", "Devis accepté"):
                par_type.setdefault(l[0], []).append(l[-1])
        self.assertEqual(par_type, {"Billet": ["90,00"], "Réservation prestataire": ["1200,50"],
                                    "Devis accepté": ["9000,00"]})
        totaux = {l[0]: l[-1] for l in lignes if l and l[0].startswith("Total")}
        self.assertEqual(totaux["Total billets"], "90,00")
        self.assertEqual(totaux["Total devis acceptés"], "9000,00")
        # données personnelles : nom et e-mail seulement
        self.assertNotIn(self.part.telephone or "téléphone", contenu)
        self.assertEqual(self.get(self.compta, "core:dashboard").context["chiffre_mois"], Decimal("9090.00"))

    def test_export_csv_par_evenement(self):
        r = self.get(self.compta, "core:comptabilite_csv", evenement=self.e_autre.pk)
        self.assertNotIn("Billet;", r.content.decode("utf-8-sig"))

    def test_export_pdf(self):
        r = self.get(self.compta, "core:comptabilite_pdf")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b"%PDF"))


class AttributionDesRolesTests(MetiersFixtures):
    def test_inscription_publique_refuse_ces_roles_meme_en_post_force(self):
        for role in permissions.roles_reserves_admin():
            r = self.client.post(reverse("utilisateurs:register"), {
                "username": f"x{role.lower()}", "first_name": "Test", "last_name": "Pirate",
                "email": f"{role.lower()}@pirate.tn", "role": role, "password1": "Tr3s-Solide!x",
                "password2": "Tr3s-Solide!x", "cgu": "on"})
            self.assertEqual(r.status_code, 200, role)                       # formulaire réaffiché, en erreur
            self.assertFalse(Utilisateur.objects.filter(username=f"x{role.lower()}").exists(), role)

    def test_seul_l_admin_attribue_ces_roles(self):
        self.client.force_login(self.orga)
        self.assertEqual(self.client.get(reverse("utilisateurs:utilisateur_creer")).status_code, 403)
        self.client.force_login(self.admin)
        r = self.client.get(reverse("utilisateurs:utilisateur_creer"))
        choix = [v for v, _ in r.context["form"].fields["role"].choices]
        for role in permissions.roles_reserves_admin():
            self.assertIn(role, choix)

    def test_cinq_roles_d_origine_inchanges(self):
        """Les menus des rôles d'origine ne gagnent aucun lien des nouveaux métiers."""
        from django.test import RequestFactory
        rf = RequestFactory()
        nouveaux = {"controle_entree", "demandes_clients", "catalogue_prestataires", "inviter_client", "comptabilite"}
        for u in (self.orga, self.part, self.client_):
            req = rf.get("/")
            req.user, req.resolver_match = u, None
            nav = navigation_pour(req)
            cles = {m["cle"] for m in nav["principale"] + nav["personnelle"]}
            self.assertFalse(cles & nouveaux, u.role)

    def test_pastilles_de_role(self):
        self.client.force_login(self.compta)
        r = self.client.get(reverse("utilisateurs:profil"))
        self.assertContains(r, 'u-role u-role-comptable">Comptable</span>')


class CommentairesDeGabaritTests(MetiersFixtures):
    """Un commentaire {# … #} écrit sur plusieurs lignes n'est pas un commentaire pour Django : il s'affiche.
    Aucune page de la Tâche 16 (ni l'inscription, ni le Kanban des réservations) ne doit donc laisser passer « {# » dans le HTML rendu."""

    def assertSansCommentaireVisible(self, r, nom):
        self.assertEqual(r.status_code, 200, nom)
        self.assertNotIn("{#", r.content.decode(), nom)
        self.assertNotIn("#}", r.content.decode(), nom)

    def test_aucun_commentaire_visible_dans_les_pages_rendues(self):
        from utilisateurs.models import CleAcces
        CleAcces.objects.create(utilisateur=self.compta, credential_id=b"cle-test", cle_publique=b"pk",
                                nom_appareil="iPhone")                     # liste d'appareils non vide
        self.client.logout()
        self.assertSansCommentaireVisible(self.client.get(reverse("utilisateurs:login")), "connexion")
        self.assertSansCommentaireVisible(self.client.get(reverse("utilisateurs:register")), "inscription")
        pages = [
            (self.compta, "utilisateurs:profil", ()), (self.compta, "core:dashboard", ()),
            (self.compta, "core:comptabilite", ()), (self.agent, "core:dashboard", ()),
            (self.agent, "participants:accueil", ()), (self.agent, "participants:accueil_liste", (self.e_jour.pk,)),
            (self.agent, "participants:checkin", (self.e_jour.pk,)), (self.logi, "core:dashboard", ()),
            (self.logi, "ressources:planning", ()), (self.comm, "core:dashboard", ()),
            (self.comm, "evenements:demandes_agence", ()), (self.comm, "prestataires:catalogue", ()),
            (self.comm, "utilisateurs:inviter_client", ()), (self.admin, "core:dashboard", ()),
            (self.admin, "utilisateurs:utilisateur_detail", (self.compta.pk,)),
            (self.orga, "evenements:modifier", (self.e_jour.pk,)),
            (self.orga, "prestataires:reservations_evenement", (self.e_jour.pk,)),
        ]
        for user, nom, args in pages:
            self.assertSansCommentaireVisible(self.get(user, nom, *args), nom)
        self.assertSansCommentaireVisible(self.get(self.compta, "utilisateurs:profil", onglet="securite"), "profil")
