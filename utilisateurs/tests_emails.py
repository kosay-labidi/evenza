"""Tâche 14 : e-mails d'Évenza (configuration, module d'envoi, e-mails métier)."""
from unittest import mock

from django.core import mail
from django.test import TestCase

from evenza.config_email import CONSOLE, SMTP, reglages_email

from .emails import envoyer
from .models import Utilisateur

MDP = "Mdp-12345!"


class EmailsTestMixin:
    """Outils communs : exécuter les envois différés (on_commit) et retrouver un e-mail."""

    def executer(self):
        return self.captureOnCommitCallbacks(execute=True)

    def html(self, message):
        return next(contenu for contenu, type_mime in message.alternatives if type_mime == "text/html")


# ===================================================================== Partie 0 : configuration et envoi
class ConfigurationEmailTests(TestCase):
    def test_console_sans_identifiants(self):
        r = reglages_email({})
        self.assertEqual(r["EMAIL_BACKEND"], CONSOLE)
        self.assertEqual(r["DEFAULT_FROM_EMAIL"], "Évenza <no-reply@evenza.tn>")
        self.assertEqual(r["SERVER_EMAIL"], r["DEFAULT_FROM_EMAIL"])
        self.assertNotIn("EMAIL_HOST", r)

    def test_console_si_une_seule_variable(self):
        self.assertEqual(reglages_email({"EMAIL_HOST_USER": "agence@gmail.com"})["EMAIL_BACKEND"], CONSOLE)
        self.assertEqual(reglages_email({"EMAIL_HOST_PASSWORD": "x" * 16})["EMAIL_BACKEND"], CONSOLE)

    def test_smtp_gmail_avec_les_deux_variables(self):
        r = reglages_email({"EMAIL_HOST_USER": "agence@gmail.com", "EMAIL_HOST_PASSWORD": "x" * 16})
        self.assertEqual(r["EMAIL_BACKEND"], SMTP)
        self.assertEqual((r["EMAIL_HOST"], r["EMAIL_PORT"], r["EMAIL_USE_TLS"], r["EMAIL_TIMEOUT"]),
                         ("smtp.gmail.com", 587, True, 10))
        self.assertEqual(r["DEFAULT_FROM_EMAIL"], "Évenza <agence@gmail.com>")
        self.assertEqual(r["SERVER_EMAIL"], "Évenza <agence@gmail.com>")

    def test_django_email_backend_reste_prioritaire(self):
        r = reglages_email({"EMAIL_HOST_USER": "a@gmail.com", "EMAIL_HOST_PASSWORD": "x" * 16,
                            "DJANGO_EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend"})
        self.assertEqual(r["EMAIL_BACKEND"], "django.core.mail.backends.locmem.EmailBackend")

    def test_exemple_env_sans_valeur_secrete(self):
        from django.conf import settings
        lignes = (settings.BASE_DIR / ".env.example").read_text(encoding="utf-8").splitlines()
        valeurs = dict(l.split("=", 1) for l in lignes if "=" in l and not l.startswith("#"))
        self.assertEqual(valeurs["EMAIL_HOST_USER"], "")
        self.assertEqual(valeurs["EMAIL_HOST_PASSWORD"], "")
        self.assertEqual(valeurs["DJANGO_SECRET_KEY"], "")
        self.assertEqual(valeurs["EVENZA_URL_PUBLIQUE"], "http://127.0.0.1:8000")
        self.assertFalse(any(k.startswith("DJANGO_EMAIL_") for k in valeurs))


