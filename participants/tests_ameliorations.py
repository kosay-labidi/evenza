"""Améliorations avancées du module Participants : badges (impression réservée à l'organisateur, sélection, photo
facultative), pièce d'identité obligatoire, occupation masquée des événements terminés, avis (étoiles / révélation).

    python manage.py test participants.tests_ameliorations --settings=participants.test_settings

Base de données de test isolée (la vraie base n'est jamais utilisée)."""
import re
from datetime import timedelta
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.template import Context, Template
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from evenements.models import Evenement

from .models import Avis, Document, Favori, Inscription
from .tests_metiers import MetiersBase, pdf


def image(fmt="PNG", taille=(800, 600), nom=None, exif=False, couleur=(40, 90, 160)):
    """Vraie image en mémoire (Pillow) sous forme de fichier téléversable."""
    img = Image.new("RGB", taille, couleur)
    sortie = BytesIO()
    options = {}
    if exif and fmt == "JPEG":
        ex = Image.Exif()
        ex[0x010F] = "AppareilSecret"
        options["exif"] = ex.tobytes()
    img.save(sortie, fmt, **options)
    ext = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp", "GIF": "gif"}[fmt]
    return SimpleUploadedFile(nom or f"photo.{ext}", sortie.getvalue(), content_type=f"image/{ext}")


class AmeliorationsBase(MetiersBase):
    def inscrit_avec_piece(self, participant=None, avec_piece=True, **kw):
        insc = Inscription.inscrire(self.e, participant or self.a, self.std, **kw)
        if avec_piece:
            Document.objects.create(inscription=insc, type_document="IDENTITE", fichier=pdf(), nom_original="cin.pdf")
        return insc


# ================================================================== 1. badges : impression réservée à l'organisateur
class BadgesImpressionTests(AmeliorationsBase):
    def setUp(self):
        super().setUp()
        self.i = self.inscrit_avec_piece(self.a)
        self.i_b = self.inscrit_avec_piece(self.b)

    def test_participant_consulte_mais_ne_peut_pas_imprimer(self):
        self.login("a")
        r = self.client.get(reverse("participants:badge", args=[self.i.pk]))
        self.assertContains(r, 'class="bg-card')                      # consultation conservée
        self.assertNotContains(r, "window.print")                     # aucun bouton d'impression
        self.assertNotContains(r, "Imprimer ce badge")
        self.assertNotContains(r, "download")
        self.assertContains(r, "réservée à l'organisateur")
        self.assertContains(r, "@media print{.app-shell{display:none!important}}")   # Ctrl+P n'imprime rien

    def test_organisateur_voit_le_bouton_imprimer_du_badge(self):
        self.login("org")
        r = self.client.get(reverse("participants:badge", args=[self.i.pk]))
        self.assertContains(r, "window.print")
        self.assertNotContains(r, "Personnaliser mon badge")          # la personnalisation reste au titulaire

    def test_interface_organisateur_selection_et_impression(self):
        self.login("org")
        r = self.client.get(reverse("participants:badges_evenement", args=[self.e.pk]))
        self.assertEqual(r.status_code, 200)
        for texte in ("Sélectionner tous", "Tout désélectionner", "Imprimer la sélection", "Imprimer tous les badges",
                      "badge<span id=\"bgm-s\">", "sélectionné"):
            self.assertContains(r, texte)
        self.assertEqual(len(re.findall(r'class="bgm-cb"', r.content.decode())), 2)      # une case par participant
        self.assertContains(r, "Sélectionner le badge de")
        self.assertContains(r, "size:A4")                                                 # format A4
        self.assertContains(r, "break-inside:avoid")                                      # jamais coupés entre deux pages
        self.assertContains(r, ".bg-item:not(.is-sel){display:none!important}")           # seuls les badges choisis
        self.assertContains(r, ".bgm-bar,.bg-tools,.filters,.pagination,.app-foot{display:none!important}")

    def test_aucun_badge_d_un_evenement_non_gere(self):
        url = reverse("participants:badges_evenement", args=[self.e.pk])
        for qui in ("org2", "a"):
            self.login(qui)
            self.assertEqual(self.client.get(url).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)
        self.login("adm")
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_participant_ne_voit_pas_le_badge_d_un_autre(self):
        self.login("a")
        self.assertEqual(self.client.get(reverse("participants:badge", args=[self.i_b.pk])).status_code, 404)
        self.login("org2")
        self.assertEqual(self.client.get(reverse("participants:badge", args=[self.i.pk])).status_code, 404)

    def test_planche_plusieurs_participants_filtre_categorie(self):
        for n in range(3):
            u = self.c.__class__.objects.create_user(f"p{n}", password="x" * 10)
            self.inscrit_avec_piece(u, categorie="VIP")
        self.login("org")
        r = self.client.get(reverse("participants:badges_evenement", args=[self.e.pk]), {"categorie": "VIP"})
        self.assertEqual(len(re.findall(r'class="bgm-cb"', r.content.decode())), 3)
        r = self.client.get(reverse("participants:badges_evenement", args=[self.e.pk]))
        self.assertEqual(len(re.findall(r'class="bgm-cb"', r.content.decode())), 5)

    def test_drapeau_piece_manquante_pour_l_organisateur(self):
        sans = self.inscrit_avec_piece(self.c, avec_piece=False)
        self.login("org")
        r = self.client.get(reverse("participants:badges_evenement", args=[self.e.pk]))
        self.assertContains(r, "Pièce d'identité manquante", count=1)
        self.assertTrue(sans.piece_identite_manquante)


