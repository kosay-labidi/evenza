"""Tâche 10 : compte prestataire ⇔ fiche prestataire.

Inscription publique d'un prestataire (compte + fiche EN_ATTENTE), invitation par l'agence d'une fiche
sans compte, aucun compte prestataire sans fiche, « Ma fiche » modifiable, compteurs de la vue d'ensemble
et ordre de l'espace personnel (« Mon profil » en dernier).
"""
import re
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import SESSION_KEY
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from evenements.models import Categorie, DemandeEvenement, Evenement, Lieu
from utilisateurs.models import Utilisateur
from utilisateurs.securite import MSG_PRESTATAIRE_SANS_FICHE

from .forms import ReservationForm
from .models import Prestataire, Reservation, Service

MDP = "Mdp-12345!"
V = Prestataire.Validation


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        mk = Utilisateur.objects.create_user
        cls.admin = mk("admin", "admin@ex.tn", MDP, role="ADMIN")
        cls.orga = mk("orga", "orga@ex.tn", MDP, role="ORGANISATEUR")
        cls.client_ = mk("client", "client@ex.tn", MDP, role="CLIENT")
        cls.part = mk("part", "part@ex.tn", MDP, role="PARTICIPANT")
        cls.traiteur = Service.objects.create(nom="Traiteur", type="TRAITEUR")
        cls.son = Service.objects.create(nom="Sonorisation", type="SON")

    def fiche(self, nom="Délices", compte=None, statut=V.APPROUVE, telephone="22 111 111", **kw):
        f = Prestataire.objects.create(nom=nom, compte=compte, statut_validation=statut, telephone=telephone, **kw)
        f.services.add(self.traiteur)
        return f

    def presta(self, username="presta", **kw):
        compte = Utilisateur.objects.create_user(username, f"{username}@ex.tn", MDP, role="PRESTATAIRE")
        return compte, self.fiche(compte=compte, **kw)


# ======================================================================= A. inscription publique
def donnees_inscription(**kw):
    d = {"role": "PRESTATAIRE", "first_name": "Amel", "last_name": "Trabelsi", "username": "amel",
         "email": "amel@ex.tn", "telephone": "", "password1": "Tres-Secret-42", "password2": "Tres-Secret-42",
         "cgu": "on", "fiche-nom": "Saveurs d'Amel", "fiche-telephone": "+216 98 765 432", "fiche-email": ""}
    d.update(kw)
    return d


