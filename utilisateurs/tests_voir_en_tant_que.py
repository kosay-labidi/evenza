"""Tâche 27 : « Voir en tant que » (consultation en lecture seule)."""
import uuid
from datetime import timedelta
from unittest import mock

from django.db import transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.permissions import REFUS_AUTH_FORTE, peut_voir_en_tant_que, refus_voir_en_tant_que

from . import consultation
from .droits import CATALOGUE
from .emails import LECTURE_SEULE, envoyer
from .journal import phrase
from .models import JournalAction, SessionActive, Utilisateur

MDP = "Mdp-12345!"
R = Utilisateur.Role
A = JournalAction.Action
CODE = "utilisateurs.voir_en_tant_que"
PROFIL = reverse("utilisateurs:profil")
FIN = reverse("utilisateurs:consultation_fin")


def debut_url(compte):
    return reverse("utilisateurs:consultation_debut", args=[compte.pk])


class BaseConsultation(TestCase):
    @classmethod
    def setUpTestData(cls):
        mk = Utilisateur.objects.create_user
        cls.admin = mk("chef", "chef@ex.tn", MDP, role=R.ADMIN, first_name="Chef")
        cls.sara = mk("sara", "sara@ex.tn", MDP, role=R.PARTICIPANT, first_name="Sara", last_name="Ben Ali")
        cls.orga = mk("orga", "orga@ex.tn", MDP, role=R.ORGANISATEUR)

    def connecter(self, compte=None, methode=SessionActive.Methode.DOUBLE_AUTH):
        compte = compte or self.admin
        self.client.force_login(compte)
        cle = self.client.session.session_key
        SessionActive.objects.update_or_create(cle_session=cle, defaults={"utilisateur": compte, "methode": methode})

    def commencer(self, cible=None, motif="ASSISTANCE", precision=""):
        return self.client.post(debut_url(cible or self.sara),
                                {"motif": motif, "precision": precision, "etape": "confirmer"})


class ConditionsTests(BaseConsultation):
    def test_catalogue(self):
        d = CATALOGUE[CODE]
        self.assertEqual(d.plafond, {R.ADMIN})
        self.assertTrue(d.sensible)
        self.assertEqual(d.verrouille, {R.ADMIN})
        from .droits import codes_accordables, motif_refus_accord
        for compte in (self.orga, self.sara):                        # jamais accordable individuellement
            self.assertNotIn(d, codes_accordables(compte))
            self.assertIsNotNone(motif_refus_accord(self.admin, compte, CODE, timezone.now() + timedelta(days=1)))

    def test_formulaire_puis_confirmation(self):
        self.connecter()
        r = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.sara.pk]))
        self.assertContains(r, debut_url(self.sara))
        r = self.client.get(debut_url(self.sara))
        self.assertContains(r, "Motif de la consultation")
        r = self.client.post(debut_url(self.sara), {"motif": "VERIFICATION", "etape": "apercu"})
        self.assertContains(r, "Commencer la consultation")
        self.assertIsNone(self.client.session.get(consultation.SESSION_CLE))
        r = self.commencer(motif="VERIFICATION")
        self.assertRedirects(r, reverse("core:dashboard"), fetch_redirect_response=False)
        e = JournalAction.objects.get(action=A.CONSULTATION_DEBUT)
        self.assertEqual((e.acteur, e.cible, e.details["motif"], e.details["duree_max"]),
                         (self.admin, self.sara, "VERIFICATION", 15))

    def test_motif_obligatoire(self):
        self.connecter()
        self.assertEqual(self.client.post(debut_url(self.sara), {"etape": "confirmer"}).status_code, 400)
        r = self.client.post(debut_url(self.sara), {"motif": "AUTRE", "precision": " ", "etape": "confirmer"})
        self.assertEqual(r.status_code, 400)
        self.assertIsNone(self.client.session.get(consultation.SESSION_CLE))
        self.commencer(motif="AUTRE", precision="Ticket 42")
        e = JournalAction.objects.get(action=A.CONSULTATION_DEBUT)
        self.assertIn("autre (ticket 42)", phrase(e))

    def _refuse(self, cible, attendu=None):
        r = self.client.get(debut_url(cible))
        self.assertEqual(r.status_code, 403)
        if attendu:
            self.assertContains(r, attendu, status_code=403)
        self.assertEqual(self.commencer(cible).status_code, 403)
        self.assertIsNone(self.client.session.get(consultation.SESSION_CLE))

    def test_cibles_refusees(self):
        self.connecter()
        autre_admin = Utilisateur.objects.create_user("adm2", "adm2@ex.tn", MDP, role=R.ADMIN)
        staff = Utilisateur.objects.create_user("tech", "tech@ex.tn", MDP, role=R.PARTICIPANT, is_staff=True)
        inactif = Utilisateur.objects.create_user("inactif", "in@ex.tn", MDP, role=R.PARTICIPANT, is_active=False)
        for cible in (autre_admin, staff, inactif, self.admin):
            with self.subTest(cible=cible.username):
                self._refuse(cible)

    def test_cible_anonymisee(self):
        from .anonymisation import anonymiser
        with transaction.atomic():
            anonymiser(self.sara)
        self.sara.refresh_from_db()
        Utilisateur.objects.filter(pk=self.sara.pk).update(is_active=True)
        self.connecter()
        self._refuse(Utilisateur.objects.get(pk=self.sara.pk))

    def test_sans_double_auth_ni_face_id(self):
        self.connecter(methode=SessionActive.Methode.MOT_DE_PASSE)
        self._refuse(self.sara, "double authentification ou Face ID")
        r = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.sara.pk]))
        self.assertContains(r, debut_url(self.sara))              # bouton visible, la page explique quoi faire
        self.assertEqual(refus_voir_en_tant_que(self.admin, self.sara, self.client.session), REFUS_AUTH_FORTE)

    def test_face_id_accepte(self):
        self.connecter(methode=SessionActive.Methode.FACE_ID)
        self.assertTrue(peut_voir_en_tant_que(self.admin, self.sara, self.client.session))

    def test_organisateur_refuse(self):
        self.connecter(self.orga)
        self._refuse(self.sara)
        self.assertFalse(peut_voir_en_tant_que(self.orga, self.sara))

    def test_pas_imbrique(self):
        self.connecter()
        self.commencer()
        autre = Utilisateur.objects.create_user("lina", "lina@ex.tn", MDP, role=R.CLIENT)
        self.assertEqual(self.client.get(debut_url(autre)).status_code, 403)
        self.assertEqual(self.commencer(autre).status_code, 403)
        self.assertEqual(self.client.session[consultation.SESSION_CLE]["cible"], self.sara.pk)


