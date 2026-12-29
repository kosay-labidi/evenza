"""Tâche 19 : carte de membre 3D (bouton « Ma carte », fenêtre, QR code, page de vérification)."""
import re
from datetime import datetime
from unittest import mock

from django.core import signing
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import carte_membre
from .models import JournalAction, Utilisateur
from .securite import email_anonyme

MDP = "Mdp-12345!"
A = JournalAction.Action
PROFIL = reverse("utilisateurs:profil")


@override_settings(EVENZA_URL_PUBLIQUE="http://localhost:8000")
class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        mk = Utilisateur.objects.create_user
        cls.sara = mk("sara", "sara.benali@gmail.com", MDP, role="PARTICIPANT", first_name="Sara",
                      last_name="Ben Ali", telephone="+216 20 111 222")
        Utilisateur.objects.filter(pk=cls.sara.pk).update(
            date_joined=timezone.make_aware(datetime(2025, 3, 14, 10, 0)))
        cls.sara.refresh_from_db()
        cls.admin = mk("admin", "admin@ex.tn", MDP, role="ADMIN")
        cls.orga = mk("orga", "orga@ex.tn", MDP, role="ORGANISATEUR")
        cls.client_ = mk("client", "client@ex.tn", MDP, role="CLIENT")
        cls.presta = mk("presta", "presta@ex.tn", MDP, role="PRESTATAIRE")

    def url_verif(self, compte):
        return reverse("utilisateurs:carte_verifier", args=[carte_membre.jeton(compte)])


class BoutonEtFenetreTests(Base):
    def test_bouton_sur_tous_les_onglets_et_pour_tous_les_roles(self):
        for compte in (self.sara, self.admin, self.orga, self.client_, self.presta):
            self.client.force_login(compte)
            for onglet in ("informations", "securite", "donnees"):
                r = self.client.get(PROFIL, {"onglet": onglet})
                self.assertContains(r, 'aria-haspopup="dialog"', msg_prefix=f"{compte.role} {onglet}")
                self.assertContains(r, "Ma carte</button>")

    def test_bouton_est_un_vrai_bouton_avec_page_de_secours(self):
        self.client.force_login(self.sara)
        html = self.client.get(PROFIL).content.decode()
        self.assertRegex(html, r'<form method="get" action="%s" class="pf-carte-form">\s*<button type="submit" '
                               r'class="pf-carte-btn" aria-haspopup="dialog"' % re.escape(
                                   reverse("utilisateurs:carte_membre")))

    def test_fenetre_fermee_au_chargement(self):
        self.client.force_login(self.sara)
        html = self.client.get(PROFIL).content.decode()
        balise = re.search(r"<dialog[^>]*>", html).group(0)
        self.assertIn('class="cm-fenetre"', balise)
        self.assertNotIn(" open", balise)
        self.assertIn("Survolez la carte pour l'incliner · Cliquez pour la retourner", html)
        self.assertIn("Retourner la carte", html)
        self.assertIn('aria-live="polite" data-carte-annonce', html)
        self.assertIn("js/carte_membre.js", html)

    def test_contenu_de_la_carte(self):
        self.client.force_login(self.sara)
        r = self.client.get(PROFIL)
        self.assertContains(r, 'Sara <em>Ben Ali</em>', html=False)
        self.assertContains(r, '<span class="u-role u-role-participant">Participant</span>')
        self.assertContains(r, "Membre depuis mars 2025")
        self.assertContains(r, f"N° EVZ-{self.sara.pk:04d}")
        self.assertContains(r, '<span class="cm-initiales">SB</span>')
        self.assertContains(r, "Pass d'accès Évenza")
        self.assertContains(r, "<b>2/4</b> protections")           # mot de passe + adresse e-mail

    def test_photo_quand_elle_existe(self):
        Utilisateur.objects.filter(pk=self.sara.pk).update(photo="profils/sara.jpg")
        self.client.force_login(self.sara)
        r = self.client.get(PROFIL)
        self.assertContains(r, '<span class="cm-photo"><img src="/media/profils/sara.jpg"')

    def test_score_de_securite(self):
        Utilisateur.objects.filter(pk=self.sara.pk).update(double_auth_active=True)
        self.client.force_login(self.sara)
        r = self.client.get(PROFIL)
        self.assertContains(r, "<b>3/4</b> protections")           # mot de passe, e-mail, double auth