# ================================================================== 5. photo facultative du badge
class BadgePhotoTests(AmeliorationsBase):
    def setUp(self):
        super().setUp()
        self.i = self.inscrit_avec_piece(self.a)
        self.url = reverse("participants:badge", args=[self.i.pk])

    def poster(self, **data):
        base = {"badge_nom": "", "badge_organisation": ""}
        return self.client.post(self.url, {**base, **data})

    def test_badge_sans_photo_ne_reserve_aucun_emplacement(self):
        self.login("a")
        r = self.client.get(self.url)
        html = r.content.decode()
        self.assertContains(r, 'data-photo="0"')
        carte = html[html.index('<div class="bg-id">'):html.index('<div class="bg-sep">')]
        self.assertNotIn("bg-photo", carte)                           # ni cadre vide, ni <img>
        self.assertNotIn("<img", carte)
        self.assertNotIn("has-photo", carte)
        self.assertContains(r, "Sans photo, votre badge reste complet")

    def test_ajout_remplacement_et_suppression(self):
        self.login("a")
        r = self.poster(photo=image("PNG"))
        self.assertRedirects(r, self.url)
        self.i.refresh_from_db()
        premiere = self.i.badge_photo.name
        self.assertTrue(premiere.startswith(f"badges/{self.i.pk}/") and premiere.endswith(".jpg"))
        page = self.client.get(self.url)
        self.assertContains(page, 'data-photo="1"')
        self.assertContains(page, reverse("participants:badge_photo", args=[self.i.pk]))
        self.assertContains(page, "Remplacer ma photo")
        # remplacement : l'ancien fichier est effacé du disque
        stockage = self.i.badge_photo.storage
        self.poster(photo=image("JPEG"))
        self.i.refresh_from_db()
        self.assertNotEqual(self.i.badge_photo.name, premiere)
        self.assertFalse(stockage.exists(premiere))
        # suppression
        courante = self.i.badge_photo.name
        self.poster(supprimer_photo="on")
        self.i.refresh_from_db()
        self.assertFalse(self.i.badge_photo)
        self.assertFalse(stockage.exists(courante))
        self.assertContains(self.client.get(self.url), 'data-photo="0"')

    def test_enregistrer_sans_photo_et_conserver_la_photo_existante(self):
        self.login("a")
        self.assertRedirects(self.poster(badge_nom="Dr A"), self.url)         # photo facultative
        self.i.refresh_from_db()
        self.assertEqual((self.i.badge_nom, bool(self.i.badge_photo)), ("Dr A", False))
        self.poster(photo=image("PNG"))
        nom = Inscription.objects.get(pk=self.i.pk).badge_photo.name
        self.poster(badge_nom="Dr Amel")                                       # nouvel envoi sans fichier : photo gardée
        self.i.refresh_from_db()
        self.assertEqual((self.i.badge_nom, self.i.badge_photo.name), ("Dr Amel", nom))

    def test_image_normalisee_sans_metadonnees(self):
        self.login("a")
        self.poster(photo=image("JPEG", taille=(3000, 2000), exif=True))
        self.i.refresh_from_db()
        with Image.open(self.i.badge_photo.open("rb")) as img:
            self.assertEqual(img.format, "JPEG")
            self.assertEqual(img.size, (480, 480))                    # recadrée en carré et réduite
            self.assertEqual(len(img.getexif()), 0)                   # EXIF / GPS supprimés

    def test_fichiers_dangereux_ou_invalides_refuses(self):
        self.login("a")
        gros = SimpleUploadedFile("gros.png", image("PNG").read() + b"0" * (3 * 1024 * 1024 + 1))
        faux = [
            SimpleUploadedFile("evil.jpg", b"<html><script>alert(1)</script></html>", content_type="image/jpeg"),
            SimpleUploadedFile("shell.php", b"<?php system($_GET['c']); ?>", content_type="image/png"),
            SimpleUploadedFile("cassee.png", bytes([0x89]) + b"PNG" + bytes([13, 10, 26, 10]) + b"pas une vraie image", content_type="image/png"),
            image("GIF"),                                             # format non autorisé
            SimpleUploadedFile("svg.png", b"<svg xmlns='http://www.w3.org/2000/svg'><script/></svg>", content_type="image/png"),
            gros,
        ]
        for f in faux:
            r = self.poster(photo=f)
            self.assertEqual(r.status_code, 400, f.name)
            self.i.refresh_from_db()
            self.assertFalse(self.i.badge_photo, f.name)
        self.assertContains(self.poster(photo=gros), "3 Mo", status_code=400)

    def test_photo_visible_seulement_par_titulaire_et_organisateur(self):
        self.login("a")
        self.poster(photo=image("PNG"))
        url = reverse("participants:badge_photo", args=[self.i.pk])
        r = self.client.get(url)
        self.assertEqual((r.status_code, r["Content-Type"], r["X-Content-Type-Options"]), (200, "image/jpeg", "nosniff"))
        self.assertIn("no-store", r["Cache-Control"])
        r.close()
        self.login("org")
        self.client.get(url).close()
        self.assertEqual(self.client.get(url).status_code, 200)
        for qui in ("b", "org2"):
            self.login(qui)
            self.assertEqual(self.client.get(url).status_code, 404, qui)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_seul_le_titulaire_envoie_une_photo(self):
        self.login("org")
        self.assertEqual(self.poster(photo=image("PNG")).status_code, 404)
        self.login("b")
        self.assertEqual(self.poster(photo=image("PNG")).status_code, 404)
        self.i.refresh_from_db()
        self.assertFalse(self.i.badge_photo)

    def test_photo_integree_au_badge_imprime_par_l_organisateur(self):
        self.login("a")
        self.poster(photo=image("PNG"))
        self.login("org")
        r = self.client.get(reverse("participants:badges_evenement", args=[self.e.pk]))
        self.assertContains(r, 'data-photo="1"')
        self.assertContains(r, reverse("participants:badge_photo", args=[self.i.pk]))

    def test_photo_supprimee_avec_la_reservation(self):
        self.login("a")
        self.poster(photo=image("PNG"))
        self.i.refresh_from_db()
        nom, stockage = self.i.badge_photo.name, self.i.badge_photo.storage
        self.i.delete()
        self.assertFalse(stockage.exists(nom))