class EnvoyerTests(EmailsTestMixin, TestCase):
    def setUp(self):
        self.compte = Utilisateur.objects.create_user("sara", "sara@ex.tn", None, first_name="Sara")
        self.contexte = {"compte": self.compte, "prenom": "Sara", "lien": "http://testserver/x/",
                         "role_libelle": "Participant", "jours": 3}

    def test_version_texte_et_version_html(self):
        with self.executer():
            envoi = envoyer("invitation", "sara@ex.tn", self.contexte, "Sujet")
        self.assertTrue(envoi.reussi)
        m = mail.outbox[0]
        self.assertEqual((m.subject, m.to), ("Sujet", ["sara@ex.tn"]))
        self.assertNotIn("<table", m.body)
        self.assertIn("http://testserver/x/", m.body)
        html = self.html(m)
        self.assertIn("<table role=\"presentation\"", html)
        self.assertIn("max-width:600px", html)
        self.assertIn("Évenza · Agence événementielle · Tunis", html)
        self.assertNotIn("<img", html)                                # aucune image obligatoire

    def test_envoi_apres_validation_de_la_transaction(self):
        with self.captureOnCommitCallbacks(execute=False) as rappels:
            envoi = envoyer("invitation", "sara@ex.tn", self.contexte, "Sujet")
        self.assertEqual(mail.outbox, [])
        self.assertIsNone(envoi.reussi)
        self.assertEqual(len(rappels), 1)

    def test_echec_journalise_sans_exception(self):
        with mock.patch("django.core.mail.EmailMultiAlternatives.send", side_effect=OSError("SMTP en panne")), \
                self.assertLogs("utilisateurs.emails", "ERROR") as journal, self.executer():
            envoi = envoyer("invitation", "sara@ex.tn", self.contexte, "Sujet")
        self.assertFalse(envoi.reussi)
        self.assertIn("invitation", journal.output[0])
        self.assertNotIn("sara@ex.tn", "".join(journal.output))      # pas d'adresse dans le journal

    def test_sans_destinataire(self):
        with self.assertLogs("utilisateurs.emails", "WARNING"), self.executer():
            self.assertFalse(envoyer("invitation", "", self.contexte, "Sujet").reussi)
        self.assertEqual(mail.outbox, [])

    def test_mot_de_passe_oublie_texte_et_html(self):
        Utilisateur.objects.filter(pk=self.compte.pk).update(password="!")   # sans importance : on fixe un mot
        self.compte.set_password(MDP)
        self.compte.save()
        from django.urls import reverse
        self.client.post(reverse("utilisateurs:password_reset"), {"email": "sara@ex.tn"})
        m = mail.outbox[0]
        self.assertIn("/mot-de-passe/", m.body)
        self.assertIn("Choisir un mot de passe", self.html(m))


# ===================================================================== Partie 1 : bienvenue et décision sur la fiche
def inscription(role, **kw):
    d = {"role": role, "first_name": "Sara", "last_name": "Ben Ali", "username": "sara", "email": "sara@ex.tn",
         "telephone": "", "password1": "Tres-Secret-42", "password2": "Tres-Secret-42", "cgu": "on",
         "fiche-nom": "Saveurs de Sara", "fiche-telephone": "+216 98 765 432", "fiche-email": ""}
    d.update(kw)
    return d


