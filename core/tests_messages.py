"""Tâche 13 C : messages de l'application en cartes encre (templates/partials/messages.html)."""
from django.contrib import messages as m
from django.contrib.messages.storage.base import Message
from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse

from utilisateurs.models import Utilisateur


class MessagesCartesTests(TestCase):
    def rendre(self, *messages):
        return render_to_string("partials/messages.html", {"messages": list(messages)})

    def test_tous_les_messages_avec_la_classe_du_niveau(self):
        html = self.rendre(Message(m.SUCCESS, "Le compte a été réactivé."), Message(m.INFO, "Invitation envoyée."),
                           Message(m.WARNING, "Fiche en attente."), Message(m.ERROR, "Suppression impossible."))
        self.assertEqual(html.count('class="toast toast-'), 4)
        for niveau, texte in (("success", "Le compte a été réactivé."), ("info", "Invitation envoyée."),
                              ("warning", "Fiche en attente."), ("error", "Suppression impossible.")):
            self.assertIn(f'class="toast toast-{niveau}"', html)
            self.assertIn(f'<p class="toast-texte">{texte}</p>', html)
        self.assertIn('aria-label="Fermer le message"', html)
        self.assertIn("data-toasts", html)

    def test_role_alert_pour_une_erreur_status_sinon(self):
        html = self.rendre(Message(m.ERROR, "Erreur"))
        self.assertIn('class="toast toast-error" role="alert" data-toast data-toast-persistant', html)
        self.assertNotIn("toast-barre", html)                                # pas de fermeture automatique
        html = self.rendre(Message(m.SUCCESS, "Bravo"))
        self.assertIn('class="toast toast-success" role="status" data-toast>', html)
        self.assertIn("toast-barre", html)

    def test_aucun_message_aucun_bloc(self):
        self.assertEqual(self.rendre().strip(), "")

    def test_message_echappe(self):
        self.assertIn("&lt;script&gt;", self.rendre(Message(m.INFO, "<script>alert(1)</script>")))

    def test_dans_une_vraie_page_et_scripts_charges(self):
        admin = Utilisateur.objects.create_user("chef", "chef@ex.tn", "Mdp-12345!", role="ADMIN")
        cible = Utilisateur.objects.create_user("cli", "cli@ex.tn", "Mdp-12345!", role="CLIENT")
        self.client.force_login(admin)
        r = self.client.post(reverse("utilisateurs:utilisateur_desactiver", args=[cible.pk]), follow=True)
        self.assertContains(r, 'class="toast toast-success" role="status"')
        self.assertContains(r, "a été désactivé")
        self.assertContains(r, "css/notifications.css")
        self.assertContains(r, "js/notifications.js")
