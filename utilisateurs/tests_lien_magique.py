"""Tâche 17, partie 3 : connexion par lien magique."""
import re
from datetime import timedelta

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import lien_magique
from .models import JournalAction, LienConnexion, SessionActive, Utilisateur
from .securite import email_anonyme, enregistrer_echec

MDP = "Mdp-12345!"
A = JournalAction.Action
DEMANDE = reverse("utilisateurs:lien_demander")
SUJET = "Évenza : votre lien de connexion"


def sans_csrf(contenu):
    return re.sub(r'name="csrfmiddlewaretoken" value="[^"]+"', "", contenu.decode())


@override_settings(EVENZA_URL_PUBLIQUE="http://localhost:8000")
class LienMagiqueTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        mk = Utilisateur.objects.create_user
        cls.sara = mk("sara", "sara@ex.tn", MDP, role="PARTICIPANT", first_name="Sara")
        cls.admin = mk("admin", "admin@ex.tn", MDP, role="ADMIN")
        cls.prudent = mk("prudent", "prudent@ex.tn", MDP, role="PARTICIPANT", double_auth_active=True)
        cls.inactif = mk("inactif", "inactif@ex.tn", MDP, role="PARTICIPANT", is_active=False)

    def setUp(self):
        cache.clear()

    def demander(self, email):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(DEMANDE, {"email": email})

    def url_du_mail(self, message):
        return re.search(r"http://localhost:8000(/comptes/connexion/lien/[^\s\"<]+/)", message.body).group(1)

    def connecte(self):
        return "_auth_user_id" in self.client.session

    # ---------------------------------------------------------------- parcours normal
    def test_lien_depuis_la_page_de_connexion(self):
        r = self.client.get(reverse("utilisateurs:login"))
        self.assertContains(r, "Recevoir un lien de connexion par e-mail")
        self.assertContains(r, DEMANDE)

    def test_parcours_complet(self):
        r = self.demander("SARA@ex.tn")
        self.assertContains(r, "Si un compte existe avec cette adresse, vous allez recevoir un lien.")
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual(m.subject, SUJET)
        self.assertIn("Me connecter", m.alternatives[0][0])
        url = self.url_du_mail(m)
        lien = LienConnexion.objects.get()
        self.assertNotIn(lien.jeton_hache, url)                          # seul le haché est stocké
        self.assertEqual(len(lien.jeton_hache), 64)
        # l'aperçu (GET) ne consomme pas le lien
        r = self.client.get(url)
        self.assertContains(r, "Me connecter")
        self.assertContains(r, 'method="post"')
        self.assertFalse(self.connecte())
        self.client.get(url)
        lien.refresh_from_db()
        self.assertIsNone(lien.utilise_le)
        # le bouton connecte
        r = self.client.post(url)
        self.assertRedirects(r, reverse("core:dashboard"), fetch_redirect_response=False)
        self.assertTrue(self.connecte())
        self.assertEqual(SessionActive.objects.get().methode, "LIEN")
        e = JournalAction.objects.get(action=A.CONNEXION_LIEN)
        self.assertEqual((e.cible, e.details), (self.sara, {}))
        # usage unique
        self.client.logout()
        r = self.client.post(url)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(self.connecte())

    def test_lien_expire_apres_15_minutes(self):
        self.demander("sara@ex.tn")
        url = self.url_du_mail(mail.outbox[0])
        lien = LienConnexion.objects.get()
        self.assertAlmostEqual((lien.expire_le - lien.date_creation).total_seconds(), 900, delta=5)
        LienConnexion.objects.update(expire_le=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.post(url).status_code, 400)
        self.assertFalse(self.connecte())

    def test_lien_falsifie(self):
        self.demander("sara@ex.tn")
        url = self.url_du_mail(mail.outbox[0])
        r = self.client.post(url[:-3] + "xx/")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.get("/comptes/connexion/lien/n-importe-quoi/").status_code, 400)
        self.assertFalse(self.connecte())

    # ---------------------------------------------------------------- même réponse partout
    def test_reponse_identique_compte_existant_ou_non(self):
        reponses = [self.demander(e) for e in ("sara@ex.tn", "inconnu@ex.tn", "admin@ex.tn", "inactif@ex.tn")]
        self.assertEqual({r.status_code for r in reponses}, {200})
        self.assertEqual(len({sans_csrf(r.content) for r in reponses}), 1)

    def test_adresse_inconnue_aucun_email(self):
        self.demander("inconnu@ex.tn")
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(LienConnexion.objects.exists())

    # ---------------------------------------------------------------- comptes refusés
    def assert_explication_sans_lien(self):
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertIn("mot de passe", m.body)
        self.assertIn("Face ID", m.body)
        self.assertNotIn("/connexion/lien/", m.body)
        self.assertNotIn("/connexion/lien/", m.alternatives[0][0])
        self.assertFalse(LienConnexion.objects.exists())

    def test_administrateur_refuse(self):
        self.demander("admin@ex.tn")
        self.assert_explication_sans_lien()

    def test_double_auth_refusee(self):
        self.demander("prudent@ex.tn")
        self.assert_explication_sans_lien()

    def test_compte_inactif_refuse(self):
        self.demander("inactif@ex.tn")
        self.assert_explication_sans_lien()

    def test_compte_anonymise_refuse(self):
        Utilisateur.objects.filter(pk=self.sara.pk).update(email=email_anonyme(self.sara.pk))
        self.demander(email_anonyme(self.sara.pk))
        self.assertFalse(LienConnexion.objects.exists())

    def test_compte_bloque_refuse(self):
        for _ in range(5):
            enregistrer_echec(_Requete(), "sara")
        self.demander("sara@ex.tn")
        self.assert_explication_sans_lien()

    def test_compte_devenu_inutilisable_apres_l_envoi(self):
        self.demander("sara@ex.tn")
        url = self.url_du_mail(mail.outbox[0])
        Utilisateur.objects.filter(pk=self.sara.pk).update(double_auth_active=True)
        r = self.client.post(url)
        self.assertEqual(r.status_code, 403)
        self.assertFalse(self.connecte())

    # ---------------------------------------------------------------- limite
    def test_trois_demandes_par_heure(self):
        for _ in range(4):
            r = self.demander("sara@ex.tn")
            self.assertContains(r, lien_magique.MSG_ENVOYE)
        self.assertEqual(len(mail.outbox), 3)
        self.assertEqual(LienConnexion.objects.count(), 3)
        self.demander("autre@ex.tn")                          # la limite est par adresse
        self.assertEqual(len(mail.outbox), 3)

    def test_adresse_invalide(self):
        r = self.demander("pas-une-adresse")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(len(mail.outbox), 0)


class _Requete:
    META = {"REMOTE_ADDR": "127.0.0.1"}            # même adresse que le client de test (blocage IP + identifiant)
