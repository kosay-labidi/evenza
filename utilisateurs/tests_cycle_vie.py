"""Tâche 25 : cycle de vie des comptes (inactivité, invitations expirées). Dates contrôlées, aucun sleep."""
from datetime import datetime, timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.management import call_command
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import cycle_vie
from .cycle_vie import JetonInvitation, jeton_invitation, jeton_lien_mot_de_passe
from .invitations import envoyer_invitation, lien_activation
from .models import JournalAction, Utilisateur
from .securite import email_anonyme

MDP = "Mdp-12345!"
R = Utilisateur.Role
A = JournalAction.Action


def il_y_a(jours):
    return timezone.now() - timedelta(days=jours)


@override_settings(EVENZA_INACTIVITE_JOURS=365, EVENZA_INACTIVITE_PREAVIS_JOURS=14,
                   EVENZA_INVITATION_VALIDITE_JOURS=14, EVENZA_URL_PUBLIQUE="http://localhost:8000")
class Base(TestCase):
    def compte(self, nom, derniere=360, role=R.PARTICIPANT, mdp=MDP, **kw):
        u = Utilisateur.objects.create_user(nom, f"{nom}@ex.tn", mdp, role=role, **kw)
        Utilisateur.objects.filter(pk=u.pk).update(date_joined=il_y_a(800),
                                                   last_login=il_y_a(derniere) if derniere is not None else None)
        u.refresh_from_db()
        return u

    def executer(self, decalage=0, **kw):
        with self.captureOnCommitCallbacks(execute=True):
            return cycle_vie.executer(maintenant=timezone.now() + timedelta(days=decalage), **kw)


class InactiviteTests(Base):
    def setUp(self):
        self.dormeur = self.compte("dormeur")                       # 360 jours : dans la fenêtre de préavis
        self.recent = self.compte("recent", derniere=30)

    def test_preavis_une_seule_fois(self):
        bilan = self.executer()
        self.assertEqual([c.pk for c, _ in bilan.preavis], [self.dormeur.pk])
        self.dormeur.refresh_from_db()
        self.assertIsNotNone(self.dormeur.preavis_inactivite_le)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, "Évenza : votre compte va être désactivé")
        self.assertIn("http://localhost:8000/", mail.outbox[0].body)
        e = JournalAction.objects.get(action=A.PREAVIS_INACTIVITE)
        self.assertIsNone(e.acteur)
        bilan = self.executer(decalage=3)                           # idempotent : aucun second préavis
        self.assertEqual((bilan.preavis, bilan.desactives), ([], []))
        self.assertEqual(len(mail.outbox), 1)

    def test_desactivation_seulement_apres_le_preavis(self):
        self.executer()
        self.assertEqual(self.executer(decalage=13).desactives, [])
        bilan = self.executer(decalage=14)
        self.assertEqual([c.pk for c in bilan.desactives], [self.dormeur.pk])
        self.dormeur.refresh_from_db()
        self.assertFalse(self.dormeur.is_active)
        e = JournalAction.objects.get(action=A.DESACTIVATION)
        self.assertIsNone(e.acteur)
        self.assertEqual(e.details, {"motif": "inactivite"})
        self.assertEqual(mail.outbox[-1].subject, "Évenza : votre compte a été désactivé")
        self.assertEqual(self.executer(decalage=15).desactives, [])  # idempotent
        self.assertTrue(Utilisateur.objects.get(pk=self.recent.pk).is_active)

    def test_jamais_de_desactivation_sans_preavis(self):
        Utilisateur.objects.filter(pk=self.dormeur.pk).update(last_login=il_y_a(500))
        bilan = self.executer()
        self.assertEqual(bilan.desactives, [])                      # prévenu d'abord, même très inactif
        self.assertEqual(len(bilan.preavis), 1)
        self.assertEqual(bilan.preavis[0][1].date(), (timezone.now() + timedelta(days=14)).date())

    def test_se_connecter_annule(self):
        self.executer()
        self.dormeur.refresh_from_db()                               # comme à la connexion : compte relu en base
        self.client.force_login(self.dormeur)                        # signal user_logged_in
        self.dormeur.refresh_from_db()
        self.assertIsNone(self.dormeur.preavis_inactivite_le)
        self.assertEqual(self.executer(decalage=14).desactives, [])
        self.assertTrue(Utilisateur.objects.get(pk=self.dormeur.pk).is_active)

    def test_exclusions(self):
        exclus = [self.compte("admin", role=R.ADMIN), self.compte("staff", is_staff=True),
                  self.compte("su", is_superuser=True), self.compte("off", is_active=False),
                  self.compte("invite", derniere=None, mdp=None)]
        anonyme = self.compte("anon")
        Utilisateur.objects.filter(pk=anonyme.pk).update(email=email_anonyme(anonyme.pk))
        exclus.append(anonyme)
        bilan = self.executer()
        self.assertEqual([c.pk for c, _ in bilan.preavis], [self.dormeur.pk])
        for c in exclus:
            self.assertIsNone(Utilisateur.objects.get(pk=c.pk).preavis_inactivite_le, c.username)

    def test_simulation_n_ecrit_rien(self):
        avant = JournalAction.objects.count()
        bilan = self.executer(simulation=True)
        self.assertEqual(len(bilan.preavis), 1)
        self.assertIsNone(Utilisateur.objects.get(pk=self.dormeur.pk).preavis_inactivite_le)
        self.assertEqual((len(mail.outbox), JournalAction.objects.count()), (0, avant))

    def test_commande(self):
        sortie = StringIO()
        call_command("cycle_vie_comptes", "--simulation", "--verbosite", "2", stdout=sortie)
        self.assertIn("[simulation]", sortie.getvalue())
        self.assertIn("préavis   : dormeur", sortie.getvalue())
        self.assertIsNone(Utilisateur.objects.get(pk=self.dormeur.pk).preavis_inactivite_le)
        sortie = StringIO()
        with self.captureOnCommitCallbacks(execute=True):
            call_command("cycle_vie_comptes", stdout=sortie)
        self.assertIn("1 compte prévenu, 0 compte désactivé", sortie.getvalue())
        call_command("cycle_vie_comptes", stdout=(sortie := StringIO()))
        self.assertIn("0 compte prévenu", sortie.getvalue())

    def test_echec_d_envoi_sans_consequence(self):
        with mock.patch("django.core.mail.EmailMultiAlternatives.send", side_effect=OSError("SMTP")):
            self.executer()
            self.executer(decalage=14)
        self.assertFalse(Utilisateur.objects.get(pk=self.dormeur.pk).is_active)

    def test_une_erreur_n_arrete_pas_les_autres(self):
        autre = self.compte("autre")
        from . import journal

        def capricieux(acteur, cible, action, **d):
            if cible.pk == self.dormeur.pk:
                raise RuntimeError("panne")
            return journal_reel(acteur, cible, action, **d)
        journal_reel = journal.journaliser
        with mock.patch.object(journal, "journaliser", side_effect=capricieux):
            bilan = self.executer()
        self.assertEqual([c.pk for c, _ in bilan.preavis], [autre.pk])
        self.assertEqual(len(bilan.erreurs), 1)
        self.assertIsNone(Utilisateur.objects.get(pk=self.dormeur.pk).preavis_inactivite_le)   # annulé

    def test_reactivation_ouvre_une_nouvelle_periode(self):
        self.executer()
        self.executer(decalage=14)
        admin = self.compte("chef", role=R.ADMIN, derniere=0)
        from .views import appliquer_statut
        compte = Utilisateur.objects.get(pk=self.dormeur.pk)
        self.assertIsNone(appliquer_statut(admin, compte, True))
        self.assertEqual(self.executer(decalage=15).preavis, [])

    def test_fiche_mentionne_le_cycle_de_vie(self):
        admin = self.compte("chef", role=R.ADMIN, derniere=0)
        self.client.force_login(admin)
        self.executer()
        r = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.dormeur.pk]))
        attendu = (timezone.localtime(timezone.now()) + timedelta(days=14)).strftime("%d/%m/%Y")
        self.assertContains(r, f"Sera désactivé le {attendu} s'il ne se connecte pas")
        self.executer(decalage=14)
        r = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.dormeur.pk]))
        self.assertContains(r, "Désactivé automatiquement pour inactivité le")
        r = self.client.get(reverse("utilisateurs:utilisateur_historique", args=[self.dormeur.pk]))
        self.assertContains(r, "Compte désactivé automatiquement (inactivité)")


