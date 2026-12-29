"""Tâche 21 : page « Nouvel utilisateur » et photo retirée par l'admin."""
import re
import shutil
import tempfile

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import JournalAction, Utilisateur

MDP = "Mdp-12345!"
CREER = reverse("utilisateurs:utilisateur_creer")
MEDIA = tempfile.mkdtemp()


def image():
    from .tests import image_test
    return image_test()


@override_settings(EVENZA_URL_PUBLIQUE="http://localhost:8000", MEDIA_ROOT=MEDIA)
class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Utilisateur.objects.create_user("chef", "chef@ex.tn", MDP, role="ADMIN")
        cls.part = Utilisateur.objects.create_user("part", "part@ex.tn", MDP, role="PARTICIPANT", first_name="Nour")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.client.force_login(self.admin)

    def donnees(self, **kw):
        d = {"first_name": "Hédi", "last_name": "Ben Ali", "email": "hedi@ex.tn", "telephone": "",
             "role": "ORGANISATEUR"}
        d.update(kw)
        return d


class PageTests(Base):
    def test_structure_et_libelles(self):
        r = self.client.get(CREER)
        self.assertContains(r, "Accueillir un <em>nouveau membre</em>")
        self.assertContains(r, f'<a href="{reverse("utilisateurs:utilisateur_liste")}">Utilisateurs</a> · Nouveau compte')
        self.assertContains(r, "Aucun mot de passe à saisir : la personne reçoit une invitation et choisit le sien.")
        self.assertContains(r, ">Rôle<")
        self.assertContains(r, ">Adresse e-mail<")
        self.assertNotContains(r, "Adresse électronique")
        self.assertContains(r, "Téléphone · facultatif")
        self.assertContains(r, "Identifiant généré :")
        self.assertContains(r, "Saisissez l'e-mail : l'invitation y sera envoyée.")
        self.assertContains(r, "Créer et inviter")
        self.assertContains(r, "La photo, c'est le membre qui l'ajoute lui-même dans « Mon profil ».")
        self.assertContains(r, 'id="catalogue-roles"')
        html = r.content.decode()
        self.assertNotIn("{#", html)
        self.assertNotIn("#}", html)

    def test_cartes_radio_des_roles_autorises(self):
        html = self.client.get(CREER).content.decode()
        valeurs = re.findall(r'<input type="radio" class="nu-radio" name="role" value="(\w+)"', html)
        self.assertEqual(valeurs, ["ADMIN", "ORGANISATEUR", "PARTICIPANT", "CLIENT"])
        self.assertNotIn('value="PRESTATAIRE"', html)
        self.assertNotIn("<select", html.split('data-nu-form')[1].split("</form>")[0])
        for phrase in ("Supervise toute la plateforme", "Gère ses événements", "Réserve des billets",
                       "Confie son événement"):
            self.assertIn(phrase, html)
        self.assertIn("Pour un prestataire, ouvrez sa fiche et utilisez « Inviter le prestataire ».", html)
        # sans JavaScript : le rôle par défaut est coché et l'aperçu le montre
        self.assertRegex(html, r'value="PARTICIPANT" checked')
        self.assertIn('<span class="u-role u-role-participant" data-nu-pastille>Participant</span>', html)

    def test_pas_de_champ_photo(self):
        r = self.client.get(CREER)
        self.assertNotIn("photo", r.context["form"].fields)
        self.assertNotContains(r, 'type="file"')


