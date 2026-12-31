"""Tâche 14, partie 4 : journal des actions sur les comptes."""
import json

from django.contrib.admin.sites import site
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django.urls import reverse

from .journal import historique, journaliser
from .models import JournalAction, Utilisateur

MDP = "Mdp-12345!"
A = JournalAction.Action


class JournalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        mk = Utilisateur.objects.create_user
        cls.chef = mk("chef", "chef@ex.tn", MDP, role="ADMIN", first_name="Hela", last_name="Chef")
        cls.sara = mk("sara", "sara@ex.tn", MDP, role="PARTICIPANT", first_name="Sara", last_name="Zitouni")

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.client.force_login(self.chef)

    def derniere(self, **filtre):
        return JournalAction.objects.filter(**filtre).first()

    def verifier(self, action, acteur, cible, **details):
        e = self.derniere(action=action)
        self.assertIsNotNone(e, action)
        self.assertEqual((e.acteur_id, e.cible_id), (acteur.pk if acteur else None, cible.pk if cible else None))
        for cle, valeur in details.items():
            self.assertEqual(e.details.get(cle), valeur)
        return e

    # ---------------------------------------------------------------- une entrée par action
    def test_changement_de_role(self):
        self.client.post(reverse("utilisateurs:utilisateur_modifier", args=[self.sara.pk]),
                         {"username": "sara", "first_name": "Sara", "last_name": "Zitouni", "email": "sara@ex.tn",
                          "telephone": "", "role": "ORGANISATEUR", "confirmer_role": "ORGANISATEUR",
                          "role_initial": "PARTICIPANT"})
        e = self.verifier(A.CHANGEMENT_ROLE, self.chef, self.sara, ancien="PARTICIPANT", nouveau="ORGANISATEUR")
        self.assertEqual(e.acteur_libelle, "Hela Chef")
        self.assertEqual(e.cible_libelle, "Sara Zitouni")
        self.assertFalse(JournalAction.objects.filter(action=A.MODIFICATION).exists())   # seul le rôle a changé

    def test_modification_liste_des_champs_sans_valeurs(self):
        self.client.post(reverse("utilisateurs:utilisateur_modifier", args=[self.sara.pk]),
                         {"username": "sara", "first_name": "Sara", "last_name": "Zitouni",
                          "email": "nouvelle@ex.tn", "telephone": "22123456", "role": "PARTICIPANT"})
        e = self.verifier(A.MODIFICATION, self.chef, self.sara)
        self.assertEqual(sorted(e.details["champs"]), ["email", "telephone"])
        self.assertNotIn("nouvelle@ex.tn", json.dumps(e.details))

    def test_creation_et_invitation(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("utilisateurs:utilisateur_creer"),
                             {"username": "karim", "first_name": "Karim", "last_name": "B", "email": "karim@ex.tn",
                              "role": "CLIENT"})
        karim = Utilisateur.objects.get(email="karim@ex.tn")
        self.verifier(A.CREATION, self.chef, karim, role="CLIENT")
        self.verifier(A.INVITATION, self.chef, karim)
        karim_invite = Utilisateur.objects.get(pk=karim.pk)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("utilisateurs:utilisateur_renvoyer_invitation", args=[karim_invite.pk]))
        self.verifier(A.INVITATION_RENVOYEE, self.chef, karim)

    def test_desactivation_reactivation_lien(self):
        self.client.post(reverse("utilisateurs:utilisateur_desactiver", args=[self.sara.pk]))
        self.verifier(A.DESACTIVATION, self.chef, self.sara)
        self.client.post(reverse("utilisateurs:utilisateur_reactiver", args=[self.sara.pk]))
        self.verifier(A.REACTIVATION, self.chef, self.sara)
        self.client.post(reverse("utilisateurs:utilisateur_lien_reinitialisation", args=[self.sara.pk]))
        self.verifier(A.LIEN_REINITIALISATION, self.chef, self.sara)

    def test_suppression_normale_et_differee(self):
        nour = Utilisateur.objects.create_user("nour", "nour@ex.tn", MDP, role="CLIENT")
        self.client.post(reverse("utilisateurs:utilisateur_supprimer", args=[self.sara.pk]))
        e = self.derniere(action=A.SUPPRESSION)
        self.assertEqual((e.acteur_id, e.cible_id, e.cible_libelle), (self.chef.pk, None, "Sara Zitouni"))
        self.client.post(reverse("utilisateurs:utilisateur_supprimer", args=[nour.pk]),       # Tâche 13 (JSON)
                         HTTP_ACCEPT="application/json", HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(JournalAction.objects.filter(action=A.SUPPRESSION, cible_libelle="nour").count(), 1)

    def test_mot_de_passe_et_blocage(self):
        self.client.force_login(self.sara)
        self.client.post(reverse("utilisateurs:password_change"),
                         {"old_password": MDP, "new_password1": "Lune-Orage-71", "new_password2": "Lune-Orage-71"})
        self.verifier(A.MOT_DE_PASSE_MODIFIE, self.sara, self.sara, origine="profil")
        self.client.logout()
        from .securite import MAX_ECHECS_COMPTE
        for _ in range(MAX_ECHECS_COMPTE + 2):
            self.client.post(reverse("utilisateurs:login"), {"username": "sara", "password": "x"})
        self.assertEqual(JournalAction.objects.filter(action=A.CONNEXION_BLOQUEE).count(), 1)
        self.verifier(A.CONNEXION_BLOQUEE, None, self.sara)

    def test_inscription_par_l_utilisateur_lui_meme(self):
        self.client.logout()
        self.client.post(reverse("utilisateurs:register"), {
            "role": "PARTICIPANT", "first_name": "Ali", "last_name": "B", "username": "ali", "email": "ali@ex.tn",
            "telephone": "", "password1": "Tres-Secret-42", "password2": "Tres-Secret-42", "cgu": "on"})
        ali = Utilisateur.objects.get(email="ali@ex.tn")        # Tâche 20 : identifiant généré
        e = self.verifier(A.CREATION, ali, ali, origine="inscription")
        self.assertEqual(historique(ali)[0].auteur, "l'utilisateur lui-même")

    def test_admin_django_actions_groupees(self):
        self.chef.is_staff = self.chef.is_superuser = True
        self.chef.save()
        self.client.force_login(self.chef)
        autre = Utilisateur.objects.create_user("autre", "autre@ex.tn", MDP, role="CLIENT")
        self.client.post(reverse("admin:utilisateurs_utilisateur_changelist"),
                         {"action": "delete_selected", "_selected_action": [self.sara.pk, autre.pk], "post": "yes"})
        self.assertEqual(JournalAction.objects.filter(action=A.SUPPRESSION).count(), 2)

    def test_desactivation_par_suppression_de_fiche(self):
        from prestataires.models import Prestataire
        presta = Utilisateur.objects.create_user("presta", "p@ex.tn", MDP, role="PRESTATAIRE")
        fiche = Prestataire.objects.create(nom="Lumière", compte=presta)
        self.client.post(reverse("prestataires:supprimer", args=[fiche.pk]))
        self.verifier(A.DESACTIVATION, self.chef, presta, motif="fiche prestataire supprimée")

    # ---------------------------------------------------------------- lisibilité, sûreté, affichage
    def test_libelles_lisibles_apres_suppression_de_l_acteur(self):
        adjoint = Utilisateur.objects.create_user("adj", "adj@ex.tn", MDP, role="ADMIN", first_name="Adel",
                                                  last_name="Ayari")
        journaliser(adjoint, self.sara, A.DESACTIVATION)
        adjoint.delete()
        e = self.derniere(action=A.DESACTIVATION)
        self.assertIsNone(e.acteur_id)
        self.assertEqual(e.acteur_libelle, "Adel Ayari")
        self.assertEqual(historique(self.sara)[0].auteur, "Adel Ayari")
        self.assertContains(self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.sara.pk]) + "?onglet=historique"),
                            "Adel Ayari")

    def test_aucune_donnee_sensible(self):
        e = journaliser(self.chef, self.sara, A.MODIFICATION, champs=["email"], password="x", new_password1="y",
                        token="abc", jeton="z", lien="http://x/y", secret_otp="1")
        self.assertEqual(e.details, {"champs": ["email"]})
        # parcours réels : aucun mot de passe, jeton ou lien dans le journal
        self.client.force_login(self.sara)
        self.client.post(reverse("utilisateurs:password_change"),
                         {"old_password": MDP, "new_password1": "Lune-Orage-71", "new_password2": "Lune-Orage-71"})
        self.client.force_login(self.chef)
        self.client.post(reverse("utilisateurs:utilisateur_lien_reinitialisation", args=[self.sara.pk]))
        tout = json.dumps(list(JournalAction.objects.values("details", "acteur_libelle", "cible_libelle")))
        for interdit in ("Lune-Orage-71", MDP, "mot-de-passe/", "pbkdf2"):
            self.assertNotIn(interdit, tout)

    def test_historique_sans_requete_par_entree(self):
        url = reverse("utilisateurs:utilisateur_detail", args=[self.sara.pk]) + "?onglet=historique"
        for _ in range(2):
            journaliser(self.chef, self.sara, A.DESACTIVATION)
        with CaptureQueriesContext(connection) as peu:
            self.client.get(url)
        for _ in range(15):
            journaliser(self.chef, self.sara, A.REACTIVATION)
        with CaptureQueriesContext(connection) as beaucoup:
            r = self.client.get(url)
        self.assertEqual(len(peu), len(beaucoup))
        self.assertContains(r, "Compte réactivé")

    def test_fiche_20_dernieres_et_voir_tout_pagine(self):
        for _ in range(25):
            journaliser(self.chef, self.sara, A.LIEN_REINITIALISATION)
        r = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.sara.pk]) + "?onglet=historique")
        self.assertEqual(r.content.decode().count('class="u-frise-item"'), 20)
        tout = reverse("utilisateurs:utilisateur_historique", args=[self.sara.pk])
        self.assertContains(r, tout)
        r = self.client.get(tout)
        self.assertEqual(r.content.decode().count('class="u-frise-item"'), 20)
        r = self.client.get(tout, {"page": 2})
        self.assertEqual(r.content.decode().count('class="u-frise-item"'), 5)
        self.client.force_login(self.sara)
        self.assertEqual(self.client.get(tout).status_code, 403)

    def test_phrases_et_auteurs(self):
        journaliser(self.chef, self.sara, A.CHANGEMENT_ROLE, ancien="PARTICIPANT", nouveau="ORGANISATEUR")
        journaliser(None, self.sara, A.CONNEXION_BLOQUEE)
        r = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.sara.pk]) + "?onglet=historique")
        self.assertContains(r, "Rôle changé : Participant → Organisateur")
        self.assertContains(r, "Système")
        self.assertNotIn("u-frise-item ok", r.content.decode())

    def test_panneau_trois_dernieres(self):
        for action in (A.DESACTIVATION, A.REACTIVATION, A.LIEN_REINITIALISATION, A.MODIFICATION):
            journaliser(self.chef, self.sara, action)
        r = self.client.get(reverse("utilisateurs:utilisateur_panneau", args=[self.sara.pk]))
        self.assertEqual(r.content.decode().count('class="u-frise-item"'), 3)
        self.assertContains(r, "Dernières actions")
        self.assertNotContains(r, "Compte désactivé")                          # la plus ancienne

    def test_admin_django_lecture_seule(self):
        modele_admin = site._registry[JournalAction]
        requete = RequestFactory().get("/")
        requete.user = Utilisateur.objects.create_superuser("root", "root@ex.tn", MDP)
        e = journaliser(self.chef, self.sara, A.DESACTIVATION)
        self.assertFalse(modele_admin.has_add_permission(requete))
        self.assertFalse(modele_admin.has_change_permission(requete, e))
        self.assertFalse(modele_admin.has_delete_permission(requete, e))
        self.assertTrue(modele_admin.has_view_permission(requete, e))
        self.client.force_login(requete.user)
        self.assertEqual(self.client.get(reverse("admin:utilisateurs_journalaction_changelist")).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin:utilisateurs_journalaction_add")).status_code, 403)
        self.client.post(reverse("admin:utilisateurs_journalaction_delete", args=[e.pk]), {"post": "yes"})
        self.assertTrue(JournalAction.objects.filter(pk=e.pk).exists())

    def test_aucune_vue_de_modification_du_journal(self):
        from django.urls import get_resolver
        noms = [n for n in get_resolver("utilisateurs.urls").reverse_dict if isinstance(n, str)]
        self.assertFalse([n for n in noms if "journal" in n or ("historique" in n and n != "utilisateur_historique")])
