"""Tâche 19 A : finitions de la page de connexion (présentation seulement)."""
import re

from django.test import TestCase, override_settings
from django.urls import reverse

LOGIN = reverse("utilisateurs:login")
GOOGLE = {"google": {"APPS": [{"client_id": "id-de-test", "secret": "secret-de-test", "key": ""}],
                     "SCOPE": ["profile", "email"]}}


class PageConnexionTests(TestCase):
    def page(self):
        r = self.client.get(LOGIN)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def test_separateur_et_autres_facons_de_se_connecter(self):
        html = self.page()
        self.assertIn('<p class="cx-ou" aria-hidden="true">ou</p>', html)
        self.assertIn('<div class="cx-autres">', html)
        # Face ID : bouton en pilule, masqué jusqu'à la vérification WebAuthn par cles_acces.js
        self.assertIn('class="cx-cle" hidden data-cle-connexion', html)
        self.assertRegex(html, re.compile(r'<button type="button" class="cx-alt" data-cle-connecter '
                                          r'aria-label="Se connecter avec Face ID ou une empreinte">.*?'
                                          r'<span>Face ID</span></button>', re.S))
        # Lien par e-mail : bouton du même style, plus de lien souligné
        self.assertRegex(html, re.compile(r'<a class="cx-alt cx-alt-lien" href="%s"[^>]*>.*?<span>Lien par e-mail</span></a>'
                                          % re.escape(reverse("utilisateurs:lien_demander")), re.S))
        self.assertNotIn('class="cx-lien"', html)
        # ordre : formulaire, séparateur, autres façons, « Créer un compte »
        self.assertLess(html.index('id="cx-form"'), html.index('class="cx-ou"'))
        self.assertLess(html.index('class="cx-ou"'), html.index('class="cx-autres"'))
        self.assertLess(html.index('class="cx-autres"'), html.index("Pas encore de compte ?"))

    def test_bouton_se_connecter_sans_icone_d_appareil_photo(self):
        html = self.page()
        bouton = re.search(r'<button class="cx-go" type="submit">(.*?)</button>', html, re.S)
        self.assertIsNotNone(bouton)
        self.assertEqual(bouton.group(1).strip(), "Se connecter")
        self.assertNotIn("<svg", bouton.group(1))

    def test_textes_d_exemple_et_phrase_d_attente(self):
        html = self.page()
        self.assertIn('placeholder="nom ou adresse e-mail"', html)
        self.assertIn('placeholder="votre mot de passe"', html)
        self.assertIn('<span class="cx-attente">Votre souvenir se révèle…</span>', html)
        self.assertIn('class="cx-eye"', html)

    def test_sans_google_pas_de_bouton_google(self):
        with self.settings(SOCIALACCOUNT_PROVIDERS={"google": {"APPS": []}}):
            self.assertNotIn("Continuer avec Google", self.page())

    @override_settings(SOCIALACCOUNT_PROVIDERS=GOOGLE)
    def test_google_dans_la_grille(self):
        html = self.page()
        debut, fin = html.index('class="cx-autres"'), html.index("Pas encore de compte ?")
        self.assertIn("Continuer avec Google", html[debut:fin])
        self.assertIn('class="logo-google"', html[debut:fin])


class StylesPageConnexionTests(TestCase):
    """Aucune coupure avec points de suspension sur les boutons Face ID et « Lien par e-mail »."""
    def test_pas_de_points_de_suspension(self):
        from django.conf import settings
        css = (settings.BASE_DIR / "static" / "css" / "connexion.css").read_text(encoding="utf-8")
        regles = [r for r in css.split("}") if ".cx-alt" in r.split("{")[0]]
        self.assertTrue(regles)
        for regle in regles:
            self.assertNotIn("text-overflow:ellipsis", regle)
