"""Tests des améliorations du CRUD des utilisateurs (lots 1 et 2) et des contrôles renforcés de la photo."""
import io
from datetime import timedelta

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from core import navigation

from . import roles
from .forms import ProfilForm
from .models import Utilisateur

MDP = "Mdp-12345!"
LISTE = reverse("utilisateurs:utilisateur_liste")


def modifier_url(u):
    return reverse("utilisateurs:utilisateur_modifier", args=[u.pk])


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        mk = Utilisateur.objects.create_user
        cls.admin = mk("chef", "chef@ex.tn", MDP, role="ADMIN", first_name="Hela", last_name="Chef")
        cls.orga = mk("orga", "orga@ex.tn", MDP, role="ORGANISATEUR", first_name="Omar", last_name="Ben Salah",
                      telephone="22123456")
        cls.part = mk("part", "part@ex.tn", MDP, role="PARTICIPANT", first_name="Sara", last_name="Zitouni")
        cls.client_ = mk("cli", "cli@ex.tn", MDP, role="CLIENT")
        cls.presta = mk("presta", "presta@ex.tn", MDP, role="PRESTATAIRE")
        cls.root = Utilisateur.objects.create_superuser("root", "root@ex.tn", MDP)
        cls.inactif = mk("dormeur", "dormeur@ex.tn", MDP, role="PARTICIPANT", is_active=False)
        ancien = timezone.now() - timedelta(days=200)
        Utilisateur.objects.filter(pk=cls.orga.pk).update(last_login=timezone.now() - timedelta(days=45),
                                                          date_joined=ancien)
        Utilisateur.objects.filter(pk=cls.part.pk).update(last_login=timezone.now() - timedelta(days=2),
                                                          date_joined=ancien)
        Utilisateur.objects.filter(pk=cls.inactif.pk).update(date_joined=ancien)

    def setUp(self):
        cache.clear()
        self.client.force_login(self.admin)

    def noms(self, **params):
        r = self.client.get(LISTE, params)
        self.assertEqual(r.status_code, 200)
        return [u.username for u in r.context["object_list"]]



