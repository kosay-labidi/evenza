"""Tests des e-mails : invitation, réponse à l'invitation, promotion depuis la liste d'attente.

À lancer avec : python manage.py test participants --settings=participants.test_settings"""
from unittest import mock

from django.core import mail
from django.test import override_settings
from django.urls import reverse

from .models import Inscription, Invitation
from .tests import GestionBase


class EmailsTests(GestionBase):
    def setUp(self):
        super().setUp()
        for compte in (self.org, self.a, self.b):
            compte.email = f"{compte.username}@x.tn"
            compte.save(update_fields=["email"])

    def inviter(self, **kw):
        """Invitation de « a » par « org » ; l'e-mail d'invitation n'est pas exécuté ici."""
        return Invitation.envoyer(self.e, self.a, self.org, **kw)

    def remplir(self):
        """Événement d'une seule place, prise par « b »."""
        self.e.capacite = 1
        self.e.save(update_fields=["capacite"])
        return Inscription.inscrire(self.e, self.b, self.std)

    def repondre(self, invitation, action):
        self.login("a")
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse("participants:invitation_repondre", args=[invitation.pk]), {"action": action})

    def test_invitation_envoyee(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.inviter(message="Venez avec nous")
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual(m.to, ["a@x.tn"])
        for attendu in ("Festival", "L, a, Tunis", "org vous invite", "Venez avec nous", "Invité",
                        reverse("participants:mes_invitations")):
            self.assertIn(attendu, m.body)

    def test_invitation_acceptee(self):
        self.repondre(self.inviter(), "accepter")
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual(m.to, ["org@x.tn"])
        self.assertIn("a a accepté votre invitation à « Festival »", m.subject)
        self.assertIn("accepté", m.body)
        self.assertIn("Date de la réponse", m.body)
        self.assertIn(reverse("participants:invitation_liste"), m.body)
        self.assertNotIn("liste d'attente", m.body)

    def test_invitation_acceptee_evenement_complet(self):
        self.remplir()
        self.repondre(self.inviter(), "accepter")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("liste d'attente", mail.outbox[0].body)

    def test_invitation_refusee(self):
        self.repondre(self.inviter(), "refuser")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["org@x.tn"])
        self.assertIn("refusé", mail.outbox[0].body)

    def test_deuxieme_reponse_sans_nouvel_email(self):
        inv = self.inviter()
        self.repondre(inv, "refuser")
        self.repondre(inv, "refuser")
        self.assertEqual(len(mail.outbox), 1)

    def test_expediteur_sans_email(self):
        inv = self.inviter()
        self.org.email = ""
        self.org.save(update_fields=["email"])
        self.assertEqual(self.repondre(inv, "accepter").status_code, 302)
        self.assertEqual(mail.outbox, [])
        inv.refresh_from_db()
        self.assertEqual(inv.statut, "ACCEPTEE")

    def test_expediteur_supprime(self):
        inv = self.inviter()
        Invitation.objects.filter(pk=inv.pk).update(envoyee_par=None)
        self.repondre(inv, "refuser")
        self.assertEqual(mail.outbox, [])

    def test_apostrophes_non_echappees_dans_les_sujets(self):
        self.e.titre = "L'été & nous"
        self.e.save(update_fields=["titre"])
        with self.captureOnCommitCallbacks(execute=True):
            inv = self.inviter()
        self.repondre(inv, "refuser")
        self.assertEqual(len(mail.outbox), 2)
        for m in mail.outbox:
            self.assertIn("L'été & nous", m.subject)

    def attente(self):
        """« b » confirmé sur l'unique place, « a » en liste d'attente."""
        confirmee = self.remplir()
        en_attente = Inscription.inscrire(self.e, self.a, self.std)
        self.assertEqual(en_attente.statut, "ATTENTE")
        return confirmee, en_attente

    def verifier_promotion(self, en_attente):
        en_attente.refresh_from_db()
        self.assertEqual(en_attente.statut, "CONFIRMEE")
        self.assertEqual([m.to for m in mail.outbox], [["a@x.tn"]])
        self.assertIn("confirmée", mail.outbox[0].body)

    def test_annulation_par_le_participant(self):
        confirmee, en_attente = self.attente()
        self.login("b")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("participants:annuler", args=[confirmee.pk]))
        self.verifier_promotion(en_attente)

    def test_annulation_par_l_organisateur(self):
        confirmee, en_attente = self.attente()
        self.login("org")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("participants:inscription_annuler", args=[confirmee.pk]))
        self.verifier_promotion(en_attente)

    def test_echec_d_envoi_ne_bloque_pas_la_reponse(self):
        for action, statut in (("accepter", "ACCEPTEE"), ("refuser", "REFUSEE")):
            with self.subTest(action):
                Inscription.objects.all().delete()
                inv = self.inviter()
                with mock.patch("participants.notifications.send_mail", side_effect=OSError("SMTP indisponible")), \
                        self.assertLogs("participants.notifications", "ERROR"):
                    self.assertEqual(self.repondre(inv, action).status_code, 302)
                inv.refresh_from_db()
                self.assertEqual(inv.statut, statut)

    def test_echec_d_envoi_ne_bloque_pas_l_annulation(self):
        confirmee, en_attente = self.attente()
        with mock.patch("participants.notifications.send_mail", side_effect=OSError("SMTP indisponible")), \
                self.assertLogs("participants.notifications", "ERROR"), \
                self.captureOnCommitCallbacks(execute=True):
            confirmee.annuler()
        confirmee.refresh_from_db()
        en_attente.refresh_from_db()
        self.assertEqual((confirmee.statut, en_attente.statut), ("ANNULEE", "CONFIRMEE"))

    @override_settings(SITE_URL="", EVENZA_URL_PUBLIQUE="https://evenza.example/")
    def test_liens_avec_l_adresse_publique_du_projet(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.inviter()
        self.assertIn("https://evenza.example" + reverse("participants:mes_invitations"), mail.outbox[0].body)

    def attente_sur_quota(self):
        """Quota « VIP » d'une seule place, prise par « b » ; « a » en liste d'attente sur ce type."""
        self.vip.quota = 1
        self.vip.save(update_fields=["quota"])
        Inscription.objects.create(evenement=self.e, participant=self.b, type_billet=self.vip)
        return Inscription.objects.create(evenement=self.e, participant=self.a, type_billet=self.vip, statut="ATTENTE")

    def modifier_quota(self, quota):
        self.login("org")
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(reverse("participants:typebillet_modifier", args=[self.vip.pk]),
                                 {"nom": "VIP", "prix": "50", "quota": quota})
        self.assertEqual(r.status_code, 302)

    def test_hausse_du_quota(self):
        en_attente = self.attente_sur_quota()
        self.modifier_quota("2")
        self.verifier_promotion(en_attente)
        self.assertIn(en_attente.get_absolute_url(), mail.outbox[0].body)

    def test_quota_devenu_illimite(self):
        en_attente = self.attente_sur_quota()
        self.modifier_quota("")
        self.verifier_promotion(en_attente)

    def test_quota_inchange_sans_promotion(self):
        en_attente = self.attente_sur_quota()
        self.modifier_quota("1")
        en_attente.refresh_from_db()
        self.assertEqual((en_attente.statut, mail.outbox), ("ATTENTE", []))

    def test_echec_d_envoi_ne_bloque_pas_l_invitation(self):
        with mock.patch("participants.notifications.send_mail", side_effect=OSError("SMTP indisponible")), \
                self.assertLogs("participants.notifications", "ERROR"), \
                self.captureOnCommitCallbacks(execute=True):
            inv = self.inviter()
        self.assertTrue(Invitation.objects.filter(pk=inv.pk, statut="EN_ATTENTE").exists())
