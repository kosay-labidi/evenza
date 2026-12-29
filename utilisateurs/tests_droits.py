"""Tâche 22 : droits fins par rôle et droits individuels (RBAC dynamique)."""
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.navigation import navigation_pour
from core.permissions import a_droit, peut_gerer_compte

from . import droits, roles
from .droits import CATALOGUE, DroitInconnu
from .models import DroitAccorde, DroitRole, JournalAction, Utilisateur

MDP = "Mdp-12345!"
R = Utilisateur.Role
A = JournalAction.Action
MATRICE = reverse("utilisateurs:roles_droits")
RETABLIR = reverse("utilisateurs:roles_droits_reinitialiser")
LISTE = reverse("utilisateurs:utilisateur_liste")
CREER = reverse("utilisateurs:utilisateur_creer")


def case(role, code):
    return f"droit__{role}__{code}"


def matrice_par_defaut(**ajouts):
    """POST de la matrice par défaut (cases verrouillées de l'Administrateur), plus ``ajouts`` (role -> [codes])."""
    post = {case(R.ADMIN, c): "1" for c in CATALOGUE}
    for role, codes in ajouts.items():
        for c in codes:
            post[case(role, c)] = "1"
    return post


@override_settings(EVENZA_URL_PUBLIQUE="http://localhost:8000")
class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Utilisateur.objects.create_user("chef", "chef@ex.tn", MDP, role=R.ADMIN, first_name="Chef")
        cls.admin2 = Utilisateur.objects.create_user("chef2", "chef2@ex.tn", MDP, role=R.ADMIN)
        cls.su = Utilisateur.objects.create_superuser("root", "root@ex.tn", MDP, role=R.PARTICIPANT)
        cls.orga = Utilisateur.objects.create_user("orga", "orga@ex.tn", MDP, role=R.ORGANISATEUR, first_name="Olfa")
        cls.part = Utilisateur.objects.create_user("part", "part@ex.tn", MDP, role=R.PARTICIPANT, first_name="Nour")
        cls.cli = Utilisateur.objects.create_user("cli", "cli@ex.tn", MDP, role=R.CLIENT)
        cls.presta = Utilisateur.objects.create_user("presta", "presta@ex.tn", MDP, role=R.PRESTATAIRE)
        cls.staff = Utilisateur.objects.create_user("tech", "tech@ex.tn", MDP, role=R.PARTICIPANT, is_staff=True)

    def connecter(self, compte):
        self.client.force_login(compte)

    def accord(self, compte, code, par=None, **kw):
        kw.setdefault("motif", "Gala de décembre")
        return DroitAccorde.objects.create(utilisateur=compte, code=code, accorde_par=par or self.admin, **kw)

    def frais(self, compte):
        """Nouvel objet : pas de cache de droits d'une vérification précédente."""
        return Utilisateur.objects.get(pk=compte.pk)

    def urls_compte(self, pk):
        """(nom, méthode, url) de chaque vue de la gestion des utilisateurs qui porte sur un compte."""
        return [
            ("fiche", "get", reverse("utilisateurs:utilisateur_detail", args=[pk])),
            ("panneau", "get", reverse("utilisateurs:utilisateur_panneau", args=[pk])),
            ("historique", "get", reverse("utilisateurs:utilisateur_historique", args=[pk])),
            ("modifier", "get", reverse("utilisateurs:utilisateur_modifier", args=[pk])),
            ("desactiver", "get", reverse("utilisateurs:utilisateur_desactiver", args=[pk])),
            ("reactiver", "get", reverse("utilisateurs:utilisateur_reactiver", args=[pk])),
            ("supprimer", "get", reverse("utilisateurs:utilisateur_supprimer", args=[pk])),
            ("renvoyer", "post", reverse("utilisateurs:utilisateur_renvoyer_invitation", args=[pk])),
            ("reinitialiser", "post", reverse("utilisateurs:utilisateur_lien_reinitialisation", args=[pk])),
            ("revoquer", "post", reverse("utilisateurs:utilisateur_revoquer_cles", args=[pk])),
            ("accorder", "get", reverse("utilisateurs:utilisateur_droit_accorder", args=[pk])),
        ]


