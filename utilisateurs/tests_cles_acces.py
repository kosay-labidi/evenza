"""Tâche 16 : connexion par Face ID (clés d'accès WebAuthn).

Les réponses de l'authentificateur sont simulées : les deux fonctions de vérification cryptographique
(``verifier_reponse_enregistrement`` et ``verifier_reponse_connexion``) sont remplacées. Tout le reste est réel :
défi en session à usage unique, expiration, compteur, règles de connexion, journal et e-mail."""
import json
import time
from types import SimpleNamespace
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from . import cles_acces
from .cles_acces import SESSION_CONNEXION, SESSION_ENREGISTREMENT, b64url
from .models import CleAcces, JournalAction, Utilisateur
from .securite import email_anonyme, enregistrer_echec

MDP = "Mdp-12345!"
CRED_ID = b"identifiant-de-cle-secret"
A = JournalAction.Action


def credential(raw=CRED_ID):
    return {"id": b64url(raw), "rawId": b64url(raw), "type": "public-key",
            "response": {"clientDataJSON": "e30", "transports": ["internal", "hybrid"]}}


@override_settings(EVENZA_URL_PUBLIQUE="http://localhost:8000", WEBAUTHN_RP_ID="localhost",
                   WEBAUTHN_ORIGINE="http://localhost:8000")
class ClesAccesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        mk = Utilisateur.objects.create_user
        cls.admin = mk("admin", "admin@ex.tn", MDP, role="ADMIN")
        cls.orga = mk("orga", "orga@ex.tn", MDP, role="ORGANISATEUR")
        cls.u = mk("sara", "sara@ex.tn", MDP, role="PARTICIPANT", first_name="Sara")
        cls.autre = mk("omar", "omar@ex.tn", MDP, role="PARTICIPANT")

    def setUp(self):
        cache.clear()                   # compteurs d'échecs (LocMemCache) remis à zéro

    # ---------------------------------------------------------------- utilitaires
    def post_json(self, nom, corps=None, client=None):
        return (client or self.client).post(reverse(nom), json.dumps(corps or {}), content_type="application/json")

    def enregistrer(self, nom="iPhone de Sara", sign_count=0, raw=CRED_ID):
        self.post_json("utilisateurs:cle_options_enregistrement")
        retour = SimpleNamespace(credential_id=raw, credential_public_key=b"cle-publique", sign_count=sign_count)
        with mock.patch.object(cles_acces, "verifier_reponse_enregistrement", return_value=retour):
            with self.captureOnCommitCallbacks(execute=True):
                return self.post_json("utilisateurs:cle_verifier_enregistrement",
                                      {"credential": credential(raw), "nom_appareil": nom})

    def cle(self, compte=None, compteur=5):
        return CleAcces.objects.create(utilisateur=compte or self.u, credential_id=CRED_ID, cle_publique=b"pk",
                                       compteur=compteur, nom_appareil="iPhone de Sara")

    def connecter(self, nouveau_compteur=6):
        r = self.post_json("utilisateurs:cle_options_connexion")
        self.assertEqual(r.status_code, 200)
        with mock.patch.object(cles_acces, "verifier_reponse_connexion",
                               return_value=SimpleNamespace(new_sign_count=nouveau_compteur)):
            return self.post_json("utilisateurs:cle_verifier_connexion", {"credential": credential()})

    # ---------------------------------------------------------------- enregistrement
    def test_options_enregistrement(self):
        self.client.force_login(self.u)
        r = self.post_json("utilisateurs:cle_options_enregistrement")
        options = r.json()["options"]
        self.assertEqual(options["rp"]["id"], "localhost")
        self.assertEqual(options["rp"]["name"], "Évenza")
        self.assertEqual(options["authenticatorSelection"]["userVerification"], "required")
        self.assertEqual(options["authenticatorSelection"]["residentKey"], "required")
        self.assertIn(SESSION_ENREGISTREMENT, self.client.session)

    def test_enregistrement_reussi_journal_et_email(self):
        self.client.force_login(self.u)
        r = self.enregistrer()
        self.assertEqual(r.status_code, 200, r.content)
        cle = CleAcces.objects.get(utilisateur=self.u)
        self.assertEqual((bytes(cle.credential_id), cle.nom_appareil, cle.transports),
                         (CRED_ID, "iPhone de Sara", ["internal", "hybrid"]))
        entree = JournalAction.objects.get(cible=self.u, action=A.CLE_AJOUTEE)
        self.assertEqual(entree.details, {"appareil": "iPhone de Sara"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, "Évenza : un nouvel appareil peut se connecter à votre compte")
        self.assertIn("/comptes/profil/", mail.outbox[0].body)
        self.assertNotIn(b64url(CRED_ID), mail.outbox[0].body)

    def test_enregistrement_reserve_au_compte_connecte(self):
        r = self.post_json("utilisateurs:cle_options_enregistrement")
        self.assertEqual(r.status_code, 302)                         # vers la page de connexion
        self.assertFalse(CleAcces.objects.exists())

    def test_defi_reutilise_refuse(self):
        self.client.force_login(self.u)
        self.enregistrer()
        retour = SimpleNamespace(credential_id=b"autre", credential_public_key=b"x", sign_count=0)
        with mock.patch.object(cles_acces, "verifier_reponse_enregistrement", return_value=retour):
            r = self.post_json("utilisateurs:cle_verifier_enregistrement", {"credential": credential(b"autre")})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["message"], cles_acces.MSG_DEFI_EXPIRE)
        self.assertEqual(CleAcces.objects.count(), 1)

    def test_defi_expire_refuse(self):
        self.client.force_login(self.u)
        self.post_json("utilisateurs:cle_options_enregistrement")
        session = self.client.session
        session[SESSION_ENREGISTREMENT]["expire"] = time.time() - 1
        session.save()
        with mock.patch.object(cles_acces, "verifier_reponse_enregistrement") as verif:
            r = self.post_json("utilisateurs:cle_verifier_enregistrement", {"credential": credential()})
        self.assertEqual(r.status_code, 400)
        verif.assert_not_called()

    def test_verification_echouee(self):
        self.client.force_login(self.u)
        self.post_json("utilisateurs:cle_options_enregistrement")
        with mock.patch.object(cles_acces, "verifier_reponse_enregistrement", side_effect=ValueError("signature")):
            r = self.post_json("utilisateurs:cle_verifier_enregistrement", {"credential": credential()})
        self.assertEqual(r.status_code, 400)
        self.assertNotIn("signature", r.json()["message"])            # jamais d'erreur technique brute
        self.assertFalse(CleAcces.objects.exists())

    # ---------------------------------------------------------------- connexion
    def test_connexion_reussie_met_a_jour_le_compteur(self):
        cle = self.cle(compteur=5)
        r = self.connecter(nouveau_compteur=6)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["redirection"], reverse("core:dashboard"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.u.pk)
        cle.refresh_from_db()
        self.assertEqual(cle.compteur, 6)
        self.assertIsNotNone(cle.derniere_utilisation)
        self.assertEqual(JournalAction.objects.get(action=A.CONNEXION_CLE).details, {"appareil": "iPhone de Sara"})
        self.assertNotIn(SESSION_CONNEXION, self.client.session)       # défi consommé

    def test_options_connexion_sans_identifiant(self):
        options = self.post_json("utilisateurs:cle_options_connexion").json()["options"]
        self.assertEqual(options["userVerification"], "required")
        self.assertEqual(options.get("allowCredentials", []), [])     # clé découvrable : aucun identifiant envoyé

    def test_compteur_qui_recule_refuse(self):
        cle = self.cle(compteur=10)
        r = self.connecter(nouveau_compteur=3)
        self.assertEqual(r.status_code, 403)
        self.assertNotIn("_auth_user_id", self.client.session)
        cle.refresh_from_db()
        self.assertEqual(cle.compteur, 10)

    def test_compteur_zero_permis(self):
        """Authentificateur sans compteur (0 → 0) : permis par la norme."""
        self.cle(compteur=0)
        self.assertEqual(self.connecter(nouveau_compteur=0).status_code, 200)

    def test_defi_de_connexion_reutilise_refuse(self):
        self.cle(compteur=1)
        self.connecter(nouveau_compteur=2)
        self.client.logout()
        with mock.patch.object(cles_acces, "verifier_reponse_connexion",
                               return_value=SimpleNamespace(new_sign_count=3)):
            r = self.post_json("utilisateurs:cle_verifier_connexion", {"credential": credential()})
        self.assertEqual(r.status_code, 400)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_compte_desactive_refuse(self):
        self.cle()
        Utilisateur.objects.filter(pk=self.u.pk).update(is_active=False)
        r = self.connecter()
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["message"], cles_acces.MSG_COMPTE_INACTIF)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_compte_anonymise_refuse(self):
        self.cle()
        Utilisateur.objects.filter(pk=self.u.pk).update(email=email_anonyme(self.u.pk))
        self.assertEqual(self.connecter().status_code, 403)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_cle_inconnue(self):
        r = self.connecter()
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["message"], cles_acces.MSG_CLE_INCONNUE)

    def test_blocage_apres_trop_d_echecs(self):
        self.cle()
        requete = SimpleNamespace(META={"REMOTE_ADDR": "127.0.0.1"})
        for _ in range(5):
            enregistrer_echec(requete, self.u.username)
        self.assertEqual(self.connecter().status_code, 429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_csrf_obligatoire(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(self.post_json("utilisateurs:cle_options_connexion", client=client).status_code, 403)
        self.assertEqual(self.post_json("utilisateurs:cle_verifier_connexion", client=client).status_code, 403)

    # ---------------------------------------------------------------- gestion des appareils
    def test_retrait_de_la_cle_d_un_autre_impossible(self):
        cle = self.cle(compte=self.autre)
        self.client.force_login(self.u)
        r = self.client.post(reverse("utilisateurs:cle_retirer", args=[cle.pk]), {"mot_de_passe": MDP})
        self.assertEqual(r.status_code, 404)
        r = self.client.post(reverse("utilisateurs:cle_renommer", args=[cle.pk]), {"nom_appareil": "pirate"})
        self.assertEqual(r.status_code, 404)
        cle.refresh_from_db()
        self.assertEqual(cle.nom_appareil, "iPhone de Sara")

    def test_retrait_demande_le_mot_de_passe(self):
        cle = self.cle()
        self.client.force_login(self.u)
        self.client.post(reverse("utilisateurs:cle_retirer", args=[cle.pk]), {"mot_de_passe": "faux"})
        self.assertTrue(CleAcces.objects.filter(pk=cle.pk).exists())
        self.client.post(reverse("utilisateurs:cle_retirer", args=[cle.pk]), {"mot_de_passe": MDP})
        self.assertFalse(CleAcces.objects.filter(pk=cle.pk).exists())
        self.assertEqual(JournalAction.objects.get(action=A.CLE_RETIREE).details, {"appareil": "iPhone de Sara"})

    def test_renommer(self):
        cle = self.cle()
        self.client.force_login(self.u)
        self.client.post(reverse("utilisateurs:cle_renommer", args=[cle.pk]), {"nom_appareil": "  Mon   iPad "})
        cle.refresh_from_db()
        self.assertEqual(cle.nom_appareil, "Mon iPad")

    def test_revocation_par_non_admin_refusee(self):
        self.cle()
        url = reverse("utilisateurs:utilisateur_revoquer_cles", args=[self.u.pk])
        for compte in (self.orga, self.autre, self.u):
            self.client.force_login(compte)
            self.assertEqual(self.client.post(url).status_code, 403, compte.role)
        self.assertEqual(CleAcces.objects.count(), 1)

    def test_revocation_par_admin(self):
        self.cle()
        self.client.force_login(self.admin)
        detail = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.u.pk]))
        self.assertContains(detail, "1 appareil enregistré")
        self.assertContains(detail, "Révoquer tous les appareils")
        self.client.post(reverse("utilisateurs:utilisateur_revoquer_cles", args=[self.u.pk]))
        self.assertFalse(CleAcces.objects.exists())
        entree = JournalAction.objects.get(action=A.CLES_REVOQUEES)
        self.assertEqual((entree.acteur, entree.cible, entree.details), (self.admin, self.u, {"nombre": 1}))

    def test_aucune_donnee_sensible_dans_le_journal(self):
        self.client.force_login(self.u)
        self.enregistrer()
        self.client.logout()
        cle = CleAcces.objects.get()
        CleAcces.objects.filter(pk=cle.pk).update(compteur=1)
        self.connecter(nouveau_compteur=2)
        self.client.force_login(self.admin)
        self.client.post(reverse("utilisateurs:utilisateur_revoquer_cles", args=[self.u.pk]))
        interdits = (b64url(CRED_ID), CRED_ID.decode(), "cle-publique", "biom")
        for entree in JournalAction.objects.filter(action__in=[A.CLE_AJOUTEE, A.CONNEXION_CLE, A.CLES_REVOQUEES]):
            texte = json.dumps(entree.details)
            for mot in interdits:
                self.assertNotIn(mot, texte)
        self.assertEqual(JournalAction.objects.filter(action__in=[A.CLE_AJOUTEE, A.CONNEXION_CLE,
                                                                  A.CLES_REVOQUEES]).count(), 3)

    # ---------------------------------------------------------------- interface
    def test_bouton_de_connexion_masque_par_defaut(self):
        r = self.client.get(reverse("utilisateurs:login"))
        self.assertContains(r, "Se connecter avec Face ID ou empreinte")
        self.assertContains(r, 'class="cx-cle" hidden data-cle-connexion')
        self.assertContains(r, 'name="password"')                     # le mot de passe reste disponible

    def test_profil_section_biometrique(self):
        self.cle()
        self.client.force_login(self.u)
        r = self.client.get(reverse("utilisateurs:profil") + "?onglet=securite")
        self.assertContains(r, "Connexion biométrique")
        self.assertContains(r, "Ajouter un appareil")          # Tâche 16 B : carte « + Ajouter un appareil »
        self.assertContains(r, "iPhone de Sara")
        self.assertNotContains(r, b64url(CRED_ID))

    def test_incitation_admin_et_comptable(self):
        compta = Utilisateur.objects.create_user("compta", "compta@ex.tn", MDP, role="COMPTABLE")
        for compte in (self.admin, compta):
            self.client.force_login(compte)
            self.assertContains(self.client.get(reverse("core:dashboard")), "Protégez votre compte avec Face ID")
        self.client.force_login(self.u)
        self.assertNotContains(self.client.get(reverse("core:dashboard")), "Protégez votre compte avec Face ID")
        self.cle(compte=self.admin)
        self.client.force_login(self.admin)
        self.assertNotContains(self.client.get(reverse("core:dashboard")), "Protégez votre compte avec Face ID")