class CreationTests(Base):
    def test_role_choisi_enregistre_et_photo_forcee_ignoree(self):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(CREER, self.donnees(role="CLIENT", photo=image()))
        u = Utilisateur.objects.get(email="hedi@ex.tn")
        self.assertRedirects(r, reverse("utilisateurs:utilisateur_detail", args=[u.pk]), fetch_redirect_response=False)
        self.assertEqual((u.role, u.username), ("CLIENT", "hedi.ben.ali"))
        self.assertFalse(u.photo)
        self.assertFalse(u.has_usable_password())

    def test_prestataire_refuse_meme_en_post_force(self):
        r = self.client.post(CREER, self.donnees(role="PRESTATAIRE"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("Inviter le prestataire", r.context["form"].errors["role"][0])
        self.assertFalse(Utilisateur.objects.filter(email="hedi@ex.tn").exists())

    def test_prenom_et_nom_obligatoires_erreurs_sous_les_champs(self):
        r = self.client.post(CREER, self.donnees(first_name="", last_name="", email="pas-un-email"))
        self.assertEqual(r.status_code, 200)
        f = r.context["form"]
        self.assertEqual(f.errors["first_name"], ["Le prénom est obligatoire."])
        self.assertEqual(f.errors["last_name"], ["Le nom est obligatoire."])
        self.assertIn("email", f.errors)
        html = r.content.decode()
        self.assertIn('<small class="err" id="id_first_name_error">Le prénom est obligatoire.</small>', html)
        self.assertIn('class="nu-champ has-error"', html)
        # focus sur le premier champ en erreur, valeurs conservées
        self.assertRegex(html, r'<input[^>]*name="first_name"[^>]*autofocus')
        self.assertNotRegex(html, r'<input[^>]*name="email"[^>]*autofocus')
        self.assertIn('value="pas-un-email"', html)
        self.assertRegex(html, r'value="ORGANISATEUR" checked')
        self.assertFalse(Utilisateur.objects.filter(email="pas-un-email").exists())

    def test_invitation_contient_la_phrase_sur_la_photo(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(CREER, self.donnees())
        m = mail.outbox[0]
        self.assertIn("Une fois connecté, ajoutez votre photo dans Mon profil.", m.body)
        self.assertIn("Une fois connecté, ajoutez votre photo dans Mon profil.", m.alternatives[0][0])


class PhotoModificationTests(Base):
    def url(self, compte=None):
        return reverse("utilisateurs:utilisateur_modifier", args=[(compte or self.part).pk])

    def donnees_modif(self, **kw):
        d = {"first_name": "Nour", "last_name": "", "email": "part@ex.tn", "telephone": "", "role": "PARTICIPANT"}
        d.update(kw)
        return d

    def test_l_admin_ne_peut_pas_envoyer_de_photo(self):
        r = self.client.get(self.url())
        self.assertNotIn("photo", r.context["form"].fields)
        self.assertNotIn("retirer_photo", r.context["form"].fields)        # pas de photo : rien à retirer
        self.assertNotContains(r, 'type="file"')
        self.assertContains(r, ">Rôle<")
        self.assertContains(r, ">Adresse e-mail<")
        self.client.post(self.url(), self.donnees_modif(photo=image()))
        self.part.refresh_from_db()
        self.assertFalse(self.part.photo)

    def test_retirer_la_photo_actuelle_journalise(self):
        self.part.photo = image()
        self.part.save()
        r = self.client.get(self.url())
        self.assertContains(r, "Retirer la photo actuelle")
        r = self.client.post(self.url(), self.donnees_modif(retirer_photo="on"))
        self.assertEqual(r.status_code, 302)
        self.part.refresh_from_db()
        self.assertFalse(self.part.photo)
        e = JournalAction.objects.get(action=JournalAction.Action.MODIFICATION, cible=self.part)
        self.assertEqual(e.details, {"photo": "retirée"})
        from .journal import phrase
        self.assertEqual(phrase(e), "Compte modifié : photo retirée")

    def test_sans_cocher_la_photo_reste(self):
        self.part.photo = image()
        self.part.save()
        self.client.post(self.url(), self.donnees_modif(first_name="Nouria"))
        self.part.refresh_from_db()
        self.assertTrue(self.part.photo)
        e = JournalAction.objects.get(action=JournalAction.Action.MODIFICATION, cible=self.part)
        self.assertEqual(e.details, {"champs": ["first_name"]})
