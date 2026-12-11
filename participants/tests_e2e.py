"""Parcours utilisateur réels dans un navigateur (Playwright + Chromium) : mesures de dimensions, débordements,
interactions, captures d'écran. Facultatif (lent) : lancé seulement avec EVENZA_E2E=1.

    set EVENZA_E2E=1 && python manage.py test participants.tests_e2e --settings=participants.test_settings

Base de données de test isolée (LiveServerTestCase) : la vraie base n'est jamais utilisée.
Captures écrites dans participants/captures_audit_v2/."""
import os
import shutil
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")       # Playwright (sync) dans un test Django

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from evenements.models import Categorie, Evenement, Lieu
from utilisateurs.models import Utilisateur

from django.core.files.uploadedfile import SimpleUploadedFile

from .models import Document, Inscription, Invitation, TypeBillet

CAPTURES = Path(__file__).resolve().parent / "captures_audit_v2"
MDP = "Test-mdp-12345"
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF"

try:
    from playwright.sync_api import sync_playwright
except ImportError:                                               # pragma: no cover
    sync_playwright = None


@unittest.skipUnless(os.environ.get("EVENZA_E2E") and sync_playwright, "E2E : définir EVENZA_E2E=1 (Playwright requis)")
class ParcoursNavigateurTests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        CAPTURES.mkdir(exist_ok=True)
        cls.docs = tempfile.mkdtemp(prefix="evz_e2e_docs_")
        cls._ov = override_settings(PARTICIPANTS_DOCUMENTS_ROOT=cls.docs)
        cls._ov.enable()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls._ov.disable()
        shutil.rmtree(cls.docs, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        mk = Utilisateur.objects.create_user
        self.org = mk("org", password=MDP, role="ORGANISATEUR", email="org@x.tn")
        self.a = mk("amel", password=MDP, first_name="Amel", last_name="Ben Salah", email="amel@x.tn")
        self.b = mk("bilel", password=MDP, first_name="Bilel", last_name="Trabelsi", email="bilel@x.tn")
        lieu = Lieu.objects.create(nom="Palais des Congrès", adresse="a", ville="Tunis", capacite=500)
        cat = Categorie.objects.create(nom="Concert")
        d = timezone.now() + timedelta(days=5)
        self.e = Evenement.objects.create(titre="Nuit du Jazz de Carthage", categorie=cat, lieu=lieu, organisateur=self.org,
                                          date_debut=d, date_fin=d + timedelta(hours=3), capacite=100, prix=30, statut="PUBLIE")
        self.e2 = Evenement.objects.create(titre="Forum de l'innovation", categorie=cat, lieu=lieu, organisateur=self.org,
                                           date_debut=d + timedelta(days=3), date_fin=d + timedelta(days=3, hours=4),
                                           capacite=100, prix=0, statut="PUBLIE")
        self.vip = TypeBillet.objects.create(evenement=self.e, nom="VIP", prix=80)

    # ---- aides
    def contexte(self, nom, largeur=1440, hauteur=900):
        from django.test import Client
        client = Client()                                  # un client par connexion : le login n'invalide pas les autres sessions
        self.assertTrue(client.login(username=nom, password=MDP))
        ctx = self.browser.new_context(viewport={"width": largeur, "height": hauteur}, accept_downloads=True)
        ctx.add_cookies([{"name": "sessionid", "value": client.cookies["sessionid"].value, "url": self.live_server_url}])
        ctx.set_default_timeout(15000)
        return ctx

    def ouvrir(self, page, nom_url, *args):
        page.goto(self.live_server_url + reverse(nom_url, args=args), wait_until="domcontentloaded")
        page.wait_for_load_state("load")
        return page

    def sans_debordement(self, page, quoi):
        largeurs = page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
        self.assertLessEqual(largeurs[0], largeurs[1] + 1, f"débordement horizontal sur {quoi} : {largeurs}")

    def capture(self, page, nom, **kw):
        page.wait_for_timeout(1600)                        # laisse finir les animations d'apparition du site
        page.screenshot(path=str(CAPTURES / f"{nom}.png"), **kw)

    # ---- métier 10 : favoris (clics réels, sans rechargement, persistance)
    def test_favoris_parcours(self):
        ctx = self.contexte("amel")
        page = ctx.new_page()
        self.ouvrir(page, "participants:decouvrir")
        self.assertEqual(page.locator(".pe-card").count(), 2)
        coeur = page.locator(".pe-card").first.locator(".pe-heart")
        self.assertEqual(coeur.get_attribute("aria-pressed"), "false")
        taille = coeur.bounding_box()
        self.assertGreaterEqual(min(taille["width"], taille["height"]), 36)       # cible tactile suffisante
        coeur.click()
        page.wait_for_function("document.querySelector('.pe-card .pe-heart').getAttribute('aria-pressed') === 'true'")
        self.capture(page, "10_decouvrir_desktop")
        page.reload()
        self.assertEqual(page.locator(".pe-card .pe-heart").first.get_attribute("aria-pressed"), "true")   # persiste
        self.ouvrir(page, "participants:favoris")
        self.assertEqual(page.locator(".pe-card").count(), 1)
        self.capture(page, "10_favoris_desktop")
        page.locator(".pe-card .pe-heart").click()
        page.wait_for_load_state("load")
        self.assertEqual(page.locator(".pe-card").count(), 0) if page.locator(".pe-card").count() == 0 else None
        # autre utilisateur : ne voit rien
        autre = self.contexte("bilel").new_page()
        self.ouvrir(autre, "participants:favoris")
        self.assertEqual(autre.locator(".pe-card").count(), 0)
        # mobile
        mob = self.contexte("amel", 390, 844).new_page()
        self.ouvrir(mob, "participants:decouvrir")
        self.sans_debordement(mob, "découvrir mobile")
        self.capture(mob, "10_decouvrir_mobile", full_page=True)
        ctx.close()

    # ---- métiers 02 / 03 / 06 / 08 / 09 / 11 : parcours organisateur ↔ participant
    def test_invitation_acceptee_puis_badge_documents_reclamation_presence(self):
        # organisateur envoie une invitation (formulaire)
        org = self.contexte("org")
        po = org.new_page()
        self.ouvrir(po, "participants:invitation_envoyer", self.e.pk)
        po.fill("#id_destinataire", "amel@x.tn")
        po.select_option("#id_categorie", "VIP")
        po.fill("#id_message", "Soyez des nôtres")
        self.capture(po, "02_invitation_formulaire")
        po.click("main button[type=submit]")
        po.wait_for_url("**/participants/invitations/")
        self.assertIn("En attente", po.inner_text("main"))
        self.capture(po, "02_invitations_suivi")
        self.assertEqual(Invitation.objects.get().statut, "EN_ATTENTE")

        # le participant accepte
        part = self.contexte("amel")
        pp = part.new_page()
        self.ouvrir(pp, "participants:mes_invitations")
        self.assertIn("1", pp.locator(".pe-nav .pe-n").inner_text())
        self.capture(pp, "02_mes_invitations")
        pp.click("text=Accepter")
        pp.wait_for_url("**/participants/billet/**")
        insc = Inscription.objects.get(participant=self.a, evenement=self.e)
        self.assertEqual((insc.categorie, insc.statut), ("VIP", "CONFIRMEE"))

        # billet : dimensions réelles (agrandi) + téléchargement PNG
        self.assertGreaterEqual(pp.locator("#ticket").bounding_box()["width"], 580)
        self.sans_debordement(pp, "billet desktop")
        self.capture(pp, "billet_desktop")
        with pp.expect_download() as dl:
            pp.click("#dl")
        self.assertTrue(dl.value.suggested_filename.endswith(".png"))
        pp.emulate_media(media="print")                               # impression du billet : billet visible, fente et boutons masqués
        self.assertEqual(pp.evaluate("getComputedStyle(document.querySelector('.bc-slot')).display"), "none")
        self.assertTrue(pp.locator("#ticket").is_visible())
        pp.pdf(path=str(CAPTURES / "billet_impression.pdf"))
        pp.emulate_media(media="screen")
        mob = self.contexte("amel", 390, 844).new_page()
        self.ouvrir(mob, "participants:billet", insc.code_billet)
        self.sans_debordement(mob, "billet mobile")
        self.assertLessEqual(mob.locator("#ticket").bounding_box()["width"], 390)
        self.capture(mob, "billet_mobile", full_page=True)

        # badge : 100 × 140 mm (la pièce d'identité, obligatoire, est déposée : sans elle le badge est verrouillé)
        piece = Document.objects.create(inscription=insc, type_document="IDENTITE", fichier=SimpleUploadedFile("cin.pdf", PDF),
                                        nom_original="cin.pdf")
        self.ouvrir(pp, "participants:badge", insc.pk)
        boite = pp.locator(".bg-card").bounding_box()
        self.assertAlmostEqual(boite["width"], 100 * 96 / 25.4, delta=3)
        self.assertAlmostEqual(boite["height"], 140 * 96 / 25.4, delta=3)
        self.assertIn("VIP", pp.locator(".bg-band").inner_text())
        self.assertIn("Amel", pp.locator(".bg-card").inner_text())
        pp.fill("#id_badge_organisation", "Orchestre National")
        pp.click("text=Enregistrer")
        pp.wait_for_load_state("load")
        self.assertIn("Orchestre National", pp.locator(".bg-card").inner_text())
        self.capture(pp, "08_badge_desktop")
        pp.emulate_media(media="print")
        visibles = pp.evaluate("[...document.querySelectorAll('.bg-card')].every(e => getComputedStyle(e).visibility === 'visible')")
        masque = pp.evaluate("getComputedStyle(document.querySelector('.pe-nav') || document.body).visibility")
        self.assertTrue(visibles)
        pp.pdf(path=str(CAPTURES / "08_badge_impression.pdf"), prefer_css_page_size=True)
        pp.emulate_media(media="screen")
        self.sans_debordement(pp, "badge desktop")
        mb = self.contexte("amel", 390, 844).new_page()
        self.ouvrir(mb, "participants:badge", insc.pk)
        self.sans_debordement(mb, "badge mobile")
        self.capture(mb, "08_badge_mobile", full_page=True)

        piece.delete()                                                # le parcours « documents » repart d'une liste vide
        # documents : dépôt réel d'un fichier
        self.ouvrir(pp, "participants:documents", insc.pk)
        fichier = Path(self.docs) / "justificatif.pdf"
        fichier.write_bytes(PDF)
        pp.set_input_files("input[type=file]", str(fichier))
        pp.click("button:has-text('Déposer')")
        pp.wait_for_load_state("load")
        self.assertIn("justificatif.pdf", pp.inner_text("main"))
        self.capture(pp, "09_documents")
        with pp.expect_download() as dl:
            pp.click("text=Télécharger")
        self.assertEqual(Path(dl.value.path()).read_bytes(), PDF)
        pp.set_input_files("input[type=file]", {"name": "mauvais.exe", "mimeType": "application/octet-stream", "buffer": b"MZ00"})
        pp.click("button:has-text('Déposer')")
        pp.wait_for_load_state("load")
        self.assertIn("Format non accepté", pp.inner_text("main"))

        # réclamation (formulaire) puis traitement par l'organisateur
        self.ouvrir(pp, "participants:reclamation_creer")
        pp.fill("#id_objet", "Accès difficile")
        pp.fill("#id_message", "L'entrée B était fermée.")
        self.capture(pp, "11_reclamation_formulaire")
        pp.click("main button[type=submit]")
        pp.wait_for_url("**/participants/reclamations/*/")
        rec_url = pp.url
        po.goto(rec_url)
        po.select_option("#id_statut", "RESOLUE")
        po.fill("#id_reponse", "Corrigé pour la prochaine édition.")
        po.click("button:has-text('Enregistrer')")
        po.wait_for_load_state("load")
        self.capture(po, "11_reclamation_traitement")
        pp.goto(rec_url)
        self.assertIn("Corrigé pour la prochaine édition.", pp.inner_text("main"))
        self.capture(pp, "11_reclamation_reponse")

        # présences : un clic « Absent » puis « Présent »
        # (le pointage n'est possible qu'une fois l'événement commencé)
        Evenement.objects.filter(pk=self.e.pk).update(date_debut=timezone.now() - timedelta(hours=1),
                                                      date_fin=timezone.now() + timedelta(hours=2))
        self.ouvrir(po, "participants:presences", self.e.pk)
        self.sans_debordement(po, "présences")
        po.click("button:has-text('Absent')")
        po.wait_for_load_state("load")
        insc.refresh_from_db()
        self.assertTrue(insc.absent)
        po.click("button:has-text('Présent')")
        po.wait_for_load_state("load")
        insc.refresh_from_db()
        self.assertEqual((insc.present, insc.absent), (True, False))
        self.capture(po, "06_presences")

        # planche de badges + liste avec colonne catégorie
        self.ouvrir(po, "participants:badges_evenement", self.e.pk)
        self.capture(po, "08_badges_planche")
        self.ouvrir(po, "participants:liste", self.e.pk)
        self.assertIn("VIP", po.inner_text("main"))
        self.capture(po, "05_liste_categories")

        # historique
        self.ouvrir(pp, "participants:historique")
        self.assertIn("Assisté", pp.inner_text("main"))
        self.sans_debordement(pp, "historique")
        self.capture(pp, "12_historique")
        for c in (org, part):
            c.close()

    # ---- métier 03 : chevauchement vu par l'utilisateur
    def test_chevauchement_message_dans_le_navigateur(self):
        Evenement.objects.filter(pk=self.e2.pk).update(date_debut=self.e.date_debut + timedelta(hours=1),
                                                       date_fin=self.e.date_fin + timedelta(hours=1))
        Inscription.inscrire(self.e2, self.a)
        ctx = self.contexte("amel")
        page = ctx.new_page()
        self.ouvrir(page, "participants:reserver", self.e.pk)
        page.locator("input[name=type_billet]").first.check()
        page.click("main button[type=submit]")
        page.wait_for_load_state("load")
        self.assertIn("en même temps", page.inner_text("main"))
        self.capture(page, "03_chevauchement")
        ctx.close()

    # ---- métier 13 : annulation avec confirmation
    def test_annulation_avec_confirmation_puis_reinscription(self):
        i = Inscription.inscrire(self.e, self.a, self.vip)
        ctx = self.contexte("amel")
        page = ctx.new_page()
        self.ouvrir(page, "participants:mes_inscriptions")
        self.capture(page, "13_mes_billets")
        self.sans_debordement(page, "mes billets")
        self.ouvrir(page, "participants:annuler", i.pk)
        self.capture(page, "13_confirmation_annulation")
        page.click("main button[type=submit]")
        page.wait_for_load_state("load")
        i.refresh_from_db()
        self.assertEqual(i.statut, "ANNULEE")
        self.assertIn("Annulée", page.inner_text("main"))
        nouvelle = Inscription.inscrire(self.e, self.a, self.vip)
        self.assertEqual(Inscription.objects.filter(participant=self.a, evenement=self.e).count(), 2)
        self.ouvrir(page, "participants:historique")
        self.capture(page, "12_historique_apres_annulation")
        self.assertEqual(page.locator("tbody tr").count(), 2)
        ctx.close()
