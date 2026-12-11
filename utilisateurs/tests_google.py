"""Tâche 17, partie 5 : « Continuer avec Google » (django-allauth).

Aucun accès réseau : le parcours OAuth réel d'allauth est suivi (bouton POST → redirection vers Google avec un
« state » → retour sur /accounts/google/login/callback/), seuls l'échange du code contre un jeton et la lecture
du profil Google sont simulés (``get_access_token_data`` et ``complete_login``)."""
from unittest import mock
from urllib.parse import parse_qs, urlparse

from allauth.socialaccount.models import SocialAccount
from allauth.socialaccount.providers.google.views import GoogleOAuth2Adapter
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from . import google
from .models import CleAcces, JournalAction, SessionActive, Utilisateur
from .securite import email_anonyme, enregistrer_echec
from .tests_double_auth import code_de

MDP = "Mdp-12345!"
A = JournalAction.Action
LOGIN = reverse("utilisateurs:login")
SECURITE = reverse("utilisateurs:profil") + "?onglet=securite"
CONFIG = {"google": {"APPS": [{"client_id": "id-client-de-test", "secret": "secret-de-test", "key": ""}],
                     "SCOPE": ["profile", "email"], "OAUTH_PKCE_ENABLED": True}}
SANS_CONFIG = {"google": {"APPS": [], "SCOPE": ["profile", "email"]}}


def profil_google(email="nour@gmail.com", sub="10001", verifie=True):
    return {"sub": sub, "email": email, "email_verified": verifie, "given_name": "Nour", "family_name": "Trabelsi",
            "name": "Nour Trabelsi"}


class _Requete:
    META = {"REMOTE_ADDR": "127.0.0.1"}


@override_settings(SOCIALACCOUNT_PROVIDERS=SANS_CONFIG)
class SansConfigurationTests(TestCase):
    def test_aucun_bouton_et_adresses_inactives(self):
        self.assertFalse(google.est_active())
        r = self.client.get(LOGIN)
        self.assertNotContains(r, "Continuer avec Google")
        self.assertNotContains(self.client.get(reverse("utilisateurs:register")), "Continuer avec Google")
        self.assertEqual(self.client.post(reverse("google_login")).status_code, 404)
        self.assertEqual(self.client.get(reverse("google_callback")).status_code, 404)

    def test_pas_de_tuile_google(self):
        u = Utilisateur.objects.create_user("sara", "sara@ex.tn", MDP, role="PARTICIPANT")
        self.client.force_login(u)
        self.assertNotContains(self.client.get(SECURITE), "Compte Google")


@override_settings(SOCIALACCOUNT_PROVIDERS=CONFIG)
class BaseGoogle(TestCase):
    """Comptes et parcours OAuth simulé, communs aux tests Google."""
    @classmethod
    def setUpTestData(cls):
        mk = Utilisateur.objects.create_user
        cls.sara = mk("sara", "sara@ex.tn", MDP, role="PARTICIPANT", first_name="Sara")
        cls.admin = mk("admin", "admin@ex.tn", MDP, role="ADMIN")

    def setUp(self):
        cache.clear()

    def flux(self, donnees, process="login", next_url=None):
        """Parcours OAuth complet, sans réseau."""
        corps = {"process": process}
        if next_url:
            corps["next"] = next_url
        depart = self.client.post(reverse("google_login"), corps)
        self.assertEqual(depart.status_code, 302)
        cible = urlparse(depart["Location"])
        self.assertEqual(cible.netloc, "accounts.google.com")
        etat = parse_qs(cible.query)["state"][0]

        def lire_profil(adaptateur, request, app, token, **kwargs):
            return adaptateur.get_provider().sociallogin_from_response(request, donnees)

        with mock.patch.object(GoogleOAuth2Adapter, "get_access_token_data",
                               return_value={"access_token": "jeton-de-test", "expires_in": 3600}), \
                mock.patch.object(GoogleOAuth2Adapter, "complete_login", lire_profil):
            return self.client.get(reverse("google_callback"), {"code": "code-de-test", "state": etat})

    def connecte(self):
        return self.client.session.get("_auth_user_id")

    def messages(self, r):
        return [str(m) for m in r.wsgi_request._messages]

    def associer(self, compte, uid="20002"):
        SocialAccount.objects.create(user=compte, provider="google", uid=uid)


