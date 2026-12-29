"""Tâche 17, partie 1 : double authentification par code à 6 chiffres envoyé par e-mail."""
import re
import time
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import cles_acces, double_auth
from .models import CleAcces, CodeVerification, JournalAction, SessionActive, Utilisateur
from .securite import connexion_bloquee, doit_renforcer_connexion
from .tests_cles_acces import CRED_ID, credential

MDP = "Mdp-12345!"
A = JournalAction.Action
LOGIN = reverse("utilisateurs:login")
VERIF = reverse("utilisateurs:verification_deux_etapes")
SUJET = "Évenza : votre code de connexion"


def code_de(message):
    return re.search(r"\b(\d{6})\b", message.body).group(1)


@override_settings(EVENZA_URL_PUBLIQUE="http://localhost:8000", WEBAUTHN_RP_ID="localhost",
                   WEBAUTHN_ORIGINE="http://localhost:8000")
class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        mk = Utilisateur.objects.create_user
        cls.sara = mk("sara", "sara@ex.tn", MDP, role="PARTICIPANT", first_name="Sara", double_auth_active=True)
        cls.omar = mk("omar", "omar@ex.tn", MDP, role="PARTICIPANT")
        cls.admin = mk("admin", "admin@ex.tn", MDP, role="ADMIN")

    def setUp(self):
        cache.clear()

    def mot_de_passe(self, identifiant="sara", mdp=MDP, **extra):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(LOGIN, {"username": identifiant, "password": mdp, **extra})

    def saisir(self, code, **extra):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(VERIF, {"code": code, **extra})

    def connecte(self):
        return "_auth_user_id" in self.client.session