# ====================================================================== catalogue
class CatalogueTests(Base):
    def test_catalogue_coherent(self):
        self.assertEqual(droits.erreurs_catalogue(), [])
        for d in CATALOGUE.values():
            self.assertLessEqual(d.par_defaut, d.plafond, d.code)
            self.assertLessEqual(d.verrouille, d.par_defaut, d.code)
            self.assertLessEqual(d.plafond, {R.ADMIN, R.ORGANISATEUR}, d.code)   # jamais un rôle externe
        self.assertEqual(CATALOGUE["utilisateurs.gerer_droits"].plafond, {R.ADMIN})

    def test_incoherence_detectee(self):
        from dataclasses import replace
        d = CATALOGUE["utilisateurs.voir"]
        faux = {d.code: replace(d, par_defaut=frozenset({R.CLIENT}))}
        self.assertTrue(droits.erreurs_catalogue(faux))
        faux = {d.code: replace(d, verrouille=frozenset({R.ORGANISATEUR}))}
        self.assertTrue(droits.erreurs_catalogue(faux))

    def test_verification_au_demarrage(self):
        from django.core.checks import run_checks
        self.assertFalse([e for e in run_checks() if e.id == "utilisateurs.E022"])

    def test_code_inconnu_leve_une_erreur(self):
        with self.assertRaises(DroitInconnu):
            a_droit(self.admin, "utilisateurs.voire")
        with self.assertRaises(DroitInconnu):
            a_droit(self.part, "inconnu")


# ====================================================================== par défaut, rien ne change
class DefautTests(Base):
    """Avec la matrice par défaut et sans accord : exactement les accès d'avant (admin seulement)."""

    def test_a_droit_par_defaut(self):
        for compte in (self.admin, self.su):
            for code in CATALOGUE:
                self.assertTrue(a_droit(compte, code), (compte, code))
        for compte in (self.orga, self.part, self.cli, self.presta, self.staff):
            for code in CATALOGUE:
                self.assertFalse(a_droit(self.frais(compte), code), (compte, code))
        from django.contrib.auth.models import AnonymousUser
        self.assertFalse(a_droit(AnonymousUser(), "utilisateurs.voir"))

    def test_vues_par_role(self):
        cible = self.part.pk
        for compte, attendu in ((self.admin, 200), (self.su, 200), (self.orga, 403), (self.part, 403),
                                (self.cli, 403), (self.presta, 403)):
            self.connecter(compte)
            for url in (LISTE, CREER, MATRICE, RETABLIR):
                self.assertEqual(self.client.get(url).status_code, attendu, (compte, url))
            for nom, methode, url in self.urls_compte(cible):
                code = getattr(self.client, methode)(url).status_code
                if attendu == 403:
                    self.assertEqual(code, 403, (compte, nom))
                elif nom != "renvoyer":                  # compte déjà activé : refus prévu par la règle d'avant
                    self.assertNotEqual(code, 403, (compte, nom))
        self.client.logout()
        for url in (LISTE, CREER, MATRICE):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302)
            self.assertIn(reverse("utilisateurs:login"), r["Location"])

    def test_menu_par_defaut(self):
        from django.test import RequestFactory
        rf = RequestFactory()
        for compte, visible in ((self.admin, True), (self.orga, False), (self.part, False), (self.cli, False)):
            req = rf.get("/")
            req.user = self.frais(compte)
            cles = [m["cle"] for m in navigation_pour(req)["principale"]]
            self.assertEqual("utilisateurs" in cles, visible, compte)

    def test_sous_lien_roles_et_droits_pour_l_admin(self):
        self.connecter(self.admin)
        r = self.client.get(LISTE)
        self.assertContains(r, f'href="{MATRICE}"')

    def test_fiche_role_inchangee(self):
        fiche = roles.fiche_role(R.ORGANISATEUR)
        self.assertFalse(fiche["gestion_comptes"])
        self.assertIn("Aucun accès à la gestion des utilisateurs", fiche["restrictions"])
        self.assertEqual(fiche["droits"], [])
        self.assertTrue(roles.fiche_role(R.ADMIN)["gestion_comptes"])
        self.assertEqual(len(roles.fiche_role(R.ADMIN)["droits"]), len(CATALOGUE))


