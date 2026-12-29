"""Tâche 20 : identifiant généré automatiquement (utilisateurs.identifiants)."""
import io
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse

from prestataires.models import Prestataire

from . import identifiants
from .identifiants import base_identifiant, enregistrer_nouveau_compte, generer_identifiant
from .models import Utilisateur

MDP = "Mdp-12345!"
REG = reverse("utilisateurs:register")


def donnees_inscription(**kw):
    d = {"role": "PARTICIPANT", "first_name": "Émna", "last_name": "Boussouibaa", "email": "emna@ex.tn",
         "telephone": "22123456", "password1": "Tres-Secret-42", "password2": "Tres-Secret-42", "cgu": "on"}
    d.update(kw)
    return d


class GenerationTests(TestCase):
    def test_accents(self):
        self.assertEqual(generer_identifiant("Émna", "Boussouibaa", ""), "emna.boussouibaa")
        self.assertEqual(generer_identifiant("Hédi", "Ben Ali", ""), "hedi.ben.ali")
        self.assertEqual(generer_identifiant("Zoë", "Çelik-Lefèvre", ""), "zoe.celik.lefevre")

    def test_tirets_espaces_et_caracteres_speciaux(self):
        self.assertEqual(generer_identifiant("Jean-Marc", "  de  la  Tour ", ""), "jean.marc.de.la.tour")
        self.assertEqual(generer_identifiant("Anne--Sophie", "O'Neil", ""), "anne.sophie.oneil")
        self.assertEqual(generer_identifiant("Ali", "Ben_Salah !", ""), "ali.ben.salah")

    def test_nom_tres_long(self):
        ident = generer_identifiant("Maximilienne", "De La Rochefoucauld-Montmorency", "")
        self.assertLessEqual(len(ident), 30)
        self.assertEqual(ident, "maximilienne.de.la.rochefoucau")
        self.assertFalse(base_identifiant("Abcdefghijklmnopqrstuvwxyzabc", "D", "").endswith("."))

    def test_sans_nom_partie_de_l_email(self):
        self.assertEqual(generer_identifiant("", "", "Sara.Ben-Ali@gmail.com"), "sara.ben.ali")

    def test_sans_rien(self):
        self.assertEqual(generer_identifiant("", "", ""), "membre")
        self.assertEqual(generer_identifiant("!!!", "", "@ex.tn"), "membre")

    def test_mots_reserves(self):
        self.assertEqual(generer_identifiant("Admin", "", ""), "admin2")
        self.assertEqual(generer_identifiant("", "", "support@ex.tn"), "support2")
        self.assertEqual(generer_identifiant("Évenza", "", ""), "evenza2")
        self.assertEqual(generer_identifiant("Supprimé", "12", ""), "supprime.122")

    def test_doublons(self):
        Utilisateur.objects.create_user("emna.boussouibaa", "a@ex.tn", MDP)
        self.assertEqual(generer_identifiant("Emna", "Boussouibaa", ""), "emna.boussouibaa2")
        Utilisateur.objects.create_user("emna.boussouibaa2", "b@ex.tn", MDP)
        self.assertEqual(generer_identifiant("Emna", "Boussouibaa", ""), "emna.boussouibaa3")

    def test_casse_differente(self):
        Utilisateur.objects.create_user("Emna.Boussouibaa", "a@ex.tn", MDP)
        self.assertEqual(generer_identifiant("Emna", "Boussouibaa", ""), "emna.boussouibaa2")

    def test_creation_simultanee_regenere(self):
        """Erreur d'unicité de la base (création simultanée) : on recommence avec le numéro suivant."""
        Utilisateur.objects.create_user("emna.boussouibaa", "a@ex.tn", MDP)
        vrai, appels = identifiants._pris, []

        def pris(candidat):                            # 1er contrôle : « libre » (l'autre création n'était pas vue)
            appels.append(candidat)
            return False if len(appels) == 1 else vrai(candidat)

        with mock.patch.object(identifiants, "_pris", side_effect=pris):
            compte = Utilisateur(first_name="Emna", last_name="Boussouibaa", email="b@ex.tn")
            compte.set_password(MDP)
            with transaction.atomic():
                enregistrer_nouveau_compte(compte)
        self.assertEqual(compte.username, "emna.boussouibaa2")
        self.assertTrue(Utilisateur.objects.filter(pk=compte.pk, username="emna.boussouibaa2").exists())

    def test_erreur_d_unicite_de_l_email_relancee(self):
        Utilisateur.objects.create_user("x", "pris@ex.tn", MDP)
        compte = Utilisateur(first_name="Sara", last_name="B", email="PRIS@ex.tn")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                enregistrer_nouveau_compte(compte)
        self.assertFalse(Utilisateur.objects.filter(username="sara.b").exists())