# ================================================================== 2. pièce d'identité obligatoire
class PieceIdentiteObligatoireTests(AmeliorationsBase):
    def setUp(self):
        super().setUp()
        self.i = self.inscrit_avec_piece(self.a, avec_piece=False)
        self.url = reverse("participants:documents", args=[self.i.pk])

    def test_mention_document_obligatoire_et_explication(self):
        self.login("a")
        r = self.client.get(self.url)
        self.assertContains(r, "Document obligatoire : pièce d'identité")
        self.assertContains(r, "Document obligatoire</span>")
        self.assertTrue(self.i.piece_identite_manquante)
        self.assertContains(self.client.get(reverse("participants:mes_inscriptions")), "Document obligatoire")
        self.assertContains(self.client.get(self.i.get_absolute_url()), "Document obligatoire")

    def test_depot_sans_fichier_refuse_avec_message(self):
        self.login("a")
        r = self.client.post(self.url, {"type_document": "IDENTITE"})
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, "Document obligatoire : joignez votre pi", status_code=400)
        self.assertFalse(self.i.documents.exists())

    def test_document_valide_accepte_et_debloque_le_badge(self):
        self.login("a")
        badge = reverse("participants:badge", args=[self.i.pk])
        self.assertContains(self.client.get(badge), "Déposer ma pièce d'identité")        # verrouillé
        self.assertNotContains(self.client.get(badge), 'class="bg-card')
        r = self.client.post(self.url, {"type_document": "IDENTITE", "fichier": pdf("cin.pdf")})
        self.assertRedirects(r, self.url)
        self.assertFalse(Inscription.objects.get(pk=self.i.pk).piece_identite_manquante)
        self.assertContains(self.client.get(badge), 'class="bg-card')
        self.assertNotContains(self.client.get(reverse("participants:mes_inscriptions")), "Document obligatoire")

    def test_fichiers_invalides_refuses_cote_serveur(self):
        self.login("a")
        gros = SimpleUploadedFile("gros.pdf", b"%PDF-1.4" + b"0" * (5 * 1024 * 1024 + 1))
        faux = [SimpleUploadedFile("script.html", b"<script>alert(1)</script>"),
                SimpleUploadedFile("faux.pdf", b"<script>pas un pdf</script>"),
                SimpleUploadedFile("faux.png", b"%PDF-1.4 en realite"), gros]
        for f in faux:
            self.assertEqual(self.client.post(self.url, {"type_document": "IDENTITE", "fichier": f}).status_code, 400, f.name)
        self.assertFalse(self.i.documents.exists())
        self.assertTrue(Inscription.objects.get(pk=self.i.pk).piece_identite_manquante)

    def test_un_autre_type_de_document_ne_remplace_pas_la_piece_d_identite(self):
        self.login("a")
        self.client.post(self.url, {"type_document": "AUTRE", "fichier": pdf("autre.pdf")})
        self.assertTrue(Inscription.objects.get(pk=self.i.pk).piece_identite_manquante)

    def test_document_refuse_par_l_organisateur_redevient_obligatoire(self):
        self.login("a")
        self.client.post(self.url, {"type_document": "IDENTITE", "fichier": pdf("cin.pdf")})
        doc = self.i.documents.get()
        self.login("org")
        self.client.post(reverse("participants:document_verifier", args=[doc.pk]), {"statut": "REFUSE", "remarque": "Illisible"})
        self.assertTrue(Inscription.objects.get(pk=self.i.pk).piece_identite_manquante)
        self.login("a")
        r = self.client.get(self.url)
        self.assertContains(r, "précédent document a été refusé")
        self.assertEqual(self.i.documents.count(), 1)                 # le document refusé n'est pas supprimé
        self.login("org")                                              # puis validation d'un nouveau dépôt
        self.login("a")
        self.client.post(self.url, {"type_document": "IDENTITE", "fichier": pdf("cin2.pdf")})
        self.login("org")
        nouveau = self.i.documents.exclude(pk=doc.pk).get()
        self.client.post(reverse("participants:document_verifier", args=[nouveau.pk]), {"statut": "VALIDE", "remarque": ""})
        self.assertFalse(Inscription.objects.get(pk=self.i.pk).piece_identite_manquante)
        self.assertContains(self.client.get(reverse("participants:inscription_detail", args=[self.i.pk])), "Validé")

    def test_organisateur_consulte_le_document_et_voit_l_etat(self):
        self.login("org")
        self.assertContains(self.client.get(reverse("participants:inscription_detail", args=[self.i.pk])), "Manquante")
        Document.objects.create(inscription=self.i, type_document="IDENTITE", fichier=pdf(), nom_original="cin.pdf")
        d = self.i.documents.get()
        self.assertEqual(self.client.get(reverse("participants:document_telecharger", args=[d.pk])).status_code, 200)

    def test_documents_deja_deposes_conserves(self):
        Document.objects.create(inscription=self.i, type_document="AUTRE", fichier=pdf(), nom_original="a.pdf")
        self.login("a")
        self.client.post(self.url, {"type_document": "IDENTITE", "fichier": pdf("cin.pdf")})
        self.assertEqual(self.i.documents.count(), 2)