@override_settings(SOCIALACCOUNT_PROVIDERS=CONFIG)
class GoogleTests(BaseGoogle):

    # ---------------------------------------------------------------- boutons
    def test_boutons(self):
        for url in (LOGIN, reverse("utilisateurs:register")):
            r = self.client.get(url)
            self.assertContains(r, "Continuer avec Google")
            self.assertContains(r, 'class="logo-google"')
            self.assertContains(r, reverse("google_login"))

    def test_uri_de_redirection(self):
        self.assertEqual(reverse("google_callback"), "/accounts/google/login/callback/")

    # ---------------------------------------------------------------- nouveau compte
    def test_nouveau_compte_participant_sans_mot_de_passe(self):
        r = self.flux(profil_google())
        self.assertRedirects(r, reverse("core:dashboard"), fetch_redirect_response=False)
        u = Utilisateur.objects.get(email="nour@gmail.com")
        self.assertEqual(int(self.connecte()), u.pk)
        self.assertEqual(u.role, "PARTICIPANT")
        self.assertFalse(u.has_usable_password())
        self.assertFalse(u.is_staff or u.is_superuser)
        self.assertEqual((u.first_name, u.last_name), ("Nour", "Trabelsi"))
        self.assertTrue(SocialAccount.objects.filter(user=u, provider="google", uid="10001").exists())
        self.assertEqual(SessionActive.objects.get(utilisateur=u).methode, "GOOGLE")
        actions = set(JournalAction.objects.filter(cible=u).values_list("action", flat=True))
        self.assertTrue({A.CREATION, A.GOOGLE_ASSOCIE, A.CONNEXION_GOOGLE} <= actions)
        for e in JournalAction.objects.filter(cible=u):
            self.assertNotIn("jeton", str(e.details))
            self.assertNotIn("10001", str(e.details))

    def test_adresse_non_verifiee_refusee(self):
        r = self.flux(profil_google(verifie=False))
        self.assertRedirects(r, LOGIN, fetch_redirect_response=False)
        self.assertFalse(self.connecte())
        self.assertFalse(Utilisateur.objects.filter(email="nour@gmail.com").exists())
        self.assertIn(google.MSG_NON_VERIFIEE, self.messages(r))

    def test_compte_existant_jamais_connecte_automatiquement(self):
        r = self.flux(profil_google(email="SARA@ex.tn"))
        self.assertRedirects(r, LOGIN, fetch_redirect_response=False)
        self.assertFalse(self.connecte())
        self.assertFalse(SocialAccount.objects.exists())
        self.assertIn("Un compte existe déjà avec cette adresse. Connectez-vous avec votre mot de passe, puis "
                      "associez Google depuis Mon profil › Sécurité.", self.messages(r))

    # ---------------------------------------------------------------- compte associé

    def test_connexion_d_un_compte_associe(self):
        self.associer(self.sara)
        r = self.flux(profil_google(email="sara.perso@gmail.com", sub="20002"))
        self.assertRedirects(r, reverse("core:dashboard"), fetch_redirect_response=False)
        self.assertEqual(int(self.connecte()), self.sara.pk)
        self.assertTrue(JournalAction.objects.filter(cible=self.sara, action=A.CONNEXION_GOOGLE).exists())

    def test_next_conserve(self):
        self.associer(self.sara)
        r = self.flux(profil_google(sub="20002"), next_url="/comptes/profil/")
        self.assertRedirects(r, "/comptes/profil/", fetch_redirect_response=False)

    def test_compte_inactif_anonymise_admin_bloque_refuses(self):
        self.associer(self.admin, uid="30003")
        r = self.flux(profil_google(sub="30003"))
        self.assertFalse(self.connecte())
        self.assertIn(google.MSG_ADMIN, self.messages(r))

        self.associer(self.sara)
        for _ in range(5):
            enregistrer_echec(_Requete(), "sara")
        r = self.flux(profil_google(sub="20002"))
        self.assertFalse(self.connecte())
        self.assertIn(google.MSG_BLOQUE, self.messages(r))
        cache.clear()

        Utilisateur.objects.filter(pk=self.sara.pk).update(is_active=False)
        self.flux(profil_google(sub="20002"))
        self.assertFalse(self.connecte())

        Utilisateur.objects.filter(pk=self.sara.pk).update(is_active=True, email=email_anonyme(self.sara.pk))
        self.flux(profil_google(sub="20002"))
        self.assertFalse(self.connecte())
        self.assertFalse(JournalAction.objects.filter(action=A.CONNEXION_GOOGLE).exists())

    def test_annulation_chez_google(self):
        depart = self.client.post(reverse("google_login"), {"process": "login"})
        etat = parse_qs(urlparse(depart["Location"]).query)["state"][0]
        r = self.client.get(reverse("google_callback"), {"error": "access_denied", "state": etat})
        self.assertRedirects(r, LOGIN, fetch_redirect_response=False)
        self.assertFalse(self.connecte())

    def test_depart_seulement_en_post(self):
        r = self.client.get(reverse("google_login"))
        self.assertNotEqual(r.status_code, 302)                        # pas de départ vers Google sur un simple GET

    # ---------------------------------------------------------------- association et dissociation (Mon profil)
    def test_associer_depuis_le_profil(self):
        self.client.force_login(self.sara)
        page = self.client.get(SECURITE)
        self.assertContains(page, "Compte Google")
        self.assertContains(page, "Non associé")
        r = self.flux(profil_google(email="sara.perso@gmail.com", sub="20002"), process="connect",
                      next_url=SECURITE)
        self.assertEqual(r.status_code, 302)
        self.assertTrue(SocialAccount.objects.filter(user=self.sara, uid="20002").exists())
        self.assertTrue(JournalAction.objects.filter(cible=self.sara, action=A.GOOGLE_ASSOCIE).exists())
        self.assertContains(self.client.get(SECURITE), "Associé")

    def test_associer_un_compte_google_deja_pris(self):
        autre = Utilisateur.objects.create_user("omar", "omar@ex.tn", MDP, role="PARTICIPANT")
        self.associer(autre, uid="20002")
        self.client.force_login(self.sara)
        r = self.flux(profil_google(sub="20002"), process="connect")
        self.assertIn(google.MSG_DEJA_AUTRE, self.messages(r))
        self.assertFalse(SocialAccount.objects.filter(user=self.sara).exists())

    def test_admin_ne_peut_pas_associer(self):
        CleAcces.objects.create(utilisateur=self.admin, credential_id=b"cle-admin", cle_publique=b"pk",
                                nom_appareil="PC")
        self.client.force_login(self.admin)
        r = self.flux(profil_google(email="admin.perso@gmail.com"), process="connect")
        self.assertIn(google.MSG_ADMIN, self.messages(r))
        self.assertFalse(SocialAccount.objects.exists())

    def test_dissocier(self):
        self.associer(self.sara)
        self.client.force_login(self.sara)
        r = self.client.post(reverse("utilisateurs:google_dissocier"))
        self.assertRedirects(r, SECURITE, fetch_redirect_response=False)
        self.assertFalse(SocialAccount.objects.exists())
        self.assertTrue(JournalAction.objects.filter(cible=self.sara, action=A.GOOGLE_DISSOCIE).exists())

    def test_dissociation_refusee_sans_mot_de_passe_ni_cle(self):
        self.associer(self.sara)
        Utilisateur.objects.filter(pk=self.sara.pk).update(password="!inutilisable")
        self.sara.refresh_from_db()
        self.client.force_login(self.sara)
        self.assertNotContains(self.client.get(SECURITE), reverse("utilisateurs:google_dissocier"))
        self.client.post(reverse("utilisateurs:google_dissocier"))
        self.assertTrue(SocialAccount.objects.exists())
        self.assertFalse(JournalAction.objects.filter(action=A.GOOGLE_DISSOCIE).exists())
        # avec une clé Face ID, c'est permis
        CleAcces.objects.create(utilisateur=self.sara, credential_id=b"cle-sara", cle_publique=b"pk",
                                nom_appareil="iPhone")
        self.client.post(reverse("utilisateurs:google_dissocier"))
        self.assertFalse(SocialAccount.objects.exists())

    def test_dissocier_seulement_en_post(self):
        self.client.force_login(self.sara)
        self.assertEqual(self.client.get(reverse("utilisateurs:google_dissocier")).status_code, 405)


