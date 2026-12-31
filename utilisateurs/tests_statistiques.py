"""Tâche 24 : statistiques des comptes (calculs sur un jeu de données daté, page, droits, carte de la vue d'ensemble)."""
from datetime import date, datetime, time, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import statistiques as st
from .journal import journaliser
from .models import CleAcces, DroitAccorde, JournalAction, SessionActive, Utilisateur
from .securite import email_anonyme

MDP = "Mdp-12345!"
R = Utilisateur.Role
M = SessionActive.Methode
A = JournalAction.Action
PAGE = reverse("utilisateurs:statistiques")


def il_y_a(jours, heure=10):
    jour = timezone.localdate() - timedelta(days=jours)
    return timezone.make_aware(datetime.combine(jour, time(heure)))


class Donnees(TestCase):
    """Aujourd'hui = J. Période 30 jours : [J-29, J] ; période précédente : [J-59, J-30]."""

    @classmethod
    def setUpTestData(cls):
        def compte(nom, role=R.PARTICIPANT, inscrit=100, connexion=None, mdp=MDP, **kw):
            u = Utilisateur.objects.create_user(nom, f"{nom}@ex.tn", mdp, role=role, **kw)
            Utilisateur.objects.filter(pk=u.pk).update(
                date_joined=il_y_a(inscrit), last_login=il_y_a(connexion) if connexion is not None else None)
            u.refresh_from_db()
            return u

        cls.admin = compte("chef", R.ADMIN, inscrit=200, connexion=0, double_auth_active=True)
        cls.admin2 = compte("chef2", R.ADMIN, inscrit=200, connexion=1)
        cls.orga = compte("orga", R.ORGANISATEUR, inscrit=5, connexion=2)              # nouveau (période)
        cls.p1 = compte("p1", inscrit=3, connexion=3)                                  # nouveau
        cls.p2 = compte("p2", inscrit=40)                                              # période précédente, jamais connecté
        cls.vieux = compte("vieux", inscrit=300, connexion=120)                        # inactif > 90 jours
        cls.off = compte("off", inscrit=150, connexion=10, is_active=False)            # désactivé
        cls.invite = compte("inv", R.CLIENT, inscrit=2, mdp=None)                       # invitation en attente
        cls.anonyme = compte("anon", inscrit=1, connexion=1)                           # anonymisé : exclu partout
        Utilisateur.objects.filter(pk=cls.anonyme.pk).update(email=email_anonyme(cls.anonyme.pk))
        CleAcces.objects.create(utilisateur=cls.p1, credential_id=b"x", cle_publique=b"y", nom_appareil="Tél")
        for u in (cls.invite, cls.p1):
            journaliser(cls.admin, u, A.INVITATION)
        for i, (u, jours, methode) in enumerate([
                (cls.admin, 0, M.DOUBLE_AUTH), (cls.admin2, 1, M.MOT_DE_PASSE), (cls.orga, 2, M.FACE_ID),
                (cls.p1, 2, M.GOOGLE), (cls.p1, 3, M.LIEN), (cls.vieux, 45, M.MOT_DE_PASSE),
                (cls.anonyme, 1, M.MOT_DE_PASSE)]):
            s = SessionActive.objects.create(utilisateur=u, cle_session=f"cle{i}", methode=methode)
            SessionActive.objects.filter(pk=s.pk).update(date_connexion=il_y_a(jours))
        for jours in (1, 2, 40):
            e = journaliser(None, cls.p2, A.CONNEXION_BLOQUEE)
            JournalAction.objects.filter(pk=e.pk).update(date=il_y_a(jours))
        e = journaliser(None, cls.anonyme, A.CONNEXION_BLOQUEE)
        JournalAction.objects.filter(pk=e.pk).update(date=il_y_a(1))
        cls.p = st.periode("30j")


