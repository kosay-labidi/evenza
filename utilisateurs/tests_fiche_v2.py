"""Tâche 28 : fiche utilisateur v2 (onglets, « Plus d'actions », résumé), panneau de la liste, barre d'actions
groupées à boutons directs. Les règles d'accès ne changent pas : on vérifie qu'elles pilotent toujours l'affichage."""
from datetime import timedelta

from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from . import fiche
from .models import DroitAccorde, Utilisateur

MDP = "Mdp-12345!"
LISTE = reverse("utilisateurs:utilisateur_liste")


def url(nom, u):
    return reverse(f"utilisateurs:utilisateur_{nom}", args=[u.pk])


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        mk = Utilisateur.objects.create_user
        cls.admin = mk("chef", "chef@ex.tn", MDP, role="ADMIN", first_name="Hela", last_name="Chef")
        cls.admin2 = mk("adjoint", "adjoint@ex.tn", MDP, role="ADMIN")
        cls.orga = mk("orga", "orga@ex.tn", MDP, role="ORGANISATEUR")
        cls.part = mk("part", "part@ex.tn", MDP, role="PARTICIPANT", telephone="+21620000000")
        cls.client_ = mk("cli", "cli@ex.tn", MDP, role="CLIENT")
        cls.presta = mk("presta", "presta@ex.tn", MDP, role="PRESTATAIRE")
        cls.root = Utilisateur.objects.create_superuser("root", "root@ex.tn", MDP)
        maintenant = timezone.now()
        Utilisateur.objects.filter(pk__in=[cls.orga.pk, cls.part.pk, cls.client_.pk, cls.presta.pk, cls.admin2.pk]) \
            .update(last_login=maintenant - timedelta(days=3), date_joined=maintenant - timedelta(days=120))

    def setUp(self):
        cache.clear()
        self.client.force_login(self.admin)

    def fiche(self, u, onglet=None):
        r = self.client.get(url("detail", u), {"onglet": onglet} if onglet else {})
        self.assertEqual(r.status_code, 200)
        return r

    def onglets(self, r):
        return [code for code, _ in r.context["onglets"]]


