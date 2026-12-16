"""Tâche 14, partie 5 : « Supprimer mon compte » avec anonymisation."""
from datetime import date, timedelta

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.permissions import peut_gerer_compte
from evenements.models import Categorie, DemandeEvenement, Evenement, Lieu
from participants.models import Inscription
from prestataires.models import Prestataire

from .anonymisation import anonymiser
from .models import JournalAction, Utilisateur

MDP = "Mdp-12345!"
URL = reverse("utilisateurs:supprimer_mon_compte")


def image_png():
    import io
    from PIL import Image
    tampon = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(tampon, "PNG")
    return SimpleUploadedFile("photo.png", tampon.getvalue(), content_type="image/png")


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        mk = Utilisateur.objects.create_user
        cls.chef = mk("chef", "chef@ex.tn", MDP, role="ADMIN")
        cls.orga = mk("orga", "orga@ex.tn", MDP, role="ORGANISATEUR")
        cls.sara = mk("sara", "Sara@Ex.tn", MDP, role="PARTICIPANT", first_name="Sara", last_name="Zitouni",
                      telephone="22123456")
        cls.lieu = Lieu.objects.create(nom="L", adresse="a", ville="Tunis", capacite=50)
        cls.cat = Categorie.objects.create(nom="Gala")

    def evenement(self, titre, jours, organisateur=None, capacite=10, statut=Evenement.Statut.PUBLIE):
        d = timezone.now() + timedelta(days=jours)
        return Evenement.objects.create(titre=titre, categorie=self.cat, lieu=self.lieu,
                                        organisateur=organisateur or self.orga, date_debut=d,
                                        date_fin=d + timedelta(hours=2), capacite=capacite, statut=statut)

    def supprimer(self, compte, mdp=MDP):
        self.client.force_login(compte)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(URL, {"mot_de_passe": mdp})


class PageEtMotDePasseTests(Base):
    def test_section_dans_le_profil(self):
        self.client.force_login(self.sara)
        r = self.client.get(reverse("utilisateurs:profil"))
        self.assertContains(r, "Supprimer mon compte")
        self.assertContains(r, f'class="btn danger-outline" href="{URL}"')

    def test_page_de_confirmation(self):
        self.client.force_login(self.sara)
        r = self.client.get(URL)
        for texte in ("Ce qui sera supprimé", "Ce qui sera conservé, de façon anonyme", "Ce qui sera annulé",
                      'name="mot_de_passe"'):
            self.assertContains(r, texte)

    def test_connexion_requise(self):
        r = self.client.post(URL, {"mot_de_passe": MDP})
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("utilisateurs:login"), r.url)

    def test_mot_de_passe_obligatoire_et_verifie(self):
        for mdp in ("", "mauvais"):
            r = self.supprimer(self.sara, mdp)
            self.assertEqual(r.status_code, 200)
            self.assertIn("mot_de_passe", r.context["form"].errors)
        self.sara.refresh_from_db()
        self.assertEqual(self.sara.username, "sara")
        self.assertEqual(mail.outbox, [])


class RefusTests(Base):
    def assert_refus(self, compte, debut_message):
        r = self.supprimer(compte)
        self.assertRedirects(r, URL, fetch_redirect_response=False)
        msgs = [str(m) for m in r.wsgi_request._messages]
        self.assertTrue(any(m.startswith(debut_message) for m in msgs), msgs)
        compte.refresh_from_db()
        self.assertTrue(compte.is_active)
        self.assertFalse(compte.est_anonymise)
        self.assertEqual(mail.outbox, [])
        from django.utils.html import escape
        self.assertContains(self.client.get(URL), escape(debut_message[:40]))   # la page l'annonce aussi

    def test_dernier_administrateur(self):
        self.assert_refus(self.chef, "Impossible : vous êtes le dernier administrateur actif")

    def test_organisateur_avec_evenements_a_venir(self):
        self.evenement("Gala", 10)
        self.evenement("Annulé", 12, statut=Evenement.Statut.ANNULE)       # ne compte pas
        self.assert_refus(self.orga, "Vous organisez 1 événement à venir. Demandez à l'agence de les réattribuer "
                                     "avant de supprimer votre compte")

    def test_client_avec_demande_en_cours(self):
        client = Utilisateur.objects.create_user("cli", "cli@ex.tn", MDP, role="CLIENT")
        for statut in ("SOUMISE", "EN_ETUDE", "DEVIS_PROPOSE", "ACCEPTEE", "EN_ORGANISATION"):
            DemandeEvenement.objects.filter(client=client).delete()
            DemandeEvenement.objects.create(client=client, titre="Mariage", description="x", statut=statut,
                                            date_souhaitee=date.today() + timedelta(days=60), nb_invites=80)
            mail.outbox.clear()
            self.assert_refus(client, "Vous avez une demande d'organisation en cours. Annulez votre demande ou "
                                      "contactez l'agence")

    def test_demande_terminee_ne_bloque_pas(self):
        client = Utilisateur.objects.create_user("cli", "cli@ex.tn", MDP, role="CLIENT")
        DemandeEvenement.objects.create(client=client, titre="Mariage", description="x", statut="ANNULEE",
                                        date_souhaitee=date.today() + timedelta(days=60), nb_invites=80)
        self.supprimer(client)
        client.refresh_from_db()
        self.assertTrue(client.est_anonymise)
        self.assertEqual(DemandeEvenement.objects.filter(client=client).count(), 1)   # conservée