# ====================================================================== matrice
class MatriceTests(Base):
    def setUp(self):
        self.connecter(self.admin)

    def enregistrer(self, post):
        """Étape de vérification puis confirmation (avec l'empreinte rendue par le serveur)."""
        r = self.client.post(MATRICE, post)
        if r.status_code != 200 or "empreinte" not in r.context or not r.context.get("confirmation"):
            return r
        return self.client.post(MATRICE, {**post, "etape": "confirmer", "empreinte": r.context["empreinte"]})

    def test_page_accessible_et_structure(self):
        r = self.client.get(MATRICE)
        self.assertContains(r, "<table")
        self.assertContains(r, 'scope="col"')
        self.assertContains(r, 'scope="row"')
        self.assertContains(r, "Ce rôle ne peut pas recevoir ce droit")
        self.assertContains(r, "Verrouillé")
        self.assertNotIn("{#", r.content.decode())

    def test_etape_de_confirmation_sans_enregistrer(self):
        r = self.client.post(MATRICE, matrice_par_defaut(ORGANISATEUR=["utilisateurs.voir"]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Vérifiez les changements")
        self.assertContains(r, "1 compte actif concerné")
        self.assertFalse(DroitRole.objects.exists())

    def test_organisateur_avec_voir_voit_la_liste_sans_boutons(self):
        self.enregistrer(matrice_par_defaut(ORGANISATEUR=["utilisateurs.voir"]))
        self.assertTrue(DroitRole.objects.filter(role=R.ORGANISATEUR, code="utilisateurs.voir", accorde=True).exists())
        self.assertEqual(JournalAction.objects.filter(action=A.DROITS_ROLE_MODIFIES).count(), 1)
        self.connecter(self.orga)
        r = self.client.get(LISTE)
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        for interdit in (CREER, "/modifier/", "/desactiver/", "/supprimer/", "renvoyer-invitation",
                         "lien-reinitialisation", "Nouvel utilisateur", MATRICE):
            self.assertNotIn(interdit, html)
        r = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.part.pk]))
        self.assertEqual(r.status_code, 200)
        for texte in ("Modifier</a>", "Désactiver", "Supprimer</a>", "Envoyer un lien", "Révoquer"):
            self.assertNotContains(r, texte)
        for nom, methode, url in self.urls_compte(self.part.pk):
            if nom in ("fiche", "panneau"):
                continue
            self.assertEqual(getattr(self.client, methode)(url).status_code, 403, nom)
        self.assertEqual(self.client.get(CREER).status_code, 403)
        self.assertEqual(self.client.get(MATRICE).status_code, 403)
        # menu : le module apparaît
        self.assertContains(self.client.get(LISTE), 'data-module="utilisateurs"')

    def test_impossible_de_retirer_un_droit_verrouille(self):
        post = matrice_par_defaut()
        del post[case(R.ADMIN, "utilisateurs.supprimer")]
        r = self.enregistrer(post)
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, "verrouillé", status_code=400)
        self.assertFalse(DroitRole.objects.exists())

    def test_impossible_d_accorder_hors_plafond(self):
        for role, code in ((R.ORGANISATEUR, "utilisateurs.supprimer"), (R.CLIENT, "utilisateurs.voir"),
                           (R.PARTICIPANT, "utilisateurs.voir")):
            r = self.enregistrer(matrice_par_defaut(**{role: [code]}))
            self.assertEqual(r.status_code, 400, (role, code))
            self.assertContains(r, "ne peut pas recevoir", status_code=400)
        self.assertFalse(DroitRole.objects.exists())
        self.assertFalse(JournalAction.objects.filter(action=A.DROITS_ROLE_MODIFIES).exists())

    def test_gerer_droits_jamais_delegable(self):
        r = self.enregistrer(matrice_par_defaut(ORGANISATEUR=["utilisateurs.voir", "utilisateurs.gerer_droits"]))
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, "réservé à l'Administrateur", status_code=400)
        self.assertFalse(DroitRole.objects.exists())
        # même en écrivant directement en base, a_droit refuse (hors plafond)
        DroitRole.objects.create(role=R.ORGANISATEUR, code="utilisateurs.gerer_droits", accorde=True)
        self.assertFalse(a_droit(self.frais(self.orga), "utilisateurs.gerer_droits"))

    def test_dependance_voir_imposee(self):
        r = self.client.post(MATRICE, matrice_par_defaut(ORGANISATEUR=["utilisateurs.inviter"]))
        self.assertContains(r, "est coché automatiquement")
        self.enregistrer(matrice_par_defaut(ORGANISATEUR=["utilisateurs.inviter"]))
        self.assertTrue(DroitRole.objects.filter(role=R.ORGANISATEUR, code="utilisateurs.voir", accorde=True).exists())
        # a_droit vérifie aussi la dépendance : une ligne forcée sans « voir » ne donne rien
        DroitRole.objects.filter(code="utilisateurs.voir").delete()
        self.assertFalse(a_droit(self.frais(self.orga), "utilisateurs.inviter"))

    def test_une_seule_entree_de_journal_par_enregistrement(self):
        self.enregistrer(matrice_par_defaut(ORGANISATEUR=["utilisateurs.voir", "utilisateurs.voir_journal"]))
        entrees = JournalAction.objects.filter(action=A.DROITS_ROLE_MODIFIES)
        self.assertEqual(entrees.count(), 1)
        self.assertEqual(len(entrees[0].details["changements"]), 2)
        self.assertEqual(set(entrees[0].details), {"changements"})

    def test_confirmation_perimee_redemandee(self):
        post = matrice_par_defaut(ORGANISATEUR=["utilisateurs.voir"])
        r = self.client.post(MATRICE, {**post, "etape": "confirmer", "empreinte": "perimee"})
        self.assertContains(r, "Vérifiez les changements")
        self.assertFalse(DroitRole.objects.exists())

    def test_retablir_les_valeurs_par_defaut(self):
        self.enregistrer(matrice_par_defaut(ORGANISATEUR=["utilisateurs.voir"]))
        r = self.client.get(RETABLIR)
        self.assertContains(r, "Oui, rétablir")
        self.client.post(RETABLIR)
        self.assertFalse(DroitRole.objects.exists())
        self.assertEqual(JournalAction.objects.filter(action=A.DROITS_REINITIALISES).count(), 1)
        self.assertFalse(a_droit(self.frais(self.orga), "utilisateurs.voir"))

    def test_fiche_role_suit_la_matrice(self):
        self.enregistrer(matrice_par_defaut(ORGANISATEUR=["utilisateurs.voir"]))
        fiche = roles.fiche_role(R.ORGANISATEUR)
        self.assertTrue(fiche["gestion_comptes"])
        self.assertIn("Consulter les comptes", fiche["droits"])
        self.assertIn("Utilisateurs", fiche["modules"])
        comp = roles.comparer_roles(R.PARTICIPANT, R.ORGANISATEUR)
        self.assertIn("Consulter les comptes", comp["droits_accordes"])