# ================================================================== 3. événements terminés : occupation masquée
class OccupationTests(AmeliorationsBase):
    def rendre(self, e):
        return Template("{% load participants_badges %}{{ e|evenement_termine }}").render(Context({"e": Evenement.objects.get(pk=e.pk)}))

    def test_regle_a_venir_en_cours_termine(self):
        self.assertEqual(self.rendre(self.e), "False")                # à venir
        self.demarre()
        self.assertEqual(self.rendre(self.e), "False")                # en cours
        self.termine()
        self.assertEqual(self.rendre(self.e), "True")                 # terminé
        self.assertEqual(self.rendre(self.e2), "False")

    def test_tableau_de_bord_selon_l_etat_de_l_evenement(self):
        Inscription.inscrire(self.e, self.a, self.std)
        url = reverse("participants:tableau_de_bord", args=[self.e.pk])
        self.login("org")
        self.assertContains(self.client.get(url), "de remplissage")                    # à venir
        self.demarre()
        self.assertContains(self.client.get(url), "de remplissage")                    # en cours
        self.termine()
        r = self.client.get(url)
        self.assertNotContains(r, "de remplissage")                                    # terminé : masqué
        self.assertContains(r, "de présence")                                          # les autres statistiques restent
        self.assertContains(r, "chiffre d'affaires")
        self.assertEqual(r.context["indicateurs"]["taux_remplissage"], 10)             # donnée conservée, seulement masquée
        self.assertEqual(Inscription.objects.filter(evenement=self.e).count(), 1)      # réservations intactes

    def test_cartes_evenement_favoris(self):
        Favori.objects.create(utilisateur=self.a, evenement=self.e)
        self.login("a")
        r = self.client.get(reverse("participants:favoris"))
        self.assertContains(r, "place(s) restante(s)")
        self.termine()
        r = self.client.get(reverse("participants:favoris"))
        self.assertNotContains(r, "place(s) restante(s)")
        self.assertNotContains(r, "Complet")
        self.assertContains(r, "Événement terminé")

    def test_page_de_reservation(self):
        self.login("a")
        url = reverse("participants:reserver", args=[self.e.pk])
        self.assertContains(self.client.get(url), "place(s) restante(s) sur")
        self.demarre()
        self.assertContains(self.client.get(url), "place(s) restante(s) sur")
        self.termine()
        r = self.client.get(url)
        self.assertNotContains(r, "place(s) restante(s) sur")
        self.assertContains(r, "Événement terminé")

    def test_synthese_organisateur(self):
        Inscription.inscrire(self.e, self.a, self.std)
        self.login("org")
        self.assertContains(self.client.get(reverse("participants:index")), "1 / 10")
        self.termine()
        self.assertNotContains(self.client.get(reverse("participants:index")), "1 / 10")


