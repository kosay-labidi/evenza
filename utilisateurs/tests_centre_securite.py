"""Tâche 16 B : « Centre de sécurité » de l'onglet Sécurité de « Mon profil » (présentation seulement)."""
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import centre_securite
from .models import CleAcces, JournalAction, Utilisateur

MDP = "Mdp-12345!"
A = JournalAction.Action
URL = reverse("utilisateurs:profil") + "?onglet=securite"


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.sara = Utilisateur.objects.create_user("sara", "sara.benali@gmail.com", MDP, role="PARTICIPANT",
                                                   first_name="Sara")
        cls.omar = Utilisateur.objects.create_user("omar", "omar@ex.tn", MDP, role="PARTICIPANT")

    def setUp(self):
        self.client.force_login(self.sara)

    def cle(self, nom="iPhone de Sara", ident=b"cle-1", compte=None, transports=()):
        return CleAcces.objects.create(utilisateur=compte or self.sara, credential_id=ident, cle_publique=b"pk",
                                       nom_appareil=nom, transports=list(transports))

    def page(self):
        r = self.client.get(URL)
        self.assertEqual(r.status_code, 200)
        return r


class ScoreTests(Base):
    """Tâche 17 : 4 protections (mot de passe, Face ID, alertes e-mail, double authentification)."""
    def test_quatre_sur_quatre(self):
        self.cle()
        Utilisateur.objects.filter(pk=self.sara.pk).update(double_auth_active=True)
        r = self.page()
        self.assertEqual(r.context["securite"]["points"], 4)
        self.assertContains(r, 'aria-label="Score de sécurité : 4 sur 4"')
        self.assertContains(r, "Votre compte est <em>bien protégé</em>", html=False)
        self.assertNotContains(r, "data-cle-lancer>Activer Face ID</a>")

    def test_trois_sur_quatre(self):
        self.cle()                                                 # mot de passe + clé + e-mail
        r = self.page()
        self.assertEqual(r.context["securite"]["points"], 3)
        self.assertContains(r, 'aria-label="Score de sécurité : 3 sur 4"')
        self.assertContains(r, "Votre compte est <em>presque protégé</em>", html=False)
        self.assertContains(r, "double authentification.")         # la protection qui manque est nommée

    def test_deux_sur_quatre_propose_face_id(self):
        r = self.page()                                            # mot de passe + e-mail
        self.assertEqual(r.context["securite"]["points"], 2)
        self.assertContains(r, 'aria-label="Score de sécurité : 2 sur 4"')
        self.assertContains(r, "Renforcez <em>votre compte</em>", html=False)
        self.assertContains(r, "Face ID, double authentification.")
        self.assertContains(r, 'class="btn primary cs-bandeau-btn" href="#appareils" data-cle-lancer>Activer Face ID</a>')

    def test_un_sur_quatre(self):
        Utilisateur.objects.filter(pk=self.sara.pk).update(email="")
        r = self.page()
        self.assertEqual(r.context["securite"]["points"], 1)
        self.assertContains(r, 'aria-label="Score de sécurité : 1 sur 4"')

    def test_mot_de_passe_inutilisable_compte(self):
        self.sara.set_unusable_password()
        self.assertEqual(centre_securite.score(self.sara, 0)["points"], 1)
        self.assertEqual(centre_securite.score(self.sara, 1)["points"], 2)
        self.sara.double_auth_active = True
        self.assertEqual(centre_securite.score(self.sara, 1)["points"], 3)


class TuilesTests(Base):
    def test_face_id_inactif_sans_cle(self):
        r = self.page()
        self.assertContains(r, '<span class="cs-statut cs-inactif">Inactif</span>', count=2)   # Face ID + double auth
        self.assertContains(r, "Activer Face ID <span")

    def test_face_id_deux_appareils(self):
        self.cle()
        self.cle("PC Windows", b"cle-2")
        r = self.page()
        self.assertContains(r, '<span class="cs-statut cs-or">2 appareils</span>')
        self.assertContains(r, "Gérer les appareils")

    def test_email_masque_dans_la_tuile_alertes(self):
        r = self.page()
        self.assertContains(r, "sar…@gmail.com")
        self.assertNotContains(r, "sara.benali@gmail.com</p>")
        self.assertEqual(centre_securite.email_masque("emna.b@gmail.com"), "emn…@gmail.com")
        self.assertEqual(centre_securite.email_masque("ali@ex.tn"), "a…@ex.tn")
        self.assertEqual(centre_securite.email_masque(""), "")

    def test_sans_email_lien_vers_informations(self):
        Utilisateur.objects.filter(pk=self.sara.pk).update(email="")
        self.assertContains(self.page(), 'href="?onglet=informations#id_email">Ajouter une adresse')