class BienvenueTests(EmailsTestMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        from prestataires.models import Service
        cls.service = Service.objects.create(nom="Traiteur", type="TRAITEUR")

    def inscrire(self, role, **kw):
        from django.urls import reverse
        d = inscription(role, **kw)
        if role == "PRESTATAIRE":
            d["fiche-services"] = [self.service.pk]
        with self.executer():
            r = self.client.post(reverse("utilisateurs:register"), d)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        return mail.outbox[0]

    def test_participant(self):
        m = self.inscrire("PARTICIPANT")
        self.assertEqual((m.subject, m.to), ("Bienvenue chez Évenza, Sara", ["sara@ex.tn"]))
        self.assertIn("http://testserver/evenements/", m.body)
        html = self.html(m)
        for texte in ("Découvrez le programme", "Réservez vos billets", "Présentez votre QR code",
                      "Voir les événements", 'href="http://testserver/evenements/"'):
            self.assertIn(texte, html)

    def test_client(self):
        from django.urls import reverse
        m = self.inscrire("CLIENT")
        self.assertEqual(m.subject, "Bienvenue chez Évenza : confiez-nous votre événement")
        lien = "http://testserver" + reverse("evenements:demande_creer")
        self.assertIn(lien, m.body)
        html = self.html(m)
        for texte in ("Décrivez votre projet", "Recevez votre devis", "Suivez chaque étape",
                      "Faire ma première demande", f'href="{lien}"'):
            self.assertIn(texte, html)

    def test_prestataire(self):
        from django.urls import reverse
        m = self.inscrire("PRESTATAIRE")
        self.assertEqual(m.subject, "Bienvenue chez Évenza : votre fiche est en cours de validation")
        lien = "http://testserver" + reverse("prestataires:ma_fiche")
        html = self.html(m)
        for texte in ("Complétez votre fiche", "Recevez des demandes", "Confirmez en un clic", "Compléter ma fiche",
                      "En attente de validation", "Nous vous écrirons dès que votre fiche sera approuvée.",
                      f'href="{lien}"'):
            self.assertIn(texte, html)
        self.assertIn("Nous vous écrirons dès que votre fiche sera approuvée.", m.body)

    def test_sans_prenom_l_identifiant(self):
        from .notifications import envoyer_bienvenue
        compte = Utilisateur.objects.create_user("sami.k", "sami@ex.tn", MDP, role="PARTICIPANT")
        with self.executer():
            envoyer_bienvenue(None, compte)                     # sans requête : pas de lien, pas d'erreur
        self.assertEqual(mail.outbox[0].subject, "Bienvenue chez Évenza, sami.k")
        self.assertNotIn("<a href", self.html(mail.outbox[0]).split("ÉVENZA", 1)[1].split("L'équipe")[0])

    def test_inscription_refusee_aucun_email(self):
        from django.urls import reverse
        with self.executer():
            self.client.post(reverse("utilisateurs:register"), inscription("PARTICIPANT", password2="autre"))
        self.assertEqual(mail.outbox, [])


class DecisionFicheTests(EmailsTestMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        from prestataires.models import Prestataire
        cls.admin = Utilisateur.objects.create_user("chef", "chef@ex.tn", MDP, role="ADMIN")
        cls.compte = Utilisateur.objects.create_user("amel", "amel@ex.tn", MDP, role="PRESTATAIRE",
                                                     first_name="Amel")
        attente = Prestataire.Validation.EN_ATTENTE
        cls.fiche = Prestataire.objects.create(nom="Saveurs d'Amel", compte=cls.compte, statut_validation=attente)
        cls.orpheline = Prestataire.objects.create(nom="Son Pro", statut_validation=attente)   # sans compte

    def setUp(self):
        self.client.force_login(self.admin)

    def decider(self, fiche, decision, **donnees):
        from django.urls import reverse
        with self.executer():
            self.client.post(reverse(f"prestataires:{decision}", args=[fiche.pk]), donnees)

    def test_approbation(self):
        from django.urls import reverse
        self.decider(self.fiche, "approuver")
        m = mail.outbox[0]
        self.assertEqual((m.subject, m.to), ("Évenza : votre fiche est approuvée", ["amel@ex.tn"]))
        self.assertIn("http://testserver" + reverse("prestataires:ma_fiche"), m.body)
        self.assertIn("Félicitations", self.html(m))

    def test_refus_avec_motif_et_lien_pour_corriger(self):
        from django.urls import reverse
        self.decider(self.fiche, "refuser", motif="Photos manquantes")
        m = mail.outbox[0]
        self.assertEqual(m.subject, "Évenza : votre fiche n'a pas été retenue")
        self.assertIn("Motif : Photos manquantes", m.body)
        self.assertIn("Photos manquantes", self.html(m))
        self.assertIn("http://testserver" + reverse("prestataires:ma_fiche_modifier"), m.body)

    def test_fiche_sans_compte_rien(self):
        self.decider(self.orpheline, "approuver")
        self.assertEqual(mail.outbox, [])

    def test_action_groupee_de_l_admin_django(self):
        from django.urls import reverse
        self.admin.is_staff = self.admin.is_superuser = True
        self.admin.save()
        self.client.force_login(self.admin)
        with self.executer():
            self.client.post(reverse("admin:prestataires_prestataire_changelist"),
                             {"action": "approuver", "_selected_action": [self.fiche.pk, self.orpheline.pk]})
        self.assertEqual([m.to for m in mail.outbox], [["amel@ex.tn"]])


# ===================================================================== Partie 2 : invitation des comptes créés par l'admin
class InvitationCompteTests(EmailsTestMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Utilisateur.objects.create_user("chef", "chef@ex.tn", MDP, role="ADMIN")
        cls.orga = Utilisateur.objects.create_user("orga", "orga@ex.tn", MDP, role="ORGANISATEUR")
        cls.actif = Utilisateur.objects.create_user("sara", "sara@ex.tn", MDP, role="PARTICIPANT")
        cls.invite = Utilisateur.objects.create_user("nour", "nour@ex.tn", None, role="CLIENT")   # pas activé
        cls.root = Utilisateur.objects.create_superuser("root", "root@ex.tn", MDP)

    def setUp(self):
        self.client.force_login(self.admin)

    def creer(self, **kw):
        from django.urls import reverse
        d = {"username": "karim", "first_name": "Karim", "last_name": "B", "email": "karim@ex.tn",
             "telephone": "", "role": "ORGANISATEUR", **kw}
        with self.executer():
            return self.client.post(reverse("utilisateurs:utilisateur_creer"), d)

    def test_formulaire_sans_mot_de_passe(self):
        from django.urls import reverse
        r = self.client.get(reverse("utilisateurs:utilisateur_creer"))
        self.assertNotContains(r, 'name="password1"')
        self.assertNotContains(r, 'name="password2"')
        self.assertNotContains(r, 'value="PRESTATAIRE"')                      # règle inchangée

    def test_creation_mot_de_passe_inutilisable_et_invitation(self):
        import re
        from django.urls import reverse
        r = self.creer()
        u = Utilisateur.objects.get(username="karim.b")         # Tâche 20 : généré depuis « Karim B »
        self.assertRedirects(r, reverse("utilisateurs:utilisateur_detail", args=[u.pk]), fetch_redirect_response=False)
        self.assertFalse(u.has_usable_password())
        self.assertTrue(u.is_active)
        m = mail.outbox[0]
        self.assertEqual((m.subject, m.to), ("Évenza : activez votre compte", ["karim@ex.tn"]))
        self.assertIn("L'équipe Évenza vous a créé un compte organisateur. Il ne vous reste qu'à choisir votre "
                      "mot de passe.", m.body)
        # Tâche 25 : validité propre aux invitations (EVENZA_INVITATION_VALIDITE_JOURS, 14 par défaut)
        self.assertIn("Ce lien est personnel et expire dans 14 jours. Si vous n'attendiez pas cette invitation, "
                      "ignorez simplement cet e-mail.", m.body)
        self.assertIn("Choisir mon mot de passe", self.html(m))
        # le lien permet de choisir le mot de passe
        lien = re.search(r"http://testserver(/\S+)", m.body).group(1)
        self.client.logout()
        r = self.client.get(lien, follow=True)
        r = self.client.post(r.redirect_chain[-1][0], {"new_password1": "Lune-Orage-71", "new_password2": "Lune-Orage-71"})
        self.assertRedirects(r, reverse("utilisateurs:password_reset_complete"), fetch_redirect_response=False)
        self.assertTrue(self.client.login(username="karim.b", password="Lune-Orage-71"))

    def test_mot_de_passe_force_en_post_ignore(self):
        self.creer(password1="Tres-Secret-42", password2="Tres-Secret-42", password="x", is_superuser="on",
                   is_staff="on")
        u = Utilisateur.objects.get(email="karim@ex.tn")
        self.assertFalse(u.has_usable_password())
        self.assertFalse(u.check_password("Tres-Secret-42"))
        self.assertFalse(u.is_staff or u.is_superuser)

    def test_email_obligatoire(self):
        r = self.creer(email="")
        self.assertEqual(r.status_code, 200)
        self.assertIn("email", r.context["form"].errors)
        self.assertFalse(Utilisateur.objects.filter(first_name="Karim").exists())

    def test_echec_d_envoi_le_compte_reste_cree(self):
        """Sous TestCase l'envoi est différé après la réponse : on simule l'Envoi en échec que la vue reçoit."""
        from django.contrib.messages import get_messages
        from django.urls import reverse
        from . import views
        with mock.patch.object(views, "envoyer_invitation") as faux:
            faux.return_value.echoue = True
            r = self.client.post(reverse("utilisateurs:utilisateur_creer"),
                                 {"username": "karim", "first_name": "Karim", "last_name": "B",
                                  "email": "karim@ex.tn", "role": "CLIENT"})
        self.assertTrue(Utilisateur.objects.filter(email="karim@ex.tn").exists())
        self.assertIn("Le compte est créé, mais l'invitation n'a pas pu être envoyée : utilisez « Renvoyer "
                      "l'invitation ».", [str(m) for m in get_messages(r.wsgi_request)])

    # ---------------------------------------------------------------- renvoyer / réinitialiser
    def url(self, nom, compte):
        from django.urls import reverse
        return reverse(f"utilisateurs:utilisateur_{nom}", args=[compte.pk])

    def test_renvoyer_seulement_pour_un_compte_non_active(self):
        from django.urls import reverse
        fiche = reverse("utilisateurs:utilisateur_detail", args=[self.invite.pk])
        self.assertContains(self.client.get(fiche), self.url("renvoyer_invitation", self.invite))
        self.assertContains(self.client.get(reverse("utilisateurs:utilisateur_panneau", args=[self.invite.pk])),
                            "Renvoyer l'invitation")
        r = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.actif.pk]))
        self.assertNotContains(r, self.url("renvoyer_invitation", self.actif))
        with self.executer():
            r = self.client.post(self.url("renvoyer_invitation", self.invite))
        self.assertRedirects(r, fiche, fetch_redirect_response=False)
        self.assertEqual(mail.outbox[0].to, ["nour@ex.tn"])
        self.assertEqual(self.client.post(self.url("renvoyer_invitation", self.actif)).status_code, 403)

    def test_lien_de_reinitialisation_seulement_compte_gerable_active(self):
        from django.urls import reverse
        r = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.actif.pk]))
        self.assertContains(r, self.url("lien_reinitialisation", self.actif))
        with self.executer():
            r = self.client.post(self.url("lien_reinitialisation", self.actif))
        m = mail.outbox[0]
        self.assertEqual((m.subject, m.to), ("Réinitialisation de votre mot de passe Évenza", ["sara@ex.tn"]))
        self.assertIn("L'agence Évenza vous envoie un lien", m.body)
        suivie = self.client.get(r.url)
        self.assertNotContains(suivie, "/comptes/mot-de-passe/M")             # l'admin ne voit jamais le lien
        self.assertNotIn("mot-de-passe/", "".join(str(x) for x in suivie.context["messages"]))
        # compte non activé, compte protégé : refusé
        self.assertEqual(self.client.post(self.url("lien_reinitialisation", self.invite)).status_code, 403)
        self.assertEqual(self.client.post(self.url("lien_reinitialisation", self.root)).status_code, 403)
        self.assertNotContains(self.client.get(reverse("utilisateurs:utilisateur_detail", args=[self.root.pk])),
                               self.url("lien_reinitialisation", self.root))

    def test_403_aux_non_administrateurs(self):
        self.client.force_login(self.orga)
        for nom, compte in (("renvoyer_invitation", self.invite), ("lien_reinitialisation", self.actif)):
            with self.executer():
                self.assertEqual(self.client.post(self.url(nom, compte)).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.post(self.url("renvoyer_invitation", self.invite)).status_code, 302)  # connexion
        self.assertEqual(mail.outbox, [])

    def test_get_refuse(self):
        self.assertEqual(self.client.get(self.url("renvoyer_invitation", self.invite)).status_code, 405)