class InscriptionPrestataireTests(Base):
    url = reverse("utilisateurs:register")

    def poster(self, **kw):
        d = donnees_inscription(**kw)
        d.setdefault("fiche-services", [self.traiteur.pk, self.son.pk])
        return self.client.post(self.url, {k: v for k, v in d.items() if v is not None})

    def test_carte_prestataire_et_etape_entreprise(self):
        r = self.client.get(self.url)
        self.assertContains(r, 'value="PRESTATAIRE"')
        self.assertContains(r, "Je propose mes services (traiteur, son, lumière, photo…) aux événements de l&#x27;agence.")
        self.assertContains(r, 'name="fiche-nom"')
        self.assertContains(r, 'name="fiche-services"')

    def test_inscription_valide_cree_compte_et_fiche_en_attente(self):
        r = self.poster()
        self.assertRedirects(r, reverse("core:dashboard"), fetch_redirect_response=False)
        u = Utilisateur.objects.get(username="amel.trabelsi")   # Tâche 20 : généré depuis « Amel Trabelsi »
        self.assertEqual(u.role, "PRESTATAIRE")
        self.assertEqual(int(self.client.session[SESSION_KEY]), u.pk)          # connecté
        f = Prestataire.objects.get(compte=u)
        self.assertEqual((f.nom, f.statut_validation, f.cree_par), ("Saveurs d'Amel", V.EN_ATTENTE, u))
        self.assertEqual(f.telephone, "98 765 432")
        self.assertEqual(f.email, "amel@ex.tn")                                  # e-mail du compte repris
        self.assertEqual(set(f.services.all()), {self.traiteur, self.son})
        r = self.client.get(reverse("core:dashboard"))
        self.assertContains(r, "Votre compte est créé. Votre fiche est en attente de validation par l&#x27;agence")
        self.assertContains(r, "data-bandeau-fiche")
        # visible par l'admin dans « Prestataires à valider », absente du formulaire de réservation
        self.client.force_login(self.admin)
        self.assertIn(f, self.client.get(reverse("prestataires:a_valider")).context["prestataires"])
        self.assertNotIn(f, ReservationForm().fields["prestataire"].queryset)

    def test_fiche_invalide_aucun_compte_cree(self):
        for cas in ({"fiche-nom": ""}, {"fiche-services": []}, {"fiche-telephone": ""}, {"fiche-telephone": "123"}):
            with self.subTest(cas=cas):
                r = self.poster(**cas)
                self.assertEqual(r.status_code, 200)
                self.assertTrue(r.context["fiche_form"].errors)
                self.assertFalse(Utilisateur.objects.filter(email="amel@ex.tn").exists())
                self.assertFalse(Prestataire.objects.filter(nom="Saveurs d'Amel").exists())
                self.assertNotIn(SESSION_KEY, self.client.session)

    def test_compte_invalide_aucune_fiche_creee(self):
        r = self.poster(password2="autre")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Prestataire.objects.filter(nom="Saveurs d'Amel").exists())

    def test_participant_et_client_sans_fiche(self):
        for i, role in enumerate(("PARTICIPANT", "CLIENT")):
            self.client.logout()
            r = self.poster(role=role, username=f"u{i}", email=f"u{i}@ex.tn", **{"fiche-nom": "Ignoré"})
            self.assertRedirects(r, reverse("core:dashboard"), fetch_redirect_response=False)
            u = Utilisateur.objects.get(email=f"u{i}@ex.tn")
            self.assertEqual(u.role, role)
            self.assertFalse(Prestataire.objects.filter(compte=u).exists())
        self.assertFalse(Prestataire.objects.filter(nom="Ignoré").exists())

    def test_roles_internes_toujours_refuses(self):
        for role in ("ADMIN", "ORGANISATEUR"):
            r = self.poster(role=role)
            self.assertEqual(r.status_code, 200, role)
            self.assertTrue(r.context["form"].errors.get("role"), role)
        self.assertFalse(Utilisateur.objects.filter(email="amel@ex.tn").exists())
        self.assertFalse(Prestataire.objects.filter(nom="Saveurs d'Amel").exists())


