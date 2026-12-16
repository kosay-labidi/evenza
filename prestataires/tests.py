from datetime import timedelta
from decimal import Decimal

from django.contrib.messages import get_messages
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from evenements.models import Categorie, Evenement, Lieu
from utilisateurs.models import Utilisateur

from .forms import PrestataireForm, ReservationForm
from .models import Prestataire, Reservation, Service

MDP = "Test12345!"


def inline_services(*services):
    """Données de l'inline « Services du prestataire » de l'admin (modèle intermédiaire PrestataireService)."""
    d = {"offres-TOTAL_FORMS": str(len(services)), "offres-INITIAL_FORMS": "0",
         "offres-MIN_NUM_FORMS": "0", "offres-MAX_NUM_FORMS": "3"}
    for i, svc in enumerate(services):
        d.update({f"offres-{i}-service": svc.pk, f"offres-{i}-actif": "on", f"offres-{i}-description": ""})
    return d


class BaseTests(TestCase):
    """Jeu de données commun : un admin, deux organisateurs, un participant, un événement, un prestataire."""

    def setUp(self):
        self.admin = Utilisateur.objects.create_superuser("admin", "admin@ex.tn", MDP)
        self.org = Utilisateur.objects.create_user("org", password=MDP, role="ORGANISATEUR")
        self.autre_org = Utilisateur.objects.create_user("org2", password=MDP, role="ORGANISATEUR")
        self.participant = Utilisateur.objects.create_user("part", password=MDP, role="PARTICIPANT")
        lieu = Lieu.objects.create(nom="L", adresse="a", ville="Tunis", capacite=100)
        cat = Categorie.objects.create(nom="Gala")
        d = timezone.now() + timedelta(days=5)
        self.evt = Evenement.objects.create(titre="E", categorie=cat, lieu=lieu, organisateur=self.org,
                                            date_debut=d, date_fin=d + timedelta(hours=2), capacite=10)
        self.evt_autre = Evenement.objects.create(titre="E2", categorie=cat, lieu=lieu, organisateur=self.autre_org,
                                                  date_debut=d, date_fin=d + timedelta(hours=2), capacite=10)
        self.traiteur = Service.objects.create(nom="Buffet", type="TRAITEUR")
        self.son = Service.objects.create(nom="Sono", type="SON")
        self.p = Prestataire.objects.create(nom="P", email="p@ex.tn")
        self.p.services.add(self.traiteur)

    def login(self, user):
        self.client.force_login(user)

    def reserver(self, evenement=None, statut="DEMANDEE"):
        return Reservation.objects.create(evenement=evenement or self.evt, prestataire=self.p,
                                          service=self.traiteur, montant=100, statut=statut)


# ---------- US 4.1 — Créer ----------
class CreerPrestataireTests(BaseTests):
    def donnees(self, **kw):
        d = {"nom": "Nouveau", "telephone": "71 234 567", "email": "nouveau@ex.tn", "services": [self.traiteur.pk, self.son.pk]}
        d.update(kw)
        return d

    def test_creation_enregistre_prestataire_et_services(self):
        self.login(self.org)
        r = self.client.post(reverse("prestataires:creer"), self.donnees(), follow=True)
        p = Prestataire.objects.get(nom="Nouveau")
        self.assertEqual(set(p.services.all()), {self.traiteur, self.son})
        self.assertContains(r, "envoyé à l&#x27;administrateur pour validation")

    def test_email_obligatoire_et_valide(self):
        self.assertFalse(PrestataireForm(data=self.donnees(email="")).is_valid())
        self.assertFalse(PrestataireForm(data=self.donnees(email="pas-un-email")).is_valid())

    def test_email_unique_insensible_a_la_casse(self):
        form = PrestataireForm(data=self.donnees(email="P@EX.TN"))
        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    def test_modifier_sans_changer_son_email_reste_valide(self):
        form = PrestataireForm(data=self.donnees(email="p@ex.tn"), instance=self.p)
        self.assertTrue(form.is_valid(), form.errors)

    def test_au_moins_un_service(self):
        form = PrestataireForm(data=self.donnees(services=[]))
        self.assertFalse(form.is_valid())
        self.assertIn("services", form.errors)


# ---------- US 4.2 — Consulter ----------
class ConsulterPrestatairesTests(BaseTests):
    def test_liste_et_detail_pour_organisateur_et_admin(self):
        for u in (self.org, self.admin):
            self.login(u)
            r = self.client.get(reverse("prestataires:liste"))
            self.assertContains(r, self.p.get_absolute_url())
            self.assertContains(r, "Traiteur")
            self.assertEqual(self.client.get(reverse("prestataires:detail", args=[self.p.pk])).status_code, 200)

    def test_acces_refuse_aux_autres_roles(self):
        self.login(self.participant)
        self.assertEqual(self.client.get(reverse("prestataires:liste")).status_code, 403)
        self.assertEqual(self.client.get(reverse("prestataires:detail", args=[self.p.pk])).status_code, 403)

    def test_anonyme_redirige_vers_connexion(self):
        self.assertEqual(self.client.get(reverse("prestataires:liste")).status_code, 302)

    def compter_requetes(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as ctx:
            self.client.get(reverse("prestataires:liste"))
        return len(ctx.captured_queries)

    def test_liste_sans_requete_n_plus_1(self):
        """Le nombre de requêtes ne dépend pas du nombre de cartes (annotate + prefetch_related)."""
        self.login(self.org)
        self.compter_requetes()  # préchauffe session / cache
        avant = self.compter_requetes()
        for i in range(6):
            x = Prestataire.objects.create(nom=f"X{i}", email=f"x{i}@ex.tn")
            x.services.add(self.son, self.traiteur)
            Reservation.objects.create(evenement=self.evt, prestataire=x, service=self.son, montant=10)
        self.assertEqual(self.compter_requetes(), avant)


# ---------- Mise en page de la liste : recherche, filtre, pagination ----------
class ListeRechercheFiltrePaginationTests(BaseTests):
    def setUp(self):
        super().setUp()
        self.lumiere = Service.objects.create(nom="Spots", type="LUMIERE")
        self.sono = Prestataire.objects.create(nom="Sono Plus", email="contact@sono.tn", telephone="22123456")
        self.sono.services.add(self.son)
        self.eclat = Prestataire.objects.create(nom="Éclat", email="eclat@ex.tn", telephone="98765432")
        self.eclat.services.add(self.lumiere, self.son)
        self.login(self.org)

    def noms(self, **params):
        r = self.client.get(reverse("prestataires:liste"), params)
        self.assertEqual(r.status_code, 200)
        return [p.nom for p in r.context["object_list"]]

    def test_recherche_par_nom_email_telephone(self):
        self.assertEqual(self.noms(q="sono"), ["Sono Plus"])
        self.assertEqual(self.noms(q="ECLAT@ex"), ["Éclat"])
        self.assertEqual(self.noms(q="98765"), ["Éclat"])

    def test_filtre_par_type_de_service_sans_doublon(self):
        self.assertEqual(self.noms(service="SON"), ["Sono Plus", "Éclat"])
        self.assertEqual(self.noms(service="LUMIERE"), ["Éclat"])
        self.assertEqual(self.noms(service="TRAITEUR"), ["P"])

    def test_filtre_inconnu_ignore(self):
        self.assertEqual(len(self.noms(service="PIRATE")), 3)

    def test_recherche_et_filtre_combines(self):
        self.assertEqual(self.noms(q="sono", service="SON"), ["Sono Plus"])
        self.assertEqual(self.noms(q="sono", service="LUMIERE"), [])

    def test_pastille_active_et_etat_vide(self):
        r = self.client.get(reverse("prestataires:liste"), {"service": "LUMIERE", "q": "zzz"})
        self.assertContains(r, 'href="?service=LUMIERE&amp;q=zzz" aria-current="true"')
        self.assertContains(r, "Aucun prestataire ne correspond")
        self.assertContains(r, "Effacer les filtres")

    def test_compteurs_reservations_par_carte(self):
        self.reserver(statut="DEMANDEE")
        self.reserver(statut="CONFIRMEE")
        self.reserver(statut="ANNULEE")
        r = self.client.get(reverse("prestataires:liste"), {"q": "P"})
        p = next(x for x in r.context["object_list"] if x.pk == self.p.pk)
        self.assertEqual((p.nb_reservations, p.nb_en_cours), (3, 2))
        self.assertEqual(r.context["stats"]["nb_demandees"], 1)

    def test_pagination_9_par_page_garde_les_filtres(self):
        for i in range(10):
            Prestataire.objects.create(nom=f"Son {i:02d}", email=f"son{i}@ex.tn").services.add(self.son)
        r = self.client.get(reverse("prestataires:liste"), {"q": "son", "service": "SON"})
        self.assertEqual(len(r.context["object_list"]), 9)
        # 10 « Son xx » + « Sono Plus » + « Éclat » (la recherche porte aussi sur le type de service : « Son »)
        self.assertEqual(r.context["paginator"].count, 12)
        self.assertContains(r, "?page=2&amp;q=son&amp;service=SON")
        r2 = self.client.get(reverse("prestataires:liste"), {"q": "son", "service": "SON", "page": 2})
        self.assertEqual(len(r2.context["object_list"]), 3)

    def test_bouton_reserver_preremplit_le_prestataire(self):
        r = self.client.get(reverse("prestataires:reserver_prestataire", args=[self.sono.pk]))
        url = reverse("prestataires:reserver", args=[self.evt.pk]) + f"?prestataire={self.sono.pk}"
        self.assertContains(r, url)
        self.assertNotContains(r, reverse("prestataires:reserver", args=[self.evt_autre.pk]))
        form = self.client.get(url).context["form"]
        self.assertEqual(str(form["prestataire"].value()), str(self.sono.pk))

    def test_detail_total_confirme_et_badges(self):
        self.reserver(statut="CONFIRMEE")
        self.reserver(statut="DEMANDEE")
        r = self.client.get(self.p.get_absolute_url())
        self.assertEqual(r.context["total_confirme"], Decimal("100"))
        self.assertContains(r, 'class="pr-badge confirmee">Confirmée')
        self.assertContains(r, 'class="pr-badge demandee">Demandée')
        self.assertContains(r, "prestataires/css/prestataires.css")


# ---------- US 4.3 — Réserver ----------
class ReserverTests(BaseTests):
    def url(self, evt=None):
        return reverse("prestataires:reserver", args=[(evt or self.evt).pk])

    def test_reservation_creee_avec_statut_demandee(self):
        self.login(self.org)
        self.client.post(self.url(), {"prestataire": self.p.pk, "service": self.traiteur.pk, "montant": "250"})
        r = Reservation.objects.get()
        self.assertEqual(r.statut, Reservation.Statut.DEMANDEE)
        self.assertEqual(r.evenement, self.evt)
        self.assertEqual(r.montant, Decimal("250"))

    def test_service_non_propose_refuse(self):
        form = ReservationForm(data={"prestataire": self.p.pk, "service": self.son.pk, "montant": "100"})
        self.assertFalse(form.is_valid())
        self.assertIn("service", form.errors)

    def test_montant_strictement_positif(self):
        for montant in ("0", "-5"):
            form = ReservationForm(data={"prestataire": self.p.pk, "service": self.traiteur.pk, "montant": montant})
            self.assertFalse(form.is_valid())
            self.assertIn("montant", form.errors)

    def test_regle_aussi_dans_le_modele(self):
        r = Reservation(evenement=self.evt, prestataire=self.p, service=self.son, montant=0)
        with self.assertRaises(ValidationError) as ctx:
            r.full_clean()
        self.assertEqual(set(ctx.exception.message_dict), {"montant", "service"})

    def test_organisateur_ne_reserve_pas_pour_l_evenement_d_un_autre(self):
        self.login(self.org)
        r = self.client.post(self.url(self.evt_autre), {"prestataire": self.p.pk, "service": self.traiteur.pk,
                                                        "montant": "100"})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(Reservation.objects.exists())


# ---------- US 4.4 — Confirmer / Annuler ----------
class ReservationStatutTests(BaseTests):
    def setUp(self):
        super().setUp()
        self.r = self.reserver()
        self.login(self.org)

    def changer(self, statut, **data):
        reponse = self.client.post(reverse("prestataires:reservation_statut", args=[self.r.pk, statut]), data)
        self.r.refresh_from_db()
        return reponse

    def test_demandee_vers_confirmee_puis_annulee(self):
        self.changer("CONFIRMEE")
        self.assertEqual(self.r.statut, "CONFIRMEE")
        self.changer("ANNULEE")
        self.assertEqual(self.r.statut, "ANNULEE")

    def test_demandee_vers_annulee(self):
        self.changer("ANNULEE")
        self.assertEqual(self.r.statut, "ANNULEE")

    def test_annulee_est_definitive(self):
        self.changer("ANNULEE")
        reponse = self.changer("CONFIRMEE")
        self.assertEqual(self.r.statut, "ANNULEE")
        self.assertIn("Impossible", " ".join(m.message for m in get_messages(reponse.wsgi_request)))

    def test_confirmee_ne_revient_pas_a_demandee(self):
        self.changer("CONFIRMEE")
        self.changer("DEMANDEE")
        self.assertEqual(self.r.statut, "CONFIRMEE")

    def test_statut_inconnu_refuse(self):
        self.changer("PIRATE")
        self.assertEqual(self.r.statut, "DEMANDEE")

    def test_get_interdit(self):
        r = self.client.get(reverse("prestataires:reservation_statut", args=[self.r.pk, "CONFIRMEE"]))
        self.assertEqual(r.status_code, 405)

    def test_autre_organisateur_refuse(self):
        self.login(self.autre_org)
        self.assertEqual(self.changer("CONFIRMEE").status_code, 403)
        self.assertEqual(self.r.statut, "DEMANDEE")

    def test_admin_autorise(self):
        self.login(self.admin)
        self.changer("CONFIRMEE")
        self.assertEqual(self.r.statut, "CONFIRMEE")

    def test_redirection_par_defaut_vers_reservations_de_l_evenement(self):
        reponse = self.changer("CONFIRMEE")
        self.assertRedirects(reponse, reverse("prestataires:reservations_evenement", args=[self.evt.pk]))

    def test_redirection_next_sur(self):
        url = self.evt.get_absolute_url()
        self.assertRedirects(self.changer("CONFIRMEE", next=url), url, fetch_redirect_response=False)

    def test_redirection_next_externe_ignoree(self):
        reponse = self.changer("CONFIRMEE", next="https://pirate.example.com/")
        self.assertRedirects(reponse, reverse("prestataires:reservations_evenement", args=[self.evt.pk]))

    def test_page_reservations_evenement(self):
        url = reverse("prestataires:reservations_evenement", args=[self.evt.pk])
        r = self.client.get(url)
        self.assertContains(r, "Confirmer")
        self.assertContains(r, "Annuler")
        self.login(self.autre_org)
        self.assertEqual(self.client.get(url).status_code, 403)


# ---------- US 4.5 — Catalogue des services ----------
class ServicesTests(BaseTests):
    def test_liaison_services_prestataires(self):
        p2 = Prestataire.objects.create(nom="P2", email="p2@ex.tn")
        p2.services.set([self.traiteur, self.son])
        self.assertEqual(set(self.traiteur.prestataires.all()), {self.p, p2})
        self.assertEqual(list(self.son.prestataires.all()), [p2])
        p2.services.remove(self.son)
        self.assertFalse(self.son.prestataires.exists())

    def test_admin_ajout_modification_suppression_service(self):
        self.login(self.admin)
        self.client.post(reverse("admin:prestataires_service_add"), {"nom": "Spots", "type": "LUMIERE"})
        s = Service.objects.get(nom="Spots")
        self.client.post(reverse("admin:prestataires_service_change", args=[s.pk]), {"nom": "Spots LED", "type": "LUMIERE"})
        s.refresh_from_db()
        self.assertEqual(s.nom, "Spots LED")
        self.client.post(reverse("admin:prestataires_service_delete", args=[s.pk]), {"post": "yes"})
        self.assertFalse(Service.objects.filter(pk=s.pk).exists())

    def test_admin_selection_multiple_des_services(self):
        self.login(self.admin)
        r = self.client.post(reverse("admin:prestataires_prestataire_add"),
                             {"nom": "Multi", "email": "multi@ex.tn", "telephone": "55 444 333",
                              "statut_validation": "APPROUVE", **inline_services(self.traiteur, self.son)})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Prestataire.objects.get(nom="Multi").services.count(), 2)
        r = self.client.get(reverse("admin:prestataires_prestataire_add"))
        # services saisis dans l'inline du modèle intermédiaire (actif / description) au lieu de filter_horizontal
        self.assertContains(r, "offres-TOTAL_FORMS")