@override_settings(MEDIA_ROOT=__import__("tempfile").mkdtemp())
class AnonymisationTests(Base):
    def test_anonymisation_complete(self):
        from django.core.files.storage import default_storage
        self.sara.photo = image_png()
        self.sara.save()
        photo = self.sara.photo.name
        self.assertTrue(default_storage.exists(photo))
        passe, futur = self.evenement("Passé", 5), self.evenement("Futur", 20, capacite=1)
        ancien = Inscription.objects.create(evenement=passe, participant=self.sara)
        billet = Inscription.objects.create(evenement=futur, participant=self.sara)
        attente = Inscription.objects.create(evenement=futur, participant=self.orga,
                                             statut=Inscription.Statut.ATTENTE)       # événement complet
        self.assertEqual(attente.statut, Inscription.Statut.ATTENTE)
        Evenement.objects.filter(pk=passe.pk).update(date_debut=timezone.now() - timedelta(days=3),
                                                     date_fin=timezone.now() - timedelta(days=3, hours=-2))

        r = self.supprimer(self.sara)
        self.assertRedirects(r, reverse("core:home"), fetch_redirect_response=False)
        compte = Utilisateur.objects.get(pk=self.sara.pk)                    # la ligne reste
        pk = compte.pk
        # plus de données personnelles
        self.assertEqual((compte.username, compte.first_name, compte.last_name, compte.email, compte.telephone),
                         (f"supprime-{pk}", "Utilisateur", "supprimé", f"supprime-{pk}@evenza.invalid", ""))
        self.assertEqual(str(compte), "Utilisateur supprimé")
        self.assertFalse(compte.photo)
        self.assertFalse(default_storage.exists(photo))                       # fichier effacé du disque
        self.assertFalse(compte.is_active or compte.has_usable_password())
        self.assertTrue(compte.est_anonymise)
        # plus de connexion possible (session fermée, ni identifiant ni mot de passe)
        self.assertNotIn("_auth_user_id", self.client.session)
        for identifiant in ("sara", "Sara@Ex.tn", f"supprime-{pk}"):
            self.assertFalse(self.client.login(username=identifiant, password=MDP))
        # billets futurs annulés, liste d'attente promue ; réservations passées conservées
        billet.refresh_from_db(); attente.refresh_from_db(); ancien.refresh_from_db()
        self.assertEqual(billet.statut, Inscription.Statut.ANNULEE)
        self.assertEqual(attente.statut, Inscription.Statut.CONFIRMEE)
        self.assertEqual(ancien.statut, Inscription.Statut.CONFIRMEE)
        # e-mail à l'ancienne adresse
        # (l'autre e-mail est la notification normale de promotion, envoyée à la personne en liste d'attente)
        adieu = [m for m in mail.outbox if m.subject == "Votre compte Évenza a été supprimé"]
        self.assertEqual(len(adieu), 1)
        m = adieu[0]
        self.assertEqual(m.to, ["Sara@ex.tn"])
        self.assertEqual(sorted(x for m_ in mail.outbox for x in m_.to), ["Sara@ex.tn", "orga@ex.tn"])
        self.assertIn("Bonjour Sara", m.body)
        # journal : entrée ANONYMISATION, sans l'ancien nom
        e = JournalAction.objects.get(action=JournalAction.Action.ANONYMISATION)
        self.assertEqual((e.acteur_id, e.cible_id, e.cible_libelle), (pk, pk, "Utilisateur supprimé"))
        self.assertFalse(JournalAction.objects.filter(cible_libelle__icontains="Zitouni").exists())

    def test_fiche_prestataire_detachee(self):
        presta = Utilisateur.objects.create_user("amel", "amel@ex.tn", MDP, role="PRESTATAIRE")
        fiche = Prestataire.objects.create(nom="Saveurs d'Amel", compte=presta)
        self.supprimer(presta)
        fiche.refresh_from_db()
        self.assertIsNone(fiche.compte_id)
        self.assertTrue(Prestataire.objects.filter(pk=fiche.pk).exists())        # la fiche reste au catalogue

    def test_deuxieme_demande_impossible(self):
        self.supprimer(self.sara)
        compte = Utilisateur.objects.get(pk=self.sara.pk)
        self.assertEqual(anonymiser(compte), "Ce compte est déjà supprimé.")
        self.client.force_login(compte)                                          # compte désactivé : session refusée
        r = self.client.post(URL, {"mot_de_passe": MDP})
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("utilisateurs:login"), r.url)
        self.assertEqual(JournalAction.objects.filter(action=JournalAction.Action.ANONYMISATION).count(), 1)

    def test_administration_utilisateur_supprime_sans_action(self):
        self.supprimer(self.sara)
        compte = Utilisateur.objects.get(pk=self.sara.pk)
        self.assertFalse(peut_gerer_compte(self.chef, compte))
        root = Utilisateur.objects.create_superuser("root", "root@ex.tn", MDP)
        self.assertFalse(peut_gerer_compte(root, compte))
        self.client.force_login(self.chef)
        r = self.client.get(reverse("utilisateurs:utilisateur_detail", args=[compte.pk]))
        self.assertContains(r, "Utilisateur supprimé")
        self.assertNotContains(r, reverse("utilisateurs:utilisateur_modifier", args=[compte.pk]))
        self.assertNotContains(r, reverse("utilisateurs:utilisateur_supprimer", args=[compte.pk]))
        r = self.client.get(reverse("utilisateurs:utilisateur_panneau", args=[compte.pk]))
        self.assertContains(r, "Utilisateur supprimé : compte anonymisé")
        for nom in ("utilisateur_modifier", "utilisateur_reactiver", "utilisateur_supprimer"):
            self.assertEqual(self.client.post(reverse(f"utilisateurs:{nom}", args=[compte.pk])).status_code, 403)
        compte.refresh_from_db()
        self.assertFalse(compte.is_active)
