"""Barre latérale de l'espace professionnel : bouton « Réduire la barre latérale » (mode icônes seulement)."""
import re

from django.test import TestCase
from django.urls import reverse

from utilisateurs.models import Utilisateur


class BarreLateraleReduiteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.orga = Utilisateur.objects.create_user("orga", "orga@ex.tn", "Mdp-12345!", role="ORGANISATEUR")

    def setUp(self):
        self.client.force_login(self.orga)
        self.html = self.client.get(reverse("core:dashboard")).content.decode()

    def test_bouton_present_avec_son_nom_accessible(self):
        bouton = re.search(r'<button[^>]*data-side-replier[^>]*>', self.html).group(0)
        self.assertIn('type="button"', bouton)
        self.assertIn('aria-label="Réduire la barre latérale"', bouton)
        self.assertIn('aria-expanded="true"', bouton)
        self.assertIn('aria-controls="app-side"', bouton)
        self.assertIn("js/barre_laterale.js", self.html)

    def test_choix_applique_avant_l_affichage(self):
        tete = self.html.split("</head>")[0]
        self.assertIn('localStorage.getItem("evenza:barre-laterale")', tete)
        self.assertIn('classList.add("side-reduite")', tete)
        self.assertRegex(tete, r"try\{.*\}catch\(e\)\{\}")

    def test_chaque_lien_garde_un_nom_accessible(self):
        barre = self.html.split('id="app-side"')[1].split("</aside>")[0]
        liens = re.findall(r'<a [^>]*class="side-link[^"]*"[^>]*>', barre)
        self.assertTrue(liens)
        for lien in liens:
            self.assertRegex(lien, r'aria-label="[^"]+"')
            self.assertRegex(lien, r'data-infobulle="[^"]+"')
        for nom in ("Retour au site", "Déconnexion"):
            self.assertIn(f'aria-label="{nom}" data-infobulle="{nom}"', barre)