# ---------- US 4.6 — Modifier / Supprimer ----------
class ModifierSupprimerTests(BaseTests):
    def test_admin_modifie_cote_site(self):
        self.login(self.admin)
        r = self.client.post(reverse("prestataires:modifier", args=[self.p.pk]),
                             {"nom": "P modifié", "telephone": "29 000 111", "email": "p@ex.tn", "services": [self.son.pk]},
                             follow=True)
        self.p.refresh_from_db()
        self.assertEqual(self.p.nom, "P modifié")
        self.assertEqual(list(self.p.services.all()), [self.son])
        self.assertContains(r, "a été modifié")

    def test_page_de_confirmation_puis_suppression(self):
        self.login(self.admin)
        url = reverse("prestataires:supprimer", args=[self.p.pk])
        self.assertContains(self.client.get(url), "Oui, supprimer")
        r = self.client.post(url, follow=True)
        self.assertFalse(Prestataire.objects.filter(pk=self.p.pk).exists())
        self.assertContains(r, "a été supprimé")

    def test_suppression_bloquee_si_reservations(self):
        self.reserver()
        self.login(self.admin)
        url = reverse("prestataires:supprimer", args=[self.p.pk])
        self.assertContains(self.client.get(url), "la suppression sera refusée")
        r = self.client.post(url, follow=True)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(Prestataire.objects.filter(pk=self.p.pk).exists())
        self.assertContains(r, "Impossible de supprimer")

    def test_suppression_bloquee_dans_l_admin_sans_erreur_500(self):
        self.reserver()
        self.login(self.admin)
        r = self.client.post(reverse("admin:prestataires_prestataire_delete", args=[self.p.pk]), {"post": "yes"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(Prestataire.objects.filter(pk=self.p.pk).exists())

    def test_organisateur_ne_peut_ni_modifier_ni_supprimer(self):
        self.login(self.org)
        self.assertEqual(self.client.get(reverse("prestataires:modifier", args=[self.p.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("prestataires:supprimer", args=[self.p.pk])).status_code, 403)
        self.assertTrue(Prestataire.objects.filter(pk=self.p.pk).exists())


# ---------- US 4.7 — Superviser ----------
class SuperviserReservationsTests(BaseTests):
    def setUp(self):
        super().setUp()
        self.r1 = self.reserver(self.evt, "DEMANDEE")
        self.r2 = self.reserver(self.evt_autre, "CONFIRMEE")
        self.r3 = self.reserver(self.evt_autre, "ANNULEE")
        self.login(self.admin)
        self.url = reverse("admin:prestataires_reservation_changelist")

    def test_admin_voit_les_reservations_de_tous_les_evenements(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(set(r.context["cl"].queryset), {self.r1, self.r2, self.r3})
        for colonne in ("column-evenement", "column-prestataire", "column-service", "column-montant", "column-statut"):
            self.assertContains(r, colonne)

    def test_filtre_par_statut(self):
        for statut, attendu in (("DEMANDEE", self.r1), ("CONFIRMEE", self.r2), ("ANNULEE", self.r3)):
            r = self.client.get(self.url, {"statut__exact": statut})
            self.assertEqual(list(r.context["cl"].queryset), [attendu])

    def test_organisateur_n_accede_pas_a_l_admin(self):
        self.login(self.org)
        self.assertEqual(self.client.get(self.url).status_code, 302)


# ---------- Mise en page : images, photo, Kanban, blocage expliqué ----------
import io
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image

from .models import IMAGES_TEMPORAIRES, image_prestataires

MEDIA_TEST = tempfile.mkdtemp(prefix="evenza-media-test-")


def image_png(nom="logo.png", taille=(40, 40)):
    tampon = io.BytesIO()
    Image.new("RGB", taille, (81, 45, 59)).save(tampon, "PNG")
    return SimpleUploadedFile(nom, tampon.getvalue(), content_type="image/png")


@override_settings(MEDIA_ROOT=MEDIA_TEST)
class PhotoPrestataireTests(BaseTests):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(MEDIA_TEST, ignore_errors=True)
        super().tearDownClass()

    def donnees(self, **kw):
        d = {"nom": "Studio Photo", "telephone": "22123456", "email": "studio@ex.tn", "services": [self.traiteur.pk]}
        d.update(kw)
        return d

    def test_ajout_avec_photo_affichee_sur_la_carte_et_la_fiche(self):
        self.login(self.org)
        self.client.post(reverse("prestataires:creer"), self.donnees(photo=image_png()))
        p = Prestataire.objects.get(email="studio@ex.tn")
        self.assertTrue(p.photo.name.startswith("prestataires/"))
        self.assertContains(self.client.get(reverse("prestataires:liste")), p.photo.url)
        self.assertContains(self.client.get(p.get_absolute_url()), p.photo.url)

    def test_photo_facultative(self):
        form = PrestataireForm(data=self.donnees())
        self.assertTrue(form.is_valid(), form.errors)

    def test_photo_trop_lourde_refusee(self):
        from unittest import mock
        with mock.patch("prestataires.forms.PHOTO_TAILLE_MAX", 10):
            form = PrestataireForm(data=self.donnees(), files={"photo": image_png()})
            self.assertFalse(form.is_valid())
            self.assertIn("3 Mo maximum", form.errors["photo"][0])

    def test_fichier_qui_n_est_pas_une_image_refuse(self):
        faux = SimpleUploadedFile("logo.png", b"pas une image", content_type="image/png")
        form = PrestataireForm(data=self.donnees(), files={"photo": faux})
        self.assertFalse(form.is_valid())
        self.assertIn("photo", form.errors)

    def test_formulaire_multipart_avec_depot_et_apercu(self):
        self.login(self.org)
        r = self.client.get(reverse("prestataires:creer"))
        self.assertContains(r, 'enctype="multipart/form-data"')
        self.assertContains(r, "data-pr-depot")
        self.assertContains(r, "data-pr-apercu")
        self.assertContains(r, "Téléphone")
        self.assertContains(r, self.traiteur.couverture_url)   # services en cartes photo


class ImagesEtPagesTests(BaseTests):
    def test_image_temporaire_si_fichier_absent(self):
        from unittest import mock
        with mock.patch("prestataires.models.finders.find", return_value=None):   # simule « fichier absent »
            self.assertTrue(image_prestataires("services/securite").endswith(IMAGES_TEMPORAIRES["services/securite"]))
            self.assertTrue(self.p.couverture_url.endswith(IMAGES_TEMPORAIRES["services/traiteur"]))

    def test_images_definitives_du_module(self):
        for nom in IMAGES_TEMPORAIRES:
            self.assertEqual(image_prestataires(nom), f"/static/prestataires/img/{nom}.webp")

    def test_liste_bandeau_cartes_et_script(self):
        self.login(self.org)
        r = self.client.get(reverse("prestataires:liste"))
        self.assertContains(r, "pl-tete")                  # l'en-tête simple remplace le bandeau photo
        self.assertNotContains(r, "pr-bandeau")
        self.assertContains(r, 'data-count="1"')
        self.assertContains(r, "data-pr-tilt")
        self.assertContains(r, "prestataires/js/prestataires.js")

    def test_etat_vide_illustre(self):
        self.login(self.org)
        r = self.client.get(reverse("prestataires:liste"), {"q": "introuvable"})
        self.assertContains(r, 'class="pr-illu"')

    def test_fiche_taux_de_confirmation(self):
        self.reserver(statut="CONFIRMEE")
        self.reserver(statut="DEMANDEE")
        self.reserver(statut="ANNULEE")
        self.reserver(statut="CONFIRMEE")
        self.login(self.admin)
        r = self.client.get(self.p.get_absolute_url())
        self.assertEqual(r.context["taux_confirmation"], 50)
        self.assertContains(r, "--taux:50")

    def test_kanban_trois_colonnes_et_boutons_selon_transitions(self):
        demandee, confirmee, annulee = (self.reserver(statut=s) for s in ("DEMANDEE", "CONFIRMEE", "ANNULEE"))
        self.login(self.org)
        r = self.client.get(reverse("prestataires:reservations_evenement", args=[self.evt.pk]))
        cols = {c["code"]: c["reservations"] for c in r.context["colonnes"]}
        self.assertEqual((cols["DEMANDEE"], cols["CONFIRMEE"], cols["ANNULEE"]), ([demandee], [confirmee], [annulee]))
        self.assertEqual(r.context["total_confirme"], Decimal("100"))
        self.assertContains(r, f'data-id="{demandee.pk}" tabindex="-1"\n    data-vers="CONFIRMEE ANNULEE"')
        self.assertContains(r, f'data-id="{confirmee.pk}" tabindex="-1"\n    data-vers="ANNULEE"')
        self.assertContains(r, reverse("prestataires:reservation_statut", args=[demandee.pk, "CONFIRMEE"]))
        self.assertNotContains(r, reverse("prestataires:reservation_statut", args=[annulee.pk, "CONFIRMEE"]))
        self.assertNotContains(r, reverse("prestataires:reservation_statut", args=[annulee.pk, "ANNULEE"]))

    def test_blocage_explique_liste_les_reservations(self):
        self.reserver(statut="CONFIRMEE")
        self.login(self.admin)
        r = self.client.get(reverse("prestataires:supprimer", args=[self.p.pk]))
        self.assertContains(r, 'class="pr-badge confirmee">Confirmée')
        self.assertContains(r, reverse("prestataires:reservations_evenement", args=[self.evt.pk]))
        self.assertNotContains(r, "Oui, supprimer")


# ---------- Validation des prestataires par l'administrateur ----------
class ValidationPrestatairesTests(BaseTests):
    def creer(self, user, nom="Proposé", email="propose@ex.tn"):
        self.login(user)
        return self.client.post(reverse("prestataires:creer"),
                                {"nom": nom, "telephone": "40 111 222", "email": email, "services": [self.traiteur.pk]},
                                follow=True)

    def en_attente(self, nom="Attente", par=None):
        p = Prestataire.objects.create(nom=nom, email=f"{nom.lower()}@ex.tn", cree_par=par or self.org,
                                       statut_validation=Prestataire.Validation.EN_ATTENTE)
        p.services.add(self.traiteur)
        return p

    # -- création
    def test_creation_organisateur_en_attente(self):
        r = self.creer(self.org)
        p = Prestataire.objects.get(nom="Proposé")
        self.assertEqual(p.statut_validation, Prestataire.Validation.EN_ATTENTE)
        self.assertEqual(p.cree_par, self.org)
        self.assertIsNone(p.valide_par)
        self.assertContains(r, "envoyé à l&#x27;administrateur pour validation")
        self.assertContains(r, "En attente de validation")

    def test_creation_admin_approuve_directement(self):
        r = self.creer(self.admin)
        p = Prestataire.objects.get(nom="Proposé")
        self.assertEqual(p.statut_validation, Prestataire.Validation.APPROUVE)
        self.assertEqual((p.cree_par, p.valide_par), (self.admin, self.admin))
        self.assertIsNotNone(p.date_validation)
        self.assertContains(r, "a été ajouté")

    def test_creation_dans_l_admin_django_approuve(self):
        self.login(self.admin)
        self.client.post(reverse("admin:prestataires_prestataire_add"),
                         {"nom": "Via admin", "email": "via@ex.tn", "telephone": "41 111 222",
                          "statut_validation": "APPROUVE", **inline_services(self.son)})
        p = Prestataire.objects.get(nom="Via admin")
        self.assertEqual((p.statut_validation, p.cree_par, p.valide_par), ("APPROUVE", self.admin, self.admin))

    # -- seul l'admin valide
    def test_seul_l_admin_valide(self):
        p = self.en_attente()
        for u in (self.org, self.autre_org, self.participant):
            self.login(u)
            self.assertEqual(self.client.get(reverse("prestataires:a_valider")).status_code, 403)
            self.assertEqual(self.client.post(reverse("prestataires:approuver", args=[p.pk])).status_code, 403)
            self.assertEqual(self.client.post(reverse("prestataires:refuser", args=[p.pk]),
                                              {"motif": "Non"}).status_code, 403)
        p.refresh_from_db()
        self.assertTrue(p.est_en_attente)

    def test_admin_approuve(self):
        p = self.en_attente()
        self.login(self.admin)
        self.assertContains(self.client.get(reverse("prestataires:a_valider")), p.nom)
        fiche = self.client.get(p.get_absolute_url())
        self.assertContains(fiche, reverse("prestataires:approuver", args=[p.pk]))
        self.assertContains(fiche, reverse("prestataires:refuser", args=[p.pk]))
        self.client.post(reverse("prestataires:approuver", args=[p.pk]))
        p.refresh_from_db()
        self.assertEqual((p.statut_validation, p.valide_par), ("APPROUVE", self.admin))
        self.assertIsNotNone(p.date_validation)

    def test_refus_exige_un_motif(self):
        p = self.en_attente()
        self.login(self.admin)
        r = self.client.post(reverse("prestataires:refuser", args=[p.pk]), {"motif": "   "}, follow=True)
        p.refresh_from_db()
        self.assertTrue(p.est_en_attente)
        self.assertContains(r, "le motif est obligatoire")
        self.client.post(reverse("prestataires:refuser", args=[p.pk]), {"motif": "Coordonnées invérifiables"})
        p.refresh_from_db()
        self.assertEqual((p.statut_validation, p.motif_refus), ("REFUSE", "Coordonnées invérifiables"))

    def test_validation_uniquement_en_post(self):
        p = self.en_attente()
        self.login(self.admin)
        self.assertEqual(self.client.get(reverse("prestataires:approuver", args=[p.pk])).status_code, 405)

    def test_compteur_en_attente_pour_l_admin(self):
        self.en_attente("A1")
        self.en_attente("A2")
        self.login(self.admin)
        r = self.client.get(reverse("prestataires:liste"))
        self.assertEqual(r.context["nb_en_attente"], 2)
        self.assertContains(r, "2 en attente")
        self.assertContains(r, reverse("prestataires:a_valider"))
        self.login(self.org)
        self.assertNotContains(self.client.get(reverse("prestataires:liste")), reverse("prestataires:a_valider"))

    # -- catalogue
    def test_catalogue_uniquement_approuves_sauf_les_siens(self):
        a = self.en_attente("Mien", par=self.org)
        b = self.en_attente("Autre", par=self.autre_org)
        b.refuser(self.admin, "Doublon")
        self.login(self.org)
        r = self.client.get(reverse("prestataires:liste"))
        self.assertEqual([p.nom for p in r.context["object_list"]], ["P", "Mien"])   # en attente : en dernier
        self.assertContains(r, 'class="pr-badge en_attente"')
        self.assertNotContains(r, reverse("prestataires:reserver_prestataire", args=[a.pk]))
        self.assertContains(r, reverse("prestataires:reserver_prestataire", args=[self.p.pk]))
        self.assertEqual(r.context["stats"]["nb_prestataires"], 1)
        # fiche d'un prestataire non approuvé proposé par un autre organisateur : introuvable
        self.assertEqual(self.client.get(b.get_absolute_url()).status_code, 404)

    def test_organisateur_voit_son_refus_et_le_motif(self):
        a = self.en_attente("Mien", par=self.org)
        a.refuser(self.admin, "Pas d'assurance professionnelle")
        self.login(self.org)
        for url in (reverse("prestataires:liste"), a.get_absolute_url()):
            r = self.client.get(url)
            self.assertContains(r, 'class="pr-badge refuse"')
            self.assertContains(r, "Pas d&#x27;assurance professionnelle")
            self.assertNotContains(r, reverse("prestataires:reserver_prestataire", args=[a.pk]))

    # -- réservation
    def test_prestataire_non_approuve_non_reservable(self):
        attente = self.en_attente("Att")
        refuse = self.en_attente("Ref")
        refuse.refuser(self.admin, "Non")
        self.login(self.org)
        for p in (attente, refuse):
            # règle du modèle (Reservation.clean)
            with self.assertRaises(ValidationError) as ctx:
                Reservation(evenement=self.evt, prestataire=p, service=self.traiteur, montant=10).full_clean()
            self.assertIn("prestataire", ctx.exception.message_dict)
            # via l'URL, même en forgeant l'identifiant
            url_choix = reverse("prestataires:reserver_prestataire", args=[p.pk])
            self.assertEqual(self.client.get(url_choix).status_code, 404)
            r = self.client.post(reverse("prestataires:reserver", args=[self.evt.pk]) + f"?prestataire={p.pk}",
                                 {"prestataire": p.pk, "service": self.traiteur.pk, "montant": "100"})
            self.assertEqual(r.status_code, 200)
            self.assertIn("prestataire", r.context["form"].errors)
        self.assertFalse(Reservation.objects.exists())

    def test_reservation_refusee_aussi_dans_l_admin_django(self):
        """Le formulaire de l'admin Django applique Reservation.clean() (testé ici hors vue : l'ajout y est fermé)."""
        from django.contrib.admin.sites import site
        p = self.en_attente()
        from django.test import RequestFactory
        requete = RequestFactory().get("/")
        requete.user = self.admin
        Form = site._registry[Reservation].get_form(requete)
        form = Form(data={"evenement": self.evt.pk, "prestataire": p.pk, "service": self.traiteur.pk,
                          "montant": "50", "statut": "DEMANDEE"})
        self.assertFalse(form.is_valid())
        self.assertIn("prestataire", form.errors)

    def test_prestataires_existants_toujours_reservables(self):
        self.assertTrue(self.p.est_approuve)    # défaut du modèle = APPROUVE, comme la migration
        self.login(self.org)
        self.client.post(reverse("prestataires:reserver", args=[self.evt.pk]),
                         {"prestataire": self.p.pk, "service": self.traiteur.pk, "montant": "80"})
        self.assertEqual(Reservation.objects.get().prestataire, self.p)

    def test_reservation_existante_reste_modifiable_apres_refus(self):
        r = self.reserver()
        self.p.refuser(self.admin, "Plus partenaire")
        r.montant = 120
        r.full_clean()           # pas d'erreur : le prestataire de la réservation n'a pas changé
        self.login(self.org)
        self.client.post(reverse("prestataires:reservation_statut", args=[r.pk, "ANNULEE"]))
        r.refresh_from_db()
        self.assertEqual(r.statut, "ANNULEE")

    def test_migration_approuve_les_existants(self):
        from importlib import import_module

        from django.apps import apps as django_apps
        Prestataire.objects.update(statut_validation="EN_ATTENTE")
        import_module("prestataires.migrations.0006_validation_prestataires").approuver_existants(django_apps, None)
        self.assertFalse(Prestataire.objects.exclude(statut_validation="APPROUVE").exists())

    # -- admin Django
    def test_admin_django_filtre_et_actions_groupees(self):
        a, b = self.en_attente("A1"), self.en_attente("A2")
        self.login(self.admin)
        url = reverse("admin:prestataires_prestataire_changelist")
        r = self.client.get(url, {"statut_validation__exact": "EN_ATTENTE"})
        self.assertEqual(set(r.context["cl"].queryset), {a, b})
        self.client.post(url, {"action": "approuver", "_selected_action": [a.pk]})
        a.refresh_from_db()
        self.assertTrue(a.est_approuve)
        # Refuser : page intermédiaire, motif obligatoire
        r = self.client.post(url, {"action": "refuser", "_selected_action": [b.pk]})
        self.assertContains(r, "Motif du refus")
        self.client.post(url, {"action": "refuser", "_selected_action": [b.pk], "confirmer_refus": "1", "motif": ""})
        b.refresh_from_db()
        self.assertTrue(b.est_en_attente)
        self.client.post(url, {"action": "refuser", "_selected_action": [b.pk], "confirmer_refus": "1",
                               "motif": "Incomplet"})
        b.refresh_from_db()
        self.assertEqual((b.statut_validation, b.motif_refus, b.valide_par), ("REFUSE", "Incomplet", self.admin))

    def test_refus_sans_motif_refuse_par_le_modele(self):
        p = self.en_attente()
        p.statut_validation = Prestataire.Validation.REFUSE
        with self.assertRaises(ValidationError):
            p.full_clean()
        with self.assertRaises(ValidationError):
            p.refuser(self.admin, "  ")


# ---------- L'administrateur ne réserve pas ----------
class AdminNeReservePasTests(BaseTests):
    def test_admin_recoit_403_sur_les_vues_de_reservation(self):
        self.login(self.admin)
        url_choix = reverse("prestataires:reserver_prestataire", args=[self.p.pk])
        url_form = reverse("prestataires:reserver", args=[self.evt.pk])
        self.assertEqual(self.client.get(url_choix).status_code, 403)
        self.assertEqual(self.client.get(url_form).status_code, 403)
        r = self.client.post(url_form, {"prestataire": self.p.pk, "service": self.traiteur.pk, "montant": "100"})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(Reservation.objects.exists())
        # ni dans l'admin Django (supervision seulement)
        self.assertEqual(self.client.get(reverse("admin:prestataires_reservation_add")).status_code, 403)

    def test_bouton_reserver_absent_pour_l_admin(self):
        self.login(self.admin)
        url_choix = reverse("prestataires:reserver_prestataire", args=[self.p.pk])
        url_form = reverse("prestataires:reserver", args=[self.evt.pk])
        self.assertNotContains(self.client.get(reverse("prestataires:liste")), url_choix)
        self.assertNotContains(self.client.get(self.p.get_absolute_url()), url_choix)
        page = self.client.get(reverse("prestataires:reservations_evenement", args=[self.evt.pk]))
        self.assertEqual(page.status_code, 200)            # supervision conservée
        self.assertNotContains(page, url_form)

    def test_admin_garde_ses_autres_droits(self):
        r = self.reserver()
        self.login(self.admin)
        for url in (reverse("prestataires:creer"), reverse("prestataires:modifier", args=[self.p.pk]),
                    reverse("prestataires:supprimer", args=[self.p.pk]), reverse("prestataires:a_valider"),
                    reverse("admin:prestataires_reservation_changelist"), self.p.get_absolute_url()):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertContains(self.client.get(reverse("admin:prestataires_reservation_changelist")), r.evenement.titre)

    def test_organisateur_peut_toujours_reserver(self):
        self.login(self.org)
        url_choix = reverse("prestataires:reserver_prestataire", args=[self.p.pk])
        url_form = reverse("prestataires:reserver", args=[self.evt.pk])
        self.assertContains(self.client.get(reverse("prestataires:liste")), url_choix)
        self.assertContains(self.client.get(self.p.get_absolute_url()), url_choix)
        self.assertContains(self.client.get(reverse("prestataires:reservations_evenement", args=[self.evt.pk])),
                            url_form)
        self.assertEqual(self.client.get(url_choix).status_code, 200)
        self.client.post(url_form, {"prestataire": self.p.pk, "service": self.traiteur.pk, "montant": "100"})
        self.assertEqual(Reservation.objects.get().evenement, self.evt)


# ---------- Téléphone tunisien ----------
class TelephoneTests(BaseTests):
    def form(self, tel, instance=None, admin=False):
        from .forms import PrestataireAdminForm
        Form = PrestataireAdminForm if admin else PrestataireForm
        data = {"nom": "T", "email": "t@ex.tn", "telephone": tel, "services": [self.traiteur.pk],
                "statut_validation": "APPROUVE"}
        return Form(data=data, instance=instance)

    def test_numeros_valides_acceptes_et_normalises(self):
        for saisie in ("22123456", "22 123 456", "22-123-456", "+216 22 123 456", "+21622123456",
                       "00216 22 123 456", "0021622123456", " 22 123 456 "):
            for admin in (False, True):
                f = self.form(saisie, admin=admin)
                self.assertTrue(f.is_valid(), (saisie, f.errors))
                self.assertEqual(f.cleaned_data["telephone"], "22 123 456")
        for premier in "234579":
            self.assertTrue(self.form(f"{premier}1234567").is_valid(), premier)

    def assertErreur(self, tel, message, **kw):
        f = self.form(tel, **kw)
        self.assertFalse(f.is_valid())
        self.assertEqual(f.errors["telephone"], [message])

    def test_trop_court_trop_long_lettres_vide(self):
        for tel in ("2212345", "221234567", "22ab3456", "téléphone", "", "+216 2212345"):
            self.assertErreur(tel, "Le numéro doit contenir 8 chiffres.")

    def test_premier_chiffre_invalide(self):
        for tel in ("12123456", "62123456", "82123456", "02123456"):
            self.assertErreur(tel, "Ce numéro n'est pas un numéro tunisien valide.")

    def test_doublon_refuse_quel_que_soit_le_format(self):
        Prestataire.objects.create(nom="Ancien", email="ancien@ex.tn", telephone="22-123-456")  # ancienne saisie
        for tel in ("22 123 456", "+216 22123456"):
            self.assertErreur(tel, "Ce numéro est déjà utilisé par un autre prestataire.")
            self.assertErreur(tel, "Ce numéro est déjà utilisé par un autre prestataire.", admin=True)

    def test_modifier_en_gardant_son_numero(self):
        self.p.telephone = "22 123 456"
        self.p.save()
        self.assertTrue(self.form("22123456", instance=self.p).is_valid())

    def test_enregistre_au_format_unique_et_affiche_sur_la_carte(self):
        self.login(self.admin)
        self.client.post(reverse("prestataires:creer"), {"nom": "Format", "email": "format@ex.tn",
                                                         "telephone": "+216-98-765-432",
                                                         "services": [self.traiteur.pk]})
        p = Prestataire.objects.get(nom="Format")
        self.assertEqual(p.telephone, "98 765 432")
        self.assertContains(self.client.get(p.get_absolute_url()), "98 765 432")   # la carte montre la ville
        self.assertContains(self.client.get(reverse("prestataires:modifier", args=[p.pk])),
                            '<p class="pr-card-meta" data-pr-apercu-tel>98 765 432</p>', html=False)

    def test_attributs_html_du_champ(self):
        self.login(self.org)
        r = self.client.get(reverse("prestataires:creer"))
        for attendu in ('type="tel"', 'inputmode="numeric"', 'maxlength="16"', 'pattern="',
                        "8 chiffres, ex. 22 123 456", "data-pr-tel"):
            self.assertContains(r, attendu)

    def test_erreur_affichee_sous_le_champ(self):
        self.login(self.org)
        r = self.client.post(reverse("prestataires:creer"), {"nom": "X", "email": "x@ex.tn", "telephone": "12345678",
                                                             "services": [self.traiteur.pk]})
        self.assertContains(r, '<small class="pr-err" role="alert">Ce numéro n&#x27;est pas un numéro tunisien valide.')
        self.assertFalse(Prestataire.objects.filter(nom="X").exists())


# ======================================================================= espace du prestataire
class EspacePrestataireTests(BaseTests):
    """Le compte prestataire voit les réservations de SA fiche, confirme ou refuse celles encore demandées,
    mais n'annule jamais une réservation confirmée. Sans fiche rattachée : état vide, jamais d'erreur 500."""

    def setUp(self):
        super().setUp()
        mk = Utilisateur.objects.create_user
        self.compte = mk("presta", password=MDP, role="PRESTATAIRE")
        self.compte2 = mk("presta2", password=MDP, role="PRESTATAIRE")
        self.sans_fiche = mk("presta3", password=MDP, role="PRESTATAIRE")
        self.client_ = mk("cli", password=MDP, role="CLIENT")
        self.p.compte = self.compte
        self.p.save()
        self.p2 = Prestataire.objects.create(nom="P2", email="p2@ex.tn", compte=self.compte2)
        self.p2.services.add(self.son)
        self.resa = Reservation.objects.create(evenement=self.evt, prestataire=self.p, service=self.traiteur,
                                               montant=Decimal("500"))
        # Disponibilités : un prestataire ne peut pas être confirmé deux fois sur le même créneau. L'événement de
        # l'autre organisateur est donc décalé d'un jour pour cette classe (avant : même heure que self.evt).
        Evenement.objects.filter(pk=self.evt_autre.pk).update(date_debut=self.evt_autre.date_debut + timedelta(days=1),
                                                              date_fin=self.evt_autre.date_fin + timedelta(days=1))
        self.evt_autre.refresh_from_db()
        self.resa_confirmee = Reservation.objects.create(evenement=self.evt_autre, prestataire=self.p,
                                                         service=self.traiteur, montant=Decimal("300"),
                                                         statut=Reservation.Statut.CONFIRMEE)
        self.resa_autre = Reservation.objects.create(evenement=self.evt, prestataire=self.p2, service=self.son,
                                                     montant=Decimal("200"))

    def statut_url(self, r, statut):
        return reverse("prestataires:reservation_statut", args=[r.pk, statut])

    def test_ne_voit_que_les_reservations_de_sa_fiche(self):
        self.login(self.compte)
        r = self.client.get(reverse("prestataires:mes_reservations"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(set(r.context["reservations"]), {self.resa, self.resa_confirmee})
        self.assertEqual(list(r.context["reservations"])[0], self.resa)   # les « Demandée » d'abord
        r = self.client.get(reverse("prestataires:mes_reservations") + "?statut=CONFIRMEE")
        self.assertEqual(list(r.context["reservations"]), [self.resa_confirmee])

    def test_confirme_une_reservation_demandee_de_sa_fiche(self):
        self.login(self.compte)
        r = self.client.post(self.statut_url(self.resa, "CONFIRMEE"))
        self.assertRedirects(r, reverse("prestataires:mes_reservations"))
        self.resa.refresh_from_db()
        self.assertEqual(self.resa.statut, Reservation.Statut.CONFIRMEE)

    def test_refuse_une_reservation_demandee_de_sa_fiche(self):
        self.login(self.compte)
        self.client.post(self.statut_url(self.resa, "ANNULEE"))
        self.resa.refresh_from_db()
        self.assertEqual(self.resa.statut, Reservation.Statut.ANNULEE)

    def test_next_sur_reste_prioritaire(self):
        self.login(self.compte)
        r = self.client.post(self.statut_url(self.resa, "CONFIRMEE"), {"next": reverse("core:dashboard")})
        self.assertRedirects(r, reverse("core:dashboard"))

    def test_refuse_sur_la_fiche_d_un_autre(self):
        self.login(self.compte)
        self.assertEqual(self.client.post(self.statut_url(self.resa_autre, "CONFIRMEE")).status_code, 403)
        self.resa_autre.refresh_from_db()
        self.assertEqual(self.resa_autre.statut, Reservation.Statut.DEMANDEE)

    def test_n_annule_pas_une_reservation_confirmee(self):
        self.login(self.compte)
        self.assertEqual(self.client.post(self.statut_url(self.resa_confirmee, "ANNULEE")).status_code, 403)
        self.resa_confirmee.refresh_from_db()
        self.assertEqual(self.resa_confirmee.statut, Reservation.Statut.CONFIRMEE)
        # l'organisateur de l'événement le peut toujours (règle inchangée)
        self.login(self.autre_org)
        self.client.post(self.statut_url(self.resa_confirmee, "ANNULEE"))
        self.resa_confirmee.refresh_from_db()
        self.assertEqual(self.resa_confirmee.statut, Reservation.Statut.ANNULEE)

    def test_organisateur_et_admin_inchanges(self):
        self.login(self.org)
        r = self.client.post(self.statut_url(self.resa, "CONFIRMEE"))
        self.assertRedirects(r, reverse("prestataires:reservations_evenement", args=[self.evt.pk]))
        self.login(self.autre_org)   # pas son événement
        self.assertEqual(self.client.post(self.statut_url(self.resa_autre, "CONFIRMEE")).status_code, 403)
        self.login(self.admin)
        self.client.post(self.statut_url(self.resa_autre, "CONFIRMEE"))
        self.resa_autre.refresh_from_db()
        self.assertEqual(self.resa_autre.statut, Reservation.Statut.CONFIRMEE)

    def test_compte_sans_fiche(self):
        """Ancien compte prestataire sans fiche : chaque page de son espace propose de créer sa fiche."""
        self.login(self.sans_fiche)
        for nom in ("prestataires:mes_reservations", "prestataires:ma_fiche", "core:dashboard"):
            r = self.client.get(reverse(nom))
            self.assertEqual(r.status_code, 200, nom)
            self.assertContains(r, "pas encore de fiche", msg_prefix=nom)
            self.assertContains(r, reverse("prestataires:ma_fiche_creer"), msg_prefix=nom)
        self.assertEqual(self.client.post(self.statut_url(self.resa, "CONFIRMEE")).status_code, 403)

    def test_ma_fiche_sans_lien_d_administration(self):
        self.login(self.compte)
        r = self.client.get(reverse("prestataires:ma_fiche"))
        self.assertEqual(r.context["fiche"], self.p)
        self.assertContains(r, "p@ex.tn")
        self.assertNotContains(r, reverse("prestataires:modifier", args=[self.p.pk]))

    def test_acces_selon_le_role(self):
        for nom in ("prestataires:mes_reservations", "prestataires:ma_fiche"):
            for u in (self.client_, self.participant, self.org):
                self.login(u)
                self.assertEqual(self.client.get(reverse(nom)).status_code, 403, f"{u.username} → {nom}")
            self.login(self.admin)   # supervision
            self.assertEqual(self.client.get(reverse(nom)).status_code, 200, nom)
            self.client.logout()
            self.assertEqual(self.client.get(reverse(nom)).status_code, 302, nom)
        self.login(self.admin)
        r = self.client.get(reverse("prestataires:mes_reservations"))
        self.assertEqual(set(r.context["reservations"]), {self.resa, self.resa_confirmee, self.resa_autre})

    def test_menu_du_prestataire(self):
        for u, attendu in ((self.compte, True), (self.admin, False), (self.org, False)):
            self.login(u)
            cles = [m["cle"] for m in self.client.get(reverse("core:dashboard")).context["nav_espace"]["personnelle"]]
            self.assertEqual("mes_reservations" in cles and "ma_fiche" in cles, attendu, u.username)

    def test_pas_de_gestion_de_l_agence(self):
        self.login(self.compte)
        for url in (reverse("prestataires:liste"), reverse("prestataires:detail", args=[self.p.pk]),
                    reverse("prestataires:reservations_evenement", args=[self.evt.pk])):
            self.assertEqual(self.client.get(url).status_code, 403, url)


# =====================================================================================================
#  Espace du prestataire (services, tarifs, disponibilités) et évaluation par l'organisateur
# =====================================================================================================
from .models import (SERVICES_MAX, Avis, HistoriqueTarif, Indisponibilite, PrestataireService,  # noqa: E402
                     Tarif, creneaux_occupes)


class EspaceBase(BaseTests):
    def setUp(self):
        super().setUp()
        mk = Utilisateur.objects.create_user
        self.compte = mk("presta_esp", password=MDP, role="PRESTATAIRE")
        self.client_role = mk("client_esp", password=MDP, role="CLIENT")
        self.p.compte = self.compte
        self.p.save()
        self.offre = PrestataireService.objects.get(prestataire=self.p, service=self.traiteur)
        self.lumiere = Service.objects.create(nom="Spots", type="LUMIERE")
        self.photo = Service.objects.create(nom="Reportage", type="PHOTO")

    def creneaux_evt(self, evt=None):
        return sorted(creneaux_occupes((evt or self.evt).date_debut, (evt or self.evt).date_fin))


class MaFicheEspaceTests(EspaceBase):
    def setUp(self):
        super().setUp()
        self.login(self.compte)
        self.url = reverse("prestataires:ma_fiche")
        self.renvoyer = reverse("prestataires:ma_fiche_renvoyer", args=[self.p.pk])

    def test_checklist_et_liens(self):
        self.offre.actif = False
        self.offre.description = "   "
        self.offre.save()
        response = self.client.get(self.url)
        self.assertEqual(response.context["pourcentage"], 0)
        self.assertEqual(len(response.context["checklist"]), 6)
        for point in response.context["checklist"]:
            self.assertFalse(point["complet"])
            self.assertContains(response, f'href="{point["url"]}"')

        self.p.telephone = "22 123 456"
        self.p.photo = "prestataires/test.jpg"
        self.p.save()
        self.assertEqual(self.client.get(self.url).context["pourcentage"], 33)

        self.offre.actif = True
        self.offre.description = "Buffet de saison"
        self.offre.save()
        Tarif.objects.create(prestataire_service=self.offre, prix_base=120)
        self.p.indisponibilites.create(date=timezone.localdate(), creneau="MATIN")
        response = self.client.get(self.url)
        self.assertEqual(response.context["pourcentage"], 100)
        self.assertContains(response, "120 DT")

    def test_bouton_et_voile_selon_le_statut(self):
        for statut, voile in (
            (Prestataire.Validation.APPROUVE, None),
            (Prestataire.Validation.EN_ATTENTE, "Invisible jusqu'à la validation"),
            (Prestataire.Validation.REFUSE, "Invisible : fiche refusée"),
        ):
            with self.subTest(statut=statut):
                Prestataire.objects.filter(pk=self.p.pk).update(statut_validation=statut)
                response = self.client.get(self.url)
                self.assertContains(response, 'class="mf-voile"', count=int(voile is not None))
                if voile:
                    self.assertContains(response, voile)
                self.assertContains(response, "Renvoyer pour validation",
                                    count=int(statut == Prestataire.Validation.REFUSE))

    def test_renvoi_est_reserve_au_proprietaire_d_une_fiche_refusee(self):
        self.assertEqual(self.client.get(self.renvoyer).status_code, 405)
        self.assertEqual(self.client.post(self.renvoyer).status_code, 403)
        self.p.refuser(self.admin, "Photo floue")
        autre = Utilisateur.objects.create_user("autre_prestataire", role="PRESTATAIRE")
        for utilisateur in (autre, self.admin):
            self.login(utilisateur)
            self.assertEqual(self.client.post(self.renvoyer).status_code, 403)
        self.p.refresh_from_db()
        self.assertTrue(self.p.est_refuse)

        self.login(self.compte)
        self.assertRedirects(self.client.post(self.renvoyer), self.url)
        self.p.refresh_from_db()
        self.assertTrue(self.p.est_en_attente)
        self.assertEqual(self.p.motif_refus, "")
        self.assertIsNone(self.p.date_validation)
        self.assertIsNone(self.p.valide_par_id)
        self.assertEqual(self.client.post(self.renvoyer).status_code, 403)

    def test_nom_en_minuscules_capitalise_uniquement_a_l_affichage(self):
        self.p.nom = "maison du jasmin"
        self.p.save(update_fields=["nom"])
        self.assertContains(self.client.get(self.url), "<h1>Maison Du Jasmin</h1>", html=True)
        self.p.refresh_from_db()
        self.assertEqual(self.p.nom, "maison du jasmin")

    def test_navigation_commune_aux_cinq_pages(self):
        onglets = {
            "ma_fiche": "Ma fiche",
            "mes_reservations": "Mes réservations",
            "espace_services": "Mes services",
            "espace_tarifs": "Mes tarifs",
            "espace_disponibilites": "Mes disponibilités",
        }
        for route, libelle in onglets.items():
            with self.subTest(route=route):
                url = reverse(f"prestataires:{route}")
                response = self.client.get(url)
                self.assertTemplateUsed(response, "prestataires/_espace_nav.html")
                self.assertContains(response, f'<a href="{url}" aria-current="page">{libelle}</a>', html=True)


class MesServicesTests(EspaceBase):
    def setUp(self):
        super().setUp()
        self.url = reverse("prestataires:espace_services")

    def test_quatrieme_service_refuse(self):
        self.p.services.add(self.son, self.lumiere)          # 3 services
        self.login(self.compte)
        r = self.client.post(self.url, {"action": "ajouter", "service": self.photo.pk})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.p.offres.count(), SERVICES_MAX)
        self.assertFalse(self.p.services.filter(pk=self.photo.pk).exists())
        with self.assertRaises(ValidationError):
            PrestataireService(prestataire=self.p, service=self.photo).full_clean()

    def test_meme_service_deux_fois_refuse(self):
        with self.assertRaises(ValidationError):
            PrestataireService(prestataire=self.p, service=self.traiteur).full_clean()

    def test_ajout_d_un_service(self):
        self.login(self.compte)
        self.client.post(self.url, {"action": "ajouter", "service": self.son.pk, "description": "Sono 500 W"})
        offre = self.p.offres.get(service=self.son)
        self.assertTrue(offre.actif)
        self.assertEqual(offre.description, "Sono 500 W")

    def test_suppression_bloquee_si_reservation_future(self):
        self.p.services.add(self.son)
        self.reserver()                                      # DEMANDEE, événement dans 5 jours
        self.login(self.compte)
        self.client.post(self.url, {"action": "supprimer", "offre": self.offre.pk})
        self.assertTrue(PrestataireService.objects.filter(pk=self.offre.pk).exists())
        self.assertFalse(self.offre.peut_etre_supprime)

    def test_suppression_possible_sans_reservation_future(self):
        self.p.services.add(self.son)
        self.login(self.compte)
        self.client.post(self.url, {"action": "supprimer", "offre": self.offre.pk})
        self.assertFalse(PrestataireService.objects.filter(pk=self.offre.pk).exists())

    def test_desactiver_en_ajax(self):
        self.login(self.compte)
        r = self.client.post(self.url, {"action": "basculer", "offre": self.offre.pk, "actif": "0"},
                             HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.json()["actif"], False)
        self.offre.refresh_from_db()
        self.assertFalse(self.offre.actif)

    def test_service_desactive_non_reservable(self):
        PrestataireService.objects.filter(pk=self.offre.pk).update(actif=False)
        r = Reservation(evenement=self.evt, prestataire=self.p, service=self.traiteur, montant=100)
        with self.assertRaises(ValidationError) as e:
            r.full_clean()
        self.assertIn("service", e.exception.message_dict)

    def test_pas_d_acces_aux_services_d_un_autre(self):
        autre = Prestataire.objects.create(nom="Autre", email="autre@ex.tn")
        autre.services.add(self.son)
        offre = autre.offres.get()
        self.login(self.compte)
        r = self.client.post(self.url, {"action": "supprimer", "offre": offre.pk})
        self.assertEqual(r.status_code, 404)


class TarifsTests(EspaceBase):
    def setUp(self):
        super().setUp()
        self.tarif = Tarif.objects.create(prestataire_service=self.offre, prix_base=Decimal("1000"),
                                          majoration_weekend=20)

    @staticmethod
    def prochain(jour_semaine):
        d = timezone.localdate()
        return d + timedelta(days=(jour_semaine - d.weekday()) % 7)

    def test_prix_pour_majore_le_samedi(self):
        self.assertEqual(self.tarif.prix_pour(self.prochain(5)), Decimal("1200.00"))   # samedi
        self.assertEqual(self.tarif.prix_pour(self.prochain(4)), Decimal("1200.00"))   # vendredi
        self.assertEqual(self.tarif.prix_pour(self.prochain(2)), Decimal("1000.00"))   # mercredi
        self.assertEqual(self.tarif.prix_pour(self.prochain(6)), Decimal("1000.00"))   # dimanche

    def test_prix_par_personne(self):
        self.tarif.unite = Tarif.Unite.PAR_PERSONNE
        self.tarif.prix_base = Decimal("25")
        self.assertEqual(self.tarif.prix_pour(self.prochain(0), nb_personnes=10), Decimal("250.00"))

    def test_prix_strictement_positif(self):
        for prix in (Decimal("0"), Decimal("-5")):
            self.tarif.prix_base = prix
            with self.assertRaises(ValidationError):
                self.tarif.full_clean()

    def test_majoration_entre_0_et_50(self):
        self.tarif.majoration_weekend = 60
        with self.assertRaises(ValidationError):
            self.tarif.full_clean()

    def test_historique_rempli_a_chaque_changement_de_prix(self):
        self.tarif.prix_base = Decimal("1500")
        self.tarif.save()
        self.tarif.majoration_weekend = 10             # pas de changement de prix : pas d'historique
        self.tarif.save()
        h = HistoriqueTarif.objects.get(tarif=self.tarif)
        self.assertEqual((h.ancien_prix, h.nouveau_prix), (Decimal("1000"), Decimal("1500")))

    def test_reservation_confirmee_garde_son_montant(self):
        r = self.reserver(statut="CONFIRMEE")
        self.tarif.prix_base = Decimal("9999")
        self.tarif.save()
        r.refresh_from_db()
        self.assertEqual(r.montant, Decimal("100"))

    def test_formulaire_de_reservation_pre_rempli(self):
        self.login(self.org)
        r = self.client.get(reverse("prestataires:reserver", args=[self.evt.pk]) + f"?prestataire={self.p.pk}")
        attendu = self.tarif.prix_pour(self.evt.date_debut)
        self.assertEqual(r.context["form"].initial["montant"], attendu)

    def test_page_mes_tarifs_enregistre(self):
        self.login(self.compte)
        url = reverse("prestataires:espace_tarifs")
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {"offre": self.offre.pk, "prix_base": "1100", "unite": "FORFAIT",
                               "majoration_weekend": "15"})
        self.tarif.refresh_from_db()
        self.assertEqual((self.tarif.prix_base, self.tarif.majoration_weekend), (Decimal("1100"), 15))
        self.assertEqual(self.tarif.historique.count(), 1)


class DisponibilitesTests(EspaceBase):
    def test_reservation_refusee_sur_un_creneau_indisponible(self):
        jour, creneau = self.creneaux_evt()[0]
        Indisponibilite.objects.create(prestataire=self.p, date=jour, creneau=creneau, motif="Congé")
        form = ReservationForm(data={"prestataire": self.p.pk, "service": self.traiteur.pk, "montant": "100"},
                               instance=Reservation(evenement=self.evt))
        self.assertFalse(form.is_valid())
        self.assertIn("indisponible", str(form.errors))

    def test_reservation_refusee_si_deja_confirme_sur_le_creneau(self):
        Reservation.objects.create(evenement=self.evt_autre, prestataire=self.p, service=self.traiteur, montant=50,
                                   statut="CONFIRMEE")      # même heure que self.evt
        r = Reservation(evenement=self.evt, prestataire=self.p, service=self.traiteur, montant=100)
        with self.assertRaises(ValidationError):
            r.full_clean()

    def test_confirmation_refusee_si_creneau_deja_pris(self):
        Reservation.objects.create(evenement=self.evt_autre, prestataire=self.p, service=self.traiteur, montant=50,
                                   statut="CONFIRMEE")
        r = self.reserver()
        with self.assertRaises(ValidationError):
            r.changer_statut(Reservation.Statut.CONFIRMEE)

    def test_creneau_reserve_impossible_a_fermer(self):
        self.reserver(statut="CONFIRMEE")
        jour, creneau = self.creneaux_evt()[0]
        with self.assertRaises(ValidationError):
            Indisponibilite(prestataire=self.p, date=jour, creneau=creneau).full_clean()
        self.login(self.compte)
        r = self.client.post(reverse("prestataires:espace_basculer"),
                             {"cases": f"{jour.isoformat()}|{creneau}", "etat": "ferme"},
                             HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(len(r.json()["refuses"]), 1)
        self.assertFalse(Indisponibilite.objects.filter(prestataire=self.p).exists())

    def test_basculer_ferme_puis_ouvre(self):
        jour = timezone.localdate() + timedelta(days=10)
        self.login(self.compte)
        url = reverse("prestataires:espace_basculer")
        cases = [f"{jour.isoformat()}|MATIN", f"{jour.isoformat()}|SOIR"]
        r = self.client.post(url, {"cases": cases, "etat": "ferme"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(len(r.json()["modifies"]), 2)
        self.assertEqual(self.p.indisponibilites.count(), 2)
        self.client.post(url, {"cases": cases[:1], "etat": "ouvert"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(list(self.p.indisponibilites.values_list("creneau", flat=True)), ["SOIR"])

    def test_planning_et_copie_de_la_semaine(self):
        self.login(self.compte)
        url = reverse("prestataires:espace_disponibilites")
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.context["planning"]["lignes"]), 3)
        lundi = r.context["lundi"]
        self.client.post(url, {"action": "copier", "semaine": lundi.isoformat()})   # rien de fermé : sans erreur
        self.assertEqual(self.client.get(url + "?semaine=" + lundi.isoformat()).status_code, 200)

    def test_calendrier_organisateur_sur_la_fiche(self):
        jour, creneau = self.creneaux_evt()[0]
        Indisponibilite.objects.create(prestataire=self.p, date=jour, creneau=creneau)
        self.login(self.org)
        r = self.client.get(self.p.get_absolute_url() + f"?mois={jour:%Y-%m}")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.context["dispo_details"][jour.isoformat()]["creneaux"][creneau])


class EvaluationTests(EspaceBase):
    def setUp(self):
        super().setUp()
        passe = timezone.now() - timedelta(days=3)
        self.evt_passe = Evenement.objects.create(titre="Passé", categorie=self.evt.categorie, lieu=self.evt.lieu,
                                                  organisateur=self.org, date_debut=passe,
                                                  date_fin=passe + timedelta(hours=3), capacite=10)
        self.resa_passee = Reservation.objects.create(evenement=self.evt_passe, prestataire=self.p,
                                                      service=self.traiteur, montant=100, statut="CONFIRMEE")
        self.notes = {"note_qualite": "5", "note_ponctualite": "4", "note_elegance": "5", "commentaire": "Parfait."}

    def url(self, r):
        return reverse("prestataires:evaluer", args=[r.pk])

    def test_organisateur_evalue_apres_la_fin(self):
        self.login(self.org)
        r = self.client.post(self.url(self.resa_passee), self.notes)
        self.assertRedirects(r, self.url(self.resa_passee) + "?scelle=1")
        avis = Avis.objects.get(reservation=self.resa_passee)
        self.assertEqual(avis.note_moyenne, 4.7)
        self.assertEqual((self.p.note_moyenne, self.p.nb_avis), (4.7, 1))

    def test_avis_refuse_avant_la_fin_de_l_evenement(self):
        r_future = self.reserver(statut="CONFIRMEE")
        self.login(self.org)
        self.client.post(self.url(r_future), self.notes)
        self.assertFalse(Avis.objects.filter(reservation=r_future).exists())
        with self.assertRaises(ValidationError):
            Avis(reservation=r_future, note_qualite=5, note_ponctualite=5, note_elegance=5).full_clean()

    def test_avis_refuse_si_reservation_non_confirmee(self):
        self.resa_passee.statut = "DEMANDEE"
        self.resa_passee.save()
        self.login(self.org)
        self.client.post(self.url(self.resa_passee), self.notes)
        self.assertFalse(Avis.objects.exists())

    def test_un_seul_avis_par_reservation(self):
        self.login(self.org)
        self.client.post(self.url(self.resa_passee), self.notes)
        self.client.post(self.url(self.resa_passee), {**self.notes, "note_qualite": "1"})
        self.assertEqual(Avis.objects.filter(reservation=self.resa_passee).count(), 1)
        self.assertEqual(Avis.objects.get().note_qualite, 5)

    def test_avis_ne_peut_plus_etre_modifie(self):
        avis = Avis.objects.create(reservation=self.resa_passee, note_qualite=3, note_ponctualite=3, note_elegance=3)
        avis.note_qualite = 5
        with self.assertRaises(ValidationError):
            avis.save()

    def test_un_autre_organisateur_ne_peut_pas_evaluer(self):
        self.login(self.autre_org)
        self.assertEqual(self.client.get(self.url(self.resa_passee)).status_code, 403)
        self.assertEqual(self.client.post(self.url(self.resa_passee), self.notes).status_code, 403)
        self.assertFalse(Avis.objects.exists())

    def test_note_affichee_sur_la_liste(self):
        Avis.objects.create(reservation=self.resa_passee, note_qualite=5, note_ponctualite=5, note_elegance=4)
        self.login(self.org)
        r = self.client.get(reverse("prestataires:liste"))
        self.assertContains(r, "1 avis")
        p = next(x for x in r.context["object_list"] if x.pk == self.p.pk)
        self.assertAlmostEqual(p.note_moyenne, 4.7)

    def test_bouton_evaluer_dans_les_reservations(self):
        self.login(self.org)
        r = self.client.get(reverse("prestataires:reservations_evenement", args=[self.evt_passe.pk]))
        # « Évaluer » ouvre l'onglet « Après l'événement » de « Mon événement » (la route evaluer reste)
        self.assertContains(r, reverse("prestataires:evenement_suivi", args=[self.evt_passe.pk]) + "?onglet=apres")


class AccesEspacePrestataireTests(EspaceBase):
    URLS = ("prestataires:espace_services", "prestataires:espace_tarifs", "prestataires:espace_disponibilites")

    def test_participant_et_client_refuses(self):
        for user in (self.participant, self.client_role, self.org):
            self.login(user)
            for nom in self.URLS:
                self.assertEqual(self.client.get(reverse(nom)).status_code, 403, (user, nom))
            r = self.client.post(reverse("prestataires:espace_basculer"), {"cases": "2030-01-01|MATIN", "etat": "ferme"})
            self.assertEqual(r.status_code, 403)

    def test_anonyme_redirige_vers_la_connexion(self):
        for nom in self.URLS:
            self.assertEqual(self.client.get(reverse(nom)).status_code, 302)

    def test_prestataire_accede_a_son_espace(self):
        self.login(self.compte)
        for nom in self.URLS:
            self.assertEqual(self.client.get(reverse(nom)).status_code, 200, nom)

    def test_prestataire_sans_fiche_redirige(self):
        sans = Utilisateur.objects.create_user("sans_fiche_esp", password=MDP, role="PRESTATAIRE")
        self.login(sans)
        r = self.client.get(reverse("prestataires:espace_services"))
        self.assertEqual(r.url, reverse("prestataires:ma_fiche"))


# =====================================================================================================
#  Vitrine 3D (consultation des prestataires par l'organisateur)
# =====================================================================================================
class VitrineBase(BaseTests):
    """Un prestataire traiteur avec deux formules (par personne) ; aides pour le JSON et l'envoi."""

    def setUp(self):
        super().setUp()
        from .models import Formule
        self.Formule = Formule
        self.f1 = Formule.objects.create(prestataire=self.p, service=self.traiteur, nom="Classique",
                                         description="Entrée · plat · dessert", prix=Decimal("19"),
                                         unite=Formule.Unite.PAR_PERSONNE, ordre=0)
        Formule.objects.create(prestataire=self.p, service=self.traiteur, nom="Prestige", prix=Decimal("38"),
                               unite=Formule.Unite.PAR_PERSONNE, ordre=1)

    def donnees(self, evenement=None):
        r = self.client.get(reverse("prestataires:vitrine_donnees"), {"evenement": (evenement or self.evt).pk})
        self.assertEqual(r.status_code, 200)
        return r.json()

    def item(self, data, pk=None, type_service="TRAITEUR"):
        svc = next(s for s in data["services"] if s["type"] == type_service)
        return next((i for i in svc["items"] if i["id"] == (pk or self.p.pk)), None)

    def envoyer(self, evenement=None, **ligne):
        import json
        corps = {"evenement": (evenement or self.evt).pk,
                 "selection": [{"prestataire": self.p.pk, "service": self.traiteur.pk, "formule": self.f1.pk,
                                "quantite": 10, **ligne}]}
        return self.client.post(reverse("prestataires:vitrine_envoyer"), json.dumps(corps),
                                content_type="application/json")


class VitrineTests(VitrineBase):
    # ---- accès ----
    def test_page_organisateur(self):
        self.login(self.org)
        r = self.client.get(reverse("prestataires:vitrine"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "prestataires/vendor/three.module.min.js")
        self.assertContains(r, "vz-evenements")

    def test_participant_client_et_prestataire_refuses(self):
        client = Utilisateur.objects.create_user("cli", password=MDP, role="CLIENT")
        presta = Utilisateur.objects.create_user("pre", password=MDP, role="PRESTATAIRE")
        for u in (self.participant, client, presta):
            self.login(u)
            for nom in ("vitrine", "vitrine_donnees"):
                self.assertEqual(self.client.get(reverse(f"prestataires:{nom}")).status_code, 403, (u, nom))
            self.assertEqual(self.envoyer().status_code, 403)

    def test_anonyme_redirige_vers_connexion(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("prestataires:vitrine")).status_code, 302)

    def test_bouton_vitrine_sur_la_liste(self):
        self.login(self.org)
        self.assertContains(self.client.get(reverse("prestataires:liste")), reverse("prestataires:vitrine"))

    def test_organisateur_ne_voit_que_ses_evenements(self):
        self.login(self.org)
        r = self.client.get(reverse("prestataires:vitrine"))
        self.assertContains(r, '"nom": "E"')
        self.assertNotContains(r, '"nom": "E2"')
        r = self.client.get(reverse("prestataires:vitrine_donnees"), {"evenement": self.evt_autre.pk})
        self.assertEqual(r.status_code, 404)

    # ---- données ----
    def test_json_ne_contient_que_les_approuves(self):
        attente = Prestataire.objects.create(nom="En attente", email="att@ex.tn",
                                             statut_validation=Prestataire.Validation.EN_ATTENTE)
        attente.services.add(self.traiteur)
        refuse = Prestataire.objects.create(nom="Refusé", email="ref@ex.tn", motif_refus="non",
                                            statut_validation=Prestataire.Validation.REFUSE)
        refuse.services.add(self.traiteur)
        for p in (attente, refuse):
            self.Formule.objects.create(prestataire=p, service=self.traiteur, nom="F", prix=10)
        self.login(self.org)
        ids = {i["id"] for s in self.donnees()["services"] for i in s["items"]}
        self.assertEqual(ids, {self.p.pk})

    def test_six_services_et_infos_evenement(self):
        self.login(self.org)
        data = self.donnees()
        self.assertEqual([s["type"] for s in data["services"]],
                         ["TRAITEUR", "SON", "LUMIERE", "DECOR", "PHOTO", "SECURITE"])
        self.assertEqual(data["evenement"]["id"], self.evt.pk)
        self.assertEqual(data["evenement"]["invites"], 10)
        it = self.item(data)
        self.assertEqual([f["nom"] for f in it["formules"]], ["Classique", "Prestige"])
        self.assertEqual(it["quantite"], 10)                       # par personne : capacité de l'événement
        self.assertIn(it["objet"], ("piece", "couscous", "buffet", "cloche", "macarons", "patisserie"))
        self.assertTrue(it["photos"])

    def test_statut_libre_option_complet(self):
        self.login(self.org)
        self.assertEqual(self.item(self.donnees())["statut"], "libre")
        r = self.reserver(evenement=self.evt_autre, statut="DEMANDEE")      # même jour, autre événement
        self.assertEqual(self.item(self.donnees())["statut"], "option")
        r.statut = "CONFIRMEE"
        r.save()
        self.assertEqual(self.item(self.donnees())["statut"], "complet")
        r.statut = "ANNULEE"
        r.save()
        self.assertEqual(self.item(self.donnees())["statut"], "libre")

    def test_indisponibilite_rend_complet(self):
        from .models import Indisponibilite
        jour = timezone.localtime(self.evt.date_debut).date()
        Indisponibilite.objects.create(prestataire=self.p, date=jour, creneau="SOIR")
        self.login(self.org)
        self.assertEqual(self.item(self.donnees())["statut"], "complet")

    def test_quantite_par_agent(self):
        from .vitrine import quantite_defaut
        self.evt.capacite = 220
        self.assertEqual(quantite_defaut(self.Formule.Unite.PAR_AGENT, self.evt), 4)
        self.evt.capacite = 30
        self.assertEqual(quantite_defaut(self.Formule.Unite.PAR_AGENT, self.evt), 2)
        self.assertEqual(quantite_defaut(self.Formule.Unite.FORFAIT, self.evt), 1)
        self.assertEqual(quantite_defaut(self.Formule.Unite.PAR_PERSONNE, self.evt), 30)

    def test_amis_et_mieux_note(self):
        dj = Prestataire.objects.create(nom="DJ", email="dj@ex.tn")
        dj.services.add(self.son)
        self.Formule.objects.create(prestataire=dj, service=self.son, nom="Soirée", prix=800)
        Reservation.objects.create(evenement=self.evt, prestataire=self.p, service=self.traiteur, montant=1)
        Reservation.objects.create(evenement=self.evt, prestataire=dj, service=self.son, montant=1)
        self.login(self.org)
        data = self.donnees()
        self.assertEqual(self.item(data)["amis"], [{"id": dj.pk, "type": "SON", "communs": 1}])
        self.assertFalse(self.item(data)["meilleur"])              # pas d'avis : pas de badge

    def test_sans_formule_le_tarif_sert_de_formule(self):
        from .models import PrestataireService, Tarif
        self.Formule.objects.all().delete()
        offre = PrestataireService.objects.get(prestataire=self.p, service=self.traiteur)
        Tarif.objects.create(prestataire_service=offre, prix_base=Decimal("20"), unite=Tarif.Unite.PAR_PERSONNE)
        self.login(self.org)
        it = self.item(self.donnees())
        self.assertEqual(it["formules"][0]["id"], "tarif")
        r = self.envoyer(formule="tarif", quantite=5)
        self.assertEqual(r.json()["crees"][0]["montant"], float(Tarif.objects.get().prix_pour(self.evt.date_debut)) * 5)

    # ---- envoi ----
    def test_envoyer_cree_reservation_demandee_avec_le_bon_montant(self):
        self.login(self.org)
        r = self.envoyer(quantite=12)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["crees"]), 1)
        resa = Reservation.objects.get(evenement=self.evt, prestataire=self.p)
        self.assertEqual(resa.statut, Reservation.Statut.DEMANDEE)
        self.assertEqual(resa.montant, Decimal("228.00"))          # 19 × 12
        # renvoyer la même sélection : refusé (déjà une réservation pour cet événement)
        self.assertEqual(len(self.envoyer().json()["refuses"]), 1)
        self.assertEqual(Reservation.objects.filter(evenement=self.evt).count(), 1)

    def test_envoyer_refuse_un_prestataire_complet(self):
        self.reserver(evenement=self.evt_autre, statut="CONFIRMEE")
        self.login(self.org)
        data = self.envoyer().json()
        self.assertEqual(data["crees"], [])
        self.assertIn("file d'attente", data["refuses"][0]["raison"])
        self.assertFalse(Reservation.objects.filter(evenement=self.evt).exists())

    def test_envoyer_option_on_te_previent(self):
        self.reserver(evenement=self.evt_autre, statut="DEMANDEE")
        self.login(self.org)
        data = self.envoyer().json()
        self.assertEqual(data["crees"], [])
        self.assertIn("on te prévient", data["refuses"][0]["raison"])

    def test_envoyer_refuse_evenement_d_un_autre_organisateur(self):
        self.login(self.org)
        r = self.envoyer(evenement=self.evt_autre)
        self.assertEqual(r.status_code, 403)
        self.assertFalse(Reservation.objects.filter(evenement=self.evt_autre).exists())

    def test_admin_ni_vitrine_d_un_autre_ni_envoi(self):
        # décision : la vitrine est réservée à l'organisateur de l'événement (admin non propriétaire → 403)
        self.login(self.admin)
        self.assertEqual(self.client.get(reverse("prestataires:vitrine")).status_code, 200)   # sans événement
        r = self.client.get(reverse("prestataires:vitrine_donnees"), {"evenement": self.evt_autre.pk})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.envoyer().status_code, 403)

    def test_envoyer_refuse_prestataire_non_approuve_et_formule_d_un_autre(self):
        self.p.statut_validation = Prestataire.Validation.EN_ATTENTE
        self.p.save()
        self.login(self.org)
        self.assertIn("approuvé", self.envoyer().json()["refuses"][0]["raison"])
        self.p.statut_validation = Prestataire.Validation.APPROUVE
        self.p.save()
        autre = Prestataire.objects.create(nom="Autre", email="autre@ex.tn")
        autre.services.add(self.traiteur)
        f = self.Formule.objects.create(prestataire=autre, service=self.traiteur, nom="X", prix=1)
        self.assertIn("Formule inconnue", self.envoyer(formule=f.pk).json()["refuses"][0]["raison"])

    def test_envoyer_quantite_invalide(self):
        self.login(self.org)
        self.assertIn("Quantité invalide", self.envoyer(quantite=0).json()["refuses"][0]["raison"])
        self.assertIn("Quantité invalide", self.envoyer(quantite="abc").json()["refuses"][0]["raison"])

    def test_envoyer_exige_le_csrf(self):
        from django.test import Client
        c = Client(enforce_csrf_checks=True)
        c.force_login(self.org)
        r = c.post(reverse("prestataires:vitrine_envoyer"), "{}", content_type="application/json")
        self.assertEqual(r.status_code, 403)

    # ---- objet signature et commande demo_vitrine ----
    def test_objet_signature_automatique_selon_le_service(self):
        self.assertIn(self.p.objet_vitrine("SON"), ("platine", "darbouka", "micro", "enceinte", "batterie"))
        self.p.objet_signature = "cloche"
        self.assertEqual(self.p.objet_vitrine("TRAITEUR"), "cloche")
        self.assertNotEqual(self.p.objet_vitrine("SON"), "cloche")     # objet d'un autre service : ignoré

    def test_demo_vitrine_ne_modifie_pas_un_prestataire_deja_rempli(self):
        from django.core.management import call_command
        self.p.ville, self.p.specialite, self.p.objet_signature = "Bizerte", "Ma spécialité", "cloche"
        self.p.save()
        vide = Prestataire.objects.create(nom="Vide", email="vide@ex.tn")
        vide.services.add(self.son)
        call_command("demo_vitrine", stdout=__import__("io").StringIO())
        self.p.refresh_from_db()
        self.assertEqual((self.p.ville, self.p.specialite, self.p.objet_signature),
                         ("Bizerte", "Ma spécialité", "cloche"))
        self.assertEqual(self.Formule.objects.filter(prestataire=self.p).count(), 2)   # inchangé
        vide.refresh_from_db()
        self.assertTrue(vide.ville and vide.specialite and vide.objet_signature)
        self.assertEqual(self.Formule.objects.filter(prestataire=vide, service=self.son).count(), 3)
        # relancée : rien ne change
        call_command("demo_vitrine", stdout=__import__("io").StringIO())
        self.assertEqual(self.Formule.objects.filter(prestataire=vide).count(), 3)


# =====================================================================================================
#  Maison des prestataires en 3D (vitrine/?evenement=PK) : données passées par json_script
# =====================================================================================================
class MaisonPrestatairesTests(VitrineBase):
    def page(self, evenement=None):
        r = self.client.get(reverse("prestataires:vitrine"), {"evenement": (evenement or self.evt).pk})
        self.assertEqual(r.status_code, 200)
        return r

    def maison(self, evenement=None):
        return self.page(evenement).context["maison"]

    def item_maison(self, maison, pk=None, type_service="TRAITEUR"):
        salle = next(s for s in maison["salles"] if s["type"] == type_service)
        return next((i for i in salle["items"] if i["id"] == (pk or self.p.pk)), None)

    # ---- accès ----
    def test_organisateur_ouvre_la_maison_de_son_evenement(self):
        self.login(self.org)
        r = self.page()
        self.assertContains(r, 'id="vz-maison"')
        self.assertContains(r, "prestataires/vendor/three.module.min.js")
        self.assertContains(r, "ses prestataires.")
        self.assertContains(r, 'id="vzNav"')
        maison = r.context["maison"]
        self.assertEqual([s["id"] for s in maison["salles"]],
                         ["traiteur", "son", "lumiere", "decor", "photo", "securite"])
        self.assertEqual(maison["evenement"]["id"], self.evt.pk)
        self.assertTrue(maison["peut_envoyer"])
        it = self.item_maison(maison)
        self.assertEqual(it["statut"], "libre")
        self.assertEqual([f["nom"] for f in it["formules"]], ["Classique", "Prestige"])
        self.assertEqual(it["formules"][0]["quantite"], 10)          # quantite_defaut : capacité (par personne)
        self.assertEqual(it["des"], 190.0)                           # sans tarif : 19 DT × 10 invités
        self.assertIsNone(it["note"])                                # « pas encore d'avis »

    def test_evenement_d_un_autre_organisateur_404(self):
        self.login(self.org)
        r = self.client.get(reverse("prestataires:vitrine"), {"evenement": self.evt_autre.pk})
        self.assertEqual(r.status_code, 404)

    def test_participant_refuse(self):
        self.login(self.participant)
        r = self.client.get(reverse("prestataires:vitrine"), {"evenement": self.evt.pk})
        self.assertEqual(r.status_code, 403)

    # ---- données ----
    def test_prestataire_en_attente_absent_meme_s_il_l_a_propose(self):
        attente = Prestataire.objects.create(nom="En attente", email="att@ex.tn", cree_par=self.org,
                                             statut_validation=Prestataire.Validation.EN_ATTENTE)
        attente.services.add(self.traiteur)
        self.Formule.objects.create(prestataire=attente, service=self.traiteur, nom="F", prix=10)
        self.login(self.org)
        maison = self.maison()
        ids = {i["id"] for s in maison["salles"] for i in s["items"]}
        self.assertEqual(ids, {self.p.pk})
        self.assertNotContains(self.page(), "En attente")

    def test_service_inactif_absent(self):
        from .models import PrestataireService
        PrestataireService.objects.filter(prestataire=self.p, service=self.traiteur).update(actif=False)
        self.login(self.org)
        self.assertIsNone(self.item_maison(self.maison()))

    def test_creneau_indisponible_desactive(self):
        from .models import Indisponibilite
        jour = timezone.localtime(self.evt.date_debut).date()
        Indisponibilite.objects.create(prestataire=self.p, date=jour, creneau="SOIR")
        self.login(self.org)
        maison = self.maison()
        it = self.item_maison(maison)
        self.assertEqual(it["creneaux"], [True, True, False])        # matin, après-midi libres ; soir barré
        self.assertEqual(maison["creneaux"], ["Matin", "Après-midi", "Soir"])
        self.assertEqual(it["statut"], "complet")                    # statuts_pour : indisponible ce jour-là

    def test_prix_des_avec_le_tarif_et_le_nombre_d_invites(self):
        from .models import PrestataireService, Tarif
        offre = PrestataireService.objects.get(prestataire=self.p, service=self.traiteur)
        tarif = Tarif.objects.create(prestataire_service=offre, prix_base=Decimal("20"),
                                     unite=Tarif.Unite.PAR_PERSONNE, majoration_weekend=10)
        self.login(self.org)
        attendu = tarif.prix_pour(self.evt.date_debut, nb_personnes=10)
        self.assertEqual(self.item_maison(self.maison())["des"], float(attendu))

    def test_note_moyenne_des_avis(self):
        from .models import Avis
        d = timezone.now() - timedelta(days=10)
        passe = Evenement.objects.create(titre="Passé", categorie=self.evt.categorie, lieu=self.evt.lieu,
                                         organisateur=self.org, date_debut=d, date_fin=d + timedelta(hours=2),
                                         capacite=10)
        r = self.reserver(evenement=passe, statut="CONFIRMEE")
        Avis.objects.create(reservation=r, note_qualite=5, note_ponctualite=4, note_elegance=3)
        self.login(self.org)
        it = self.item_maison(self.maison())
        self.assertEqual((it["note"], it["nb_avis"]), (4.0, 1))

    def test_deja_reserve_pour_cet_evenement_confirme(self):
        self.reserver(statut="CONFIRMEE")
        self.login(self.org)
        self.assertEqual(self.item_maison(self.maison())["statut"], "confirme")

    def test_nombre_de_requetes_constant(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from .vitrine import donnees_maison

        def compte():
            with CaptureQueriesContext(connection) as ctx:
                donnees_maison(self.evt, self.org)
            return len(ctx.captured_queries)

        avant = compte()
        for k in range(4):
            p = Prestataire.objects.create(nom=f"Extra {k}", email=f"x{k}@ex.tn")
            p.services.add(self.son)
            self.Formule.objects.create(prestataire=p, service=self.son, nom="F", prix=100)
        self.assertEqual(compte(), avant)

    # ---- envoi ----
    def test_envoi_cree_des_reservations_demandees(self):
        self.login(self.org)
        r = self.envoyer(quantite=10, creneau="Soir")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["crees"]), 1)
        resa = Reservation.objects.get(evenement=self.evt, prestataire=self.p)
        self.assertEqual(resa.statut, Reservation.Statut.DEMANDEE)
        self.assertEqual(resa.montant, Decimal("190.00"))
        self.assertEqual(self.item_maison(self.maison())["statut"], "demande")   # la maison s'en souvient

    def test_envoi_refuse_un_conflit_de_disponibilite(self):
        from .models import Indisponibilite
        jour = timezone.localtime(self.evt.date_debut).date()
        for creneau in ("MATIN", "APRES_MIDI", "SOIR"):
            Indisponibilite.objects.create(prestataire=self.p, date=jour, creneau=creneau)
        self.login(self.org)
        data = self.envoyer().json()
        self.assertEqual(data["crees"], [])
        self.assertEqual(data["refuses"][0]["prestataire"], self.p.pk)
        self.assertTrue(data["refuses"][0]["raison"])
        self.assertFalse(Reservation.objects.filter(evenement=self.evt).exists())

    def test_conflit_reservation_confirmee_ailleurs_refuse_par_clean(self):
        """Le même refus que Reservation.clean / conflit_disponibilite : réservé (CONFIRMÉE) le même jour."""
        self.reserver(evenement=self.evt_autre, statut="CONFIRMEE")
        conflit = Reservation(evenement=self.evt, prestataire=self.p, service=self.traiteur, montant=10)
        self.assertTrue(conflit.conflit_disponibilite())
        self.login(self.org)
        data = self.envoyer().json()
        self.assertEqual(data["crees"], [])
        self.assertFalse(Reservation.objects.filter(evenement=self.evt).exists())


# =====================================================================================================
#  Liste des prestataires : disponibilités pour un événement, prix de départ, en attente en dernier
# =====================================================================================================
class ListeDisponibilitesTests(BaseTests):
    def setUp(self):
        super().setUp()
        from .models import Formule, PrestataireService, Tarif
        # self.p : CONFIRMÉ le jour de self.evt (sur l'événement d'un autre organisateur) → complet
        self.reserver(evenement=self.evt_autre, statut="CONFIRMEE")
        # q : seulement DEMANDÉ ce jour-là → en option ; tarif de base 600 DT
        self.q = Prestataire.objects.create(nom="Quartet", email="q@ex.tn", ville="Sousse")
        offre = PrestataireService.objects.create(prestataire=self.q, service=self.son)
        Tarif.objects.create(prestataire_service=offre, prix_base=Decimal("600"))
        Reservation.objects.create(evenement=self.evt_autre, prestataire=self.q, service=self.son, montant=10)
        # r : libre ; formule 15 DT par personne (moins chère que la suivante)
        self.r = Prestataire.objects.create(nom="Régal", email="r@ex.tn", ville="Carthage")
        self.r.services.add(self.traiteur)
        Formule.objects.create(prestataire=self.r, service=self.traiteur, nom="Simple", prix=Decimal("15"),
                               unite=Formule.Unite.PAR_PERSONNE)
        Formule.objects.create(prestataire=self.r, service=self.traiteur, nom="Riche", prix=Decimal("40"),
                               unite=Formule.Unite.PAR_PERSONNE)
        d = timezone.now() + timedelta(days=30)
        self.evt_loin = Evenement.objects.create(titre="Loin", categorie=self.evt.categorie, lieu=self.evt.lieu,
                                                 organisateur=self.org, date_debut=d,
                                                 date_fin=d + timedelta(hours=2), capacite=50)
        self.login(self.org)

    def page(self, **params):
        r = self.client.get(reverse("prestataires:liste"), params)
        self.assertEqual(r.status_code, 200)
        return r

    def statuts(self, r):
        return {p.nom: p.statut for p in r.context["object_list"]}

    # ---- pile d'invitations ----
    def test_pile_d_invitations_un_carton_par_evenement(self):
        from evenements.models import Evenement as E
        E.objects.filter(pk=self.evt_loin.pk).update(statut=E.Statut.PUBLIE)
        E.objects.filter(pk=self.evt.pk).update(statut=E.Statut.BROUILLON)
        r = self.page(evenement=self.evt_loin.pk)
        html = r.content.decode()
        self.assertEqual(html.count("data-pl-inv="), 2)
        self.assertNotIn("pl-billets-z", html)
        self.assertContains(r, f'data-pl-inv="{self.evt_loin.pk}"')
        suivi = reverse("prestataires:evenement_suivi", args=[self.evt_loin.pk])
        self.assertContains(r, f'href="{suivi}" aria-current="true"')     # l'actif, devant → « Mon événement »
        self.assertContains(r, f'data-pl-filtre="?evenement={self.evt_loin.pk}"')
        self.assertContains(r, "Disponibilités pour")
        self.assertContains(r, "1/2")
        self.assertContains(r, "2/2")
        self.assertEqual(html.count('class="pl-tampon"'), 1)                 # seul le brouillon est tamponné
        self.assertContains(r, "<em>3</em> prestataires libres ce jour")
        self.assertContains(r, "data-pl-prec")
        self.assertContains(r, "❚❚ pause")
        for zone in ("kpis", "outils", "resultats"):                           # zones rechargées en fetch
            self.assertContains(r, f'data-pl-zone="{zone}"')
        self.assertContains(r, f'{reverse("prestataires:vitrine")}?evenement={self.evt_loin.pk}')

    def test_pile_sans_fleches_avec_un_seul_evenement(self):
        self.evt_loin.delete()
        r = self.page()
        self.assertContains(r, "1/1")
        self.assertNotContains(r, "data-pl-prec")

    def test_statut_par_evenement(self):
        r = self.page(evenement=self.evt.pk)
        self.assertEqual(r.context["evenement_actif"], self.evt)
        self.assertEqual(self.statuts(r), {"P": "complet", "Quartet": "option", "Régal": "libre"})
        self.assertEqual(r.context["stats"]["nb_libres"], 1)
        self.assertContains(r, f'data-pl-filtre="?evenement={self.evt.pk}"')
        self.assertContains(r, f'href="{reverse("prestataires:evenement_suivi", args=[self.evt.pk])}" aria-current="true"')
        self.assertContains(r, "Réserver quand même")
        self.assertContains(r, "m'alerter")
        # complet : bouton grisé, sans lien de réservation
        self.assertNotContains(r, reverse("prestataires:reserver_prestataire", args=[self.p.pk]))
        self.assertContains(r, reverse("prestataires:reserver_prestataire", args=[self.r.pk])
                            + f"?evenement={self.evt.pk}")
        # un autre jour : tout le monde est libre
        r = self.page(evenement=self.evt_loin.pk)
        self.assertEqual(self.statuts(r), {"P": "libre", "Quartet": "libre", "Régal": "libre"})
        self.assertEqual(r.context["stats"]["nb_libres"], 3)
        self.assertNotContains(r, "Réserver quand même")

    def test_tri_disponibles_d_abord_et_evenement_d_un_autre_ignore(self):
        r = self.page(evenement=self.evt_autre.pk)        # pas le sien : on revient au premier événement
        self.assertEqual(r.context["evenement_actif"], self.evt)
        self.assertEqual([p.nom for p in r.context["object_list"]], ["Régal", "Quartet", "P"])

    def test_prix_de_depart_reserve_n_fois_et_nouveau(self):
        r = self.page(evenement=self.evt.pk)
        cartes = {p.nom: p for p in r.context["object_list"]}
        self.assertEqual((cartes["Régal"].prix_depart, cartes["Régal"].prix_unite), (Decimal("15"), "/ pers."))
        self.assertEqual((cartes["Quartet"].prix_depart, cartes["Quartet"].prix_unite), (Decimal("600"), ""))
        self.assertIsNone(cartes["P"].prix_depart)
        self.assertContains(r, "réservé 1 fois")
        self.assertContains(r, "Nouveau")
        self.assertContains(r, "Carthage")
        self.assertEqual([p.nom for p in self.page(tri="prix").context["object_list"]], ["Régal", "Quartet", "P"])
        # une photo de couverture différente par carte
        couvertures = [p.couverture_carte for p in r.context["object_list"]]
        self.assertEqual(len(set(couvertures)), len(couvertures))

    def test_prestataire_en_attente_toujours_en_dernier(self):
        attente = Prestataire.objects.create(nom="Aaa Proposé", email="a@ex.tn", cree_par=self.org,
                                             statut_validation=Prestataire.Validation.EN_ATTENTE)
        attente.services.add(self.son)
        for tri in ("dispo", "note", "prix", "pop"):
            noms = [p.nom for p in self.page(evenement=self.evt.pk, tri=tri).context["object_list"]]
            self.assertEqual(noms[-1], "Aaa Proposé", tri)
            self.assertEqual(len(noms), 4, tri)
        r = self.page()
        self.assertIsNone(next(p for p in r.context["object_list"] if p.pk == attente.pk).statut)
        self.assertContains(r, "pl-carte attente")
        self.assertContains(r, "Réservable après validation par l'admin")

    def test_reserver_avec_evenement_va_au_formulaire(self):
        url = reverse("prestataires:reserver_prestataire", args=[self.r.pk])
        r = self.client.get(url, {"evenement": self.evt.pk})
        self.assertRedirects(r, reverse("prestataires:reserver", args=[self.evt.pk]) + f"?prestataire={self.r.pk}")
        # événement d'un autre organisateur : on reste sur le choix de l'événement
        self.assertEqual(self.client.get(url, {"evenement": self.evt_autre.pk}).status_code, 200)

    def test_etat_vide_effacer_les_filtres(self):
        r = self.page(q="introuvable", evenement=self.evt.pk)
        self.assertContains(r, "Effacer les filtres")
        self.assertContains(r, f'href="?evenement={self.evt.pk}" data-pl-effacer')

    # ---- améliorations : favoris sur toutes les pages, demande déjà envoyée, libres par billet ----
    def test_favoris_filtres_par_le_serveur_et_gardes_dans_les_liens(self):
        r = self.page(evenement=self.evt.pk, favoris=f"{self.r.pk},{self.q.pk},x")
        self.assertEqual({p.nom for p in r.context["object_list"]}, {"Régal", "Quartet"})
        self.assertTrue(r.context["seul_favoris"])
        self.assertContains(r, f"favoris={self.r.pk}%2C{self.q.pk}")          # pastilles, billets, pagination
        self.assertContains(r, 'data-pl-seul-fav aria-pressed="true"')
        vide = self.page(favoris="")
        self.assertContains(vide, "Aucun coup de cœur ici")
        self.assertContains(vide, "Effacer les filtres")

    def test_demande_deja_envoyee_remplace_reserver(self):
        Reservation.objects.create(evenement=self.evt, prestataire=self.r, service=self.traiteur, montant=10)
        r = self.page(evenement=self.evt.pk)
        regal = next(p for p in r.context["object_list"] if p.pk == self.r.pk)
        self.assertEqual(regal.deja, "DEMANDEE")
        self.assertContains(r, "Demande envoyée")
        self.assertNotContains(r, reverse("prestataires:reserver_prestataire", args=[self.r.pk]))

    def test_nombre_de_libres_sur_chaque_billet(self):
        r = self.page(evenement=self.evt.pk)
        libres = {b["evt"].pk: b["libres"] for b in r.context["billets"]}
        self.assertEqual(libres, {self.evt.pk: 1, self.evt_loin.pk: 3})
        self.assertContains(r, "<em>3</em> prestataires libres ce jour")
