"""Tâche 17, partie 2 : sessions actives."""
import time
from datetime import timedelta

from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from . import sessions_actives
from .models import JournalAction, SessionActive, Utilisateur

MDP = "Mdp-12345!"
NOUVEAU = "Nouveau-mdp-678!"
A = JournalAction.Action
LOGIN = reverse("utilisateurs:login")
PROFIL = reverse("utilisateurs:profil") + "?onglet=securite"
UA_CHROME_WIN = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                 "Chrome/124.0 Safari/537.36")
UA_SAFARI_IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                    "Version/17.4 Mobile/15E148 Safari/604.1")


class DescriptionTests(TestCase):
    def test_appareil(self):
        d = sessions_actives.decrire_appareil
        self.assertEqual(d(UA_CHROME_WIN), "Chrome sur Windows")
        self.assertEqual(d(UA_SAFARI_IPHONE), "Safari sur iPhone")
        self.assertEqual(d("Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4; rv:125.0) Gecko/20100101 Firefox/125.0"),
                         "Firefox sur Mac")
        self.assertEqual(d("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 "
                           "Safari/537.36 Edg/124.0"), "Edge sur Windows")
        self.assertEqual(d("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/124.0 Mobile "
                           "Safari/537.36"), "Chrome sur Android")
        self.assertEqual(d(""), "Appareil inconnu")
        self.assertEqual(sessions_actives.type_appareil("Safari sur iPhone"), "telephone")
        self.assertEqual(sessions_actives.type_appareil("Chrome sur Windows"), "ordinateur")

    def test_ip_masquee(self):
        m = sessions_actives.masquer_ip
        self.assertEqual(m("196.203.45.12"), "196.203.x.x")
        self.assertEqual(m("2001:db8:85a3::8a2e:370:7334"), "2001:db8:…")
        self.assertEqual(m("pas une ip"), "")
        self.assertEqual(m(None), "")


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.sara = Utilisateur.objects.create_user("sara", "sara@ex.tn", MDP, role="PARTICIPANT")
        cls.omar = Utilisateur.objects.create_user("omar", "omar@ex.tn", MDP, role="PARTICIPANT")

    def setUp(self):
        cache.clear()

    def navigateur(self, identifiant="sara", ua=UA_CHROME_WIN, ip="196.203.45.12"):
        c = Client(HTTP_USER_AGENT=ua, REMOTE_ADDR=ip)
        r = c.post(LOGIN, {"username": identifiant, "password": MDP})
        self.assertEqual(r.status_code, 302)
        return c

    def connecte(self, client):
        return client.get(reverse("core:dashboard")).status_code == 200


class CycleDeVieTests(Base):
    def test_connexion_cree_la_ligne(self):
        c = self.navigateur()
        s = SessionActive.objects.get(utilisateur=self.sara)
        self.assertEqual(s.cle_session, c.session.session_key)
        self.assertEqual(s.appareil, "Chrome sur Windows")
        self.assertEqual(s.ip_masquee, "196.203.x.x")
        self.assertEqual(s.methode, "MOT_DE_PASSE")
        self.assertFalse(SessionActive.objects.filter(ip_masquee__contains="45.12").exists())

    def test_deconnexion_supprime_la_ligne(self):
        c = self.navigateur()
        c.post(reverse("utilisateurs:logout"))
        self.assertFalse(SessionActive.objects.exists())

    def test_bloc_sessions_actives(self):
        c = self.navigateur()
        self.navigateur(ua=UA_SAFARI_IPHONE, ip="41.230.1.2")
        r = c.get(PROFIL)
        self.assertContains(r, "Sessions actives")
        self.assertContains(r, "Chrome sur Windows")
        self.assertContains(r, "Safari sur iPhone")
        self.assertContains(r, "41.230.x.x")
        self.assertContains(r, "Mot de passe")
        self.assertContains(r, "Cette session", count=1)
        self.assertContains(r, "Déconnecter toutes les autres sessions")
        self.assertContains(r, "actif il y a")

    def test_activite_mise_a_jour_au_plus_toutes_les_5_minutes(self):
        c = self.navigateur()
        s = SessionActive.objects.get()
        ancienne = timezone.now() - timedelta(hours=1)
        SessionActive.objects.filter(pk=s.pk).update(derniere_activite=ancienne)
        c.get(reverse("core:dashboard"))                                # moins de 5 min : rien n'est écrit
        s.refresh_from_db()
        self.assertEqual(s.derniere_activite, ancienne)
        session = c.session
        session[sessions_actives.SESSION_ACTIVITE] = time.time() - 301
        session.save()
        c.get(reverse("core:dashboard"))
        s.refresh_from_db()
        self.assertGreater(s.derniere_activite, ancienne)

    def test_session_anterieure_ajoutee_a_la_liste(self):
        self.client.force_login(self.sara)                              # sans ligne (avant la fonctionnalité)
        SessionActive.objects.all().delete()
        session = self.client.session
        session[sessions_actives.SESSION_ACTIVITE] = 0
        session.save()
        self.client.get(reverse("core:dashboard"))
        self.assertEqual(SessionActive.objects.get().cle_session, self.client.session.session_key)