# ======================================================================== onglets
class OngletsTests(Base):
    def test_onglets_selon_le_role_du_compte(self):
        attendus = {self.orga: "activite", self.part: "activite", self.client_: "activite",
                    self.presta: "activite"}
        for compte, defaut in attendus.items():
            r = self.fiche(compte)
            self.assertEqual(self.onglets(r), ["activite", "acces", "securite", "historique"], compte.role)
            self.assertEqual(r.context["onglet"], defaut)
        # un administrateur n'a pas d'activité métier : pas d'onglet Activité vide, l'onglet Accès s'ouvre
        r = self.fiche(self.admin2)
        self.assertEqual(self.onglets(r), ["acces", "securite", "historique"])
        self.assertEqual(r.context["onglet"], "acces")
        self.assertNotContains(r, "?onglet=activite")

    def test_historique_masque_sans_le_droit_voir_journal(self):
        DroitAccorde.objects.create(utilisateur=self.orga, code="utilisateurs.voir", accorde_par=self.admin, motif="m")
        self.client.force_login(self.orga)
        r = self.fiche(self.part)
        self.assertNotIn("historique", self.onglets(r))
        self.assertNotContains(r, "?onglet=historique")
        r = self.fiche(self.part, "historique")                 # onglet masqué demandé : retour à l'onglet par défaut
        self.assertEqual(r.context["onglet"], "activite")
        self.assertNotIn("historique", r.context)
        r = self.fiche(self.part, "securite")                   # pas de données tirées du journal sans le droit
        self.assertNotIn("connexions_bloquees", r.context)
        self.assertNotContains(r, "Connexions bloquées")

    def test_onglet_demande_et_valeur_inconnue(self):
        for onglet in ("acces", "securite", "historique", "activite"):
            r = self.fiche(self.part, onglet)
            self.assertEqual(r.context["onglet"], onglet)
            self.assertContains(r, f'id="p-{onglet}"')
            self.assertContains(r, f'id="o-{onglet}" href="?onglet={onglet}" data-onglet="{onglet}" aria-current="page"')
        for valeur in ("pirate", "", "ACCES", "<script>"):
            self.assertEqual(self.fiche(self.part, valeur).context["onglet"], "activite")
        self.assertEqual(fiche.onglet_demande("x", ["acces", "securite"]), "acces")

    def test_seul_l_onglet_affiche_est_calcule(self):
        r = self.fiche(self.part, "acces")
        self.assertIn("fiche_role", r.context)
        for absent in ("activite", "sessions", "historique"):
            self.assertNotIn(absent, r.context)
        r = self.fiche(self.part, "securite")
        self.assertIn("sessions", r.context)
        self.assertNotIn("fiche_role", r.context)

    def test_ancres_droits_et_consentements(self):
        self.assertContains(self.fiche(self.part, "acces"), 'id="droits"')
        self.assertContains(self.fiche(self.part, "securite"), 'id="consentements"')
        r = self.client.get(url("droit_accorder", self.orga))
        self.assertContains(r, url("detail", self.orga) + "?onglet=acces#droits")


    def test_description_du_role_par_lien_ou_sur_place(self):
        r = self.fiche(self.orga, "acces")                       # l'administrateur ouvre « Rôles et droits »
        self.assertContains(r, reverse("utilisateurs:roles_droits") + "#role-organisateur")
        self.assertContains(self.client.get(reverse("utilisateurs:roles_droits")), 'id="role-organisateur"')
        DroitAccorde.objects.create(utilisateur=self.orga, code="utilisateurs.voir", accorde_par=self.admin, motif="m")
        self.client.force_login(self.orga)                       # lecteur délégué : texte sur place, pas de lien
        r = self.fiche(self.part, "acces")
        self.assertNotContains(r, "#role-participant")
        self.assertContains(r, "Description du rôle")


# ======================================================================== activité par rôle
class ActiviteTests(Base):
    def test_client_sans_inscriptions_ni_evenements_organises(self):
        r = self.fiche(self.client_)
        self.assertContains(r, "Demandes d'organisation")
        self.assertNotContains(r, "Inscriptions")
        self.assertNotContains(r, "Événements organisés")

    def test_participant_et_organisateur(self):
        r = self.fiche(self.part)
        self.assertContains(r, "Inscriptions")
        self.assertNotContains(r, "Demandes d'organisation")
        r = self.fiche(self.orga)
        self.assertContains(r, "Événements organisés")
        self.assertNotContains(r, "Inscriptions")

    def test_nombre_de_requetes_borne_par_onglet(self):
        from evenements.models import Categorie, Evenement, Lieu
        lieu = Lieu.objects.create(nom="L", adresse="a", ville="Tunis", capacite=50)
        cat = Categorie.objects.create(nom="C")
        d = timezone.now() + timedelta(days=3)

        def creer(n):
            for i in range(n):
                Evenement.objects.create(titre=f"E{i}", categorie=cat, lieu=lieu, organisateur=self.orga,
                                         date_debut=d, date_fin=d + timedelta(hours=2), capacite=10)
        mesures = {}
        for etape, n in (("peu", 1), ("beaucoup", 12)):
            creer(n)
            for onglet in ("activite", "acces", "securite", "historique"):
                with CaptureQueriesContext(connection) as q:
                    self.fiche(self.orga, onglet)
                mesures[(etape, onglet)] = len(q)
        for onglet in ("activite", "acces", "securite", "historique"):
            self.assertEqual(mesures[("peu", onglet)], mesures[("beaucoup", onglet)], onglet)
            self.assertLessEqual(mesures[("beaucoup", onglet)], 40, onglet)