class AppareilsTests(Base):
    def test_une_carte_par_cle_et_carte_d_ajout(self):
        self.cle()
        self.cle("PC Windows", b"cle-2")
        self.cle("Mac d'Omar", b"cle-omar", compte=self.omar)              # la clé d'un autre n'apparaît pas
        r = self.page()
        self.assertContains(r, 'class="cs-appareil"', count=2)
        self.assertContains(r, "iPhone de Sara")
        self.assertContains(r, "PC Windows")
        self.assertNotContains(r, "Mac d&#x27;Omar")
        self.assertContains(r, "Ajouter un appareil")
        self.assertContains(r, "Pas encore utilisé pour se connecter", count=2)
        self.assertNotContains(r, 'class="cs-vide"')
        self.assertContains(r, 'id="appareils"')

    def test_etat_vide_sans_cle(self):
        r = self.page()
        self.assertContains(r, 'class="cs-vide"')
        self.assertContains(r, "Connectez-vous en un geste, sans mot de passe.")
        self.assertContains(r, "Activer Face ID sur cet appareil")
        self.assertNotContains(r, 'class="cs-appareil"')

    def test_derniere_connexion_et_formulaires_sans_js(self):
        c = self.cle()
        CleAcces.objects.filter(pk=c.pk).update(derniere_utilisation=timezone.now() - timedelta(hours=2))
        r = self.page()
        self.assertContains(r, "Dernière connexion il y a 2")
        self.assertContains(r, reverse("utilisateurs:cle_renommer", args=[c.pk]))
        self.assertContains(r, reverse("utilisateurs:cle_retirer", args=[c.pk]))
        self.assertContains(r, 'name="mot_de_passe"')                     # confirmation par mot de passe gardée

    def test_identifiant_de_cle_jamais_affiche(self):
        c = self.cle(ident=b"identifiant-secret")
        r = self.page()
        self.assertNotContains(r, centre_securite.b64url(b"identifiant-secret"))
        self.assertContains(r, f'data-cle-ident="{centre_securite.empreinte_cle(bytes(c.credential_id))}"')

    def test_type_d_appareil(self):
        t = centre_securite.type_appareil
        self.assertEqual(t(CleAcces(nom_appareil="iPhone de Sara")), "telephone")
        self.assertEqual(t(CleAcces(nom_appareil="Téléphone Android")), "telephone")
        self.assertEqual(t(CleAcces(nom_appareil="Clé", transports=["hybrid"])), "telephone")
        self.assertEqual(t(CleAcces(nom_appareil="PC Windows", transports=["internal"])), "ordinateur")


