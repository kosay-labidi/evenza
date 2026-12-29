"""Tâche 23 : actions groupées, export CSV et import CSV."""
from unittest import mock

from django.core import mail, signing
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from . import actions_groupees as ag
from .models import DroitAccorde, JournalAction, Utilisateur
from .securite import email_anonyme

MDP = "Mdp-12345!"
R = Utilisateur.Role
A = JournalAction.Action
GROUPE = reverse("utilisateurs:utilisateur_actions_groupees")
EXPORT = reverse("utilisateurs:utilisateur_export")
IMPORT = reverse("utilisateurs:utilisateur_import")
LISTE = reverse("utilisateurs:utilisateur_liste")


@override_settings(EVENZA_URL_PUBLIQUE="http://localhost:8000")
class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Utilisateur.objects.create_user("chef", "chef@ex.tn", MDP, role=R.ADMIN)
        cls.orga = Utilisateur.objects.create_user("orga", "orga@ex.tn", MDP, role=R.ORGANISATEUR)
        cls.p1 = Utilisateur.objects.create_user("p1", "p1@ex.tn", MDP, role=R.PARTICIPANT, first_name="Amel")
        cls.p2 = Utilisateur.objects.create_user("p2", "p2@ex.tn", MDP, role=R.PARTICIPANT, first_name="Bilel")
        cls.inactif = Utilisateur.objects.create_user("p3", "p3@ex.tn", MDP, role=R.PARTICIPANT, is_active=False)
        cls.staff = Utilisateur.objects.create_user("tech", "tech@ex.tn", MDP, role=R.PARTICIPANT, is_staff=True)
        cls.invite = Utilisateur.objects.create_user("inv", "inv@ex.tn", None, role=R.CLIENT)    # pas activé

    def setUp(self):
        self.client.force_login(self.admin)

    def groupe(self, action, comptes, etape="verifier"):
        return self.client.post(GROUPE, {"action": action, "etape": etape, "ids": [c.pk for c in comptes]})


