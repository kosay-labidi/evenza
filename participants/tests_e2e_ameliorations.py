"""Parcours navigateur (Playwright + Chromium) des améliorations avancées : badges (sélection, impression A4 multi-pages,
photo facultative), étoiles interactives et révélation des avis, pièce d'identité obligatoire, occupation masquée.
Facultatif (lent) : lancé seulement avec EVENZA_E2E=1.

    set EVENZA_E2E=1 && python manage.py test participants.tests_e2e_ameliorations --settings=participants.test_settings

Base de données de test isolée (LiveServerTestCase) : la vraie base n'est jamais utilisée.
Captures et PDF écrits dans participants/captures_ameliorations/."""
import os
import re
import shutil
import tempfile
import unittest
from datetime import timedelta
from io import BytesIO
from pathlib import Path

os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")       # Playwright (sync) dans un test Django

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from evenements.models import Categorie, Evenement, Lieu
from utilisateurs.models import Utilisateur

from .models import Avis, Document, Inscription, TypeBillet

CAPTURES = Path(__file__).resolve().parent / "captures_ameliorations"
MDP = "Test-mdp-12345"
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF"

try:
    from playwright.sync_api import sync_playwright
except ImportError:                                               # pragma: no cover
    sync_playwright = None


def nb_pages(chemin):
    """Nombre de pages d'un PDF (sans dépendance : on compte les objets /Type /Page)."""
    return len(re.findall(rb"/Type\s*/Page(?![s\w])", Path(chemin).read_bytes()))