class PendantConsultationTests(BaseConsultation):
    def setUp(self):
        self.connecter()
        self.commencer()

    def test_identite_substituee_et_bandeau(self):
        r = self.client.get(PROFIL)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["user"], self.sara)
        self.assertEqual(r.wsgi_request.utilisateur_reel, self.admin)
        self.assertContains(r, 'class="vt-bandeau"')
        self.assertContains(r, "Vous voyez Évenza en tant que <b>Sara Ben Ali</b> (participant)", html=False)
        self.assertContains(r, "reste <b data-vt-reste")
        self.assertContains(r, FIN)
        self.assertEqual(self.client.session[consultation.SESSION_CLE]["pages"], 1)

    def test_ecritures_refusees(self):
        for methode in ("post", "put", "delete", "patch"):
            with self.subTest(methode=methode):
                r = getattr(self.client, methode)(PROFIL, {"first_name": "Pirate"})
                self.assertEqual(r.status_code, 403)
                self.assertContains(r, "lecture seule", status_code=403)
        self.sara.refresh_from_db()
        self.assertEqual(self.sara.first_name, "Sara")

    def test_telechargements_bloques(self):
        bloques = (reverse("utilisateurs:carte_membre"), reverse("utilisateurs:donnees_telecharger"),
                   reverse("participants:billet", args=[uuid.uuid4()]),
                   reverse("participants:document_telecharger", args=[1]))
        for url in bloques:
            with self.subTest(url=url):
                r = self.client.get(url)
                self.assertEqual(r.status_code, 403)
                self.assertContains(r, "téléchargements de données personnelles", status_code=403)

    def test_aucun_email(self):
        jeton = LECTURE_SEULE.set(True)
        try:
            with self.captureOnCommitCallbacks(execute=True):
                envoi = envoyer("invitation", "x@ex.tn", {}, "Sujet")
        finally:
            LECTURE_SEULE.reset(jeton)
        self.assertIs(envoi.reussi, False)
        from django.core import mail
        self.assertEqual(len(mail.outbox), 0)

    def test_cible_inchangee(self):
        avant = Utilisateur.objects.get(pk=self.sara.pk).last_login
        sessions = SessionActive.objects.filter(utilisateur=self.sara).count()
        for _ in range(3):
            self.client.get(PROFIL)
        self.assertEqual(Utilisateur.objects.get(pk=self.sara.pk).last_login, avant)
        self.assertEqual(SessionActive.objects.filter(utilisateur=self.sara).count(), sessions)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.admin.pk)

    def test_retour_a_mon_compte(self):
        self.client.get(PROFIL)
        self.client.get(PROFIL)
        r = self.client.post(FIN)
        self.assertRedirects(r, reverse("utilisateurs:utilisateur_detail", args=[self.sara.pk]),
                             fetch_redirect_response=False)
        self.assertIsNone(self.client.session.get(consultation.SESSION_CLE))
        fin = JournalAction.objects.get(action=A.CONSULTATION_FIN)
        self.assertEqual((fin.acteur, fin.cible, fin.details["fin"], fin.details["pages"], fin.details["duree_min"]),
                         (self.admin, self.sara, "retour", 2, 1))
        r = self.client.get(PROFIL)
        self.assertEqual(r.context["user"], self.admin)
        self.assertNotContains(r, 'class="vt-bandeau"')

    def test_expiration_apres_15_minutes(self):
        plus_tard = timezone.now() + timedelta(minutes=15, seconds=1)
        with mock.patch("utilisateurs.consultation.timezone.now", return_value=plus_tard):
            r = self.client.get(PROFIL)
        self.assertRedirects(r, reverse("utilisateurs:utilisateur_detail", args=[self.sara.pk]),
                             fetch_redirect_response=False)
        self.assertIsNone(self.client.session.get(consultation.SESSION_CLE))
        fin = JournalAction.objects.get(action=A.CONSULTATION_FIN)
        self.assertEqual((fin.details["fin"], fin.details["duree_min"]), ("expiration", 15))

    def test_deconnexion_termine(self):
        self.client.post(reverse("utilisateurs:logout"))
        self.assertIsNone(self.client.session.get("_auth_user_id"))
        fin = JournalAction.objects.get(action=A.CONSULTATION_FIN)
        self.assertEqual((fin.acteur, fin.details["fin"]), (self.admin, "deconnexion"))
        self.assertFalse(JournalAction.objects.filter(acteur=self.sara).exists())       # rien au nom de la cible

    def test_centre_de_securite_de_la_cible(self):
        self.client.post(FIN)
        self.client.force_login(self.sara)
        r = self.client.get(PROFIL + "?onglet=securite")
        self.assertContains(r, "Un administrateur a consulté votre espace pour : demande d&#x27;assistance")