# ====================================================================== accords individuels
class AccordTests(Base):
    def test_actif_expire_retire_a_venir(self):
        a = self.accord(self.orga, "utilisateurs.voir")
        self.assertTrue(a_droit(self.frais(self.orga), "utilisateurs.voir"))
        a.date_fin = timezone.now() - timedelta(minutes=1)
        a.save()
        self.assertFalse(a_droit(self.frais(self.orga), "utilisateurs.voir"))
        a.date_fin, a.revoque_le = None, timezone.now()
        a.save()
        self.assertFalse(a_droit(self.frais(self.orga), "utilisateurs.voir"))
        a.revoque_le, a.date_debut = None, timezone.now() + timedelta(days=1)
        a.save()
        self.assertFalse(a_droit(self.frais(self.orga), "utilisateurs.voir"))

    def test_accord_hors_plafond_sans_effet(self):
        self.accord(self.part, "utilisateurs.voir")
        self.assertFalse(a_droit(self.frais(self.part), "utilisateurs.voir"))
        self.accord(self.orga, "utilisateurs.voir")
        self.accord(self.orga, "utilisateurs.supprimer")
        self.assertFalse(a_droit(self.frais(self.orga), "utilisateurs.supprimer"))

    def accorder_post(self, cible, **kw):
        d = {"code": "utilisateurs.voir", "motif": "Gala", "duree": "", "date_fin": ""}
        d.update(kw)
        return self.client.post(reverse("utilisateurs:utilisateur_droit_accorder", args=[cible.pk]), d)

    def test_accorder_depuis_la_fiche(self):
        self.client.force_login(self.admin)
        fiche = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.orga.pk]), {"onglet": "acces"})
        self.assertContains(fiche, "Accorder un droit")
        with self.captureOnCommitCallbacks(execute=True):
            r = self.accorder_post(self.orga, code="utilisateurs.voir_journal", duree="30")
        self.assertEqual(r.status_code, 302)
        codes = set(DroitAccorde.objects.filter(utilisateur=self.orga).values_list("code", flat=True))
        self.assertEqual(codes, {"utilisateurs.voir", "utilisateurs.voir_journal"})   # dépendance accordée aussi
        self.assertTrue(a_droit(self.frais(self.orga), "utilisateurs.voir_journal"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, "Évenza : vos accès ont changé")
        self.assertIn("Consulter l'historique", mail.outbox[0].body)
        self.assertEqual(len(mail.outbox[0].alternatives), 1)
        entrees = JournalAction.objects.filter(action=A.DROIT_ACCORDE, cible=self.orga)
        self.assertEqual(entrees.count(), 2)
        for e in entrees:
            self.assertLessEqual(set(e.details), {"code", "motif", "date_fin"})
        fiche = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.orga.pk]), {"onglet": "acces"})
        self.assertContains(fiche, "Accordé par Chef jusqu")

    def test_motif_obligatoire(self):
        self.client.force_login(self.admin)
        r = self.accorder_post(self.orga, motif="")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(DroitAccorde.objects.exists())

    def test_droit_sensible_date_de_fin_obligatoire_et_90_jours(self):
        self.client.force_login(self.admin)
        self.accorder_post(self.orga, code="utilisateurs.inviter")
        self.assertFalse(DroitAccorde.objects.filter(code="utilisateurs.inviter").exists())
        loin = (timezone.localdate() + timedelta(days=91)).isoformat()
        r = self.accorder_post(self.orga, code="utilisateurs.inviter", date_fin=loin)
        self.assertContains(r, "90 jours")
        self.assertFalse(DroitAccorde.objects.filter(code="utilisateurs.inviter").exists())
        ok = (timezone.localdate() + timedelta(days=90)).isoformat()
        self.assertEqual(self.accorder_post(self.orga, code="utilisateurs.inviter", date_fin=ok).status_code, 302)
        self.assertTrue(DroitAccorde.objects.filter(code="utilisateurs.inviter").exists())
        # garde-fou serveur indépendant du formulaire
        self.assertIsNotNone(droits.motif_refus_accord(self.admin, self.frais(self.orga), "utilisateurs.reinitialiser"))

    def test_hors_plafond_refuse(self):
        self.client.force_login(self.admin)
        self.accorder_post(self.part, code="utilisateurs.voir")
        self.accorder_post(self.orga, code="utilisateurs.supprimer", duree="7")
        self.accorder_post(self.orga, code="utilisateurs.gerer_droits", duree="7")
        self.assertFalse(DroitAccorde.objects.exists())
        self.assertIn("ne peut pas recevoir", droits.motif_refus_accord(self.admin, self.part, "utilisateurs.voir"))

    def test_a_soi_meme_refuse(self):
        self.client.force_login(self.admin)
        self.assertIsNotNone(droits.motif_refus_accord(self.admin, self.admin, "utilisateurs.voir"))
        r = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.admin.pk]))
        self.assertNotContains(r, "dr-form")
        self.accorder_post(self.admin)
        self.assertFalse(DroitAccorde.objects.exists())

    def test_non_admin_ne_peut_pas_accorder(self):
        self.accord(self.orga, "utilisateurs.voir")
        self.client.force_login(self.orga)
        self.assertEqual(self.accorder_post(self.cli).status_code, 403)
        self.assertEqual(DroitAccorde.objects.count(), 1)

    def test_retirer(self):
        a = self.accord(self.orga, "utilisateurs.voir")
        self.client.force_login(self.admin)
        url = reverse("utilisateurs:utilisateur_droit_retirer", args=[self.orga.pk, a.pk])
        self.assertContains(self.client.get(url), "Oui, retirer")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url)
        a.refresh_from_db()
        self.assertIsNotNone(a.revoque_le)
        self.assertEqual(a.revoque_par, self.admin)
        self.assertTrue(DroitAccorde.objects.filter(pk=a.pk).exists())     # jamais supprimé
        self.assertFalse(a_droit(self.frais(self.orga), "utilisateurs.voir"))
        self.assertEqual(JournalAction.objects.filter(action=A.DROIT_RETIRE, cible=self.orga).count(), 1)
        self.assertEqual(len(mail.outbox), 1)
        fiche = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.orga.pk]), {"onglet": "acces"})
        self.assertContains(fiche, "Historique des accords")

    def test_expiration_sans_email(self):
        self.accord(self.orga, "utilisateurs.voir", date_fin=timezone.now() - timedelta(seconds=1))
        self.assertFalse(a_droit(self.frais(self.orga), "utilisateurs.voir"))
        self.assertEqual(len(mail.outbox), 0)
        # un nouvel accord reste possible après expiration (contrainte « un seul ouvert »)
        crees, refus = droits.accorder(self.admin, self.orga, "utilisateurs.voir", "Nouveau gala")
        self.assertIsNone(refus)
        self.assertEqual(len(crees), 1)

    def test_echec_d_envoi_ne_fait_pas_echouer_l_action(self):
        self.client.force_login(self.admin)
        with mock.patch("django.core.mail.EmailMultiAlternatives.send", side_effect=OSError("SMTP")), \
                self.captureOnCommitCallbacks(execute=True):
            r = self.accorder_post(self.orga)
        self.assertEqual(r.status_code, 302)
        self.assertTrue(DroitAccorde.objects.filter(utilisateur=self.orga).exists())

    def test_email_envoye_apres_commit(self):
        with self.captureOnCommitCallbacks(execute=False) as rappels:
            droits.accorder(self.admin, self.orga, "utilisateurs.voir", "Gala")
        self.assertEqual(len(mail.outbox), 0)
        self.assertTrue(rappels)
        for rappel in rappels:
            rappel()
        self.assertEqual(len(mail.outbox), 1)


