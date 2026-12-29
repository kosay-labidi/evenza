"""Tâche 26 (et 26 B) : documents légaux et consentements.

Depuis la Tâche 26 B, la base de test n'a aucun document en vigueur (la migration ne les crée plus) : chaque classe
publie les versions 1.0 avec ``publier_documents_initiaux``, comme le déploiement."""
import json
import re
from datetime import timedelta

from django.core import mail
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import consentements as cs
from .documents_initiaux import publier_documents_initiaux, verifier_documents_en_vigueur
from .models import Consentement, DocumentLegal, DroitAccorde, JournalAction, Utilisateur
from .tests import donnees_inscription
from .tests_google import CONFIG, BaseGoogle, profil_google

MDP = "Mdp-12345!"
R = Utilisateur.Role
M = Consentement.Methode
T = DocumentLegal.Type
LOGIN = reverse("utilisateurs:login")
MAJ = reverse("utilisateurs:conditions_maj")
GESTION = reverse("utilisateurs:documents_legaux")
DASHBOARD = reverse("core:dashboard")


def publier(version="1.1", type_=T.CGU, resume="Nouvelle section sur les avis."):
    return cs.publier(None, type_, version, f"CGU {version}", "# Titre\nTexte **important**.", resume)


class AvecDocuments:
    """Versions 1.0 publiées comme au déploiement (``manage.py publier_documents_initiaux``)."""
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        publier_documents_initiaux()


class CommandeEtCheckTests(TestCase):
    def test_base_neuve_sans_document_rien_a_accepter(self):
        self.assertFalse(DocumentLegal.objects.exists())
        u = Utilisateur.objects.create_user("u", "u@ex.tn", MDP)
        self.client.force_login(u)
        self.assertEqual(self.client.get(DASHBOARD).status_code, 200)

    def test_commande_idempotente_sans_consentement_invente(self):
        from io import StringIO
        from django.core.management import call_command
        Utilisateur.objects.create_user("u", "u@ex.tn", MDP)
        sortie = StringIO()
        call_command("publier_documents_initiaux", stdout=sortie)
        self.assertIn("Publié", sortie.getvalue())
        docs = DocumentLegal.objects.filter(en_vigueur=True)
        self.assertEqual(sorted(docs.values_list("type", "version")), [("CGU", "1.0"), ("CONFIDENTIALITE", "1.0")])
        self.assertTrue(all("MODÈLE À FAIRE RELIRE" in d.contenu for d in docs))
        self.assertEqual(Consentement.objects.count(), 0)
        sortie = StringIO()
        call_command("publier_documents_initiaux", stdout=sortie)                     # relancée : rien de plus
        self.assertIn("Rien à faire", sortie.getvalue())
        self.assertEqual(DocumentLegal.objects.count(), 2)

    def test_ne_remplace_jamais_une_version_publiee(self):
        cs.publier(None, T.CGU, "2.0", "CGU relues", "Texte relu", "Relecture")
        self.assertEqual([d.type for d in publier_documents_initiaux()], ["CONFIDENTIALITE"])
        self.assertEqual(list(DocumentLegal.objects.filter(type=T.CGU).values_list("version", "en_vigueur")),
                         [("2.0", True)])

    def test_check_avertit_en_production_seulement(self):
        with override_settings(DEBUG=False):
            self.assertEqual([w.id for w in verifier_documents_en_vigueur()], ["utilisateurs.W026"])
        with override_settings(DEBUG=True):
            self.assertEqual(verifier_documents_en_vigueur(), [])
        publier_documents_initiaux()
        with override_settings(DEBUG=False):
            self.assertEqual(verifier_documents_en_vigueur(), [])


