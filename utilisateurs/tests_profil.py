"""Tâche 15 : nouvelle page « Mon profil » (bandeau, onglets, photo, mot de passe, validateur)."""
import io
import shutil
import tempfile

from django.contrib.auth.password_validation import validate_password
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from .models import JournalAction, Utilisateur
from .validateurs import MajusculeEtChiffreValidator

MDP = "Mdp-12345!"
URL = reverse("utilisateurs:profil")
URL_PHOTO = reverse("utilisateurs:profil_photo")
URL_MDP = reverse("utilisateurs:password_change")


def image(nom="photo.png", fmt="PNG"):
    from PIL import Image
    tampon = io.BytesIO()
    Image.new("RGB", (10, 10), "white").save(tampon, fmt)
    return SimpleUploadedFile(nom, tampon.getvalue(), content_type=f"image/{fmt.lower()}")


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.sara = Utilisateur.objects.create_user("sara", "sara@ex.tn", MDP, role="PARTICIPANT",
                                                   first_name="Sara", last_name="Zitouni")
        cls.autre = Utilisateur.objects.create_user("omar", "omar@ex.tn", MDP, role="CLIENT")

    def setUp(self):
        self.media = tempfile.mkdtemp()
        reglage = override_settings(MEDIA_ROOT=self.media)
        reglage.enable()
        self.addCleanup(reglage.disable)
        self.addCleanup(shutil.rmtree, self.media, True)
        self.client.force_login(self.sara)

    def msgs(self, r):
        return [str(m) for m in r.wsgi_request._messages]


class PageTests(Base):
    def test_bandeau_pour_chaque_role(self):
        mois = timezone.localtime(timezone.now()).strftime("%Y")
        for role in Utilisateur.Role.values:
            compte = Utilisateur.objects.create_user(f"u-{role.lower()}", f"{role.lower()}@ex.tn", MDP, role=role,
                                                     first_name="Nour", last_name="Ben")
            self.client.force_login(compte)
            r = self.client.get(URL)
            self.assertEqual(r.status_code, 200, role)
            # libellé échappé : « Agent d'accueil » (Tâche 16) contient une apostrophe
            self.assertContains(r, f'class="u-role u-role-{role.lower()}">{escape(compte.get_role_display())}</span>')
            self.assertContains(r, f"@{compte.username} · Membre depuis ")
            self.assertContains(r, mois)
            self.assertContains(r, '<h1 class="pf-nom">Nour Ben</h1>', html=False)
            self.assertContains(r, 'aria-label="Modifier la photo de profil"')

    def test_onglet_par_defaut_securite_et_valeur_inconnue(self):
        for demande, attendu in ((None, "informations"), ("securite", "securite"), ("donnees", "donnees"),
                                 ("<script>", "informations"), ("admin", "informations")):
            r = self.client.get(URL, {"onglet": demande} if demande else {})
            self.assertEqual(r.context["onglet"], attendu, demande)
            self.assertContains(r, f'id="pf-tab-{attendu}" href="?onglet={attendu}" aria-controls="pf-{attendu}" '
                                   f'data-onglet="{attendu}" aria-selected="true"')
            self.assertContains(r, 'aria-selected="true"', count=1)

    def test_contenu_des_trois_sections(self):
        r = self.client.get(URL)
        for texte in ("Enregistrer", "Mot de passe", "Jamais modifié", "Changer mon mot de passe",
                      "Un e-mail de confirmation vous sera envoyé.", "Au moins 8 caractères", "Au moins une majuscule",
                      "Au moins un chiffre", "Vos données personnelles seront effacées.",
                      reverse("utilisateurs:supprimer_mon_compte"), "JPG, PNG ou WebP, 2 Mo maximum",
                      'name="depuis" value="profil"'):
            self.assertContains(r, texte)
        self.assertNotContains(r, "Retirer la photo")             # pas de photo : pas de « Retirer »

    def test_date_du_dernier_changement_de_mot_de_passe(self):
        JournalAction.objects.create(cible=self.sara, action=JournalAction.Action.MOT_DE_PASSE_MODIFIE)
        self.assertContains(self.client.get(URL), "Modifié il y a ")