# ====================================================================== délégation à un organisateur
class DelegationTests(Base):
    def setUp(self):
        for code in ("utilisateurs.voir", "utilisateurs.inviter", "utilisateurs.reinitialiser"):
            self.accord(self.orga, code, date_fin=timezone.now() + timedelta(days=7))
        self.connecter(self.orga)

    def donnees(self, role, n=1):
        return {"first_name": "Hédi", "last_name": "Ben Ali " + "abcdefghij"[n], "email": f"hedi{n}@ex.tn", "telephone": "",
                "role": role}

    def test_organisateur_invite_seulement_participant_ou_client(self):
        r = self.client.get(CREER)
        self.assertEqual(r.status_code, 200)
        self.assertEqual([v for v, _ in r.context["form"].fields["role"].choices], [R.PARTICIPANT, R.CLIENT])
        for i, role in enumerate((R.ADMIN, R.ORGANISATEUR, R.PRESTATAIRE)):
            r = self.client.post(CREER, self.donnees(role, i))
            self.assertEqual(r.status_code, 200, role)
            self.assertFalse(Utilisateur.objects.filter(email=f"hedi{i}@ex.tn").exists(), role)
        r = self.client.post(CREER, self.donnees(R.CLIENT, 9))
        self.assertEqual(r.status_code, 302, (r.status_code, r.content[:300]))
        self.assertTrue(Utilisateur.objects.filter(email="hedi9@ex.tn", role=R.CLIENT).exists())

    def test_cible_limitee_par_delegation(self):
        self.assertTrue(a_droit(self.frais(self.orga), "utilisateurs.reinitialiser", self.part))
        for cible in (self.admin, self.orga, self.staff, self.su, self.presta):
            self.assertFalse(a_droit(self.frais(self.orga), "utilisateurs.reinitialiser", cible), cible)
        url = reverse("utilisateurs:utilisateur_lien_reinitialisation", args=[self.admin.pk])
        self.assertEqual(self.client.post(url).status_code, 403)
        url = reverse("utilisateurs:utilisateur_lien_reinitialisation", args=[self.part.pk])
        self.assertEqual(self.client.post(url).status_code, 302)

    def test_aucun_bouton_de_gestion(self):
        r = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.part.pk]))
        self.assertContains(r, "Envoyer un lien de réinitialisation")
        self.assertNotContains(r, reverse("utilisateurs:utilisateur_modifier", args=[self.part.pk]))
        self.assertNotContains(r, "Compte technique protégé")