@override_settings(SOCIALACCOUNT_PROVIDERS=CONFIG)
class GoogleDoubleAuthTests(BaseGoogle):
    """Double authentification active : après Google, le code à 6 chiffres est exigé comme après le mot de passe.
    Seul Face ID en est dispensé (voir tests_double_auth.EtapeCodeTests.test_face_id_ne_demande_pas_de_code)."""
    VERIF = reverse("utilisateurs:verification_deux_etapes")

    def setUp(self):
        super().setUp()
        Utilisateur.objects.filter(pk=self.sara.pk).update(double_auth_active=True)
        self.associer(self.sara)

    def flux_avec_code(self, **kwargs):
        with self.captureOnCommitCallbacks(execute=True):
            return self.flux(profil_google(sub="20002"), **kwargs)

    def saisir(self, code):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(self.VERIF, {"code": code})

    def test_google_ne_connecte_pas_sans_le_code(self):
        r = self.flux_avec_code()
        self.assertRedirects(r, self.VERIF, fetch_redirect_response=False)
        self.assertFalse(self.connecte())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, "Évenza : votre code de connexion")
        self.assertFalse(JournalAction.objects.filter(action=A.CONNEXION_GOOGLE).exists())   # pas encore
        self.assertFalse(SessionActive.objects.exists())
        # les autres pages restent fermées
        r = self.client.get(reverse("core:dashboard"))
        self.assertEqual(r.status_code, 302)
        self.assertFalse(self.connecte())

    def test_bon_code_apres_google(self):
        self.flux_avec_code(next_url="/comptes/profil/")
        r = self.saisir(code_de(mail.outbox[0]))
        self.assertRedirects(r, "/comptes/profil/", fetch_redirect_response=False)
        self.assertEqual(int(self.connecte()), self.sara.pk)
        self.assertEqual(SessionActive.objects.get(utilisateur=self.sara).methode, "GOOGLE_CODE")
        e = JournalAction.objects.get(action=A.CONNEXION_GOOGLE)
        self.assertEqual((e.cible, e.details), (self.sara, {}))

    def test_codes_faux_apres_google(self):
        self.flux_avec_code()
        code = code_de(mail.outbox[0])
        faux = "000000" if code != "000000" else "111111"
        for _ in range(4):
            self.assertEqual(self.saisir(faux).status_code, 400)
        self.assertRedirects(self.saisir(faux), LOGIN, fetch_redirect_response=False)
        self.assertFalse(self.connecte())
        self.assertEqual(JournalAction.objects.filter(action=A.CODE_ECHOUE).count(), 5)
        self.assertFalse(JournalAction.objects.filter(action=A.CONNEXION_GOOGLE).exists())

    def test_sans_double_auth_google_connecte_directement(self):
        Utilisateur.objects.filter(pk=self.sara.pk).update(double_auth_active=False)
        r = self.flux(profil_google(sub="20002"))
        self.assertRedirects(r, reverse("core:dashboard"), fetch_redirect_response=False)
        self.assertTrue(self.connecte())
        self.assertEqual(SessionActive.objects.get().methode, "GOOGLE")