@override_settings(EVENZA_URL_PUBLIQUE="http://localhost:8000")
class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Utilisateur.objects.create_user("admin", "admin@ex.tn", MDP, role="ADMIN")
        cls.ancien = Utilisateur.objects.create_user("Ancien_Compte@2019", "ancien@ex.tn", MDP, role="PARTICIPANT",
                                                     first_name="Émna", last_name="Boussouibaa")


class CreationParAdminTests(Base):
    url = reverse("utilisateurs:utilisateur_creer")

    def donnees(self, **kw):
        d = {"first_name": "Hédi", "last_name": "Ben Ali", "email": "hedi@ex.tn", "telephone": "",
             "role": "ORGANISATEUR"}
        d.update(kw)
        return d

    def test_pas_de_champ_identifiant_et_apercu(self):
        self.client.force_login(self.admin)
        r = self.client.get(self.url)
        self.assertNotIn("username", r.context["form"].fields)
        self.assertNotContains(r, 'name="username"')
        self.assertContains(r, "data-identifiant-apercu")
        self.assertContains(r, "js/identifiant_apercu.js")

    def test_identifiant_genere_et_annonce(self):
        self.client.force_login(self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(self.url, self.donnees(), follow=True)
        compte = Utilisateur.objects.get(email="hedi@ex.tn")
        self.assertEqual(compte.username, "hedi.ben.ali")
        self.assertContains(r, "Le compte « hedi.ben.ali » a été créé")
        self.assertIn("Votre identifiant : hedi.ben.ali (vous pouvez aussi vous connecter avec votre adresse e-mail)",
                      mail.outbox[0].body)
        self.assertIn("<strong>hedi.ben.ali</strong>", mail.outbox[0].alternatives[0][0])

    def test_doublon_recoit_un_numero(self):
        Utilisateur.objects.create_user("Hedi.Ben.Ali", "autre@ex.tn", MDP)
        self.client.force_login(self.admin)
        r = self.client.post(self.url, self.donnees(), follow=True)
        self.assertEqual(Utilisateur.objects.get(email="hedi@ex.tn").username, "hedi.ben.ali2")
        self.assertContains(r, "« hedi.ben.ali2 »")

    def test_post_force_avec_username_ignore(self):
        self.client.force_login(self.admin)
        self.client.post(self.url, self.donnees(username="pirate"))
        self.assertFalse(Utilisateur.objects.filter(username="pirate").exists())
        self.assertEqual(Utilisateur.objects.get(email="hedi@ex.tn").username, "hedi.ben.ali")


class InscriptionTests(Base):
    def test_identifiant_genere_message_et_email(self):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(REG, donnees_inscription(username="choisi"), follow=True)
        compte = Utilisateur.objects.get(email="emna@ex.tn")
        # « Émna Boussouibaa » existe déjà (ancien compte, autre identifiant) : la base est libre
        self.assertEqual(compte.username, "emna.boussouibaa")
        self.assertFalse(Utilisateur.objects.filter(username="choisi").exists())
        self.assertContains(r, "Votre identifiant : emna.boussouibaa")
        corps = mail.outbox[0].body
        self.assertIn("Votre identifiant : emna.boussouibaa (vous pouvez aussi vous connecter avec votre adresse "
                      "e-mail)", corps)

    def test_formulaire_sans_champ_identifiant(self):
        r = self.client.get(REG)
        self.assertNotContains(r, 'name="username"')
        self.assertContains(r, "data-identifiant-apercu")

    def test_connexion_avec_l_identifiant_genere(self):
        self.client.post(REG, donnees_inscription())
        self.client.logout()
        r = self.client.post(reverse("utilisateurs:login"), {"username": "emna.boussouibaa",
                                                             "password": "Tres-Secret-42"})
        self.assertEqual(r.status_code, 302)


class InvitationPrestataireTests(Base):
    def test_identifiant_genere_et_dans_l_email(self):
        fiche = Prestataire.objects.create(nom="Délices de Carthage", statut_validation="APPROUVE",
                                           telephone="22 111 111")
        self.client.force_login(self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(reverse("prestataires:inviter", args=[fiche.pk]),
                                 {"email": "sami@delices.tn", "first_name": "Sâmi", "last_name": "Kéfi",
                                  "username": "pirate"}, follow=True)
        fiche.refresh_from_db()
        self.assertEqual(fiche.compte.username, "sami.kefi")
        self.assertContains(r, "« sami.kefi »")
        self.assertIn("Votre identifiant : sami.kefi", mail.outbox[0].body)
        self.assertFalse(Utilisateur.objects.filter(username="pirate").exists())


class ComptesExistantsTests(Base):
    def test_profil_lecture_seule_et_aucun_renommage(self):
        self.client.force_login(self.ancien)
        r = self.client.get(reverse("utilisateurs:profil"))
        self.assertContains(r, 'id="pf-identifiant" value="Ancien_Compte@2019" readonly')
        self.client.post(reverse("utilisateurs:profil"), {"first_name": "Émna", "last_name": "B", "email": "ancien@ex.tn",
                                                          "telephone": "", "username": "nouveau"})
        self.ancien.refresh_from_db()
        self.assertEqual(self.ancien.username, "Ancien_Compte@2019")

    def test_creer_un_compte_ne_touche_pas_les_autres(self):
        avant = dict(Utilisateur.objects.values_list("pk", "username"))
        self.client.post(REG, donnees_inscription())
        apres = dict(Utilisateur.objects.values_list("pk", "username"))
        self.assertEqual({pk: apres[pk] for pk in avant}, avant)

    def test_seed_demo_ne_renomme_pas_et_genere_pour_les_nouveaux(self):
        Utilisateur.objects.create_user("organisateur", "organisateur@evenza.tn", MDP, role="ORGANISATEUR")
        call_command("seed_demo", stdout=io.StringIO())
        self.assertTrue(Utilisateur.objects.filter(username="organisateur").exists())     # ancien : inchangé
        self.assertFalse(Utilisateur.objects.filter(username="koussay.organisateur").exists())
        self.assertEqual(Utilisateur.objects.get(email="participant@evenza.tn").username, "sara.ben.ali")
        self.assertEqual(Utilisateur.objects.get(email="client@evenza.tn").username, "mehdi.ben.salah")


class ModificationParAdminTests(Base):
    """L'identifiant est affiché en lecture seule dans la modification d'un compte ; un « username » forcé est ignoré."""
    def url(self):
        return reverse("utilisateurs:utilisateur_modifier", args=[self.ancien.pk])

    def test_identifiant_en_lecture_seule(self):
        self.client.force_login(self.admin)
        r = self.client.get(self.url())
        self.assertNotIn("username", r.context["form"].fields)
        self.assertNotContains(r, 'name="username"')
        self.assertContains(r, 'id="u-identifiant" value="Ancien_Compte@2019" readonly')

    def test_username_force_ignore(self):
        self.client.force_login(self.admin)
        r = self.client.post(self.url(), {"username": "pirate", "first_name": "Émna", "last_name": "B",
                                          "email": "ancien@ex.tn", "telephone": "", "role": "PARTICIPANT"})
        self.assertEqual(r.status_code, 302)
        self.ancien.refresh_from_db()
        self.assertEqual((self.ancien.username, self.ancien.last_name), ("Ancien_Compte@2019", "B"))
        self.assertFalse(Utilisateur.objects.filter(username="pirate").exists())


class BarreForceMotDePasseTests(TestCase):
    """Inscription : la barre de force du mot de passe n'utilise que les variables de DESIGN.md."""
    def test_aucune_couleur_en_dur(self):
        html = self.client.get(REG).content.decode()
        script = html[html.index("force du mot de passe"):]
        self.assertNotRegex(script[:600], r"#[0-9A-Fa-f]{3,6}\b")
        self.assertIn("m.dataset.niveau = s", script)
        from django.contrib.staticfiles import finders
        css = open(finders.find("css/auth.css"), encoding="utf-8").read()
        for regle in ('.meter i[data-niveau="1"]{background:var(--err)}', '[data-niveau="2"]{background:var(--warn)}',
                      '[data-niveau="3"]{background:var(--bronze)}', '[data-niveau="4"]{background:var(--gold)}'):
            self.assertIn(regle, css)