# ====================================================================== garde-fous existants prioritaires
class GardeFousTests(Base):
    def test_peut_gerer_compte_reste_prioritaire(self):
        # un admin métier ne gère pas un compte technique, même s'il a tous les droits
        self.assertFalse(peut_gerer_compte(self.admin, self.staff))
        for code in ("utilisateurs.modifier", "utilisateurs.supprimer", "utilisateurs.reinitialiser"):
            self.assertFalse(a_droit(self.admin, code, self.staff))
            self.assertTrue(a_droit(self.su, code, self.staff))
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("utilisateurs:utilisateur_modifier", args=[self.staff.pk])).status_code,
                         403)

    def test_dernier_admin_toujours_protege(self):
        Utilisateur.objects.filter(pk__in=[self.admin2.pk, self.su.pk]).update(is_active=False)
        self.client.force_login(self.admin)
        self.client.post(reverse("utilisateurs:utilisateur_desactiver", args=[self.admin.pk]))
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_compte_inactif_ou_anonymise_sans_droit(self):
        self.accord(self.orga, "utilisateurs.voir")
        inactif = self.frais(self.orga)
        inactif.is_active = False
        self.assertFalse(a_droit(inactif, "utilisateurs.voir"))
        admin_inactif = self.frais(self.admin)
        admin_inactif.is_active = False
        self.assertFalse(a_droit(admin_inactif, "utilisateurs.voir"))
        from .securite import email_anonyme
        anonyme = self.frais(self.admin2)
        anonyme.email = email_anonyme(anonyme.pk)
        self.assertFalse(a_droit(anonyme, "utilisateurs.voir"))

    def test_superutilisateur_a_tout(self):
        for code in CATALOGUE:
            self.assertTrue(a_droit(self.su, code))
        self.assertEqual(len(droits.droits_effectifs(self.su)), len(CATALOGUE))