class FermetureTests(Base):
    def test_fermer_une_autre_session(self):
        a = self.navigateur()
        b = self.navigateur(ua=UA_SAFARI_IPHONE)
        cle_b = b.session.session_key
        autre = SessionActive.objects.get(cle_session=cle_b)
        r = a.post(reverse("utilisateurs:session_fermer", args=[autre.pk]))
        self.assertRedirects(r, reverse("utilisateurs:profil") + "?onglet=securite#sessions",
                             fetch_redirect_response=False)
        self.assertFalse(SessionActive.objects.filter(pk=autre.pk).exists())
        self.assertFalse(Session.objects.filter(session_key=cle_b).exists())
        r = b.get(reverse("core:dashboard"))                            # l'appareil fermé revient à la connexion
        self.assertEqual(r.status_code, 302)
        self.assertIn(LOGIN, r["Location"])
        self.assertTrue(self.connecte(a))
        e = JournalAction.objects.get(action=A.SESSION_FERMEE)
        self.assertEqual(e.details, {"appareil": "Safari sur iPhone"})

    def test_session_d_un_autre_compte_introuvable(self):
        a = self.navigateur()
        self.navigateur("omar")
        session_omar = SessionActive.objects.get(utilisateur=self.omar)
        r = a.post(reverse("utilisateurs:session_fermer", args=[session_omar.pk]))
        self.assertEqual(r.status_code, 404)
        self.assertTrue(SessionActive.objects.filter(pk=session_omar.pk).exists())

    def test_session_courante_non_fermee_par_ce_bouton(self):
        a = self.navigateur()
        courante = SessionActive.objects.get()
        a.post(reverse("utilisateurs:session_fermer", args=[courante.pk]))
        self.assertTrue(self.connecte(a))

    def test_fermer_seulement_en_post(self):
        a = self.navigateur()
        courante = SessionActive.objects.get()
        self.assertEqual(a.get(reverse("utilisateurs:session_fermer", args=[courante.pk])).status_code, 405)

    def test_fermer_toutes_les_autres(self):
        a = self.navigateur()
        b = self.navigateur(ua=UA_SAFARI_IPHONE)
        c = self.navigateur(ip="10.0.0.1")
        omar = self.navigateur("omar")
        a.post(reverse("utilisateurs:sessions_fermer_autres"))
        self.assertTrue(self.connecte(a))
        self.assertFalse(self.connecte(b))
        self.assertFalse(self.connecte(c))
        self.assertTrue(self.connecte(omar))                            # les autres comptes ne bougent pas
        self.assertEqual(SessionActive.objects.filter(utilisateur=self.sara).count(), 1)
        self.assertEqual(JournalAction.objects.get(action=A.SESSIONS_FERMEES).details, {"nombre": 2})

    def test_changement_de_mot_de_passe_ferme_les_autres(self):
        a = self.navigateur()
        b = self.navigateur(ua=UA_SAFARI_IPHONE)
        r = a.post(reverse("utilisateurs:password_change"),
                   {"old_password": MDP, "new_password1": NOUVEAU, "new_password2": NOUVEAU})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(self.connecte(a))                               # la session courante reste ouverte
        self.assertFalse(self.connecte(b))
        restante = SessionActive.objects.get(utilisateur=self.sara)
        self.assertEqual(restante.cle_session, a.session.session_key)   # sa ligne suit la nouvelle clé
        e = JournalAction.objects.get(action=A.SESSIONS_FERMEES)
        self.assertEqual(e.details, {"nombre": 1, "origine": "mot_de_passe"})
        self.assertNotIn(NOUVEAU, str(e.details))