class QrCodeTests(Base):
    # Tâche 29 : le jeton est signé avec horodatage (TimestampSigner, à la seconde). La page et la valeur attendue
    # étaient signées à deux instants : sous charge, à une seconde d'écart, les adresses différaient. On fige
    # l'horodatage le temps du test ; le code de la carte n'est pas modifié.
    @mock.patch.object(signing.TimestampSigner, "timestamp", return_value=signing.b62_encode(1_766_000_000))
    def test_qr_svg_encode_l_adresse_de_verification_sans_donnee_personnelle(self, _horodatage):
        self.client.force_login(self.sara)
        r = self.client.get(PROFIL)
        url = r.context["carte"]["url_verification"]
        self.assertEqual(url, "http://localhost:8000" + self.url_verif(self.sara))
        for donnee in ("sara", "Sara", "Ben Ali", "gmail", "+216", "20 111 222"):
            self.assertNotIn(donnee.lower(), url.lower())
        # le SVG de la page est exactement celui de cette adresse (segno est déterministe)
        svg = str(carte_membre.qr_svg(url))
        self.assertTrue(svg.startswith("<svg "))
        self.assertIn(svg, r.content.decode())
        self.assertIn('stroke="currentColor"', svg)                  # aucune couleur en dur
        for donnee in ("Sara", "Ben Ali", "sara.benali", "+216"):
            self.assertNotIn(donnee, svg)

    def test_jeton_signe_seulement_l_identifiant(self):
        valeur = carte_membre.jeton(self.sara)
        self.assertEqual(signing.loads(valeur, salt=carte_membre.SEL), self.sara.pk)
        self.assertNotIn("sara", valeur.lower())


class VerificationTests(Base):
    def test_admin_et_organisateur(self):
        for compte in (self.admin, self.orga):
            self.client.force_login(compte)
            r = self.client.get(self.url_verif(self.sara))
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, "Compte actif")
            self.assertContains(r, "Sara Ben Ali")
            self.assertContains(r, "Participant")
            self.assertContains(r, '<span class="cm-initiales">SB</span>')
        entrees = JournalAction.objects.filter(action=A.CARTE_VERIFIEE)
        self.assertEqual(entrees.count(), 2)
        self.assertEqual({e.cible for e in entrees}, {self.sara})
        self.assertEqual({e.acteur for e in entrees}, {self.admin, self.orga})
        self.assertEqual(entrees.first().details, {"resultat": "valide"})

    def test_autres_roles_403(self):
        for compte in (self.sara, self.client_, self.presta):
            self.client.force_login(compte)
            self.assertEqual(self.client.get(self.url_verif(self.admin)).status_code, 403, compte.role)
        self.assertFalse(JournalAction.objects.filter(action=A.CARTE_VERIFIEE).exists())

    def test_anonyme_renvoye_a_la_connexion(self):
        r = self.client.get(self.url_verif(self.sara))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("utilisateurs:login"), r["Location"])

    def test_jeton_modifie(self):
        self.client.force_login(self.orga)
        valeur = carte_membre.jeton(self.sara)
        faux = valeur[:-2] + ("aa" if not valeur.endswith("aa") else "bb")
        r = self.client.get(reverse("utilisateurs:carte_verifier", args=[faux]))
        self.assertContains(r, "Carte non valide")
        self.assertNotContains(r, "Sara")
        forge = signing.dumps(self.sara.pk, salt="autre-sel", compress=True)
        self.assertContains(self.client.get(reverse("utilisateurs:carte_verifier", args=[forge])), "Carte non valide")

    def test_compte_inactif(self):
        Utilisateur.objects.filter(pk=self.sara.pk).update(is_active=False)
        self.client.force_login(self.orga)
        r = self.client.get(self.url_verif(self.sara))
        self.assertContains(r, "Carte non valide")
        self.assertNotContains(r, "Ben Ali")
        e = JournalAction.objects.get(action=A.CARTE_VERIFIEE)
        self.assertEqual((e.cible, e.details), (self.sara, {"resultat": "non_valide"}))

    def test_compte_anonymise(self):
        Utilisateur.objects.filter(pk=self.sara.pk).update(email=email_anonyme(self.sara.pk))
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(self.url_verif(self.sara)), "Carte non valide")


class PageSansJavascriptTests(Base):
    def test_page_carte(self):
        self.client.force_login(self.sara)
        r = self.client.get(reverse("utilisateurs:carte_membre"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'class="cm-plat"')
        self.assertContains(r, 'Sara <em>Ben Ali</em>', html=False)
        self.assertContains(r, f"N° EVZ-{self.sara.pk:04d}")
        self.assertContains(r, '<svg role="img" aria-label="QR code de vérification de la carte"')
        self.assertNotContains(r, "<dialog")

    def test_page_carte_exige_d_etre_connecte(self):
        r = self.client.get(reverse("utilisateurs:carte_membre"))
        self.assertEqual(r.status_code, 302)

    def test_aucun_commentaire_visible(self):
        self.client.force_login(self.sara)
        pages = [self.client.get(PROFIL), self.client.get(reverse("utilisateurs:carte_membre"))]
        self.client.force_login(self.orga)
        pages += [self.client.get(self.url_verif(self.sara)),
                  self.client.get(reverse("utilisateurs:carte_verifier", args=["faux"]))]
        for r in pages:
            self.assertEqual(r.status_code, 200)
            self.assertNotIn("{#", r.content.decode())
            self.assertNotIn("#}", r.content.decode())