class ActivitesTests(Base):
    def journal(self, action, cible=None, il_y_a=None, **details):
        e = JournalAction.objects.create(acteur=cible or self.sara, cible=cible or self.sara, action=action,
                                         details=details)
        if il_y_a is not None:
            JournalAction.objects.filter(pk=e.pk).update(date=timezone.now() - il_y_a)
        return e

    def test_seulement_les_actions_de_securite_du_compte_connecte_5_au_plus(self):
        for i in range(7):
            self.journal(A.CONNEXION_CLE, il_y_a=timedelta(minutes=10 * (i + 1)), appareil=f"Appareil {i}")
        self.journal(A.MODIFICATION, champs=["telephone"])                    # pas une action de sécurité
        self.journal(A.CONNEXION_CLE, cible=self.omar, appareil="Mac d'Omar")  # autre compte
        with self.assertNumQueries(1):
            activites = centre_securite.dernieres_activites(self.sara)
        self.assertEqual([a["libelle"] for a in activites],
                         [f"Face ID · Appareil {i}" for i in range(5)])         # plus récentes en premier
        r = self.page()
        self.assertEqual(len(r.context["activites"]), 5)
        self.assertNotContains(r, "Mac d&#x27;Omar")
        self.assertContains(r, "Face ID · Appareil 0")
        self.assertNotContains(r, "Face ID · Appareil 5")

    def test_libelles_et_dates(self):
        self.journal(A.CLE_AJOUTEE, appareil="PC Windows")
        self.journal(A.MOT_DE_PASSE_MODIFIE, il_y_a=timedelta(days=1))
        self.journal(A.CONNEXION_BLOQUEE, il_y_a=timedelta(days=40))
        r = self.page()
        self.assertContains(r, "Nouvel appareil ajouté · PC Windows")
        self.assertContains(r, "Mot de passe modifié")
        self.assertContains(r, "Connexion bloquée après plusieurs échecs")
        maintenant = timezone.localtime()
        self.assertEqual(centre_securite.date_activite(maintenant.replace(hour=19, minute=31), maintenant
                                                       .replace(hour=23)), "Aujourd'hui à 19:31")
        self.assertEqual(centre_securite.date_activite(maintenant.replace(hour=18, minute=42) - timedelta(days=1),
                                                       maintenant), "Hier à 18:42")

    def test_aucune_activite(self):
        self.assertContains(self.page(), "Aucune activité récente.")

    def test_lien_historique_reserve_a_qui_y_a_acces(self):
        self.assertNotContains(self.page(), "Voir tout l'historique")
        admin = Utilisateur.objects.create_user("admin", "admin@ex.tn", MDP, role="ADMIN")
        self.client.force_login(admin)
        r = self.client.get(URL)
        self.assertContains(r, reverse("utilisateurs:utilisateur_historique", args=[admin.pk]))
        self.assertEqual(self.client.get(reverse("utilisateurs:utilisateur_historique",
                                                 args=[admin.pk])).status_code, 200)


class GabaritTests(Base):
    def test_aucun_commentaire_visible(self):
        self.cle()
        r = self.page()
        self.assertNotContains(r, "{#")
        self.assertNotContains(r, "#}")


class FormulaireMotDePasseTests(Base):
    """Le formulaire « Changer mon mot de passe » est replié par défaut et ne s'ouvre seul qu'en cas d'erreurs."""

    def test_replie_par_defaut_sans_autofocus(self):
        r = self.page()
        self.assertContains(r, 'data-pf-form-mdp hidden')
        self.assertNotContains(r, "data-ouvert")
        self.assertContains(r, 'aria-controls="pf-form-mdp" aria-expanded="false" data-pf-deplier')
        self.assertNotContains(r, "autofocus")
        # sans JavaScript, « Modifier → » mène à la page dédiée au changement de mot de passe
        self.assertContains(r, f'<a class="cs-lien" href="{reverse("utilisateurs:password_change")}"')
        self.assertEqual(self.client.get(reverse("utilisateurs:password_change")).status_code, 200)

    def test_ouvert_apres_un_envoi_en_erreur(self):
        r = self.client.post(reverse("utilisateurs:password_change"),
                             {"depuis": "profil", "old_password": "faux", "new_password1": "Nouveau-Secret-88",
                              "new_password2": "Nouveau-Secret-88"})
        self.assertContains(r, "data-pf-form-mdp data-ouvert")
        self.assertNotContains(r, "data-pf-form-mdp hidden")
        self.assertContains(r, 'aria-expanded="true" data-pf-deplier')

    def test_une_seule_unite_de_temps(self):
        e = JournalAction.objects.create(cible=self.sara, action=A.MOT_DE_PASSE_MODIFIE)
        JournalAction.objects.filter(pk=e.pk).update(date=timezone.now() - timedelta(days=3, hours=5))
        r = self.page()
        self.assertEqual(r.context["mdp_modifie_depuis"], "3\xa0jours")
        self.assertContains(r, "Modifié il y a 3\xa0jours</p>")
        JournalAction.objects.filter(pk=e.pk).update(date=timezone.now() - timedelta(hours=1, minutes=20))
        self.assertContains(self.page(), "Modifié il y a 1\xa0heure</p>")


class TitreActiviteTests(Base):
    def test_bloc_renomme(self):
        r = self.page()
        self.assertContains(r, "Activité de sécurité</h3>")
        self.assertNotContains(r, "Dernières connexions")