class DocumentsTests(AvecDocuments, TestCase):

    def test_une_seule_version_en_vigueur(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            DocumentLegal.objects.create(type=T.CGU, version="9", titre="x", contenu="x", en_vigueur=True)
        nouveau = publier()
        self.assertEqual(list(DocumentLegal.objects.filter(type=T.CGU, en_vigueur=True)), [nouveau])
        self.assertEqual(JournalAction.objects.filter(action=JournalAction.Action.DOCUMENT_PUBLIE).latest("pk").details,
                         {"document": "CGU", "version": "1.1"})

    def test_pages_publiques_et_versions(self):
        publier()
        r = self.client.get(reverse("utilisateurs:conditions_utilisation"))
        self.assertContains(r, "Version 1.1")
        self.assertContains(r, "<strong>important</strong>", html=False)
        r = self.client.get(reverse("utilisateurs:conditions_utilisation"), {"version": "1.0"})
        self.assertContains(r, "version précédente, plus en vigueur")
        self.assertEqual(self.client.get(reverse("utilisateurs:confidentialite")).status_code, 200)

    def test_rendu_echappe_le_html(self):
        html = cs.rendu("# T\n<script>alert(1)</script>\n- **a**")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("<li><strong>a</strong></li>", html)

    def test_ip_tronquee(self):
        self.assertEqual(cs.ip_tronquee("196.203.45.17"), "196.203.45.0/24")
        self.assertEqual(cs.ip_tronquee("2001:db8:abcd:12::1"), "2001:db8:abcd::/48")
        self.assertEqual(cs.ip_tronquee("pas-une-ip"), "")

    def test_consentement_ni_modifie_ni_supprime(self):
        u = Utilisateur.objects.create_user("u", "u@ex.tn", MDP)
        c = cs.enregistrer(u, None, M.MISE_A_JOUR)[0]
        with self.assertRaises(ValueError):
            c.save()
        with self.assertRaises(ValueError):
            c.delete()
        self.assertEqual(cs.enregistrer(u, None, M.MISE_A_JOUR), [])           # enregistré une seule fois


class RecueilTests(AvecDocuments, TestCase):
    def test_inscription_case_obligatoire_et_consentement(self):
        r = self.client.post(reverse("utilisateurs:register"), donnees_inscription(cgu=""))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Utilisateur.objects.filter(email="sara@ex.tn").exists())
        page = self.client.get(reverse("utilisateurs:register")).content.decode()
        case = re.search(r'<input[^>]*id="id_cgu"[^>]*>', page).group(0)
        self.assertNotIn("checked", case)
        self.assertIn(reverse("utilisateurs:confidentialite"), page)
        self.client.post(reverse("utilisateurs:register"), donnees_inscription(), REMOTE_ADDR="196.203.45.17")
        u = Utilisateur.objects.get(email="sara@ex.tn")
        self.assertEqual(sorted(u.consentements.values_list("document__type", "methode", "adresse_ip")),
                         [("CGU", "INSCRIPTION", "196.203.45.0/24"), ("CONFIDENTIALITE", "INSCRIPTION", "196.203.45.0/24")])

    @override_settings(EVENZA_URL_PUBLIQUE="http://testserver")
    def test_activation_d_invitation(self):
        from django.test import RequestFactory
        from .invitations import lien_activation
        invite = Utilisateur.objects.create_user("inv", "inv@ex.tn", None)
        lien = lien_activation(RequestFactory().get("/"), invite).replace("http://testserver", "")
        page = self.client.get(lien, follow=True)
        self.assertContains(page, 'name="consentement"')
        self.assertNotContains(page, 'name="consentement" id="id_consentement" required checked')
        self.client.post(page.redirect_chain[-1][0], {"new_password1": "Lune-Orage-71", "new_password2": "Lune-Orage-71",
                                                     "consentement": "on"})
        self.assertEqual(set(invite.consentements.values_list("methode", flat=True)), {M.INVITATION})
        self.assertEqual(invite.consentements.count(), 2)

    @override_settings(EVENZA_URL_PUBLIQUE="http://testserver")
    def test_activation_sans_case_exige_l_acceptation(self):
        from django.test import RequestFactory
        from .invitations import lien_activation
        invite = Utilisateur.objects.create_user("inv", "inv@ex.tn", None)
        lien = lien_activation(RequestFactory().get("/"), invite).replace("http://testserver", "")
        page = self.client.get(lien, follow=True)
        self.client.post(page.redirect_chain[-1][0], {"new_password1": "Lune-Orage-71", "new_password2": "Lune-Orage-71"})
        self.assertEqual(invite.consentements.count(), 0)
        self.client.post(LOGIN, {"username": "inv", "password": "Lune-Orage-71"})
        self.assertRedirects(self.client.get(DASHBOARD), f"{MAJ}?next={DASHBOARD}", fetch_redirect_response=False)


    @override_settings(EVENZA_URL_PUBLIQUE="http://testserver")
    def test_activation_sans_case_puis_nouvelle_session(self):
        """26 B : compte activé sans case cochée, puis connexion depuis une NOUVELLE session (autre appareil) :
        l'acceptation est exigée, puisqu'aucun consentement n'existe pour la version en vigueur."""
        from django.test import Client, RequestFactory
        from .invitations import lien_activation
        invite = Utilisateur.objects.create_user("inv", "inv@ex.tn", None)
        lien = lien_activation(RequestFactory().get("/"), invite).replace("http://testserver", "")
        page = self.client.get(lien, follow=True)
        self.client.post(page.redirect_chain[-1][0], {"new_password1": "Lune-Orage-71", "new_password2": "Lune-Orage-71"})
        self.assertEqual(invite.consentements.count(), 0)
        autre_appareil = Client()
        autre_appareil.post(LOGIN, {"username": "inv", "password": "Lune-Orage-71"})
        self.assertEqual(int(autre_appareil.session["_auth_user_id"]), invite.pk)
        self.assertNotIn(cs.SESSION_CONSENTEMENT, autre_appareil.session)
        self.assertRedirects(autre_appareil.get(DASHBOARD), f"{MAJ}?next={DASHBOARD}", fetch_redirect_response=False)
        self.assertEqual(autre_appareil.post(MAJ, {"accepte": "on"}).status_code, 302)
        self.assertEqual(set(invite.consentements.values_list("methode", flat=True)), {M.MISE_A_JOUR})
        self.assertEqual(autre_appareil.get(DASHBOARD).status_code, 200)


