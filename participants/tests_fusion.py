"""Tests de la fusion : espace de l'agent d'accueil et contrôle d'entrée, avec les règles de présence du module."""
from django.urls import reverse

from utilisateurs.models import Utilisateur

from .models import Inscription
from .tests import GestionBase, MDP


class AccueilAgentFusionTests(GestionBase):
    def setUp(self):
        super().setUp()
        self.agent = Utilisateur.objects.create_user("agent", password=MDP, role="AGENT_ACCUEIL")
        self.demarre()
        self.e.agents_accueil.add(self.agent)
        self.insc = Inscription.objects.create(evenement=self.e, participant=self.a, type_billet=self.std)

    def url(self, nom, evenement=None):
        return reverse(f"participants:{nom}", args=[(evenement or self.e).pk])

    def test_lien_liste_du_check_in_selon_le_role(self):
        for compte, liste in (("org", "liste"), ("agent", "accueil_liste")):
            with self.subTest(compte):
                self.login(compte)
                r = self.client.get(self.url("checkin"))
                self.assertContains(r, f'href="{self.url(liste)}"')
                self.assertTrue(r.context["commence"])

    def test_agent_pointe_et_voit_les_compteurs(self):
        self.login("agent")
        self.client.post(self.url("checkin"), {"code": str(self.insc.code_billet)})
        r = self.client.get(reverse("participants:accueil"))
        self.assertEqual([(e.pk, e.nb_presents, e.nb_confirmes) for e in r.context["evenements"]], [(self.e.pk, 1, 1)])
        self.assertEqual(self.client.get(self.url("accueil_liste")).context["presents"], 1)

    def test_agent_limite_a_ses_evenements_et_sans_droits_de_gestion(self):
        self.login("agent")
        for nom in ("checkin", "accueil_liste"):
            self.assertEqual(self.client.get(self.url(nom, self.e2)).status_code, 403)
        for nom in ("liste", "presences", "badges_evenement", "invitation_envoyer", "participation_ajouter",
                    "tableau_de_bord"):
            with self.subTest(nom):
                self.assertEqual(self.client.get(self.url(nom)).status_code, 403)
        self.assertEqual(self.client.get(reverse("participants:inscription_detail", args=[self.insc.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("participants:badge", args=[self.insc.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("participants:documents", args=[self.insc.pk])).status_code, 404)

    def test_espace_accueil_refuse_aux_autres_roles(self):
        for compte in ("a", "org"):
            self.login(compte)
            self.assertEqual(self.client.get(reverse("participants:accueil")).status_code, 403)