# ====================================================================== actions groupées
class ActionsGroupeesTests(Base):
    def test_403_sans_le_droit(self):
        for compte in (self.orga, self.p1):
            self.client.force_login(compte)
            self.assertEqual(self.groupe("desactiver", [self.p2], "confirmer").status_code, 403)
        self.p2.refresh_from_db()
        self.assertTrue(self.p2.is_active)

    def test_liste_affiche_les_cases_seulement_avec_le_droit(self):
        r = self.client.get(LISTE)
        self.assertContains(r, 'name="ids"')
        self.assertContains(r, 'name="action" value="desactiver"')       # Tâche 28 : un bouton par action
        DroitAccorde.objects.create(utilisateur=self.orga, code="utilisateurs.voir", accorde_par=self.admin, motif="m")
        self.client.force_login(self.orga)
        r = self.client.get(LISTE)
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'name="ids"')
        self.assertNotContains(r, EXPORT)

    def test_confirmation_avec_comptes_ignores_et_raisons(self):
        r = self.groupe("desactiver", [self.p1, self.admin, self.inactif, self.staff])
        self.assertEqual(r.status_code, 200)
        self.assertEqual([c.pk for c in r.context["a_traiter"]], [self.p1.pk])
        raisons = {c.pk: raison for c, raison in r.context["ignores"]}
        self.assertEqual(raisons[self.admin.pk], "votre propre compte")
        self.assertEqual(raisons[self.inactif.pk], "déjà désactivé")
        self.assertEqual(raisons[self.staff.pk], "compte technique protégé")
        self.p1.refresh_from_db()
        self.assertTrue(self.p1.is_active)                         # rien n'est fait à l'étape de vérification

    def test_execution_journal_par_compte_et_recapitulatif(self):
        r = self.groupe("desactiver", [self.p1, self.p2, self.staff], "confirmer")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(set(Utilisateur.objects.filter(is_active=False).values_list("pk", flat=True)),
                         {self.p1.pk, self.p2.pk, self.inactif.pk})
        self.assertEqual(JournalAction.objects.filter(action=A.DESACTIVATION).count(), 2)
        recap = JournalAction.objects.get(action=A.ACTION_GROUPEE)
        self.assertEqual(recap.details, {"operation": "desactiver", "traites": 2, "ignores": 1})
        msgs = [str(m) for m in r.wsgi_request._messages]
        self.assertIn("2 comptes désactivés, 1 ignoré.", msgs)

    def test_dernier_admin_actif_protege(self):
        autre = Utilisateur.objects.create_user("chef2", "chef2@ex.tn", MDP, role=R.ADMIN)
        self.client.force_login(autre)
        r = self.groupe("desactiver", [self.admin])
        self.assertEqual(len(r.context["a_traiter"]), 1)
        a_traiter, ignores = ag.analyser(autre, ag.ACTIONS["desactiver"], [self.admin.pk, autre.pk])
        self.assertIn("votre propre compte", [raison for _, raison in ignores])

    def test_revalidation_au_post_final(self):
        r = self.groupe("reactiver", [self.inactif])
        self.assertEqual(len(r.context["a_traiter"]), 1)
        Utilisateur.objects.filter(pk=self.inactif.pk).update(is_active=True)     # changé entre-temps
        self.groupe("reactiver", [self.inactif], "confirmer")
        self.assertFalse(JournalAction.objects.filter(action=A.REACTIVATION).exists())
        self.assertEqual(JournalAction.objects.get(action=A.ACTION_GROUPEE).details["ignores"], 1)

    def test_limite_de_100(self):
        r = self.client.post(GROUPE, {"action": "desactiver", "etape": "confirmer", "ids": list(range(1, 102))})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(JournalAction.objects.filter(action=A.ACTION_GROUPEE).exists())

    def test_action_inconnue_ou_exclue(self):
        for action in ("supprimer", "changer_role", "inconnue"):
            self.groupe(action, [self.p1], "confirmer")
        self.assertTrue(Utilisateur.objects.filter(pk=self.p1.pk).exists())
        self.assertFalse(JournalAction.objects.filter(action=A.ACTION_GROUPEE).exists())

    def test_renvoyer_invitation_et_emails_apres_commit(self):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.groupe("renvoyer", [self.invite, self.p1], "confirmer")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["inv@ex.tn"])
        self.assertEqual(JournalAction.objects.filter(action=A.INVITATION_RENVOYEE).count(), 1)
        _, ignores = ag.analyser(self.admin, ag.ACTIONS["renvoyer"], [self.p1.pk])
        self.assertEqual(ignores[0][1], "invitation déjà activée")

    def test_reinitialiser(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.groupe("reinitialiser", [self.p1, self.p2, self.invite], "confirmer")
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["p1@ex.tn", "p2@ex.tn"])
        self.assertEqual(JournalAction.objects.filter(action=A.LIEN_REINITIALISATION).count(), 2)
        for e in JournalAction.objects.filter(action=A.LIEN_REINITIALISATION):
            self.assertEqual(e.details, {})


# ====================================================================== export
class ExportTests(Base):
    def lignes(self, r):
        texte = r.content.decode("utf-8")
        self.assertTrue(texte.startswith("﻿"))
        return [l.split(";") for l in texte.lstrip("﻿").strip().split("\r\n")]

    def test_403_sans_le_droit(self):
        self.client.force_login(self.orga)
        self.assertEqual(self.client.get(EXPORT).status_code, 403)

    def test_export_filtre_bom_et_nom_de_fichier(self):
        r = self.client.get(EXPORT, {"role": R.PARTICIPANT, "statut": "actif"})
        self.assertEqual(r.status_code, 200)
        self.assertRegex(r["Content-Disposition"], r'filename="evenza-utilisateurs-\d{4}-\d{2}-\d{2}\.csv"')
        lignes = self.lignes(r)
        self.assertEqual(lignes[0][0], "Identifiant")
        self.assertEqual(sorted(l[0] for l in lignes[1:]), ["p1", "p2", "tech"])      # tout, pas seulement la page
        e = JournalAction.objects.get(action=A.EXPORT_UTILISATEURS)
        self.assertEqual(e.details, {"lignes": 3, "filtres": {"role": R.PARTICIPANT, "statut": "actif"}})

    def test_injection_de_formules_neutralisee(self):
        Utilisateur.objects.filter(pk=self.p1.pk).update(first_name="=HYPERLINK(\"x\")", last_name="+1", telephone="-2")
        texte = self.client.get(EXPORT, {"q": "p1@"}).content.decode()
        self.assertIn("'=HYPERLINK", texte)
        self.assertIn(";'+1;", texte)
        self.assertIn(";'-2;", texte)
        self.assertEqual(ag.cellule_sure("@SOMME"), "'@SOMME")
        self.assertEqual(ag.cellule_sure("\tx"), "'\tx")
        self.assertEqual(ag.cellule_sure("Amel"), "Amel")

    def test_aucun_champ_sensible_et_anonymises_exclus(self):
        anonyme = Utilisateur.objects.create_user("anon", "x@ex.tn", MDP, role=R.PARTICIPANT)
        anonyme.email = email_anonyme(anonyme.pk)
        anonyme.save()
        r = self.client.get(EXPORT)
        texte = r.content.decode()
        self.assertNotIn("anon", texte)
        self.assertNotIn("pbkdf2", texte)
        self.assertNotIn("photo", texte.lower())
        self.assertEqual(len(self.lignes(r)[0]), 10)


