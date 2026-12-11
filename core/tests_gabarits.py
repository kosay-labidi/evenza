"""Commentaires de gabarit : un commentaire {# … #} écrit sur plusieurs lignes n'est pas un commentaire pour
Django, il s'affiche à l'écran. Aucune page rendue ne doit donc laisser passer « {# » ni « #} »."""
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from evenements.models import Categorie, Evenement, Lieu
from utilisateurs.models import CleAcces, Utilisateur

MDP = "Mdp-12345!"


class CommentairesDeGabaritTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        mk = Utilisateur.objects.create_user
        cls.admin = mk("admin", "admin@ex.tn", MDP, role="ADMIN")
        cls.orga = mk("orga", "orga@ex.tn", MDP, role="ORGANISATEUR")
        cls.part = mk("part", "part@ex.tn", MDP, role="PARTICIPANT", first_name="Sara")
        lieu = Lieu.objects.create(nom="Salle", adresse="a", ville="Tunis", capacite=500)
        cat = Categorie.objects.create(nom="Gala")
        debut = timezone.now() + timedelta(hours=2)
        cls.evenement = Evenement.objects.create(titre="Gala du jour", date_debut=debut, date_fin=debut + timedelta(hours=3),
                                                 categorie=cat, lieu=lieu, capacite=100, organisateur=cls.orga,
                                                 statut="PUBLIE")
        CleAcces.objects.create(utilisateur=cls.part, credential_id=b"cle-test", cle_publique=b"pk",
                                nom_appareil="iPhone")                     # liste d'appareils non vide

    def assertSansCommentaireVisible(self, r, nom):
        self.assertEqual(r.status_code, 200, nom)
        self.assertNotIn("{#", r.content.decode(), nom)
        self.assertNotIn("#}", r.content.decode(), nom)

    def get(self, user, url_name, *args, **params):
        self.client.force_login(user)
        return self.client.get(reverse(url_name, args=args), params)

    def test_aucun_commentaire_visible_dans_les_pages_rendues(self):
        self.assertSansCommentaireVisible(self.client.get(reverse("utilisateurs:login")), "connexion")
        self.assertSansCommentaireVisible(self.client.get(reverse("utilisateurs:register")), "inscription")
        pages = [
            (self.part, "utilisateurs:profil", ()), (self.part, "core:dashboard", ()),
            (self.admin, "core:dashboard", ()), (self.admin, "utilisateurs:utilisateur_detail", (self.part.pk,)),
            (self.orga, "participants:checkin", (self.evenement.pk,)),
            (self.orga, "evenements:modifier", (self.evenement.pk,)),
            (self.orga, "prestataires:reservations_evenement", (self.evenement.pk,)),
        ]
        for user, nom, args in pages:
            self.assertSansCommentaireVisible(self.get(user, nom, *args), nom)
        self.assertSansCommentaireVisible(self.get(self.part, "utilisateurs:profil", onglet="securite"), "profil")
        self.assertSansCommentaireVisible(self.get(self.part, "utilisateurs:profil", onglet="donnees"), "mes données")

    def test_pages_de_la_tache_17(self):
        """Double authentification, lien magique, renforcement administrateur (Tâche 17)."""
        self.client.logout()
        self.assertSansCommentaireVisible(self.client.get(reverse("utilisateurs:lien_demander")), "lien")
        r = self.client.get("/comptes/connexion/lien/invalide/")
        self.assertEqual(r.status_code, 400)
        self.assertNotIn("{#", r.content.decode())
        Utilisateur.objects.filter(pk=self.part.pk).update(double_auth_active=True)
        self.client.post(reverse("utilisateurs:login"), {"username": "part", "password": MDP})
        self.assertSansCommentaireVisible(self.client.get(reverse("utilisateurs:verification_deux_etapes")),
                                          "vérification en deux étapes")
        self.assertSansCommentaireVisible(self.get(self.part, "utilisateurs:double_auth_desactiver"), "désactiver")
        self.assertSansCommentaireVisible(self.get(self.admin, "utilisateurs:renforcer_connexion"), "renforcer")
        self.client.force_login(self.orga)
        self.client.post(reverse("utilisateurs:double_auth_activer"))
        self.assertSansCommentaireVisible(self.client.get(reverse("utilisateurs:double_auth_confirmer")), "activer")