class InvitationTests(Base):
    def setUp(self):
        self.request = RequestFactory().get("/")
        self.invite = self.compte("invite", derniere=None, mdp=None)

    def lien(self):
        return lien_activation(self.request, self.invite).replace("http://localhost:8000", "")

    def test_lien_valable_puis_expire(self):
        envoyer_invitation(self.request, self.invite)
        r = self.client.get(self.lien(), follow=True)
        self.assertTrue(r.context["validlink"])
        passe = datetime.now() - timedelta(days=15)
        with mock.patch.object(JetonInvitation, "_now", return_value=passe):
            lien = self.lien()
        Utilisateur.objects.filter(pk=self.invite.pk).update(invitation_envoyee_le=il_y_a(15))
        r = self.client.get(lien, follow=True)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.context["validlink"])
        self.assertContains(r, "Invitation expirée")

    def test_renvoyer_redonne_un_delai_complet(self):
        Utilisateur.objects.filter(pk=self.invite.pk).update(invitation_envoyee_le=il_y_a(20))
        self.invite.refresh_from_db()
        self.assertTrue(cycle_vie.invitation_expiree(self.invite))
        envoyer_invitation(self.request, self.invite)
        self.invite.refresh_from_db()
        self.assertFalse(cycle_vie.invitation_expiree(self.invite))
        self.assertTrue(jeton_lien_mot_de_passe.check_token(self.invite, jeton_invitation.make_token(self.invite)))

    def test_liens_de_reinitialisation_intacts(self):
        actif = self.compte("actif", derniere=1)
        self.assertTrue(jeton_lien_mot_de_passe.check_token(actif, default_token_generator.make_token(actif)))
        # un jeton d'invitation ne vaut rien pour un compte déjà activé
        self.assertFalse(jeton_lien_mot_de_passe.check_token(actif, jeton_invitation.make_token(actif)))
        # un jeton « mot de passe oublié » n'est pas prolongé à 14 jours : sel distinct
        self.assertFalse(jeton_invitation.check_token(actif, default_token_generator.make_token(actif)))

    def test_liste_statut_et_filtre(self):
        expire = self.compte("expire", derniere=None, mdp=None)
        Utilisateur.objects.filter(pk=expire.pk).update(invitation_envoyee_le=il_y_a(15))
        envoyer_invitation(self.request, self.invite)                   # valable
        admin = self.compte("chef", role=R.ADMIN, derniere=0)
        self.client.force_login(admin)
        r = self.client.get(reverse("utilisateurs:utilisateur_liste"), {"statut": "invitation_expiree"})
        self.assertEqual([u.pk for u in r.context["object_list"]], [expire.pk])
        self.assertContains(r, "Invitation expirée")
        r = self.client.get(reverse("utilisateurs:statistiques"))
        self.assertEqual(r.context["cycle_vie"]["invitations_expirees"], 1)
        self.assertContains(r, "?statut=invitation_expiree")