# ====================================================================== import
def fichier(texte, nom="comptes.csv", bom=False):
    contenu = ("﻿" if bom else "") + texte
    return SimpleUploadedFile(nom, contenu.encode("utf-8"), content_type="text/csv")


class ImportTests(Base):
    CSV = ("prenom;nom;email;telephone;role\n"
           "Salma;Trabelsi;salma@ex.tn;;Participant\n"
           "Karim;Jaziri;KARIM@ex.tn;;CLIENT\n"
           "Nadia;Ayari;p1@EX.tn;;Participant\n"            # e-mail déjà utilisé (casse ignorée)
           "Omar;Sassi;karim@ex.tn;;Client\n"               # doublon dans le fichier
           "Lina;Gharbi;lina@ex.tn;;Prestataire\n"          # rôle interdit
           "Rim;Mansour;rim@ex.tn;;Chef\n"                   # rôle inconnu
           ";Mansour;sans@ex.tn;;Client\n"                   # prénom manquant
           "Hela;Ben Ali;pas-un-email;;Client\n")           # e-mail invalide

    def apercu(self, texte=None, **kw):
        return self.client.post(IMPORT, {"fichier": fichier(texte or self.CSV, **kw)})

    def test_403_sans_les_droits(self):
        self.client.force_login(self.orga)
        self.assertEqual(self.client.get(IMPORT).status_code, 403)
        self.assertEqual(self.client.post(IMPORT, {"etape": "confirmer", "jeton": "x"}).status_code, 403)

    def test_apercu_sans_ecriture_et_erreurs(self):
        avant = Utilisateur.objects.count()
        r = self.apercu(bom=True)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Utilisateur.objects.count(), avant)
        lignes = {l["valeurs"]["prenom"] or "?": l for l in r.context["apercu"]}
        self.assertTrue(lignes["Salma"]["ok"])
        self.assertEqual(lignes["Salma"]["identifiant"], "salma.trabelsi")
        self.assertTrue(lignes["Karim"]["ok"])
        self.assertIn("déjà", " ".join(lignes["Nadia"]["raisons"]))
        self.assertIn("e-mail en double dans le fichier", lignes["Omar"]["raisons"])
        self.assertIn("rôle interdit « Prestataire »", lignes["Lina"]["raisons"])
        self.assertIn("rôle inconnu « Chef »", lignes["Rim"]["raisons"])
        self.assertFalse(lignes["?"]["ok"])
        self.assertFalse(lignes["Hela"]["ok"])
        self.assertEqual(r.context["nb_ok"], 2)

    def test_confirmation_cree_les_lignes_valides_et_invite_apres_commit(self):
        jeton = self.apercu().context["jeton"]
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(IMPORT, {"etape": "confirmer", "jeton": jeton})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Utilisateur.objects.filter(email="salma@ex.tn", role=R.PARTICIPANT).exists())
        compte = Utilisateur.objects.get(email__iexact="karim@ex.tn")
        self.assertFalse(compte.has_usable_password())
        self.assertFalse(Utilisateur.objects.filter(email="lina@ex.tn").exists())
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(JournalAction.objects.filter(action=A.CREATION).count(), 2)
        self.assertEqual(JournalAction.objects.filter(action=A.INVITATION).count(), 2)
        self.assertEqual(JournalAction.objects.get(action=A.IMPORT_COMPTES).details, {"crees": 2, "erreurs": 6})

    def test_jeton_modifie_ou_prestataire_force(self):
        r = self.client.post(IMPORT, {"etape": "confirmer", "jeton": "faux"})
        self.assertEqual(r.status_code, 302)
        forge = signing.dumps([{"prenom": "Lina", "nom": "Gharbi", "email": "lina@ex.tn", "telephone": "",
                                "role": "PRESTATAIRE"}], salt="autre", compress=True)
        self.client.post(IMPORT, {"etape": "confirmer", "jeton": forge})
        self.assertFalse(Utilisateur.objects.filter(email="lina@ex.tn").exists())
        # même signé correctement, la ligne est revalidée et refusée
        signe = signing.dumps([{"prenom": "Lina", "nom": "Gharbi", "email": "lina@ex.tn", "telephone": "",
                                "role": "PRESTATAIRE"}], salt=ag.SEL_IMPORT, compress=True)
        self.client.post(IMPORT, {"etape": "confirmer", "jeton": signe})
        self.assertFalse(Utilisateur.objects.filter(email="lina@ex.tn").exists())

    def test_revalidation_au_post_final(self):
        jeton = self.apercu().context["jeton"]
        Utilisateur.objects.create_user("autre", "salma@ex.tn", MDP)          # e-mail pris entre-temps
        self.client.post(IMPORT, {"etape": "confirmer", "jeton": jeton})
        self.assertEqual(Utilisateur.objects.filter(email__iexact="salma@ex.tn").count(), 1)

    def test_limites_et_formats(self):
        trop = "prenom;nom;email;telephone;role\n" + "".join(f"A;B;a{i}@ex.tn;;Client\n" for i in range(201))
        self.assertContains(self.apercu(trop), "200 au plus")
        gros = SimpleUploadedFile("g.csv", b"x" * (ag.MAX_OCTETS + 1), content_type="text/csv")
        self.assertContains(self.client.post(IMPORT, {"fichier": gros}), "1 Mo")
        latin = SimpleUploadedFile("l.csv", "prenom;nom;email;telephone;role\nÉlé;Nà;e@ex.tn;;Client\n".encode("latin-1"))
        self.assertContains(self.client.post(IMPORT, {"fichier": latin}), "UTF-8")
        self.assertContains(self.apercu("nom;email\nA;b@ex.tn\n"), "Colonnes manquantes")
        virgules = "prenom,nom,email,telephone,role\nSalma,Trabelsi,salma@ex.tn,,Participant\n"
        self.assertEqual(self.apercu(virgules).context["nb_ok"], 1)
        self.assertContains(self.apercu(nom="x.txt"), ".csv")

    def test_organisateur_delegue_ne_cree_que_participant_ou_client(self):
        for code in ("utilisateurs.voir", "utilisateurs.inviter", "utilisateurs.importer"):
            DroitAccorde.objects.create(utilisateur=self.orga, code=code, accorde_par=self.admin, motif="m")
        self.client.force_login(self.orga)
        r = self.apercu("prenom;nom;email;telephone;role\nA;Admin;a@ex.tn;;ADMIN\nO;Orga;o@ex.tn;;Organisateur\n"
                        "C;Client;c@ex.tn;;Client\n")
        self.assertEqual([l["ok"] for l in r.context["apercu"]], [False, False, True])

    def test_modele_telechargeable(self):
        r = self.client.get(reverse("utilisateurs:utilisateur_import_modele"))
        self.assertIn("prenom;nom;email;telephone;role", r.content.decode("utf-8"))

    def test_echec_d_envoi_ne_bloque_pas(self):
        jeton = self.apercu().context["jeton"]
        with mock.patch("django.core.mail.EmailMultiAlternatives.send", side_effect=OSError("SMTP")), \
                self.captureOnCommitCallbacks(execute=True):
            self.client.post(IMPORT, {"etape": "confirmer", "jeton": jeton})
        self.assertTrue(Utilisateur.objects.filter(email="salma@ex.tn").exists())