class EtapeCodeTests(Base):
    def test_mot_de_passe_correct_ne_connecte_pas_et_envoie_un_code(self):
        r = self.mot_de_passe()
        self.assertRedirects(r, VERIF, fetch_redirect_response=False)
        self.assertFalse(self.connecte())
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual(m.subject, SUJET)
        self.assertEqual(m.to, ["sara@ex.tn"])
        self.assertIn("10 minutes", m.body)
        self.assertIn("Si ce n'est pas vous, changez votre mot de passe", m.body)
        code = code_de(m)
        self.assertIn(code, m.alternatives[0][0])                         # version HTML
        stocke = CodeVerification.objects.get(utilisateur=self.sara)
        self.assertNotEqual(stocke.code_hache, code)                      # haché, jamais en clair
        self.assertNotIn(code, stocke.code_hache)
        self.assertEqual(len(stocke.code_hache), 64)

    def test_page_de_verification(self):
        self.mot_de_passe()
        r = self.client.get(VERIF)
        self.assertContains(r, "Vérification en deux étapes")
        self.assertContains(r, 'inputmode="numeric"')
        self.assertContains(r, 'autocomplete="one-time-code"')
        self.assertContains(r, "s…@ex.tn")                                 # adresse masquée
        self.assertContains(r, "Renvoyer le code")

    def test_bon_code_connecte_une_seule_fois(self):
        self.mot_de_passe()
        code = code_de(mail.outbox[0])
        r = self.saisir(f" {code[:3]} {code[3:]} ")                       # collage avec espaces accepté
        self.assertRedirects(r, reverse("core:dashboard"), fetch_redirect_response=False)
        self.assertTrue(self.connecte())
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.sara.pk)
        self.assertEqual(SessionActive.objects.get(utilisateur=self.sara).methode, "DOUBLE_AUTH")
        self.assertTrue(CodeVerification.objects.get(utilisateur=self.sara).utilise)
        self.assertNotIn(double_auth.SESSION_ATTENTE, self.client.session)
        # usage unique
        self.assertEqual(double_auth.verifier_code(self.sara, CodeVerification.Objet.CONNEXION, code)[0], "absent")

    def test_next_sur_conserve(self):
        self.mot_de_passe(next="/comptes/profil/")
        r = self.saisir(code_de(mail.outbox[0]))
        self.assertRedirects(r, "/comptes/profil/", fetch_redirect_response=False)

    def test_next_externe_ignore(self):
        self.mot_de_passe(next="https://pirate.example/")
        r = self.saisir(code_de(mail.outbox[0]))
        self.assertRedirects(r, reverse("core:dashboard"), fetch_redirect_response=False)

    def test_mauvais_code_journalise_sans_le_code(self):
        self.mot_de_passe()
        code = code_de(mail.outbox[0])
        faux = "000000" if code != "000000" else "111111"
        r = self.saisir(faux)
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, "Il vous reste 4 essais", status_code=400)
        self.assertFalse(self.connecte())
        e = JournalAction.objects.get(action=A.CODE_ECHOUE)
        self.assertEqual(e.cible, self.sara)
        self.assertEqual(e.details, {"objet": "connexion"})
        self.assertNotIn(faux, str(e.details))
        self.assertNotIn(code, str(e.details))

    def test_cinq_essais_puis_retour_a_la_connexion(self):
        self.mot_de_passe()
        code = code_de(mail.outbox[0])
        faux = "000000" if code != "000000" else "111111"
        for _ in range(4):
            self.assertEqual(self.saisir(faux).status_code, 400)
        r = self.saisir(faux)
        self.assertRedirects(r, LOGIN, fetch_redirect_response=False)
        self.assertNotIn(double_auth.SESSION_ATTENTE, self.client.session)
        self.assertFalse(self.connecte())
        # même le bon code ne sert plus
        self.assertRedirects(self.saisir(code), LOGIN, fetch_redirect_response=False)
        self.assertFalse(self.connecte())

    def test_les_echecs_comptent_dans_le_blocage(self):
        self.mot_de_passe()
        for _ in range(5):
            self.saisir("999999" if code_de(mail.outbox[0]) != "999999" else "888888")
        requete = SimpleNamespace(META={"REMOTE_ADDR": "127.0.0.1"})
        self.assertTrue(connexion_bloquee(requete, "sara"))
        r = self.mot_de_passe()
        self.assertEqual(r.status_code, 429)
        self.assertFalse(self.connecte())

    def test_code_expire(self):
        self.mot_de_passe()
        code = code_de(mail.outbox[0])
        CodeVerification.objects.update(expire_le=timezone.now() - timedelta(seconds=1))
        r = self.saisir(code)
        self.assertRedirects(r, LOGIN, fetch_redirect_response=False)
        self.assertFalse(self.connecte())

    def test_code_valable_dix_minutes(self):
        self.mot_de_passe()
        c = CodeVerification.objects.get()
        self.assertAlmostEqual((c.expire_le - c.date_creation).total_seconds(), 600, delta=5)

    def test_attente_expiree(self):
        self.mot_de_passe()
        session = self.client.session
        session[double_auth.SESSION_ATTENTE]["expire"] = time.time() - 1
        session.save()
        r = self.client.get(VERIF)
        self.assertRedirects(r, LOGIN, fetch_redirect_response=False)
        self.assertNotIn(double_auth.SESSION_ATTENTE, self.client.session)

    def test_sans_attente_la_page_renvoie_a_la_connexion(self):
        self.assertRedirects(self.client.get(VERIF), LOGIN, fetch_redirect_response=False)
        self.assertRedirects(self.saisir("123456"), LOGIN, fetch_redirect_response=False)

    def test_renvoyer_le_code_une_fois_par_minute(self):
        self.mot_de_passe()
        premier = code_de(mail.outbox[0])
        faux = "000000" if premier != "000000" else "111111"
        self.saisir(faux)                                                   # 1 essai utilisé
        r = self.saisir("", renvoyer="1")
        self.assertRedirects(r, VERIF, fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)                               # trop tôt : rien n'est envoyé
        session = self.client.session
        session[double_auth.SESSION_ATTENTE]["dernier_envoi"] = time.time() - 61
        session.save()
        self.saisir("", renvoyer="1")
        self.assertEqual(len(mail.outbox), 2)
        second = code_de(mail.outbox[1])
        self.assertEqual(double_auth.essais_restants(self.sara, CodeVerification.Objet.CONNEXION), 4)  # suivi
        if premier != second:                                               # l'ancien code ne fonctionne plus
            self.assertEqual(self.saisir(premier).status_code, 400)
        self.assertRedirects(self.saisir(second), reverse("core:dashboard"), fetch_redirect_response=False)

    def test_sans_double_auth_connexion_directe(self):
        r = self.mot_de_passe("omar")
        self.assertRedirects(r, reverse("core:dashboard"), fetch_redirect_response=False)
        self.assertTrue(self.connecte())
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(SessionActive.objects.get(utilisateur=self.omar).methode, "MOT_DE_PASSE")

    def test_mauvais_mot_de_passe_aucun_code(self):
        r = self.mot_de_passe(mdp="faux")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(CodeVerification.objects.exists())

    def test_face_id_ne_demande_pas_de_code(self):
        CleAcces.objects.create(utilisateur=self.sara, credential_id=CRED_ID, cle_publique=b"pk", compteur=5,
                                nom_appareil="iPhone de Sara")
        import json
        self.client.post(reverse("utilisateurs:cle_options_connexion"), "{}", content_type="application/json")
        with mock.patch.object(cles_acces, "verifier_reponse_connexion",
                               return_value=SimpleNamespace(new_sign_count=6)):
            r = self.client.post(reverse("utilisateurs:cle_verifier_connexion"),
                                 json.dumps({"credential": credential()}), content_type="application/json")
        self.assertTrue(r.json()["ok"])
        self.assertTrue(self.connecte())
        self.assertFalse(CodeVerification.objects.exists())
        self.assertEqual(SessionActive.objects.get(utilisateur=self.sara).methode, "FACE_ID")


class ActivationTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.omar)

    def activer(self):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse("utilisateurs:double_auth_activer"))

    def confirmer(self, code):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse("utilisateurs:double_auth_confirmer"), {"code": code})

    def test_tuile_activer(self):
        r = self.client.get(reverse("utilisateurs:profil") + "?onglet=securite")
        self.assertContains(r, "Double authentification")
        self.assertContains(r, reverse("utilisateurs:double_auth_activer"))

    def test_activation_par_code(self):
        r = self.activer()
        self.assertRedirects(r, reverse("utilisateurs:double_auth_confirmer"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("activation", mail.outbox[0].subject)
        self.omar.refresh_from_db()
        self.assertFalse(self.omar.double_auth_active)                     # pas avant le code
        r = self.confirmer(code_de(mail.outbox[0]))
        self.omar.refresh_from_db()
        self.assertTrue(self.omar.double_auth_active)
        e = JournalAction.objects.get(action=A.DOUBLE_AUTH_ACTIVEE)
        self.assertEqual((e.acteur, e.cible, e.details), (self.omar, self.omar, {}))

    def test_mauvais_code_d_activation(self):
        self.activer()
        code = code_de(mail.outbox[0])
        r = self.confirmer("000000" if code != "000000" else "111111")
        self.assertEqual(r.status_code, 400)
        self.omar.refresh_from_db()
        self.assertFalse(self.omar.double_auth_active)
        self.assertEqual(JournalAction.objects.get(action=A.CODE_ECHOUE).details, {"objet": "activation"})

    def test_activation_get_seulement_en_post(self):
        self.assertEqual(self.client.get(reverse("utilisateurs:double_auth_activer")).status_code, 405)

    def test_activation_sans_email_refusee(self):
        Utilisateur.objects.filter(pk=self.omar.pk).update(email="")
        self.activer()
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(CodeVerification.objects.exists())

    def test_activation_exige_d_etre_connecte(self):
        self.client.logout()
        r = self.client.post(reverse("utilisateurs:double_auth_activer"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(LOGIN, r["Location"])


class DesactivationTests(Base):
    URL = reverse("utilisateurs:double_auth_desactiver")

    def test_mot_de_passe_exige(self):
        self.client.force_login(self.sara)
        r = self.client.post(self.URL, {"mot_de_passe": "faux"})
        self.assertEqual(r.status_code, 400)
        self.sara.refresh_from_db()
        self.assertTrue(self.sara.double_auth_active)
        self.assertFalse(JournalAction.objects.filter(action=A.DOUBLE_AUTH_DESACTIVEE).exists())

    def test_desactivation(self):
        self.client.force_login(self.sara)
        self.client.post(self.URL, {"mot_de_passe": MDP})
        self.sara.refresh_from_db()
        self.assertFalse(self.sara.double_auth_active)
        e = JournalAction.objects.get(action=A.DOUBLE_AUTH_DESACTIVEE)
        self.assertNotIn(MDP, str(e.details))

    def test_admin_sans_cle_ne_peut_pas_desactiver(self):
        Utilisateur.objects.filter(pk=self.admin.pk).update(double_auth_active=True)
        self.client.force_login(self.admin)
        r = self.client.post(self.URL, {"mot_de_passe": MDP})
        self.assertRedirects(r, reverse("utilisateurs:profil") + "?onglet=securite", fetch_redirect_response=False)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.double_auth_active)
        page = self.client.get(reverse("utilisateurs:profil") + "?onglet=securite")
        self.assertContains(page, "tant que vous n&#x27;avez pas activé Face ID")

    def test_admin_avec_cle_peut_desactiver(self):
        Utilisateur.objects.filter(pk=self.admin.pk).update(double_auth_active=True)
        CleAcces.objects.create(utilisateur=self.admin, credential_id=b"cle-admin", cle_publique=b"pk",
                                nom_appareil="PC")
        self.client.force_login(self.admin)
        self.client.post(self.URL, {"mot_de_passe": MDP})
        self.admin.refresh_from_db()
        self.assertFalse(self.admin.double_auth_active)


class RenforcementAdminTests(Base):
    def test_regle(self):
        self.assertTrue(doit_renforcer_connexion(self.admin))
        self.assertFalse(doit_renforcer_connexion(self.omar))
        self.admin.double_auth_active = True
        self.assertFalse(doit_renforcer_connexion(self.admin))

    def test_admin_sans_protection_redirige_apres_connexion(self):
        self.mot_de_passe("admin")
        self.assertTrue(self.connecte())
        r = self.client.get(reverse("core:dashboard"))
        self.assertRedirects(r, reverse("utilisateurs:renforcer_connexion"), fetch_redirect_response=False)
        r = self.client.get(reverse("utilisateurs:renforcer_connexion"))
        self.assertContains(r, "Activer la double authentification")
        self.assertContains(r, "Activer Face ID")
        # les pages pour s'équiper restent accessibles
        self.assertEqual(self.client.get(reverse("utilisateurs:profil") + "?onglet=securite").status_code, 200)
        # une fois la double authentification activée, l'espace professionnel s'ouvre
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("utilisateurs:double_auth_activer"))
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("utilisateurs:double_auth_confirmer"), {"code": code_de(mail.outbox[-1])})
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 200)

    def test_admin_avec_cle_non_redirige(self):
        CleAcces.objects.create(utilisateur=self.admin, credential_id=b"cle-admin", cle_publique=b"pk",
                                nom_appareil="PC")
        self.mot_de_passe("admin")
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 200)

    def test_participant_jamais_redirige(self):
        self.mot_de_passe("omar")
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("utilisateurs:renforcer_connexion")).status_code, 302)