# ====================================================================== changement de rôle
class ChangementRoleTests(Base):
    def test_accords_hors_plafond_retires_et_journalises(self):
        a = self.accord(self.orga, "utilisateurs.voir", date_fin=timezone.now() + timedelta(days=3))
        self.client.force_login(self.admin)
        url = reverse("utilisateurs:utilisateur_modifier", args=[self.orga.pk])
        donnees = {"first_name": "Olfa", "last_name": "", "email": "orga@ex.tn", "telephone": "", "role": R.PARTICIPANT}
        r = self.client.post(url, donnees)
        self.assertContains(r, "ne peut pas recevoir « Consulter les comptes »")
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(url, {**donnees, "confirmer_role": R.PARTICIPANT, "role_initial": R.ORGANISATEUR})
        self.assertEqual(r.status_code, 302)
        a.refresh_from_db()
        self.assertIsNotNone(a.revoque_le)
        self.assertEqual(a.revoque_par, self.admin)
        e = JournalAction.objects.get(action=A.DROIT_RETIRE, cible=self.orga)
        self.assertEqual(e.details["raison"], "changement de rôle")
        self.assertEqual(len(mail.outbox), 1)


# ====================================================================== requêtes SQL
class RequetesTests(Base):
    def test_nombre_de_requetes_borne(self):
        self.accord(self.orga, "utilisateurs.voir")
        DroitRole.objects.create(role=R.ORGANISATEUR, code="utilisateurs.voir_journal", accorde=True)
        orga = self.frais(self.orga)
        with self.assertNumQueries(2):                           # matrice + accords du compte, une fois
            for _ in range(5):
                for code in CATALOGUE:
                    a_droit(orga, code)
        with self.assertNumQueries(0):                           # admin (verrouillé) et rôle externe : aucune
            for code in CATALOGUE:
                a_droit(self.admin, code)
                a_droit(self.part, code)
        fictif = roles._compte_fictif(R.ORGANISATEUR)
        with self.assertNumQueries(1):                           # compte non enregistré : pas d'accord lu
            for code in CATALOGUE:
                a_droit(fictif, code)

    def test_journal_phrases(self):
        from .journal import phrase
        droits.accorder(self.admin, self.orga, "utilisateurs.voir", "Gala",
                        droits.fin_de_journee(timezone.localdate() + timedelta(days=7)))
        e = JournalAction.objects.get(action=A.DROIT_ACCORDE)
        self.assertIn("Droit accordé : « Consulter les comptes » jusqu'au", phrase(e))