# ======================================================================= B. invitation
class InvitationTests(Base):
    def setUp(self):
        self.f = self.fiche(email="contact@delices.tn")

    def url(self, f=None):
        return reverse("prestataires:inviter", args=[(f or self.f).pk])

    def test_bouton_et_email_prerempli(self):
        self.client.force_login(self.admin)
        r = self.client.get(self.f.get_absolute_url())
        self.assertContains(r, self.url())
        r = self.client.get(self.url())
        self.assertEqual(r.context["form"].initial["email"], "contact@delices.tn")

    def test_invitation_cree_le_compte_et_envoie_un_lien_qui_fonctionne(self):
        self.client.force_login(self.admin)
        with self.captureOnCommitCallbacks(execute=True):           # l'e-mail part après la transaction
            r = self.client.post(self.url(), {"email": "Contact@Delices.tn", "first_name": "Sami", "last_name": "K"})
        self.assertRedirects(r, self.f.get_absolute_url(), fetch_redirect_response=False)
        self.f.refresh_from_db()
        compte = self.f.compte
        self.assertIsNotNone(compte)
        self.assertEqual((compte.role, compte.email, compte.username, compte.is_active),
                         ("PRESTATAIRE", "contact@delices.tn", "sami.k", True))    # Tâche 20 : prénom.nom
        self.assertFalse(compte.has_usable_password())
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual(m.subject, "Évenza : activez votre compte")
        self.assertEqual(m.to, ["contact@delices.tn"])
        lien = re.search(r"http://testserver(/\S+)", m.body).group(1)
        # le lien mène au choix du mot de passe, qui active le compte
        self.client.logout()
        r = self.client.get(lien, follow=True)
        self.assertEqual(r.status_code, 200)
        r = self.client.post(r.redirect_chain[-1][0] if r.redirect_chain else lien,
                             {"new_password1": "Nouveau-Mdp-77", "new_password2": "Nouveau-Mdp-77"})
        self.assertRedirects(r, reverse("utilisateurs:password_reset_complete"), fetch_redirect_response=False)
        compte.refresh_from_db()
        self.assertTrue(compte.check_password("Nouveau-Mdp-77"))
        self.assertTrue(self.client.login(username="sami.k", password="Nouveau-Mdp-77"))

    def test_renvoyer_tant_que_non_active(self):
        self.client.force_login(self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.url(), {"email": "contact@delices.tn"})
        self.f.refresh_from_db()
        url = reverse("prestataires:renvoyer_invitation", args=[self.f.pk])
        self.assertContains(self.client.get(self.f.get_absolute_url()), url)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url)
        self.assertEqual(len(mail.outbox), 2)
        compte = self.f.compte
        compte.set_password("Active-42!")
        compte.save()
        self.assertNotContains(self.client.get(self.f.get_absolute_url()), url)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url)
        self.assertEqual(len(mail.outbox), 2)                                    # plus rien à renvoyer

    def test_email_deja_utilise_refuse(self):
        self.client.force_login(self.admin)
        n = Utilisateur.objects.count()
        r = self.client.post(self.url(), {"email": "CLIENT@ex.tn"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.context["form"].errors["email"])
        self.assertEqual(Utilisateur.objects.count(), n)
        self.f.refresh_from_db()
        self.assertIsNone(self.f.compte)
        self.assertEqual(len(mail.outbox), 0)

    def test_autres_roles_refuses(self):
        for u in (self.orga, self.client_, self.part):
            self.client.force_login(u)
            self.assertEqual(self.client.get(self.url()).status_code, 403, u.role)
            self.assertEqual(self.client.post(self.url(), {"email": "x@ex.tn"}).status_code, 403, u.role)
        compte, _ = self.presta("p1", telephone="22 222 222", nom="Autre")
        self.client.force_login(compte)
        self.assertEqual(self.client.post(self.url(), {"email": "x@ex.tn"}).status_code, 403)
        self.f.refresh_from_db()
        self.assertIsNone(self.f.compte)

    def test_fiche_rattachee_ou_refusee(self):
        _, rattachee = self.presta("p2", nom="Rattachée", telephone="22 333 333")
        refusee = self.fiche("Refusée", statut=V.REFUSE, telephone="22 444 444", motif_refus="Doublon")
        self.client.force_login(self.admin)
        for f in (rattachee, refusee):
            self.assertNotContains(self.client.get(f.get_absolute_url()), self.url(f))
            r = self.client.post(self.url(f), {"email": "nouveau@ex.tn"})
            self.assertRedirects(r, f.get_absolute_url(), fetch_redirect_response=False)
        self.assertFalse(Utilisateur.objects.filter(email="nouveau@ex.tn").exists())
        refusee.refresh_from_db()
        self.assertIsNone(refusee.compte)


# ======================================================================= C. aucun compte orphelin
class ComptesOrphelinsTests(Base):
    def test_creation_admin_sans_role_prestataire(self):
        self.client.force_login(self.admin)
        url = reverse("utilisateurs:utilisateur_creer")
        r = self.client.get(url)
        self.assertNotIn("PRESTATAIRE", [v for v, _ in r.context["form"].fields["role"].choices])
        self.assertContains(r, "Inviter le prestataire")
        r = self.client.post(url, {"username": "force", "email": "force@ex.tn", "role": "PRESTATAIRE",
                                   "is_active": "on", "password1": "Tres-Secret-42", "password2": "Tres-Secret-42"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Utilisateur.objects.filter(email="force@ex.tn").exists())

    def modifier_role(self, compte, role):
        self.client.force_login(self.admin)
        return self.client.post(reverse("utilisateurs:utilisateur_modifier", args=[compte.pk]), {
            "username": compte.username, "email": compte.email, "first_name": "", "last_name": "",
            "telephone": "", "role": role, "confirmer_role": role, "role_initial": compte.role})

    def test_passage_au_role_prestataire_sans_fiche_refuse(self):
        r = self.modifier_role(self.part, "PRESTATAIRE")
        self.assertEqual(r.status_code, 200)
        self.assertIn(MSG_PRESTATAIRE_SANS_FICHE, r.context["form"].errors["role"])
        self.part.refresh_from_db()
        self.assertEqual(self.part.role, "PARTICIPANT")

    def test_quitter_le_role_prestataire_detache_la_fiche(self):
        compte, fiche = self.presta()
        self.client.force_login(self.admin)
        # l'étape de confirmation annonce le détachement
        r = self.client.post(reverse("utilisateurs:utilisateur_modifier", args=[compte.pk]), {
            "username": compte.username, "email": compte.email, "role": "PARTICIPANT"})
        self.assertContains(r, "sera détachée du compte")
        r = self.modifier_role(compte, "PARTICIPANT")
        self.assertRedirects(r, reverse("utilisateurs:utilisateur_detail", args=[compte.pk]),
                             fetch_redirect_response=False)
        fiche.refresh_from_db()
        self.assertIsNone(fiche.compte)
        self.assertTrue(Prestataire.objects.filter(pk=fiche.pk).exists())         # la fiche reste au catalogue
        # revenir prestataire sans fiche : refusé
        compte.refresh_from_db()
        self.assertIn(MSG_PRESTATAIRE_SANS_FICHE, self.modifier_role(compte, "PRESTATAIRE").context["form"].errors["role"])

    def test_suppression_de_fiche_desactive_le_compte(self):
        compte, fiche = self.presta()
        self.client.force_login(self.admin)
        url = reverse("prestataires:supprimer", args=[fiche.pk])
        self.assertContains(self.client.get(url), "Le compte sera désactivé")
        self.client.post(url)
        self.assertFalse(Prestataire.objects.filter(pk=fiche.pk).exists())
        compte.refresh_from_db()
        self.assertFalse(compte.is_active)

    def test_fiche_protegee_rien_ne_change(self):
        compte, fiche = self.presta()
        lieu = Lieu.objects.create(nom="Salle", adresse="a", ville="Tunis", capacite=100)
        d = timezone.now() + timedelta(days=10)
        evt = Evenement.objects.create(titre="Gala", organisateur=self.orga, categorie=Categorie.objects.create(nom="C"),
                                       lieu=lieu, date_debut=d, date_fin=d + timedelta(hours=2), capacite=50)
        Reservation.objects.create(evenement=evt, prestataire=fiche, service=self.traiteur, montant=Decimal("10"))
        self.client.force_login(self.admin)
        self.client.post(reverse("prestataires:supprimer", args=[fiche.pk]))
        self.assertTrue(Prestataire.objects.filter(pk=fiche.pk, compte=compte).exists())
        compte.refresh_from_db()
        self.assertTrue(compte.is_active)

    def test_reactivation_sans_fiche_refusee(self):
        compte, fiche = self.presta()
        self.client.force_login(self.admin)
        self.client.post(reverse("prestataires:supprimer", args=[fiche.pk]))
        compte.refresh_from_db()
        self.assertFalse(compte.is_active)
        self.client.post(reverse("utilisateurs:utilisateur_reactiver", args=[compte.pk]))
        compte.refresh_from_db()
        self.assertFalse(compte.is_active)

    def test_admin_django(self):
        from django.contrib.admin.sites import site
        from django.test import RequestFactory
        requete = RequestFactory().get("/")
        requete.user = self.admin
        modele_admin = site._registry[Utilisateur]
        creation = modele_admin.get_form(requete, None)()                     # formulaire d'ajout de l'admin
        self.assertNotIn("PRESTATAIRE", [v for v, _ in creation.fields["role"].choices])
        form_cls = modele_admin.get_form(requete, self.part)
        data = {"username": "part", "email": "part@ex.tn", "role": "PRESTATAIRE", "is_active": "on",
                "date_joined_0": "2026-01-01", "date_joined_1": "10:00:00"}
        form = form_cls(data, instance=self.part)
        self.assertFalse(form.is_valid())
        self.assertIn(MSG_PRESTATAIRE_SANS_FICHE, form.non_field_errors())
        # fiche : le compte ne se rattache pas à la main dans l'admin
        self.assertIn("compte", site._registry[Prestataire].get_readonly_fields(requete))


# ======================================================================= D. « Ma fiche »
class MaFicheTests(Base):
    url = reverse("prestataires:ma_fiche_modifier")

    def setUp(self):
        self.compte, self.f = self.presta()
        self.client.force_login(self.compte)

    def poster(self, **kw):
        d = {"nom": self.f.nom, "telephone": self.f.telephone, "email": "", "services": [self.traiteur.pk]}
        d.update(kw)
        return self.client.post(self.url, d)

    def test_page_ma_fiche(self):
        r = self.client.get(reverse("prestataires:ma_fiche"))
        self.assertContains(r, "Approuvée")
        self.assertContains(r, self.url)

    def test_modifier_le_telephone_garde_le_statut(self):
        r = self.poster(telephone="98 000 000")
        self.assertRedirects(r, reverse("prestataires:ma_fiche"), fetch_redirect_response=False)
        self.f.refresh_from_db()
        self.assertEqual((self.f.telephone, self.f.statut_validation), ("98 000 000", V.APPROUVE))
        self.assertEqual(self.f.email, "presta@ex.tn")                          # vide → e-mail du compte

    def test_telephone_obligatoire(self):
        r = self.poster(telephone="")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.context["form"].errors["telephone"])

    def test_modifier_les_services_renvoie_en_validation(self):
        self.poster(services=[self.traiteur.pk, self.son.pk])
        self.f.refresh_from_db()
        self.assertEqual(self.f.statut_validation, V.EN_ATTENTE)
        self.assertNotIn(self.f, ReservationForm().fields["prestataire"].queryset)   # plus réservable

    def test_modifier_une_fiche_refusee_la_renvoie_en_validation(self):
        self.f.refuser(self.admin, "Photo floue")
        self.assertContains(self.client.get(reverse("prestataires:ma_fiche")), "Photo floue")
        self.poster(nom="Délices de Carthage")
        self.f.refresh_from_db()
        self.assertEqual((self.f.statut_validation, self.f.motif_refus), (V.EN_ATTENTE, ""))

    def test_reservations_inchangees(self):
        lieu = Lieu.objects.create(nom="Salle", adresse="a", ville="Tunis", capacite=100)
        d = timezone.now() + timedelta(days=10)
        evt = Evenement.objects.create(titre="Gala", organisateur=self.orga, categorie=Categorie.objects.create(nom="C"),
                                       lieu=lieu, date_debut=d, date_fin=d + timedelta(hours=2), capacite=50)
        resa = Reservation.objects.create(evenement=evt, prestataire=self.f, service=self.traiteur,
                                          montant=Decimal("10"), statut=Reservation.Statut.CONFIRMEE)
        self.poster(nom="Nouveau nom")
        resa.refresh_from_db()
        self.assertEqual(resa.statut, Reservation.Statut.CONFIRMEE)

    def test_seulement_sa_propre_fiche(self):
        autre, f2 = self.presta("autre", nom="Autre", telephone="22 555 555")
        self.poster(nom="Changé")
        f2.refresh_from_db()
        self.assertEqual(f2.nom, "Autre")
        for u in (self.admin, self.orga, self.client_, self.part):
            self.client.force_login(u)
            self.assertEqual(self.client.get(self.url).status_code, 403, u.role)
            self.assertEqual(self.client.get(reverse("prestataires:ma_fiche_creer")).status_code, 403, u.role)

    def test_compte_sans_fiche_cree_sa_fiche(self):
        sans = Utilisateur.objects.create_user("ancien", "ancien@ex.tn", MDP, role="PRESTATAIRE")
        self.client.force_login(sans)
        self.assertRedirects(self.client.get(self.url), reverse("prestataires:ma_fiche_creer"))
        r = self.client.post(reverse("prestataires:ma_fiche_creer"),
                             {"nom": "Lumières du Sud", "telephone": "29 123 456", "services": [self.son.pk]})
        self.assertRedirects(r, reverse("prestataires:ma_fiche"), fetch_redirect_response=False)
        f = Prestataire.objects.get(compte=sans)
        self.assertEqual((f.statut_validation, f.cree_par, f.email), (V.EN_ATTENTE, sans, "ancien@ex.tn"))
        # une seule fiche par compte
        self.assertRedirects(self.client.get(reverse("prestataires:ma_fiche_creer")), self.url)

    def test_icone_ma_fiche_differente_de_mon_profil(self):
        r = self.client.get(reverse("core:dashboard"))
        icones = {m["cle"]: m["icone"] for m in r.context["nav_espace"]["personnelle"]}
        self.assertNotEqual(icones["ma_fiche"], icones["profil"])


# ======================================================================= §2 compteurs et ordre du menu
class CompteursEtMenuTests(Base):
    def demande(self, statut):
        d = DemandeEvenement.objects.create(client=self.client_, titre=f"D {statut}", description="x",
                                            date_souhaitee=timezone.localdate() + timedelta(days=40), nb_invites=10)
        DemandeEvenement.objects.filter(pk=d.pk).update(statut=statut,
                                                        responsable=None if statut == "SOUMISE" else self.orga)

    def kpi(self, user, libelle):
        self.client.force_login(user)
        html = self.client.get(reverse("core:dashboard")).content.decode()
        return int(re.search(r'<b data-count="(\d+)">\d+</b><span>' + libelle, html).group(1))

    def test_compteurs_affiches(self):
        for s in DemandeEvenement.Statut.values:
            self.demande(s)
        self.assertEqual(self.kpi(self.admin, "Demandes clients à traiter"), 2)        # SOUMISE + EN_ETUDE
        self.assertEqual(self.kpi(self.orga, "Demandes clients à traiter"), 2)
        # SOUMISE, EN_ETUDE, DEVIS_PROPOSE, ACCEPTEE (pas DEVIS_REFUSE)
        self.assertEqual(self.kpi(self.client_, "Demandes en cours"), 4)
        autre = Utilisateur.objects.create_user("autre", "autre@ex.tn", MDP, role="CLIENT")
        self.assertEqual(self.kpi(autre, "Demandes en cours"), 0)

    def test_mon_profil_en_dernier_pour_chaque_role(self):
        compte, _ = self.presta()
        for u in (self.admin, self.orga, self.client_, self.part, compte):
            self.client.force_login(u)
            perso = [m["cle"] for m in self.client.get(reverse("core:dashboard")).context["nav_espace"]["personnelle"]]
            self.assertEqual(perso[-1], "profil", u.role)