class CalculsTests(Donnees):
    def test_periodes_et_parametre_invalide(self):
        self.assertEqual(st.periode("7j").jours, 7)
        self.assertEqual(st.periode("12m").jours, 365)
        self.assertEqual(st.periode("pirate").cle, "30j")
        self.assertEqual(st.periode_depuis_get({"periode": "<script>"}).cle, "30j")
        self.assertEqual(st.periode_depuis_get({"periode": "90j"}).cle, "90j")
        p = st.periode("7j", aujourd_hui=date(2026, 3, 10))
        self.assertEqual(timezone.localtime(p.debut).date(), date(2026, 3, 4))
        self.assertEqual(timezone.localtime(p.fin).date(), date(2026, 3, 11))
        self.assertFalse(st.periode("30j").par_semaine)
        self.assertTrue(st.periode("90j").par_semaine)

    def test_chiffres_cles_sans_anonymises(self):
        with self.assertNumQueries(2):
            c = st.chiffres_cles(self.p)
        self.assertEqual(c["total"], 8)
        self.assertEqual(c["actifs"], 7)
        self.assertEqual(c["desactives"], 1)
        self.assertEqual(c["jamais_connectes"], 2)                    # p2, inv
        self.assertEqual(c["invitations_attente"], 1)                 # inv
        self.assertEqual(c["crees"], 3)                               # orga, p1, inv
        self.assertEqual(c["crees_prec"], 1)                          # p2
        self.assertEqual(c["total_debut"], 5)
        self.assertEqual(c["connectes"], 5)                           # chef, chef2, orga, p1, off
        self.assertEqual((c["connexions"], c["connexions_prec"]), (5, 1))

    def test_variation(self):
        self.assertEqual(st.variation(3, 1), {"sens": "hausse", "fleche": "↑", "texte": "+2 (+200 %)", "ecart": 2})
        self.assertEqual(st.variation(1, 4)["texte"], "−3 (−75 %)")
        self.assertEqual(st.variation(2, 2)["sens"], "stable")
        self.assertEqual(st.variation(2, 0)["texte"], "+2")

    def test_repartition_roles(self):
        with self.assertNumQueries(1):
            r = {l["cle"]: l["n"] for l in st.repartition_roles()}
        self.assertEqual(r, {R.ADMIN: 2, R.ORGANISATEUR: 1, R.PARTICIPANT: 3, R.PRESTATAIRE: 0, R.CLIENT: 1})

    def test_inscriptions_par_jour_et_par_semaine(self):
        with self.assertNumQueries(1):
            serie = st.inscriptions(self.p)
        self.assertEqual(len(serie), 30)
        self.assertEqual(serie[-1]["jour"], timezone.localdate())
        par_jour = {s["jour"]: s["n"] for s in serie}
        self.assertEqual(par_jour[timezone.localdate() - timedelta(days=5)], 1)
        self.assertEqual(sum(par_jour.values()), 3)
        semaines = st.inscriptions(st.periode("90j"))
        self.assertTrue(all(s["jour"].weekday() == 0 for s in semaines))
        self.assertEqual(sum(s["n"] for s in semaines), 4)

    def test_connexions_et_methodes(self):
        self.assertEqual(sum(s["n"] for s in st.connexions(self.p)), 5)
        with self.assertNumQueries(1):
            m = {l["libelle"]: l["n"] for l in st.connexions_par_methode(self.p)}
        self.assertEqual(m, {"Mot de passe": 2, "Face ID": 1, "Lien e-mail": 1, "Google": 1, "Méthode non enregistrée": 0})

    def test_securite(self):
        with self.assertNumQueries(2):
            s = st.securite(self.p)
        self.assertEqual((s["actifs"], s["proteges"], s["part"]), (7, 2, 29))          # chef (2FA), p1 (clé)
        self.assertEqual((s["admins"], s["admins_proteges"], s["part_admins"]), (2, 1, 50))
        self.assertEqual((s["bloquees"], s["bloquees_prec"]), (2, 1))

    def test_activite(self):
        with self.assertNumQueries(1):
            a = st.activite()
        self.assertEqual(a["inactifs"], 1)                            # vieux
        self.assertEqual((a["invites"], a["invites_actives"], a["taux_activation"]), (2, 1, 50))

    def test_base_vide(self):
        Utilisateur.objects.all().delete()
        self.assertIsNone(st.securite(self.p)["part"])
        self.assertIsNone(st.activite()["taux_activation"])
        g = st.courbe(st.inscriptions(self.p), self.p)
        self.assertTrue(g["vide"])
        self.assertTrue(st.barres_horizontales(st.repartition_roles())["vide"])


class PageTests(Donnees):
    def test_403_sans_le_droit(self):
        for u in (self.orga, self.p1):
            self.client.force_login(u)
            self.assertEqual(self.client.get(PAGE).status_code, 403)

    def test_page_admin_requetes_bornees(self):
        self.client.force_login(self.admin)
        self.client.get(PAGE)                                         # caches (droits, session) chauffés
        with self.assertNumQueries(14):           # + 2 : « Cycle de vie » (Tâche 25) ; + 1 : consentements (26 B)
            r = self.client.get(PAGE, {"periode": "90j"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'role="img"', count=4)
        self.assertContains(r, "Données du graphique", count=4)
        self.assertContains(r, "?connexion=jamais")
        self.assertContains(r, "?statut=inactif")
        self.assertContains(r, "par rapport aux 90 jours précédents")
        self.assertNotContains(r, "anon@")
        self.assertEqual(r.context["chiffres"]["total"], 8)            # le compte anonymisé n'est pas compté

    def test_toutes_les_periodes_et_parametre_invalide(self):
        self.client.force_login(self.admin)
        for valeur in ("7j", "30j", "90j", "12m", "pirate", ""):
            r = self.client.get(PAGE, {"periode": valeur})
            self.assertEqual(r.status_code, 200, valeur)
        self.assertEqual(r.context["periode"].cle, "30j")

    def test_organisateur_avec_le_droit_sans_liens_vers_la_liste(self):
        DroitAccorde.objects.create(utilisateur=self.orga, code="utilisateurs.statistiques", accorde_par=self.admin,
                                    motif="soutenance")
        self.client.force_login(self.orga)
        r = self.client.get(PAGE)
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "?connexion=jamais")              # pas de droit « voir » : pas de lien
        self.assertContains(self.client.get(reverse("core:dashboard")), 'id="t-carte-utilisateurs"')


class VueEnsembleTests(Donnees):
    def test_carte_seulement_avec_le_droit(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse("core:dashboard"))
        self.assertContains(r, 'id="t-carte-utilisateurs"')
        self.assertEqual(r.context["carte_utilisateurs"], {"actifs": 7, "nouveaux": 3, "invitations": 1})
        self.client.force_login(self.orga)
        self.assertNotContains(self.client.get(reverse("core:dashboard")), 'id="t-carte-utilisateurs"')