# =============================================================== Liste simplifiée : trouver quelqu'un
class ListeSimplifieeTests(Base):
    def test_recherche_nom_identifiant_email_telephone(self):
        self.assertEqual(self.noms(q="zitou"), ["part"])                         # nom
        self.assertEqual(self.noms(q="Omar"), ["orga"])                          # prénom
        self.assertEqual(self.noms(q="dormeur"), ["dormeur"])                    # identifiant
        self.assertEqual(self.noms(q="cli@ex"), ["cli"])                         # e-mail
        self.assertEqual(self.noms(q="22123"), ["orga"])                         # téléphone

    def test_onglet_role_filtre_et_effectifs(self):
        r = self.client.get(LISTE, {"role": "PARTICIPANT"})
        participants = set(Utilisateur.objects.filter(role="PARTICIPANT").values_list("username", flat=True))
        self.assertEqual({u.username for u in r.context["object_list"]}, participants)
        effectifs = {val: n for val, _, n in r.context["onglets_roles"]}
        for role in Utilisateur.Role.values:
            self.assertEqual(effectifs[role], Utilisateur.objects.filter(role=role).count(), role)
        self.assertEqual(r.context["total_tous_roles"], Utilisateur.objects.count())
        self.assertContains(r, 'aria-current="page">Participant')
        # les effectifs suivent la recherche en cours
        r = self.client.get(LISTE, {"q": "zitou", "role": "ADMIN"})
        effectifs = {val: n for val, _, n in r.context["onglets_roles"]}
        self.assertEqual((effectifs["PARTICIPANT"], effectifs["ADMIN"], r.context["total_tous_roles"]), (1, 0, 1))
        self.assertContains(r, "role=PARTICIPANT")
        self.assertContains(r, "q=zitou")

    def test_role_invalide_ignore(self):
        r = self.client.get(LISTE, {"role": "PIRATE"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["role_actif"], "")
        self.assertEqual(len(r.context["object_list"]), Utilisateur.objects.count())

    def test_chaque_ligne_contient_un_lien_vers_la_fiche(self):
        r = self.client.get(LISTE)
        self.assertContains(r, "data-u-ligne", count=Utilisateur.objects.count())
        for u in Utilisateur.objects.all():
            self.assertContains(r, f'href="{reverse("utilisateurs:utilisateur_detail", args=[u.pk])}"')

    def test_plus_de_case_a_cocher_ni_bouton_d_action(self):
        html = self.client.get(LISTE).content.decode()
        self.assertNotIn('type="checkbox"', html)
        for u in Utilisateur.objects.all():
            for action in ("modifier", "desactiver", "reactiver", "supprimer"):
                self.assertNotIn(reverse(f"utilisateurs:utilisateur_{action}", args=[u.pk]), html)
        for retire in ("Chiffres globaux", "Trier par", "Filtres avancés", "Par page", "Cartes"):
            self.assertNotIn(retire, html)

    def test_interdite_aux_non_administrateurs(self):
        for compte in (self.orga, self.part, self.client_, self.presta):
            c = Client()
            c.force_login(compte)
            self.assertEqual(c.get(LISTE).status_code, 403, compte.role)

    def test_url_des_actions_groupees_supprimee(self):
        url = LISTE + "actions-groupees/"
        self.assertEqual(self.client.post(url, {"action": "desactiver", "ids": [self.part.pk]}).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertTrue(Utilisateur.objects.get(pk=self.part.pk).is_active)

    def test_tri_par_nom_et_connexion_relative(self):
        self.assertEqual(self.noms(), ["orga", "chef", "cli", "dormeur", "presta", "root", "part"])
        r = self.client.get(LISTE)
        connexion = {u.username: u.connexion for u in r.context["object_list"]}
        self.assertEqual(connexion["chef"], "À l'instant")                       # force_login
        self.assertEqual(connexion["orga"], "Il y a 45 j")
        self.assertEqual(connexion["cli"], "Jamais connecté")
        self.assertContains(r, "· vous")
        from .views import connexion_relative
        maintenant = timezone.now()
        self.assertEqual(connexion_relative(maintenant - timedelta(hours=3, minutes=10), maintenant), "Il y a 3 h")
        self.assertEqual(connexion_relative(maintenant - timedelta(minutes=20), maintenant), "Il y a 1 h")

    def test_pagination_par_20_conserve_les_filtres(self):
        for i in range(25):
            Utilisateur.objects.create_user(f"p{i:02d}", f"p{i}@ex.tn", MDP, role="PARTICIPANT")
        r = self.client.get(LISTE, {"role": "PARTICIPANT", "q": "p"})
        self.assertEqual(len(r.context["object_list"]), 20)
        self.assertContains(r, "?page=2&q=p&amp;role=PARTICIPANT")

    def test_etat_vide_et_effacer_la_recherche(self):
        r = self.client.get(LISTE, {"q": "zzz", "role": "CLIENT"})
        self.assertContains(r, "Aucun utilisateur trouvé.")
        self.assertContains(r, 'href="?role=CLIENT">Effacer la recherche')


# =============================================================== Amélioration 4 : fiche
class FicheTests(Base):
    def fiche(self, u):
        r = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[u.pk]))
        self.assertEqual(r.status_code, 200)
        return r

    def test_organisateur(self):
        from evenements.models import Categorie, Evenement, Lieu
        lieu = Lieu.objects.create(nom="L", adresse="a", ville="Tunis", capacite=50)
        d = timezone.now() + timedelta(days=3)
        Evenement.objects.create(titre="Gala", categorie=Categorie.objects.create(nom="C"), lieu=lieu,
                                 organisateur=self.orga, date_debut=d, date_fin=d + timedelta(hours=2), capacite=10)
        r = self.fiche(self.orga)
        self.assertEqual(r.context["activite"]["nb_evenements"], 1)
        self.assertContains(r, "Événements organisés")
        self.assertEqual(r.context["fiche_role"]["modules"], [m.label for m in navigation.modules()
                                                              if m.cle != "utilisateurs"])

    def test_participant(self):
        r = self.fiche(self.part)
        self.assertEqual(r.context["activite"]["inscriptions"]["total"], 0)
        self.assertContains(r, "Aucun module de gestion")
        self.assertContains(r, "Depuis la dernière connexion")                  # vu il y a 2 jours
        self.assertContains(self.fiche(self.client_), "Jamais connecté")

    def test_prestataire_avec_et_sans_fiche(self):
        self.assertContains(self.fiche(self.presta), "Aucune fiche rattachée")
        from prestataires.models import Prestataire
        Prestataire.objects.create(nom="Son Pro", compte=self.presta, email="son@ex.tn")
        r = self.fiche(self.presta)
        self.assertEqual(str(r.context["activite"]["prestataire"]["fiche"]), "Son Pro")
        # règles prestataire désormais appliquées : espace dédié, plus de section « préparées »
        self.assertContains(r, "Mes réservations")
        self.assertNotContains(r, "Préparées, pas encore appliquées")

    def test_client_sans_fonctionnalite_fictive(self):
        r = self.fiche(self.client_)
        self.assertContains(r, "Demandes d'organisation")   # activité réelle du client (plus de texte fictif)
        # l'espace client existe désormais (« Mes demandes ») : plus de mention de fonctionnalité future
        self.assertContains(r, "Mes demandes")
        self.assertNotContains(r, "fonctionnalité future, non disponible")

    def test_compte_protege(self):
        r = self.fiche(self.root)
        self.assertContains(r, "Compte technique protégé")
        self.assertNotContains(r, modifier_url(self.root))