class PhotoTests(Base):
    def test_modifier_puis_retirer_sa_photo(self):
        r = self.client.post(URL_PHOTO, {"photo": image()})
        self.assertRedirects(r, URL, fetch_redirect_response=False)
        self.assertIn("Photo de profil mise à jour.", self.msgs(r))
        self.sara.refresh_from_db()
        self.assertTrue(self.sara.photo)
        self.assertContains(self.client.get(URL), "Retirer la photo")
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(URL_PHOTO, {"action": "retirer"})
        self.assertIn("Photo de profil retirée.", self.msgs(r))
        self.sara.refresh_from_db()
        self.assertFalse(self.sara.photo)
        self.assertEqual(JournalAction.objects.filter(cible=self.sara, action=JournalAction.Action.MODIFICATION,
                                                      details__champs=["photo"]).count(), 2)

    def test_seul_le_compte_connecte_est_modifie(self):
        self.client.post(URL_PHOTO, {"photo": image(), "pk": self.autre.pk, "username": "pirate",
                                     "role": "ADMIN", "first_name": "X"})
        self.autre.refresh_from_db()
        self.sara.refresh_from_db()
        self.assertFalse(self.autre.photo)
        self.assertEqual((self.sara.username, self.sara.role, self.sara.first_name), ("sara", "PARTICIPANT", "Sara"))

    def test_fichier_invalide_refuse(self):
        faux = SimpleUploadedFile("photo.png", b"pas une image", content_type="image/png")
        for fichier in (faux, image("photo.gif", "GIF")):
            r = self.client.post(URL_PHOTO, {"photo": fichier})
            self.assertRedirects(r, URL, fetch_redirect_response=False)
            self.assertTrue(self.msgs(r))
        r = self.client.post(URL_PHOTO, {})
        self.assertIn("Choisissez une image.", self.msgs(r))
        self.sara.refresh_from_db()
        self.assertFalse(self.sara.photo)

    def test_anonyme_et_get(self):
        self.client.logout()
        r = self.client.post(URL_PHOTO, {"photo": image()})
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("utilisateurs:login"), r.url)
        self.client.force_login(self.sara)
        self.assertEqual(self.client.get(URL_PHOTO).status_code, 405)


class MotDePasseTests(Base):
    def test_erreur_revient_sur_l_onglet_securite(self):
        r = self.client.post(URL_MDP, {"depuis": "profil", "old_password": "faux",
                                       "new_password1": "Nouveau-Secret-88", "new_password2": "Nouveau-Secret-88"})
        self.assertEqual(r.status_code, 200)
        self.assertTemplateUsed(r, "utilisateurs/profil.html")
        self.assertEqual(r.context["onglet"], "securite")
        self.assertTrue(r.context["form_mdp"].errors.get("old_password"))
        self.assertContains(r, "data-pf-form-mdp data-ouvert")
        self.assertContains(r, 'class="err"')
        self.assertEqual(r.context["form"].instance.pk, self.sara.pk)       # onglet Informations intact

    def test_sans_depuis_la_page_dediee_reste_utilisee(self):
        r = self.client.post(URL_MDP, {"old_password": "faux", "new_password1": "x", "new_password2": "x"})
        self.assertTemplateUsed(r, "utilisateurs/password_change_form.html")

    def test_succes_envoie_toujours_l_alerte(self):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(URL_MDP, {"depuis": "profil", "old_password": MDP,
                                           "new_password1": "Nouveau-Secret-88", "new_password2": "Nouveau-Secret-88"})
        self.assertRedirects(r, URL, fetch_redirect_response=False)
        self.assertEqual([m.to for m in mail.outbox], [["sara@ex.tn"]])

    def test_majuscule_et_chiffre_exiges(self):
        for mdp in ("nouveau-secret-88", "Nouveau-Secret-xx"):
            r = self.client.post(URL_MDP, {"depuis": "profil", "old_password": MDP,
                                           "new_password1": mdp, "new_password2": mdp})
            self.assertEqual(r.status_code, 200, mdp)
            self.assertTrue(r.context["form_mdp"].errors, mdp)


class ValidateurTests(TestCase):
    def test_refuse_sans_majuscule_ou_sans_chiffre(self):
        v = MajusculeEtChiffreValidator()
        for mdp, message in (("secretlong88", "une majuscule"), ("SecretLong", "un chiffre"),
                             ("secretlong", "une majuscule et un chiffre")):
            with self.assertRaisesMessage(ValidationError, message):
                v.validate(mdp)
        v.validate("SecretLong8")
        v.validate("Écrin2026")                                     # majuscule accentuée acceptée

    def test_branche_dans_auth_password_validators(self):
        with self.assertRaises(ValidationError):
            validate_password("tranquille-soiree-88")
        validate_password("Tranquille-Soiree-88")