@override_settings(SOCIALACCOUNT_PROVIDERS=CONFIG)
class GoogleConsentementTests(AvecDocuments, BaseGoogle):
    def test_premiere_connexion_google(self):
        self.flux(profil_google())
        compte = Utilisateur.objects.get(email="nour@gmail.com")
        self.assertEqual(compte.consentements.count(), 0)
        self.assertRedirects(self.client.get(DASHBOARD), f"{MAJ}?next={DASHBOARD}", fetch_redirect_response=False)
        self.client.post(MAJ, {"accepte": "on"})
        self.assertEqual(set(compte.consentements.values_list("methode", flat=True)), {M.GOOGLE})
        self.assertEqual(self.client.get(DASHBOARD).status_code, 200)


class MiseAJourTests(AvecDocuments, TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.part = Utilisateur.objects.create_user("part", "part@ex.tn", MDP, role=R.PARTICIPANT)
        cs.enregistrer(cls.part, None, M.INSCRIPTION)

    def connecter(self):
        return self.client.post(LOGIN, {"username": "part", "password": MDP})

    def test_aucune_redirection_sans_nouvelle_version(self):
        self.connecter()
        self.assertEqual(self.client.get(DASHBOARD).status_code, 200)

    def test_nouvelle_version_redirige_puis_acceptation_unique(self):
        publier()
        self.connecter()
        r = self.client.get(DASHBOARD)
        self.assertRedirects(r, f"{MAJ}?next={DASHBOARD}", fetch_redirect_response=False)
        page = self.client.get(MAJ)
        self.assertContains(page, "Mise à jour de nos conditions")
        self.assertContains(page, "Nouvelle section sur les avis.")
        self.assertEqual(self.client.post(MAJ, {}).status_code, 400)                   # case obligatoire
        r = self.client.post(MAJ, {"accepte": "on", "next": DASHBOARD})
        self.assertRedirects(r, DASHBOARD, fetch_redirect_response=False)
        self.assertEqual(self.part.consentements.filter(document__version="1.1").count(), 1)
        self.client.post(MAJ, {"accepte": "on"})
        self.assertEqual(self.part.consentements.count(), 3)                            # 1.0 ×2 + 1.1, une fois
        self.assertEqual(self.client.get(DASHBOARD).status_code, 200)

    def test_pages_qui_restent_accessibles(self):
        publier()
        self.connecter()
        for url in (reverse("utilisateurs:conditions_utilisation"), reverse("utilisateurs:confidentialite"),
                    reverse("core:home"), reverse("core:contact"), "/static/css/style.css",
                    reverse("utilisateurs:cle_options_connexion")):
            r = self.client.get(url)
            self.assertNotEqual(r.get("Location", ""), f"{MAJ}?next={url}", url)
        self.assertRedirects(self.client.get(reverse("utilisateurs:profil")),
                             f"{MAJ}?next={reverse('utilisateurs:profil')}", fetch_redirect_response=False)
        self.client.post(reverse("utilisateurs:logout"))
        self.assertIsNone(self.client.session.get("_auth_user_id"))

    def test_regle_independante_de_la_session(self):
        """26 B : seule la base compte. force_login (aucune méthode de connexion, aucun indicateur de session) est
        bloqué dès qu'un consentement manque pour la version en vigueur."""
        self.client.force_login(self.part)
        self.assertEqual(self.client.get(DASHBOARD).status_code, 200)
        publier()
        self.assertRedirects(self.client.get(DASHBOARD), f"{MAJ}?next={DASHBOARD}", fetch_redirect_response=False)
        self.assertNotIn(cs.SESSION_CONSENTEMENT, self.client.session)

    def test_compte_existant_sans_consentement(self):
        ancien = Utilisateur.objects.create_user("ancien", "ancien@ex.tn", MDP)
        Utilisateur.objects.filter(pk=ancien.pk).update(date_joined=timezone.now() - timedelta(days=400))
        self.client.post(LOGIN, {"username": "ancien", "password": MDP})
        self.assertRedirects(self.client.get(DASHBOARD), f"{MAJ}?next={DASHBOARD}", fetch_redirect_response=False)
        self.assertContains(self.client.get(MAJ), "Avant de continuer")


class TransparenceTests(AvecDocuments, TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.admin = Utilisateur.objects.create_user("chef", "chef@ex.tn", MDP, role=R.ADMIN)
        cls.part = Utilisateur.objects.create_user("part", "part@ex.tn", MDP, role=R.PARTICIPANT)

    def setUp(self):
        class Req:
            META = {"REMOTE_ADDR": "41.226.10.20"}
        cs.enregistrer(self.part, Req(), M.INSCRIPTION)
        cs.enregistrer(self.admin, None, M.MISE_A_JOUR)            # 26 B : l'administrateur a accepté, lui aussi

    def test_fiche_et_profil(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.part.pk]), {"onglet": "securite"})
        self.assertContains(r, 'id="t-consentements"')
        self.assertContains(r, "(inscription)")
        self.client.force_login(self.part)
        r = self.client.get(reverse("utilisateurs:profil") + "?onglet=donnees")
        self.assertContains(r, "Mes consentements")

    def test_export(self):
        from .export_donnees import donnees
        d = donnees(self.part)
        self.assertEqual(len(d["consentements"]), 2)
        self.assertEqual(d["consentements"][0]["adresse_ip"], "41.226.10.0/24")
        json.dumps(d)

    def test_anonymisation_garde_les_consentements_sans_ip(self):
        from .anonymisation import anonymiser
        with transaction.atomic():
            self.assertIsNone(anonymiser(self.part))
        self.assertEqual(list(Consentement.objects.filter(utilisateur=self.part).values_list("adresse_ip", flat=True)),
                         ["", ""])

    def test_droits_page_documents_legaux(self):
        orga = Utilisateur.objects.create_user("orga", "orga@ex.tn", MDP, role=R.ORGANISATEUR)
        cs.enregistrer(orga, None, M.MISE_A_JOUR)
        self.client.force_login(orga)
        self.assertEqual(self.client.get(GESTION).status_code, 403)
        donnees = {"type": "CGU", "version": "2.0", "titre": "t", "contenu": "c", "resume_changements": "r",
                   "etape": "confirmer"}
        self.assertEqual(self.client.post(GESTION, donnees).status_code, 403)
        self.assertFalse(DocumentLegal.objects.filter(version="2.0").exists())
        # droit verrouillé : jamais accordable individuellement
        from .droits import motif_refus_accord
        self.assertIsNotNone(motif_refus_accord(self.admin, orga, "utilisateurs.documents_legaux"))

    def test_publication_apercu_puis_confirmation(self):
        self.client.force_login(self.admin)
        donnees = {"type": "CGU", "version": "1.1", "titre": "Conditions", "contenu": "# Nouveau\nTexte",
                   "resume_changements": "Ajout d'une section."}
        r = self.client.post(GESTION, {**donnees, "etape": "apercu"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["nb_comptes"], 2)
        self.assertContains(r, "devront accepter")
        self.assertFalse(DocumentLegal.objects.filter(version="1.1").exists())
        r = self.client.post(GESTION, {**donnees, "etape": "confirmer"})
        self.assertRedirects(r, GESTION, fetch_redirect_response=False)
        self.assertTrue(DocumentLegal.objects.get(type="CGU", version="1.1").en_vigueur)
        # 26 B : la nouvelle version s'applique aussi à l'administrateur qui l'a publiée
        self.assertRedirects(self.client.get(GESTION), f"{MAJ}?next={GESTION}", fetch_redirect_response=False)
        self.client.post(MAJ, {"accepte": "on"})
        r = self.client.post(GESTION, {**donnees, "etape": "confirmer"})              # version déjà publiée
        self.assertEqual(r.status_code, 400)
        self.assertEqual(len(mail.outbox), 0)