# ================================================================== 4. avis : étoiles interactives et révélation
class AvisInterfaceTests(AmeliorationsBase):
    def setUp(self):
        super().setUp()
        self.i = Inscription.inscrire(self.e, self.a, self.std)
        self.demarre()
        Inscription.objects.filter(pk=self.i.pk).update(present=True)
        self.termine()
        self.url = reverse("participants:avis", args=[self.i.pk])

    def test_formulaire_cinq_etoiles_radio_accessibles(self):
        self.login("a")
        r = self.client.get(self.url)
        html = r.content.decode()
        self.assertEqual(len(re.findall(r'<input type="radio" name="note"', html)), 5)
        self.assertEqual(html.count('class="av-star"'), 5)
        self.assertContains(r, 'role="radiogroup"')
        self.assertContains(r, "prefers-reduced-motion")
        self.assertContains(r, "av-glow")                              # effet lumineux discret

    def test_note_enregistree_correctement(self):
        self.login("a")
        r = self.client.post(self.url, {"note": "4", "commentaire": "Très bien"})
        self.assertRedirects(r, self.e.get_absolute_url(), fetch_redirect_response=False)
        a = Avis.objects.get(inscription=self.i)
        self.assertEqual((a.note, a.commentaire), (4, "Très bien"))

    def test_note_invalide_ou_absente_refusee(self):
        self.login("a")
        for data in ({"commentaire": "x"}, {"note": "0"}, {"note": "6"}, {"note": "abc"}):
            r = self.client.post(self.url, data)
            self.assertEqual(r.status_code, 200, data)
        self.assertContains(self.client.post(self.url, {"commentaire": "x"}), "Choisissez une note")
        self.assertFalse(Avis.objects.exists())

    def test_modification_suppression_et_moderation(self):
        avis = Avis.objects.create(inscription=self.i, note=2, commentaire="Moyen")
        self.login("a")
        page = self.client.get(reverse("participants:avis_modifier", args=[avis.pk]))
        self.assertRegex(page.content.decode(), r'value="2"[^>]*id="id_note_1"[^>]*checked')
        self.client.post(reverse("participants:avis_modifier", args=[avis.pk]), {"note": "5", "commentaire": "Génial"})
        avis.refresh_from_db()
        self.assertEqual((avis.note, avis.commentaire), (5, "Génial"))
        self.login("b")
        self.assertEqual(self.client.post(reverse("participants:avis_modifier", args=[avis.pk]), {"note": "1"}).status_code, 403)
        self.login("org2")
        self.assertEqual(self.client.post(reverse("participants:avis_supprimer", args=[avis.pk])).status_code, 403)
        self.login("org")                                              # modération par l'organisateur de l'événement
        self.client.post(reverse("participants:avis_supprimer", args=[avis.pk]))
        self.assertFalse(Avis.objects.exists())

    def test_suppression_par_l_auteur(self):
        avis = Avis.objects.create(inscription=self.i, note=3)
        self.login("a")
        self.client.post(reverse("participants:avis_supprimer", args=[avis.pk]))
        self.assertFalse(Avis.objects.exists())

    def test_eligibilite_inchangee(self):
        self.login("b")                                                # n'a pas assisté
        self.assertEqual(self.client.get(self.url).status_code, 404)
        Inscription.objects.filter(pk=self.i.pk).update(present=False)
        self.login("a")
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_liste_avis_cartes_revelation_et_etat_vide(self):
        self.login("org")
        r = self.client.get(reverse("participants:avis_liste"))
        self.assertContains(r, "Aucun avis pour le moment")            # état vide élégant
        self.assertNotContains(r, 'class="avr-card"')
        Avis.objects.create(inscription=self.i, note=4, commentaire="Superbe soirée")
        r = self.client.get(reverse("participants:avis_liste"))
        self.assertContains(r, 'class="avr-card"')
        self.assertContains(r, 'aria-label="Note : 4 sur 5"')
        self.assertContains(r, "Superbe soirée")
        self.assertContains(r, "requestAnimationFrame")                # révélation progressive au défilement
        self.assertContains(r, "prefers-reduced-motion")
        self.assertContains(r, reverse("participants:avis_supprimer", args=[Avis.objects.get().pk]))   # modération conservée
        self.assertContains(self.client.get(reverse("participants:avis_liste"), {"note": 1}), "Aucun avis ne correspond")

    def test_liste_beaucoup_d_avis_paginee(self):
        for n in range(15):
            u = self.c.__class__.objects.create_user(f"u{n}", password="x" * 10)
            insc = Inscription.objects.create(evenement=self.e, participant=u, present=True)
            Avis.objects.create(inscription=insc, note=1 + n % 5, commentaire=f"Avis {n}")
        self.login("org")
        r = self.client.get(reverse("participants:avis_liste"))
        self.assertEqual(r.content.decode().count('class="avr-card"'), 12)
        self.assertEqual(self.client.get(reverse("participants:avis_liste"), {"page": 2}).content.decode().count('class="avr-card"'), 3)

    def test_detail_avis(self):
        avis = Avis.objects.create(inscription=self.i, note=5, commentaire="Parfait")
        self.login("a")
        r = self.client.get(reverse("participants:avis_detail", args=[avis.pk]))
        self.assertContains(r, 'aria-label="Note : 5 sur 5"')
        self.assertContains(r, "Parfait")