# =============================================================== Amélioration 5 : aperçu du rôle
class ApercuRoleTests(Base):
    def test_catalogue_calcule_depuis_les_regles(self):
        cat = roles.catalogue()
        self.assertEqual(set(cat), set(Utilisateur.Role.values))
        self.assertIn("Utilisateurs", cat["ADMIN"]["modules"])
        self.assertNotIn("Utilisateurs", cat["ORGANISATEUR"]["modules"])
        for r in ("PARTICIPANT", "CLIENT", "PRESTATAIRE"):
            self.assertEqual(cat[r]["modules"], [])
        self.assertTrue(cat["ADMIN"]["gestion_comptes"])
        self.assertFalse(cat["ORGANISATEUR"]["gestion_comptes"])

    def test_formulaires_contiennent_l_apercu(self):
        for url in (reverse("utilisateurs:utilisateur_creer"), modifier_url(self.part)):
            r = self.client.get(url)
            self.assertContains(r, 'id="catalogue-roles"')
            self.assertContains(r, "data-role-apercu")
            self.assertContains(r, "utilisateurs/js/utilisateurs.js")


# =============================================================== Amélioration 6 : confirmation du rôle
class ChangementRoleTests(Base):
    def donnees(self, u, **kw):
        d = {"username": u.username, "email": u.email, "first_name": u.first_name, "last_name": u.last_name,
             "telephone": u.telephone, "role": u.role}
        d.update(kw)
        return d

    def test_etape_de_confirmation_puis_enregistrement(self):
        r = self.client.post(modifier_url(self.part), self.donnees(self.part, role="ORGANISATEUR"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Confirmer le changement")
        self.assertEqual(r.context["confirmation"]["comparaison"]["retires"], [])
        self.assertIn("Événements", r.context["confirmation"]["comparaison"]["accordes"])
        self.part.refresh_from_db()
        self.assertEqual(self.part.role, "PARTICIPANT")                         # rien d'enregistré
        r = self.client.post(modifier_url(self.part), self.donnees(self.part, role="ORGANISATEUR",
                             confirmer_role="ORGANISATEUR", role_initial="PARTICIPANT"))
        self.assertEqual(r.status_code, 302)
        self.part.refresh_from_db()
        self.assertEqual(self.part.role, "ORGANISATEUR")

    def test_modification_ordinaire_sans_confirmation(self):
        r = self.client.post(modifier_url(self.part), self.donnees(self.part, first_name="Nour"))
        self.assertEqual(r.status_code, 302)
        self.part.refresh_from_db()
        self.assertEqual(self.part.first_name, "Nour")

    def test_confirmation_manipulee_ou_perimee(self):
        # confirmation donnée pour un AUTRE rôle que celui envoyé
        r = self.client.post(modifier_url(self.part), self.donnees(self.part, role="ADMIN",
                             confirmer_role="ORGANISATEUR", role_initial="PARTICIPANT"))
        self.assertContains(r, "Confirmer le changement")
        # le rôle a changé entre l'affichage et la confirmation (autre administrateur)
        Utilisateur.objects.filter(pk=self.part.pk).update(role="CLIENT")
        r = self.client.post(modifier_url(self.part), self.donnees(self.part, role="ORGANISATEUR",
                             confirmer_role="ORGANISATEUR", role_initial="PARTICIPANT"))
        self.assertContains(r, "Confirmer le changement")
        self.part.refresh_from_db()
        self.assertEqual(self.part.role, "CLIENT")

    def test_garde_fous_meme_avec_confirmation(self):
        r = self.client.post(modifier_url(self.admin), self.donnees(self.admin, role="PARTICIPANT",
                             confirmer_role="PARTICIPANT", role_initial="ADMIN"))
        self.assertContains(r, "Vous ne pouvez pas retirer votre propre rôle")
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.role, "ADMIN")
        r = self.client.post(modifier_url(self.root), self.donnees(self.root, role="PARTICIPANT",
                             confirmer_role="PARTICIPANT", role_initial=self.root.role))
        self.assertEqual(r.status_code, 403)                                    # compte protégé

    def test_un_admin_retrograde_un_autre_apres_confirmation(self):
        adj = Utilisateur.objects.create_user("adj", "adj@ex.tn", MDP, role="ADMIN")
        self.client.force_login(adj)
        r = self.client.post(modifier_url(self.admin), self.donnees(self.admin, role="ORGANISATEUR"))
        self.assertTrue(r.context["confirmation"]["gestion_comptes_retiree"])
        r = self.client.post(modifier_url(self.admin), self.donnees(self.admin, role="ORGANISATEUR",
                             confirmer_role="ORGANISATEUR", role_initial="ADMIN"))
        self.assertEqual(r.status_code, 302)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.role, "ORGANISATEUR")

    def test_avertissement_evenements_organises(self):
        from evenements.models import Categorie, Evenement, Lieu
        lieu = Lieu.objects.create(nom="L", adresse="a", ville="Tunis", capacite=50)
        d = timezone.now() + timedelta(days=3)
        Evenement.objects.create(titre="Gala", categorie=Categorie.objects.create(nom="C"), lieu=lieu,
                                 organisateur=self.orga, date_debut=d, date_fin=d + timedelta(hours=2), capacite=10)
        r = self.client.post(modifier_url(self.orga), self.donnees(self.orga, role="PARTICIPANT"))
        c = r.context["confirmation"]
        self.assertEqual(c["donnees"]["Événements organisés"], 1)
        self.assertIn("dont 1 à venir", c["avertissements"][0])
        self.assertIn("Événements", c["comparaison"]["retires"])


# =============================================================== Photo : contrôles renforcés
def image(fmt="PNG", taille=(20, 20), nom="photo.png"):
    from PIL import Image
    tampon = io.BytesIO()
    Image.new("RGB", taille, "red").save(tampon, fmt)
    return SimpleUploadedFile(nom, tampon.getvalue(), content_type="image/png")


class PhotoRenforceeTests(Base):
    def formulaire(self, fichier):
        data = {"first_name": "Sara", "last_name": "Z", "email": "part@ex.tn", "telephone": ""}
        return ProfilForm(data, {"photo": fichier}, instance=self.part)

    def test_format_reel_verifie(self):
        f = self.formulaire(image("GIF", nom="faux.png"))
        self.assertFalse(f.is_valid())
        self.assertIn("photo", f.errors)
        self.assertTrue(self.formulaire(image("PNG")).is_valid())
        self.assertTrue(self.formulaire(image("WEBP", nom="ok.webp")).is_valid())

    def test_svg_et_dimensions(self):
        svg = SimpleUploadedFile("x.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>", content_type="image/svg+xml")
        self.assertFalse(self.formulaire(svg).is_valid())
        self.assertFalse(self.formulaire(image("PNG", taille=(4001, 10))).is_valid())