# ===================================================================== Partie 3 : alertes de sécurité
class AlertesSecuriteTests(EmailsTestMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.sara = Utilisateur.objects.create_user("sara", "sara@ex.tn", MDP, role="PARTICIPANT", first_name="Sara")

    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def test_mot_de_passe_modifie_depuis_le_profil(self):
        from django.urls import reverse
        self.client.force_login(self.sara)
        with self.executer():
            self.client.post(reverse("utilisateurs:password_change"),
                             {"old_password": MDP, "new_password1": "Lune-Orage-71", "new_password2": "Lune-Orage-71"})
        m = mail.outbox[0]
        self.assertEqual((m.subject, m.to), ("Évenza : votre mot de passe a été modifié", ["sara@ex.tn"]))
        self.assertIn("(heure de Tunis)", m.body)
        self.assertIn("Si vous n'êtes pas à l'origine de ce changement, réinitialisez votre mot de passe "
                      "immédiatement", m.body)
        self.assertIn("http://testserver" + reverse("utilisateurs:password_reset"), m.body)

    def test_heure_en_fuseau_de_tunis(self):
        from datetime import datetime, timezone as tz
        from unittest import mock as m
        from django.utils import timezone
        fixe = datetime(2026, 7, 1, 10, 30, tzinfo=tz.utc)                 # 11 h 30 à Tunis (UTC+1)
        with m.patch.object(timezone, "now", return_value=fixe), self.executer():
            from .notifications import envoyer_alerte_mot_de_passe
            envoyer_alerte_mot_de_passe(None, self.sara)
        self.assertIn("1 juillet 2026 à 11:30", mail.outbox[0].body)

    def test_mot_de_passe_modifie_apres_mot_de_passe_oublie(self):
        import re
        from django.urls import reverse
        self.client.post(reverse("utilisateurs:password_reset"), {"email": "sara@ex.tn"})
        lien = re.search(r"http://testserver(/\S+)", mail.outbox[0].body).group(1)
        r = self.client.get(lien, follow=True)
        with self.executer():
            self.client.post(r.redirect_chain[-1][0], {"new_password1": "Lune-Orage-71",
                                                       "new_password2": "Lune-Orage-71"})
        self.assertEqual([m.subject for m in mail.outbox[1:]], ["Évenza : votre mot de passe a été modifié"])

    def test_pas_d_alerte_a_l_activation_d_une_invitation(self):
        import re
        from django.urls import reverse
        from .invitations import lien_activation
        invite = Utilisateur.objects.create_user("nour", "nour@ex.tn", None, role="CLIENT")
        requete = self.client.get("/").wsgi_request
        chemin = re.search(r"http://testserver(/\S+)", lien_activation(requete, invite)).group(1)
        r = self.client.get(chemin, follow=True)
        with self.executer():
            self.client.post(r.redirect_chain[-1][0], {"new_password1": "Lune-Orage-71",
                                                       "new_password2": "Lune-Orage-71"})
        invite.refresh_from_db()
        self.assertTrue(invite.has_usable_password())
        self.assertEqual(mail.outbox, [])

    # ---------------------------------------------------------------- blocage
    def echouer(self, identifiant, fois):
        from django.urls import reverse
        reponses = []
        with self.executer():
            for _ in range(fois):
                reponses.append(self.client.post(reverse("utilisateurs:login"),
                                                 {"username": identifiant, "password": "mauvais"}))
        return reponses

    def test_un_seul_email_de_blocage_par_periode(self):
        from .securite import DUREE_BLOCAGE, MAX_ECHECS_COMPTE
        self.echouer("sara", MAX_ECHECS_COMPTE + 3)
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual((m.subject, m.to), ("Évenza : connexion temporairement bloquée", ["sara@ex.tn"]))
        self.assertIn(f"{DUREE_BLOCAGE // 60} minutes", m.body)
        self.assertIn("/mot-de-passe/oublie/", m.body)
        self.assertNotIn("127.0.0.1", m.body + self.html(m))                   # aucune adresse IP

    def test_par_email_aussi(self):
        from .securite import MAX_ECHECS_COMPTE
        self.echouer("SARA@ex.tn", MAX_ECHECS_COMPTE)
        self.assertEqual(len(mail.outbox), 1)

    def test_identifiant_inconnu_aucun_email_et_meme_reponse(self):
        from .securite import MAX_ECHECS_COMPTE
        connu = self.echouer("sara", MAX_ECHECS_COMPTE + 1)
        from django.core.cache import cache
        cache.clear()
        inconnu = self.echouer("fantome", MAX_ECHECS_COMPTE + 1)
        self.assertEqual(len(mail.outbox), 1)                                     # seulement pour « sara »
        self.assertEqual([r.status_code for r in connu], [r.status_code for r in inconnu])
        nettoyer = lambda r: r.content.decode().replace("sara", "X").replace("fantome", "X")
        import re
        sans_jeton = lambda t: re.sub(r'name="csrfmiddlewaretoken" value="[^"]+"', "", t)
        self.assertEqual(sans_jeton(nettoyer(connu[-2])), sans_jeton(nettoyer(inconnu[-2])))
        self.assertEqual(sans_jeton(nettoyer(connu[-1])), sans_jeton(nettoyer(inconnu[-1])))


class GabaritsEmailsTests(TestCase):
    def test_chaque_email_a_ses_deux_versions_et_aucune_image(self):
        from django.conf import settings
        dossier = settings.BASE_DIR / "templates" / "emails"
        modeles = {f.stem for f in dossier.iterdir()
                   if f.suffix in (".txt", ".html") and not f.name.startswith(("_", "base"))}
        self.assertEqual(modeles, {"invitation", "reinitialisation", "bienvenue", "fiche_approuvee", "fiche_refusee",
                                   "alerte_mot_de_passe", "alerte_blocage", "compte_supprime",
                                   "nouvel_appareil",                       # Tâche 16 : clé d'accès ajoutée
                                   # Tâche 17 : code à 6 chiffres, lien magique (et son refus sans lien)
                                   "code_verification", "lien_connexion", "lien_connexion_refuse",
                                   "acces_modifies",                        # Tâche 22 : droit accordé ou retiré
                                   "preavis_inactivite", "desactivation_inactivite"})   # Tâche 25
        for m in modeles:
            self.assertTrue((dossier / f"{m}.txt").exists(), m)
            self.assertTrue((dossier / f"{m}.html").exists(), m)
            self.assertNotIn("<img", (dossier / f"{m}.html").read_text(encoding="utf-8"))
        base = (dossier / "base.html").read_text(encoding="utf-8")
        self.assertIn('lang="fr"', base)
        self.assertIn('aria-hidden="true"', base)                     # monogramme décoratif