def png_octets(taille=(900, 700)):
    """Portrait synthétique (dégradé + « visage ») pour voir clairement le recadrage dans le badge."""
    img = Image.new("RGB", taille, (216, 196, 168))
    px = img.load()
    for y in range(taille[1]):
        for x in range(taille[0]):
            px[x, y] = (200 - y // 8, 170 - y // 12, 140 + x // 20)
    from PIL import ImageDraw
    d = ImageDraw.Draw(img)
    cx, cy = taille[0] // 2, int(taille[1] * .42)
    d.ellipse((cx - 120, cy - 150, cx + 120, cy + 100), fill=(236, 205, 178))
    d.ellipse((cx - 260, cy + 140, cx + 260, cy + 640), fill=(56, 48, 44))
    sortie = BytesIO()
    img.save(sortie, "PNG")
    return sortie.getvalue()


@unittest.skipUnless(os.environ.get("EVENZA_E2E") and sync_playwright, "E2E : définir EVENZA_E2E=1 (Playwright requis)")
class AmeliorationsNavigateurTests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        CAPTURES.mkdir(exist_ok=True)
        cls.docs = tempfile.mkdtemp(prefix="evz_e2e_amel_")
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
        self.org2 = mk("org2", password=MDP, role="ORGANISATEUR", email="org2@x.tn")
        self.a = mk("amel", password=MDP, first_name="Amel", last_name="Ben Salah", email="amel@x.tn")
        lieu = Lieu.objects.create(nom="Palais des Congrès", adresse="a", ville="Tunis", capacite=500)
        cat = Categorie.objects.create(nom="Concert")
        d = timezone.now() + timedelta(days=5)
        self.e = Evenement.objects.create(titre="Nuit du Jazz de Carthage", categorie=cat, lieu=lieu, organisateur=self.org,
                                          date_debut=d, date_fin=d + timedelta(hours=3), capacite=100, prix=30, statut="PUBLIE")
        self.std = TypeBillet.objects.create(evenement=self.e, nom="Standard", prix=30)

    # ---- aides
    def contexte(self, nom, largeur=1440, hauteur=900, **kw):
        from django.test import Client
        client = Client()
        self.assertTrue(client.login(username=nom, password=MDP))
        ctx = self.browser.new_context(viewport={"width": largeur, "height": hauteur}, accept_downloads=True, **kw)
        ctx.add_cookies([{"name": "sessionid", "value": client.cookies["sessionid"].value, "url": self.live_server_url}])
        ctx.set_default_timeout(20000)
        return ctx

    def ouvrir(self, page, nom_url, *args):
        page.goto(self.live_server_url + reverse(nom_url, args=args), wait_until="domcontentloaded")
        page.wait_for_load_state("load")
        return page

    def sans_debordement(self, page, quoi):
        largeurs = page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
        self.assertLessEqual(largeurs[0], largeurs[1] + 1, f"débordement horizontal sur {quoi} : {largeurs}")

    def capture(self, page, nom, attente=900, **kw):
        page.wait_for_timeout(attente)
        page.screenshot(path=str(CAPTURES / f"{nom}.png"), **kw)

    def participant(self, i, photo=False, avec_piece=True, categorie="STANDARD"):
        u = Utilisateur.objects.create_user(f"p{i}", password=MDP, first_name=f"Prenom{i}", last_name=f"Nom{i:02d}")
        insc = Inscription.inscrire(self.e, u, self.std, categorie=categorie)
        if avec_piece:
            Document.objects.create(inscription=insc, type_document="IDENTITE", fichier=SimpleUploadedFile("c.pdf", PDF), nom_original="c.pdf")
        if photo:
            from django.core.files.base import ContentFile
            from .models import traiter_photo_badge
            f = SimpleUploadedFile("p.png", png_octets(), content_type="image/png")
            insc.badge_photo.save("p.jpg", traiter_photo_badge(f), save=True)
        return insc

    # =========================================================== 1 + 5 : badges de l'organisateur, impression A4
    def test_badges_organisateur_selection_et_impression_a4(self):
        inscrits = [self.participant(i, photo=(i % 3 == 0), categorie=("VIP" if i == 1 else "STANDARD")) for i in range(9)]
        ctx = self.contexte("org")
        page = ctx.new_page()
        self.ouvrir(page, "participants:badges_evenement", self.e.pk)
        page.wait_for_selector(".bg-item")
        self.assertEqual(page.locator(".bg-item").count(), 9)
        self.assertEqual(page.inner_text("#bgm-n"), "0")
        self.assertTrue(page.locator("#bgm-sel").is_disabled())
        # Option A : tout sélectionner / tout désélectionner
        page.click("#bgm-all")
        self.assertEqual(page.inner_text("#bgm-n"), "9")
        self.assertEqual(page.locator(".bg-item.is-sel").count(), 9)
        page.click("#bgm-none")
        self.assertEqual(page.inner_text("#bgm-n"), "0")
        # Option B : trois cases cochées, compteur dynamique
        for k in (0, 3, 6):
            page.locator(".bgm-cb").nth(k).check()
        self.assertEqual(page.inner_text("#bgm-n"), "3")
        self.assertFalse(page.locator("#bgm-sel").is_disabled())
        self.capture(page, "badges_organisateur_desktop", attente=1500)

        # rendu imprimé de la sélection : seulement 3 badges, aucun menu / bouton / case
        page.emulate_media(media="print")
        self.assertEqual(page.locator(".bg-item:visible").count(), 3)
        for sel in (".app-side", ".app-top", ".bgm-bar", ".bg-pick", ".page-banner", ".app-foot"):
            self.assertFalse(page.locator(sel).first.is_visible(), f"{sel} visible à l'impression")
        page.pdf(path=str(CAPTURES / "badges_selection_3.pdf"), format="A4", print_background=True, prefer_css_page_size=True)
        self.assertEqual(nb_pages(CAPTURES / "badges_selection_3.pdf"), 1)

        # tous les badges : 9 badges = 3 pages A4 (4 + 4 + 1), aucun badge coupé entre deux pages
        page.emulate_media(media="screen")
        page.click("#bgm-all")
        page.emulate_media(media="print")
        self.assertEqual(page.locator(".bg-item:visible").count(), 9)
        chemin = CAPTURES / "badges_tous_9.pdf"
        page.pdf(path=str(chemin), format="A4", print_background=True, prefer_css_page_size=True)
        self.assertEqual(nb_pages(chemin), 3)
        try:
            from pypdf import PdfReader
        except ImportError:                                        # pypdf absent : l'analyse du texte est faite à part
            PdfReader = None
        if PdfReader:
            textes = [p.extract_text() or "" for p in PdfReader(str(chemin)).pages]
            self.assertEqual([len(re.findall(r"Nom0\d", t)) for t in textes], [4, 4, 1])
            for insc in inscrits:                                  # nom et code du billet sur la MÊME page : badge entier
                nom = insc.participant.last_name
                page_nom = [k for k, t in enumerate(textes) if nom in t]
                page_code = [k for k, t in enumerate(textes) if insc.code_court in t]
                self.assertEqual(page_nom, page_code, f"badge de {nom} coupé entre deux pages")
        page.screenshot(path=str(CAPTURES / "badges_apercu_impression.png"), full_page=True)
        # un « Imprimer » réel déclenche bien window.print()
        page.emulate_media(media="screen")
        page.evaluate("window.__imp = 0; window.print = () => { window.__imp++; }; 0")
        page.click("#bgm-print-all")
        self.assertEqual(page.evaluate("window.__imp"), 1)
        page.click("#bgm-none")
        page.locator(".bgm-cb").nth(1).check()
        page.click("#bgm-sel")
        self.assertEqual(page.evaluate("window.__imp"), 2)
        ctx.close()

        # mobile
        mob = self.contexte("org", 390, 844, is_mobile=True, has_touch=True).new_page()
        self.ouvrir(mob, "participants:badges_evenement", self.e.pk)
        mob.wait_for_selector(".bg-item")
        self.sans_debordement(mob, "badges organisateur mobile")
        self.capture(mob, "badges_organisateur_mobile", full_page=False)

        # autre organisateur : refus
        autre = self.contexte("org2").new_page()
        rep = autre.goto(self.live_server_url + reverse("participants:badges_evenement", args=[self.e.pk]))
        self.assertEqual(rep.status, 403)

    # =========================================================== 1 + 5 : badge du participant, photo facultative
    def test_badge_participant_sans_impression_photo_facultative(self):
        insc = self.participant(100, avec_piece=False)               # premier participant : pièce manquante
        Inscription.objects.filter(pk=insc.pk).update(participant=self.a)
        insc.refresh_from_db()
        ctx = self.contexte("amel")
        page = ctx.new_page()
        self.ouvrir(page, "participants:badge", insc.pk)
        self.assertIn("document obligatoire", page.inner_text("main").lower())   # verrouillé sans pièce d'identité
        self.assertEqual(page.locator(".bg-card").count(), 0)
        self.capture(page, "badge_verrouille_piece_manquante")
        Document.objects.create(inscription=insc, type_document="IDENTITE", fichier=SimpleUploadedFile("c.pdf", PDF), nom_original="c.pdf")

        self.ouvrir(page, "participants:badge", insc.pk)
        self.assertEqual(page.locator(".bg-card").count(), 1)
        self.assertEqual(page.get_by_role("button", name=re.compile("Imprimer", re.I)).count(), 0)    # plus d'impression
        self.assertEqual(page.locator("a[download]").count(), 0)                                      # ni téléchargement
        page.emulate_media(media="print")
        self.assertFalse(page.locator(".bg-card").first.is_visible())                                  # Ctrl+P n'imprime rien
        page.emulate_media(media="screen")

        # cas B : sans photo, aucun cadre vide, infos recentrées entre la marque et le séparateur
        self.assertEqual(page.locator(".bg-photo").count(), 0)
        marge = page.evaluate("""() => { const r = s => document.querySelector(s).getBoundingClientRect();
            const z = r('.bg-id'), p = r('.bg-prenom'), n = r('.bg-nom');
            return Math.abs((p.top + n.bottom) / 2 - (z.top + z.bottom) / 2); }""")
        self.assertLess(marge, 4, f"identité mal centrée sans photo (écart {marge}px)")
        sans_photo = page.locator(".bg-card").screenshot(path=str(CAPTURES / "badge_sans_photo.png"))

        # cas A : ajout d'une photo avec aperçu immédiat et animation douce
        chemin = Path(self.docs) / "portrait.png"
        chemin.write_bytes(png_octets())
        page.set_input_files("input[type=file]", str(chemin))
        page.wait_for_selector(".bg-card.has-photo")
        page.wait_for_timeout(700)
        boite = page.locator(".bg-photo").bounding_box()
        self.assertGreater(boite["width"], 80)                       # photo visible (≈ 27 mm)
        self.assertAlmostEqual(boite["width"], boite["height"], delta=2)
        self.assertGreater(page.evaluate("document.querySelector('.bg-photo img').naturalWidth"), 0)
        page.locator(".bg-card").screenshot(path=str(CAPTURES / "badge_avec_photo_apercu.png"))
        self.assertLessEqual(page.evaluate("document.querySelector('.bg-nom').getBoundingClientRect().bottom"),
                             page.evaluate("document.querySelector('.bg-sep').getBoundingClientRect().top"))   # rien ne déborde
        page.click("#bg-form button[type=submit]")
        page.wait_for_function("window.__bgSaved === true", timeout=15000)
        insc.refresh_from_db()
        self.assertTrue(insc.badge_photo)
        page.wait_for_function("!document.documentElement.classList.contains('bga-arm')", timeout=15000)
        self.assertTrue(page.locator(".bg-card.has-photo .bg-photo img").is_visible())
        self.assertGreater(page.evaluate("document.querySelector('.bg-photo img').naturalWidth"), 0)       # servie par la vue privée
        self.capture(page, "badge_participant_avec_photo_desktop", full_page=True)

        # remplacement, puis fichier invalide côté navigateur
        page.set_input_files("input[type=file]", str(chemin))
        page.wait_for_timeout(500)
        faux = Path(self.docs) / "faux.txt"
        faux.write_text("pas une image")
        page.set_input_files("input[type=file]", str(faux))
        self.assertIn("Format non accepté", page.inner_text("#bg-photo-err"))
        # suppression
        self.ouvrir(page, "participants:badge", insc.pk)
        page.check("#id_supprimer_photo")
        page.wait_for_function("!document.querySelector('.bg-card').classList.contains('has-photo')")
        page.click("#bg-form button[type=submit]")
        page.wait_for_function("window.__bgSaved === true", timeout=15000)
        insc.refresh_from_db()
        self.assertFalse(insc.badge_photo)
        self.assertEqual(page.locator(".bg-photo").count(), 0)
        ctx.close()

        # mobile
        mob = self.contexte("amel", 390, 844, is_mobile=True, has_touch=True).new_page()
        self.ouvrir(mob, "participants:badge", insc.pk)
        self.sans_debordement(mob, "badge participant mobile")
        self.capture(mob, "badge_participant_mobile", full_page=True)

    def test_badge_imprime_avec_et_sans_photo_cote_a_cote(self):
        self.participant(1, photo=True, categorie="VIP")
        self.participant(2, photo=False)
        self.participant(3, photo=True)
        self.participant(4, photo=False, categorie="INTERVENANT")
        page = self.contexte("org").new_page()
        self.ouvrir(page, "participants:badges_evenement", self.e.pk)
        page.click("#bgm-all")
        page.wait_for_timeout(800)
        page.emulate_media(media="print")
        page.screenshot(path=str(CAPTURES / "badges_planche_avec_sans_photo.png"), full_page=True)
        # sans photo : pas de cadre ; avec photo : cadre rond visible
        self.assertEqual(page.locator(".bg-card[data-photo='0'] .bg-photo").count(), 0)
        self.assertEqual(page.locator(".bg-card[data-photo='1'] .bg-photo:visible").count(), 2)

    # =========================================================== 4 : avis — étoiles interactives (n°25)
    def avis_possible(self):
        insc = Inscription.inscrire(self.e, self.a, self.std)
        Evenement.objects.filter(pk=self.e.pk).update(date_debut=timezone.now() - timedelta(days=2),
                                                      date_fin=timezone.now() - timedelta(days=1))
        Inscription.objects.filter(pk=insc.pk).update(present=True)
        return insc

    def test_etoiles_interactives_desktop(self):
        insc = self.avis_possible()
        ctx = self.contexte("amel")
        page = ctx.new_page()
        self.ouvrir(page, "participants:avis", insc.pk)
        stars = page.locator(".av-star")
        self.assertEqual(stars.count(), 5)
        self.assertEqual(page.locator(".av-star.lit").count(), 0)                       # état non sélectionné
        stars.nth(3).hover()                                                            # survol progressif jusqu'à la 4e
        page.wait_for_timeout(350)
        self.assertEqual(page.locator(".av-star.hov").count(), 4)
        self.capture(page, "avis_etoiles_survol_desktop", attente=100)
        page.mouse.move(5, 5)
        page.wait_for_timeout(200)
        self.assertEqual(page.locator(".av-star.hov").count(), 0)
        stars.nth(3).click()                                                            # clic : la note est conservée
        page.wait_for_timeout(150)
        self.assertTrue(page.locator("#id_note_3").is_checked())
        self.assertEqual(page.locator(".av-star.lit").count(), 4)                       # état sélectionné
        self.assertIn("4/5", page.inner_text(".av-out"))
        self.assertTrue(page.locator(".av-star.glow").count() >= 1)                     # éclat lumineux discret
        page.mouse.move(5, 5)
        page.wait_for_timeout(900)
        self.assertEqual(page.locator(".av-star.lit").count(), 4)                       # conservée après la sortie du survol
        page.fill("textarea", "Une soirée magnifique, organisation parfaite.")
        self.capture(page, "avis_etoiles_selection_desktop", attente=200)
        page.click("main button[type=submit]")
        page.wait_for_load_state("load")
        self.assertEqual(Avis.objects.get(inscription=insc).note, 4)                    # note enregistrée correctement
        # clavier : flèches sur le groupe de radios
        self.ouvrir(page, "participants:avis_modifier", Avis.objects.get().pk)
        self.assertEqual(page.locator(".av-star.lit").count(), 4)                       # note existante restituée
        page.locator("#id_note_4").focus()
        page.keyboard.press("Space")
        page.wait_for_timeout(100)
        self.assertEqual(page.locator(".av-star.lit").count(), 5)
        ctx.close()

    def test_etoiles_interactives_mobile_toucher(self):
        insc = self.avis_possible()
        ctx = self.contexte("amel", 390, 844, is_mobile=True, has_touch=True)
        page = ctx.new_page()
        self.ouvrir(page, "participants:avis", insc.pk)
        self.sans_debordement(page, "formulaire d'avis mobile")
        boite = page.locator(".av-star").first.bounding_box()
        self.assertGreaterEqual(min(boite["width"], boite["height"]), 44)               # cible tactile suffisante
        page.locator(".av-star").nth(4).tap()
        page.wait_for_timeout(200)
        self.assertEqual(page.locator(".av-star.lit").count(), 5)
        self.assertTrue(page.locator("#id_note_4").is_checked())
        self.capture(page, "avis_etoiles_mobile", attente=800)
        page.locator(".av-star").nth(1).tap()
        self.assertEqual(page.locator(".av-star.lit").count(), 2)
        with page.expect_navigation():
            page.tap("main button[type=submit]")
        self.assertEqual(Avis.objects.get(inscription=insc).note, 2)
        ctx.close()

    def test_etoiles_reduced_motion(self):
        insc = self.avis_possible()
        ctx = self.contexte("amel", reduced_motion="reduce")
        page = ctx.new_page()
        self.ouvrir(page, "participants:avis", insc.pk)
        page.locator(".av-star").nth(2).click()
        page.wait_for_timeout(100)
        self.assertEqual(page.locator(".av-star.lit").count(), 3)                       # la sélection fonctionne
        self.assertEqual(page.locator(".av-star.glow").count(), 0)                      # sans animation d'éclat
        duree = page.evaluate("getComputedStyle(document.querySelector('.av-star svg')).transitionDuration")
        self.assertLess(float(duree.rstrip("s")), 0.001)                                 # transitions neutralisées
        ctx.close()

    # =========================================================== 4 : avis — révélation (n°26)
    def beaucoup_d_avis(self, n=12):
        Evenement.objects.filter(pk=self.e.pk).update(date_debut=timezone.now() - timedelta(days=2),
                                                      date_fin=timezone.now() - timedelta(days=1))
        textes = ["Organisation impeccable, accueil chaleureux et programme riche.", "Très belle soirée, je recommande.",
                  "", "Un peu d'attente à l'entrée mais le concert valait le coup.", "Ambiance exceptionnelle !"]
        for k in range(n):
            u = Utilisateur.objects.create_user(f"r{k}", password=MDP, first_name=f"Rim{k}", last_name="Test")
            insc = Inscription.objects.create(evenement=self.e, participant=u, present=True)
            Avis.objects.create(inscription=insc, note=1 + (k * 2) % 5, commentaire=textes[k % 5])

    def test_revelation_des_avis_progressive(self):
        self.beaucoup_d_avis(12)
        ctx = self.contexte("org", 1440, 700)
        page = ctx.new_page()
        self.ouvrir(page, "participants:avis_liste")
        page.wait_for_selector(".avr-list.avr-js")
        cartes = page.locator(".avr-card")
        self.assertEqual(cartes.count(), 12)
        # les cartes hors écran ne sont pas encore révélées (opacité 0), les premières apparaissent progressivement
        dernier = cartes.nth(11)
        self.assertEqual(page.evaluate("getComputedStyle(document.querySelectorAll('.avr-card')[11]).opacity"), "0")
        page.wait_for_timeout(1800)
        self.assertGreaterEqual(page.locator(".avr-card.is-in").count(), 2)
        self.assertEqual(page.evaluate("getComputedStyle(document.querySelectorAll('.avr-card')[0]).opacity"), "1")
        self.capture(page, "avis_revelation_desktop", attente=300)
        dernier.scroll_into_view_if_needed()
        page.wait_for_timeout(2200)
        self.assertEqual(page.locator(".avr-card.is-in").count(), 12)                   # tout finit révélé
        self.assertEqual(page.evaluate("getComputedStyle(document.querySelectorAll('.avr-card')[11]).opacity"), "1")
        self.assertEqual(page.evaluate("getComputedStyle(document.querySelectorAll('.avr-card')[11].querySelector('.avs-i')).opacity"), "1")
        page.evaluate("window.scrollTo(0, 0)")
        self.capture(page, "avis_liste_complete_desktop", attente=300, full_page=True)
        ctx.close()
        # mobile
        mob = self.contexte("org", 390, 844, is_mobile=True, has_touch=True).new_page()
        self.ouvrir(mob, "participants:avis_liste")
        mob.wait_for_selector(".avr-list.avr-js")
        self.sans_debordement(mob, "avis mobile")
        mob.evaluate("window.scrollTo(0, 640)")
        mob.wait_for_timeout(2500)
        self.capture(mob, "avis_revelation_mobile", attente=200)

    def test_revelation_reduced_motion_et_etat_vide(self):
        self.beaucoup_d_avis(4)
        ctx = self.contexte("org", reduced_motion="reduce")
        page = ctx.new_page()
        self.ouvrir(page, "participants:avis_liste")
        self.assertEqual(page.locator(".avr-list.avr-js").count(), 0)                   # aucune animation armée
        self.assertEqual(page.evaluate("getComputedStyle(document.querySelectorAll('.avr-card')[3]).opacity"), "1")
        ctx.close()
        vide = self.contexte("org2").new_page()
        self.ouvrir(vide, "participants:avis_liste")
        self.assertIn("aucun avis pour le moment", vide.inner_text("main").lower())
        self.capture(vide, "avis_etat_vide")

    def test_detail_avis_et_moderation_conservee(self):
        self.beaucoup_d_avis(2)
        ctx = self.contexte("org")
        page = ctx.new_page()
        self.ouvrir(page, "participants:avis_liste")
        page.wait_for_timeout(1500)
        pk = Avis.objects.first().pk
        self.ouvrir(page, "participants:avis_detail", pk)
        page.wait_for_selector(".avr-card.is-in, .avr-card")
        page.wait_for_timeout(2000)
        self.capture(page, "avis_detail_desktop", attente=100)
        self.ouvrir(page, "participants:avis_supprimer", pk)
        page.click("main button[type=submit]")
        page.wait_for_load_state("load")
        self.assertFalse(Avis.objects.filter(pk=pk).exists())                            # modération toujours fonctionnelle
        ctx.close()

    # =========================================================== 2 : pièce d'identité obligatoire
    def test_document_obligatoire_parcours(self):
        insc = Inscription.inscrire(self.e, self.a, self.std)
        ctx = self.contexte("amel")
        page = ctx.new_page()
        self.ouvrir(page, "participants:documents", insc.pk)
        self.assertIn("Document obligatoire", page.inner_text("main"))
        self.capture(page, "document_obligatoire_desktop", full_page=True)
        page.click("main form button[type=submit]")                                   # sans fichier : le navigateur bloque déjà
        self.assertEqual(insc.documents.count(), 0)
        page.evaluate("document.querySelector('main form[enctype]').noValidate = true")  # on neutralise la vérification du navigateur
        page.click("main form button[type=submit]")                                   # pour prouver que le SERVEUR refuse aussi
        page.wait_for_load_state("load")
        self.assertIn("Document obligatoire : joignez votre pièce d'identité", page.inner_text("main"))
        self.assertEqual(insc.documents.count(), 0)
        self.capture(page, "document_obligatoire_erreur", full_page=True)
        faux = Path(self.docs) / "faux.pdf"
        faux.write_bytes(b"<html>pas un pdf</html>")
        page.set_input_files("input[type=file]", str(faux))
        page.click("main form button[type=submit]")
        page.wait_for_load_state("load")
        self.assertEqual(insc.documents.count(), 0)
        bon = Path(self.docs) / "cin.pdf"
        bon.write_bytes(PDF)
        page.set_input_files("input[type=file]", str(bon))
        page.click("main form button[type=submit]")
        page.wait_for_load_state("load")
        self.assertEqual(insc.documents.count(), 1)
        self.assertNotIn("Document obligatoire :", page.inner_text("main").split("Déposer un document")[0])
        self.capture(page, "document_depose_desktop", full_page=True)
        mob = self.contexte("amel", 390, 844, is_mobile=True, has_touch=True).new_page()
        self.ouvrir(mob, "participants:documents", insc.pk)
        self.sans_debordement(mob, "documents mobile")
        # l'organisateur consulte / valide
        org = self.contexte("org").new_page()
        self.ouvrir(org, "participants:documents", insc.pk)
        org.select_option("select[name=statut]", "VALIDE")
        org.click("td.row-actions form button[type=submit]")
        org.wait_for_load_state("load")
        self.assertEqual(insc.documents.get().statut, "VALIDE")
        self.capture(org, "document_organisateur_desktop")

    # =========================================================== 3 : occupation masquée des événements terminés
    def test_occupation_selon_etat_de_l_evenement(self):
        Inscription.inscrire(self.e, self.a, self.std)
        page = self.contexte("org").new_page()
        self.ouvrir(page, "participants:tableau_de_bord", self.e.pk)
        self.assertIn("de remplissage", page.inner_text("main"))                         # à venir
        self.capture(page, "occupation_a_venir")
        Evenement.objects.filter(pk=self.e.pk).update(date_debut=timezone.now() - timedelta(hours=1),
                                                      date_fin=timezone.now() + timedelta(hours=1))
        self.ouvrir(page, "participants:tableau_de_bord", self.e.pk)
        self.assertIn("de remplissage", page.inner_text("main"))                         # en cours
        Evenement.objects.filter(pk=self.e.pk).update(date_debut=timezone.now() - timedelta(days=2),
                                                      date_fin=timezone.now() - timedelta(days=1))
        self.ouvrir(page, "participants:tableau_de_bord", self.e.pk)
        self.assertNotIn("de remplissage", page.inner_text("main"))                      # terminé
        self.assertIn("de présence", page.inner_text("main"))
        self.capture(page, "occupation_termine")

    # =========================================================== badge v2 : composition et animation après enregistrement
    def titulaire_avec_piece(self, **kw):
        insc = self.participant(200, avec_piece=False)
        Inscription.objects.filter(pk=insc.pk).update(participant=self.a)
        insc.refresh_from_db()
        Document.objects.create(inscription=insc, type_document="IDENTITE", fichier=SimpleUploadedFile("c.pdf", PDF), nom_original="c.pdf")
        for k, v in kw.items():
            setattr(insc, k, v)
        insc.save()
        return insc

    def geometrie(self, page):
        """Rectangles clés du badge : permet de prouver l'absence de chevauchement et de débordement."""
        return page.evaluate("""() => { const q = s => { const e = document.querySelector('.bg-card ' + s); return e ? e.getBoundingClientRect().toJSON() : null; };
            const c = document.querySelector('.bg-card').getBoundingClientRect().toJSON();
            return {card: c, band: q('.bg-band'), brand: q('.bg-brand'), id: q('.bg-id'), photo: q('.bg-photo'), prenom: q('.bg-prenom'),
                    nom: q('.bg-nom'), org: q('.bg-org'), sep: q('.bg-sep'), evt: q('.bg-evt'), meta: q('.bg-meta'), qr: q('.bg-qrbox'), code: q('.bg-code')}; }""")

    def verifier_composition(self, g, avec_photo):
        ordre = ["band", "brand", "id", "sep", "evt", "meta", "qr", "code"]
        for a, b in zip(ordre, ordre[1:]):                                  # aucun bloc ne chevauche le suivant
            self.assertLessEqual(g[a]["bottom"], g[b]["top"] + 1.0, f"{a} chevauche {b}")
        self.assertLessEqual(g["code"]["bottom"], g["card"]["bottom"], "contenu hors du badge")
        if avec_photo:
            self.assertIsNotNone(g["photo"])
            self.assertGreaterEqual(g["photo"]["top"], g["brand"]["bottom"] + 6, f"photo trop près du logo {({k:(round(v['top']),round(v['bottom'])) for k,v in g.items() if v})}")
            self.assertGreaterEqual(g["photo"]["top"], g["id"]["top"])
            self.assertLessEqual(g["prenom"]["top"], g["prenom"]["bottom"])
            self.assertGreaterEqual(g["prenom"]["top"], g["photo"]["bottom"] + 3, "prénom collé à la photo")
        else:
            self.assertIsNone(g["photo"])
        last = g["org"] or g["nom"] or g["prenom"]
        self.assertLessEqual(last["bottom"], g["id"]["bottom"] + 1, f"identité qui déborde {g} fit={getattr(self, '_fit', None)}")
        self.assertGreaterEqual(g["qr"]["width"], 100, "QR trop petit")

    def test_badge_v2_composition_quatre_cas_desktop_mobile(self):
        insc = self.titulaire_avec_piece()
        for nom, largeur, haut, kw in (("desktop", 1440, 900, {}), ("mobile", 390, 844, {"is_mobile": True, "has_touch": True})):
            page = self.contexte("amel", largeur, haut, **kw).new_page()
            # 1. sans photo
            self.ouvrir(page, "participants:badge", insc.pk)
            page.wait_for_timeout(600)
            self.verifier_composition(self.geometrie(page), False)
            page.locator(".bg-card").screenshot(path=str(CAPTURES / f"apres_badge_sans_photo_{nom}.png"))
            # 2. avec photo
            chemin = Path(self.docs) / "portrait.png"
            chemin.write_bytes(png_octets())
            page.set_input_files("input[type=file]", str(chemin))
            page.wait_for_timeout(1100)
            self.verifier_composition(self.geometrie(page), True)
            page.locator(".bg-card").screenshot(path=str(CAPTURES / f"apres_badge_avec_photo_{nom}.png"))
        insc.refresh_from_db()
        self.assertFalse(insc.badge_photo)                                 # aperçu seulement : rien n'a été enregistré

    def test_badge_v2_contenu_long_sans_debordement(self):
        self.e.titre = "Grand Festival International de Musique et des Arts Vivants de Carthage"
        self.e.save()
        insc = self.titulaire_avec_piece(badge_organisation="Directrice du développement international")
        Utilisateur.objects.filter(pk=self.a.pk).update(first_name="Marie-Antoinette", last_name="De La Fontaine-Castellane")
        from django.core.files.base import ContentFile
        from .models import traiter_photo_badge
        insc.badge_photo.save("p.jpg", traiter_photo_badge(SimpleUploadedFile("p.png", png_octets(), content_type="image/png")), save=True)
        page = self.contexte("amel").new_page()
        self.ouvrir(page, "participants:badge", insc.pk)
        page.wait_for_timeout(900)
        self._fit = page.evaluate("[document.querySelector('.bg-card').style.getPropertyValue('--fit'), document.querySelector('.bg-id-in').offsetHeight, document.querySelector('.bg-id').clientHeight, document.querySelector('.bg-prenom').offsetHeight, document.querySelector('.bg-nom').offsetHeight, document.querySelector('.bg-org').offsetHeight]")
        self.verifier_composition(self.geometrie(page), True)
        page.locator(".bg-card").screenshot(path=str(CAPTURES / "apres_badge_contenu_long.png"))

    def enregistrer_et_suivre(self, page, nom_capture, delai_pose=700):
        """Clique « Enregistrer » (réponse du serveur retardée pour voir le chargement), puis capture l'animation."""
        import time
        page.route("**/participants/inscription/*/badge/", lambda r: (time.sleep(0.8), r.continue_()) if r.request.method == "POST" else r.continue_())
        page.click("#bg-save")
        page.wait_for_selector("#bg-save.is-loading", timeout=3000)           # état de chargement pendant l'enregistrement réel
        self.assertIn("Enregistrement", page.inner_text("#bg-save"))
        page.screenshot(path=str(CAPTURES / f"{nom_capture}_1_chargement.png"))
        page.wait_for_function("window.__bgSaved === true", timeout=15000)    # page rechargée APRÈS confirmation du serveur
        return time.time()

    def test_badge_v2_animation_apres_enregistrement_desktop(self):
        insc = self.titulaire_avec_piece()
        ctx = self.contexte("amel", 1440, 900)
        page = ctx.new_page()
        page.on("pageerror", lambda e: self.fail(f"erreur JS : {e}"))
        self.ouvrir(page, "participants:badge", insc.pk)
        self.capture(page, "avant_badge_page_desktop", attente=200, full_page=True)
        chemin = Path(self.docs) / "portrait.png"
        chemin.write_bytes(png_octets())
        page.set_input_files("input[type=file]", str(chemin))
        page.fill("#id_badge_organisation", "Orchestre National")
        self.assertTrue(page.locator("#bg-draft.on").is_visible())             # mention « aperçu non enregistré »
        page.click("#bg-preview")                                              # prévisualisation sans enregistrer
        page.wait_for_timeout(1200)
        insc.refresh_from_db()
        self.assertEqual((bool(insc.badge_photo), insc.badge_organisation), (False, ""))
        page.screenshot(path=str(CAPTURES / "badge_v2_previsualisation_desktop.png"))
        self.assertGreater(page.evaluate("window.pageYOffset"), 0)             # la page a défilé vers le badge
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        t0 = self.enregistrer_et_suivre(page, "badge_v2_desktop")
        # --- l'animation vient de démarrer : badge masqué au tout début puis révélé progressivement
        etats = []
        for k, attente in enumerate((300, 900, 1100, 1100, 1000, 3000), start=2):
            page.wait_for_timeout(attente)
            etats.append(page.evaluate("document.querySelector('.bg-card').getAnimations().length"))
            page.screenshot(path=str(CAPTURES / f"badge_v2_desktop_{k}_animation.png"))
        self.assertTrue(any(n > 0 for n in etats[:3]), f"aucune animation en cours : {etats}")
        page.wait_for_timeout(2500)
        # --- état final : badge visible, entier, sous la barre du haut, message affiché, photo présente
        fin = page.evaluate("""() => { const c = document.querySelector('.bg-card'), r = c.getBoundingClientRect(), bar = document.querySelector('.app-top').getBoundingClientRect();
            return {vis: getComputedStyle(c).visibility, op: getComputedStyle(c).opacity, top: r.top, bottom: r.bottom, h: innerHeight, barBottom: bar.bottom,
                    arm: document.documentElement.classList.contains('bga-arm'), toast: document.getElementById('bg-toast').getBoundingClientRect().height,
                    photo: !!document.querySelector('.bg-card.has-photo .bg-photo img'), y: pageYOffset}; }""")
        self.assertEqual((fin["vis"], fin["op"], fin["arm"]), ("visible", "1", False))
        self.assertGreaterEqual(fin["top"], fin["barBottom"], "en-tête du badge sous la barre du haut")
        self.assertLessEqual(fin["bottom"], fin["h"], "badge non entièrement visible")
        self.assertGreater(fin["toast"], 20)
        self.assertTrue(fin["photo"])
        self.assertIn("Badge mis à jour avec succès", page.inner_text("#bg-toast"))
        insc.refresh_from_db()
        self.assertTrue(insc.badge_photo)
        self.assertEqual(insc.badge_organisation, "Orchestre National")
        page.screenshot(path=str(CAPTURES / "badge_v2_desktop_final.png"))
        # --- une actualisation ne rejoue pas l'animation, et le badge reste affiché
        page.reload()
        page.wait_for_load_state("load")
        self.assertFalse(page.evaluate("!!window.__bgArm || !!window.__bgSaved"))
        self.assertEqual(page.evaluate("document.querySelector('.bg-card').getAnimations().length"), 0)
        self.assertEqual(page.evaluate("getComputedStyle(document.querySelector('.bg-card')).visibility"), "visible")
        self.assertFalse(page.locator("#bg-toast.on").count())
        # --- remplacement de la photo, puis suppression : même enchaînement, badge toujours affiché
        page.route("**/participants/inscription/*/badge/", lambda r: r.continue_())
        page.set_input_files("input[type=file]", str(chemin))
        page.wait_for_timeout(900)
        page.click("#bg-save")
        page.wait_for_function("window.__bgSaved === true", timeout=15000)
        page.wait_for_timeout(7500)
        self.assertEqual(page.evaluate("getComputedStyle(document.querySelector('.bg-card')).visibility"), "visible")
        self.assertTrue(page.locator(".bg-card.has-photo").count())
        page.check("#id_supprimer_photo")
        page.wait_for_function("!document.querySelector('.bg-card').classList.contains('has-photo')")
        page.click("#bg-save")
        page.wait_for_function("window.__bgSaved === true", timeout=15000)
        page.wait_for_timeout(7500)
        insc.refresh_from_db()
        self.assertFalse(insc.badge_photo)
        self.assertEqual(page.evaluate("getComputedStyle(document.querySelector('.bg-card')).visibility"), "visible")
        self.assertEqual(page.locator(".bg-photo").count(), 0)
        self.verifier_composition(self.geometrie(page), False)
        page.screenshot(path=str(CAPTURES / "badge_v2_desktop_apres_suppression.png"))
        ctx.close()

    def test_badge_v2_animation_mobile(self):
        insc = self.titulaire_avec_piece()
        page = self.contexte("amel", 390, 844, is_mobile=True, has_touch=True).new_page()
        page.on("pageerror", lambda e: self.fail(f"erreur JS : {e}"))
        self.ouvrir(page, "participants:badge", insc.pk)
        chemin = Path(self.docs) / "portrait.png"
        chemin.write_bytes(png_octets())
        page.set_input_files("input[type=file]", str(chemin))
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        self.enregistrer_et_suivre(page, "badge_v2_mobile")
        for k, attente in enumerate((500, 1300, 1500, 1500, 5000), start=2):
            page.wait_for_timeout(attente)
            page.screenshot(path=str(CAPTURES / f"badge_v2_mobile_{k}_animation.png"))
        fin = page.evaluate("""() => { const r = document.querySelector('.bg-card').getBoundingClientRect(), bar = document.querySelector('.app-top').getBoundingClientRect();
            return {top: r.top, bottom: r.bottom, h: innerHeight, barBottom: bar.bottom, vis: getComputedStyle(document.querySelector('.bg-card')).visibility}; }""")
        self.assertEqual(fin["vis"], "visible")
        self.assertGreaterEqual(fin["top"], fin["barBottom"] - 1)
        insc.refresh_from_db()
        self.assertTrue(insc.badge_photo)
        self.sans_debordement(page, "badge mobile après animation")

    def test_badge_v2_reduced_motion(self):
        insc = self.titulaire_avec_piece()
        page = self.contexte("amel", reduced_motion="reduce").new_page()
        self.ouvrir(page, "participants:badge", insc.pk)
        chemin = Path(self.docs) / "portrait.png"
        chemin.write_bytes(png_octets())
        page.set_input_files("input[type=file]", str(chemin))
        page.click("#bg-save")
        page.wait_for_function("window.__bgSaved === true", timeout=15000)
        page.wait_for_timeout(600)
        self.assertFalse(page.evaluate("document.documentElement.classList.contains('bga-arm')"))     # jamais de badge masqué
        self.assertEqual(page.evaluate("document.querySelector('.bg-card').getAnimations().length"), 0)
        self.assertTrue(page.locator("#bg-toast.on").count())                                           # message affiché sans animation
        self.assertEqual(page.evaluate("getComputedStyle(document.querySelector('.bg-card')).visibility"), "visible")

    def test_badge_v2_fichier_invalide_pas_d_animation(self):
        insc = self.titulaire_avec_piece()
        page = self.contexte("amel").new_page()
        self.ouvrir(page, "participants:badge", insc.pk)
        faux = Path(self.docs) / "faux.png"
        faux.write_bytes(bytes([0x89]) + b"PNG" + bytes([13, 10, 26, 10]) + b"pas une image")
        page.evaluate("document.querySelector('input[type=file]').removeAttribute('accept')")
        page.set_input_files("input[type=file]", {"name": "faux.png", "mimeType": "image/png", "buffer": faux.read_bytes()})
        page.click("#bg-save")
        page.wait_for_load_state("load")
        page.wait_for_timeout(1500)
        self.assertFalse(page.evaluate("!!window.__bgSaved"))                  # refus du serveur : pas d'animation de succès
        self.assertIn("pas une image valide", page.inner_text("main"))
        insc.refresh_from_db()
        self.assertFalse(insc.badge_photo)

    def test_bouton_inviter_visible_sans_filtre(self):
        for nom, l, h, kw in (("desktop", 1440, 900, {}), ("mobile", 390, 844, {"is_mobile": True, "has_touch": True})):
            page = self.contexte("org", l, h, **kw).new_page()
            self.ouvrir(page, "participants:invitation_liste")          # aucun événement filtré
            bouton = page.locator("#inv-go")
            self.assertTrue(bouton.is_visible())
            page.screenshot(path=str(CAPTURES / f"invitation_bouton_inviter_{nom}.png"))
            bouton.click()                                              # sans choix : reste sur la page, pas d'erreur
            self.assertIn("/invitations/", page.url)
            page.select_option("#inv-evt", index=1)                     # choix de l'événement
            bouton.click()
            page.wait_for_url(f"**/evenement/{self.e.pk}/invitations/envoyer/")
            self.assertTrue(page.locator("form").count() > 0)