# ======================================================================== en-tête et « Plus d'actions »
class ActionsTests(Base):
    def test_plus_d_actions_selon_les_droits(self):
        r = self.fiche(self.part)
        html = r.content.decode()
        self.assertIn("Plus d'actions", html)
        for action in ("desactiver", "supprimer", "lien_reinitialisation", "modifier"):
            self.assertIn(url(action, self.part), html)
        # Supprimer est la dernière action du menu, après un séparateur
        menu = html[html.index("data-fv-menu"):html.index("</details>", html.index("data-fv-menu"))]
        self.assertLess(menu.index(url("desactiver", self.part)), menu.index("fv-sep"))
        self.assertGreater(menu.index(url("supprimer", self.part)), menu.index("fv-sep"))
        self.assertIn(url("supprimer", self.part), menu[menu.rindex("<li"):])

    def test_compte_protege_et_soi_meme(self):
        r = self.fiche(self.root)
        self.assertContains(r, "Compte technique protégé")
        for action in ("modifier", "desactiver", "supprimer"):
            self.assertNotContains(r, url(action, self.root))
        r = self.fiche(self.admin)                               # son propre compte : ni désactiver, ni supprimer
        self.assertContains(r, url("modifier", self.admin))
        for action in ("desactiver", "supprimer"):
            self.assertNotContains(r, url(action, self.admin))

    def test_lecteur_delegue_sans_action(self):
        DroitAccorde.objects.create(utilisateur=self.orga, code="utilisateurs.voir", accorde_par=self.admin, motif="m")
        self.client.force_login(self.orga)
        r = self.fiche(self.part)
        self.assertFalse(r.context["plus_d_actions"])
        self.assertNotContains(r, "data-fv-menu")
        for action in ("modifier", "desactiver", "supprimer"):
            self.assertNotContains(r, url(action, self.part))

    def test_statut_et_role_distincts(self):
        r = self.fiche(self.part)
        self.assertContains(r, "fv-pastille fv-role")
        self.assertContains(r, "fv-statut is-actif")
        Utilisateur.objects.filter(pk=self.part.pk).update(is_active=False)
        self.assertContains(self.fiche(self.part), "fv-statut is-desactive")
        invite = Utilisateur.objects.create_user("inv", "inv@ex.tn", None, role="PARTICIPANT")
        self.assertIn(fiche.statut(invite)["code"], ("invitation", "expiree"))

    def test_resume_cree_le_et_anciennete_sur_une_ligne(self):
        r = self.fiche(self.part)
        self.assertContains(r, "Créé le")
        self.assertRegex(r.content.decode(), r"· il y a \d+\xa0mois</dd>|· il y a \d+ mois</dd>")   # une seule unité
        self.assertNotContains(r, "Ancienneté")
        self.assertContains(r, 'data-fv-copier="part@ex.tn"')


# ======================================================================== panneau et barre groupée
class PanneauEtBarreTests(Base):
    def test_panneau_meme_en_tete_et_resume(self):
        r = self.client.get(url("panneau", self.part))
        self.assertContains(r, "fv-pastille fv-role")
        self.assertContains(r, "fv-statut is-actif")
        self.assertContains(r, "Double authentification")
        self.assertContains(r, "Ouvrir la fiche complète")
        self.assertNotContains(r, "fv-onglets")

    def test_barre_a_boutons_directs(self):
        r = self.client.get(LISTE)
        self.assertNotContains(r, "Choisir une action")
        for cle in ("desactiver", "reactiver", "renvoyer", "reinitialiser"):
            self.assertContains(r, f'name="action" value="{cle}"', count=2)   # bouton direct + menu petit écran
        self.assertContains(r, "Lien de réinitialisation")

    def test_bouton_direct_poste_l_action(self):
        r = self.client.post(reverse("utilisateurs:utilisateur_actions_groupees"),
                             {"etape": "verifier", "action": "desactiver", "ids": [self.part.pk], "retour": ""})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "part")
        self.part.refresh_from_db()
        self.assertTrue(self.part.is_active)                     # étape de vérification : rien n'est appliqué
