"""Tests des 13 métiers simples du module Participants (un groupe de tests par métier).

À lancer avec : python manage.py test participants --settings=participants.test_settings
(base de test isolée, e-mails en mémoire, documents dans un dossier temporaire)."""
import shutil
import tempfile
from datetime import timedelta

from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from evenements.models import Evenement
from utilisateurs.models import Utilisateur

from .models import Avis, Document, Favori, Inscription, Invitation, Reclamation, TypeBillet
from .tests import GestionBase, MDP

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


def pdf(nom="piece.pdf", contenu=PDF):
    return SimpleUploadedFile(nom, contenu, content_type="application/pdf")


class MetiersBase(GestionBase):
    def setUp(self):
        super().setUp()
        self.c = Utilisateur.objects.create_user("c", password=MDP, email="c@x.tn", telephone="22111222")
        self.a.email, self.a.telephone = "a@x.tn", "99000111"
        self.a.save()

    def evenement(self, titre, debut=None, duree=2, capacite=10, org=None, **kw):
        debut = debut or timezone.now() + timedelta(days=10)
        return Evenement.objects.create(titre=titre, categorie=self.e.categorie, lieu=self.e.lieu, organisateur=org or self.org,
                                        date_debut=debut, date_fin=debut + timedelta(hours=duree), capacite=capacite,
                                        prix=0, statut="PUBLIE", **kw)


# ---------------------------------------------------------------- 01 participants
class M01ParticipationTests(MetiersBase):
    def test_ajout_par_organisateur_avec_categorie(self):
        self.login("org")
        r = self.client.post(reverse("participants:participation_ajouter", args=[self.e.pk]),
                             {"destinataire": "A@x.tn", "type_billet": self.std.pk, "quantite": 2, "categorie": "INTERVENANT"})
        i = Inscription.objects.get(evenement=self.e, participant=self.a)
        self.assertRedirects(r, reverse("participants:inscription_detail", args=[i.pk]))
        self.assertEqual((i.categorie, i.quantite, i.statut), ("INTERVENANT", 2, "CONFIRMEE"))

    def test_ajout_refuse_compte_inconnu_et_doublon(self):
        self.login("org")
        url = reverse("participants:participation_ajouter", args=[self.e.pk])
        r = self.client.post(url, {"destinataire": "personne", "type_billet": self.std.pk, "quantite": 1, "categorie": "VIP"})
        self.assertContains(r, "Aucun compte actif")
        Inscription.inscrire(self.e, self.a, self.std)
        r = self.client.post(url, {"destinataire": "a", "type_billet": self.std.pk, "quantite": 1, "categorie": "VIP"})
        self.assertContains(r, "déjà une réservation")
        self.assertEqual(Inscription.objects.filter(evenement=self.e).count(), 1)

    def test_ajout_refuse_aux_autres(self):
        url = reverse("participants:participation_ajouter", args=[self.e.pk])
        data = {"destinataire": "a", "type_billet": self.std.pk, "quantite": 1, "categorie": "VIP"}
        self.login("org2")                                       # organisateur d'un autre événement
        self.assertEqual(self.client.post(url, data).status_code, 403)
        self.login("a")
        self.assertEqual(self.client.post(url, data).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.post(url, data).status_code, 302)   # vers la connexion
        self.assertFalse(Inscription.objects.exists())

    def test_evenement_complet_met_en_liste_d_attente(self):
        petit = self.evenement("Petit", capacite=1)
        Inscription.inscrire(petit, self.a)
        self.login("org")
        self.client.post(reverse("participants:participation_ajouter", args=[petit.pk]),
                         {"destinataire": "b", "quantite": 1, "categorie": "STANDARD"})
        self.assertEqual(Inscription.objects.get(evenement=petit, participant=self.b).statut, "ATTENTE")

    def test_modification_de_la_participation(self):
        i = Inscription.inscrire(self.e, self.a, self.std, 1)
        self.login("org")
        url = reverse("participants:participation_modifier", args=[i.pk])
        self.assertContains(self.client.get(url), "Participation de")
        r = self.client.post(url, {"categorie": "VIP", "type_billet": self.vip.pk, "quantite": 3})
        self.assertRedirects(r, reverse("participants:inscription_detail", args=[i.pk]))
        i.refresh_from_db()
        self.assertEqual((i.categorie, i.type_billet, i.quantite, i.montant), ("VIP", self.vip, 3, 150))

    def test_modification_refusee_hors_perimetre(self):
        i = Inscription.inscrire(self.e, self.a, self.std)
        url = reverse("participants:participation_modifier", args=[i.pk])
        self.login("org2")
        self.assertEqual(self.client.get(url).status_code, 403 if False else 404)
        self.login("a")
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_retrait_de_la_participation_conserve_le_compte(self):
        i = Inscription.inscrire(self.e, self.a, self.std)
        self.login("org")
        self.client.post(reverse("participants:inscription_annuler", args=[i.pk]))
        i.refresh_from_db()
        self.assertEqual(i.statut, "ANNULEE")
        self.assertTrue(Utilisateur.objects.filter(pk=self.a.pk).exists())

    def test_liste_detail_et_filtre(self):
        i = Inscription.inscrire(self.e, self.a, self.std)
        self.login("org")
        r = self.client.get(reverse("participants:liste", args=[self.e.pk]))
        self.assertContains(r, "Ajouter un participant")
        self.assertContains(self.client.get(reverse("participants:inscription_detail", args=[i.pk])), "Catégorie")


# ---------------------------------------------------------------- 02 invitations
class M02InvitationTests(MetiersBase):
    def envoyer(self, **kw):
        self.login("org")
        data = {"destinataire": "a", "categorie": "INVITE", "message": "Bienvenue"}
        data.update(kw)
        return self.client.post(reverse("participants:invitation_envoyer", args=[self.e.pk]), data)

    def test_envoi_cree_invitation_et_envoie_un_email_en_memoire(self):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.envoyer()
        self.assertRedirects(r, reverse("participants:invitation_liste"))
        inv = Invitation.objects.get()
        self.assertEqual((inv.statut, inv.invite, inv.envoyee_par), ("EN_ATTENTE", self.a, self.org))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Festival", mail.outbox[0].subject)

    def test_destinataires_incoherents_refuses(self):
        self.assertContains(self.envoyer(destinataire="inconnu"), "Aucun compte actif")
        self.assertContains(self.envoyer(destinataire="org"), "vous inviter vous-même")
        Inscription.inscrire(self.e, self.b, self.std)
        self.assertContains(self.envoyer(destinataire="b"), "déjà inscrit")
        self.envoyer()
        self.assertContains(self.envoyer(), "invitation en attente")
        self.assertEqual(Invitation.objects.count(), 1)

    def test_envoi_refuse_aux_non_gestionnaires(self):
        url = reverse("participants:invitation_envoyer", args=[self.e.pk])
        self.login("org2")
        self.assertEqual(self.client.post(url, {"destinataire": "a", "categorie": "INVITE"}).status_code, 403)
        self.login("a")
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_accepter_cree_la_reservation_avec_la_categorie(self):
        inv = Invitation.envoyer(self.e, self.a, self.org, "VIP")
        self.login("a")
        r = self.client.post(reverse("participants:invitation_repondre", args=[inv.pk]), {"action": "accepter"})
        i = Inscription.objects.get(evenement=self.e, participant=self.a)
        self.assertRedirects(r, i.get_absolute_url())
        inv.refresh_from_db()
        self.assertEqual((inv.statut, i.categorie, i.statut, inv.inscription), ("ACCEPTEE", "VIP", "CONFIRMEE", i))

    def test_accepter_sur_evenement_complet_va_en_liste_d_attente(self):
        petit = self.evenement("Petit", capacite=1)
        Inscription.inscrire(petit, self.b)
        inv = Invitation.envoyer(petit, self.a, self.org)
        self.assertEqual(inv.accepter().statut, "ATTENTE")

    def test_refuser_puis_plus_de_reponse_possible(self):
        inv = Invitation.envoyer(self.e, self.a, self.org)
        self.login("a")
        url = reverse("participants:invitation_repondre", args=[inv.pk])
        self.client.post(url, {"action": "refuser"})
        inv.refresh_from_db()
        self.assertEqual(inv.statut, "REFUSEE")
        self.assertFalse(Inscription.objects.exists())
        self.client.post(url, {"action": "accepter"})            # déjà répondu
        inv.refresh_from_db()
        self.assertEqual(inv.statut, "REFUSEE")
        self.assertFalse(Inscription.objects.exists())

    def test_reponse_d_un_autre_compte_404(self):
        inv = Invitation.envoyer(self.e, self.a, self.org)
        self.login("b")
        self.assertEqual(self.client.post(reverse("participants:invitation_repondre", args=[inv.pk]), {"action": "accepter"}).status_code, 404)
        inv.refresh_from_db()
        self.assertEqual(inv.statut, "EN_ATTENTE")

    def test_invitation_perimee_apres_la_fin_de_l_evenement(self):
        inv = Invitation.envoyer(self.e, self.a, self.org)
        self.termine()
        with self.assertRaises(ValidationError):
            inv.accepter()

    def test_suivi_par_statut_et_isolement_des_organisateurs(self):
        Invitation.envoyer(self.e, self.a, self.org)
        Invitation.envoyer(self.e2, self.a, self.org2)
        self.login("org")
        r = self.client.get(reverse("participants:invitation_liste"), {"statut": "EN_ATTENTE"})
        self.assertEqual([x.evenement for x in r.context["object_list"]], [self.e])
        self.assertContains(r, "En attente")
        self.login("a")
        self.assertEqual(self.client.get(reverse("participants:invitation_liste")).status_code, 403)

    def test_page_mes_invitations_et_compteur(self):
        Invitation.envoyer(self.e, self.a, self.org)
        self.login("a")
        r = self.client.get(reverse("participants:mes_invitations"))
        self.assertContains(r, "Accepter")
        self.assertContains(r, 'class="pe-n">1<')
        self.login("b")
        self.assertNotContains(self.client.get(reverse("participants:mes_invitations")), "Accepter")


# ---------------------------------------------------------------- 03 inscriptions
class M03InscriptionTests(MetiersBase):
    def test_chevauchement_refuse_message_clair(self):
        x = self.evenement("X", debut=self.e.date_debut + timedelta(hours=1))
        Inscription.inscrire(self.e, self.a)
        with self.assertRaisesMessage(ValidationError, "en même temps"):
            Inscription.inscrire(x, self.a)

    def test_evenements_consecutifs_ou_separes_acceptes(self):
        Inscription.inscrire(self.e, self.a)
        suivant = self.evenement("Suivant", debut=self.e.date_fin)                 # commence quand l'autre finit
        lointain = self.evenement("Lointain", debut=self.e.date_debut + timedelta(days=30))
        Inscription.inscrire(suivant, self.a)
        Inscription.inscrire(lointain, self.a)
        self.assertEqual(Inscription.objects.filter(participant=self.a).count(), 3)

    def test_meme_telephone_ou_email_sur_un_autre_compte_detecte(self):
        Inscription.inscrire(self.e, self.a)
        self.c.telephone = self.a.telephone
        self.c.save()
        x = self.evenement("X", debut=self.e.date_debut)
        with self.assertRaisesMessage(ValidationError, "téléphone"):
            Inscription.inscrire(x, self.c)
        Utilisateur.objects.filter(pk=self.c.pk).update(telephone="55", email="")   # plus rien en commun
        Inscription.inscrire(x, Utilisateur.objects.get(pk=self.c.pk))

    def test_annulation_ou_evenement_annule_libere_l_horaire(self):
        i = Inscription.inscrire(self.e, self.a)
        x = self.evenement("X", debut=self.e.date_debut)
        i.annuler()
        Inscription.inscrire(x, self.a)

    def test_la_liste_d_attente_compte_aussi_comme_occupation(self):
        petit = self.evenement("Petit", debut=self.e.date_debut, capacite=1)
        Inscription.inscrire(petit, self.b)
        attente = Inscription.inscrire(petit, self.a)
        self.assertEqual(attente.statut, "ATTENTE")
        with self.assertRaises(ValidationError):
            Inscription.inscrire(self.e, self.a)

    def test_parcours_web_message_de_chevauchement(self):
        x = self.evenement("X", debut=self.e.date_debut)
        Inscription.inscrire(x, self.a)
        self.login("a")
        r = self.client.post(reverse("participants:reserver", args=[self.e.pk]), {"type_billet": self.std.pk, "quantite": 1})
        self.assertContains(r, "en même temps")
        self.assertFalse(Inscription.objects.filter(evenement=self.e, participant=self.a).exists())
        r = self.client.post(reverse("participants:reserver", args=[self.e.pk]), {"type_billet": self.std.pk, "quantite": 1, "etape": "confirmer"})
        self.assertContains(r, "en même temps")

    def test_inscription_simple_chevauchement_message(self):
        sans_types = self.evenement("Libre", debut=self.e.date_debut)
        Inscription.inscrire(self.e, self.a)
        self.login("a")
        r = self.client.post(reverse("participants:inscrire", args=[sans_types.pk]), follow=True)
        self.assertContains(r, "en même temps")

    def test_pas_de_double_inscription_et_donnees_invalides(self):
        Inscription.inscrire(self.e, self.a)
        with self.assertRaisesMessage(ValidationError, "déjà une réservation"):
            Inscription.inscrire(self.e, self.a)
        self.login("b")
        r = self.client.post(reverse("participants:reserver", args=[self.e.pk]), {"type_billet": self.std.pk, "quantite": 99})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Inscription.objects.filter(participant=self.b).exists())


# ---------------------------------------------------------------- 04 liste d'attente
class M04ListeAttenteTests(MetiersBase):
    def test_complet_attente_ordre_promotion_et_pas_de_doublon(self):
        petit = self.evenement("Petit", capacite=1)
        i1 = Inscription.inscrire(petit, self.a)
        i2 = Inscription.inscrire(petit, self.b)
        i3 = Inscription.inscrire(petit, self.c)
        self.assertEqual([i1.statut, i2.statut, i3.statut], ["CONFIRMEE", "ATTENTE", "ATTENTE"])
        self.assertTrue(petit.est_complet)
        self.assertEqual((i2.position_attente, i3.position_attente), (1, 2))
        with self.assertRaises(ValidationError):
            Inscription.inscrire(petit, self.b)                  # doublon en liste d'attente
        i1.annuler()
        i2.refresh_from_db(), i3.refresh_from_db()
        self.assertEqual((i2.statut, i3.statut, i3.position_attente), ("CONFIRMEE", "ATTENTE", 1))
        self.assertLessEqual(petit.nb_inscrits, petit.capacite)

    def test_consultation_organisateur_filtre_attente(self):
        petit = self.evenement("Petit", capacite=1)
        Inscription.inscrire(petit, self.a)
        Inscription.inscrire(petit, self.b)
        self.login("org")
        r = self.client.get(reverse("participants:liste", args=[petit.pk]), {"statut": "ATTENTE"})
        self.assertEqual([x.participant for x in r.context["object_list"]], [self.b])

    def test_quantite_depassant_la_capacite_va_en_attente(self):
        petit = self.evenement("Petit", capacite=2)
        self.assertEqual(Inscription.inscrire(petit, self.a, None, 3).statut, "ATTENTE")
        self.assertEqual(petit.nb_inscrits, 0)


# ---------------------------------------------------------------- 05 catégories
class M05CategorieTests(MetiersBase):
    def test_categorie_par_participation_et_non_par_compte(self):
        ia = Inscription.inscrire(self.e, self.a, self.vip, categorie="INTERVENANT")
        autre = self.evenement("Autre", debut=self.e.date_debut + timedelta(days=3))
        ib = Inscription.inscrire(autre, self.a)
        self.assertEqual((ia.categorie, ib.categorie), ("INTERVENANT", "STANDARD"))
        self.assertEqual(set(Inscription.Categorie.values), {"STANDARD", "VIP", "INVITE", "INTERVENANT"})

    def test_billet_vip_donne_la_categorie_vip_par_defaut(self):
        self.assertEqual(Inscription.inscrire(self.e, self.a, self.vip).categorie, "VIP")
        self.assertEqual(Inscription.inscrire(self.e, self.b, self.std).categorie, "STANDARD")

    def test_filtre_et_affichage(self):
        Inscription.inscrire(self.e, self.a, self.vip)
        Inscription.inscrire(self.e, self.b, self.std)
        self.login("org")
        url = reverse("participants:liste", args=[self.e.pk])
        r = self.client.get(url, {"categorie": "VIP"})
        self.assertEqual([x.participant for x in r.context["object_list"]], [self.a])
        self.assertContains(r, "Toutes les catégories")
        self.assertEqual(len(self.client.get(url, {"categorie": "N'IMPORTE"}).context["object_list"]), 2)

    def test_categorie_independante_du_role_utilisateur(self):
        i = Inscription.inscrire(self.e, self.org2, self.std, categorie="VIP")      # un organisateur peut être VIP ailleurs
        self.assertEqual((i.categorie, self.org2.role), ("VIP", "ORGANISATEUR"))


# ---------------------------------------------------------------- 06 présences
class M06PresenceTests(MetiersBase):
    def setUp(self):
        super().setUp()
        self.i = Inscription.inscrire(self.e, self.a, self.std)
        self.demarre()                                   # pointage possible seulement une fois l'événement commencé

    def agir(self, action, insc=None):
        return self.client.post(reverse("participants:presence_action", args=[(insc or self.i).pk]), {"action": action})

    def test_presence_absence_et_reinitialisation(self):
        self.login("org")
        self.assertRedirects(self.agir("present"), reverse("participants:presences", args=[self.e.pk]))
        self.i.refresh_from_db()
        self.assertEqual((self.i.present, self.i.absent), (True, False))
        self.agir("absent")                                                  # déjà entré : refusé
        self.i.refresh_from_db()
        self.assertEqual((self.i.present, self.i.absent), (True, False))
        self.agir("reset"), self.agir("absent")
        self.i.refresh_from_db()
        self.assertEqual((self.i.present, self.i.absent), (False, True))
        self.agir("present")                                                 # arrivé en retard
        self.i.refresh_from_db()
        self.assertEqual((self.i.present, self.i.absent), (True, False))

    def test_consultation_par_evenement_et_filtres(self):
        ib = Inscription.inscrire(self.e, self.b, self.std)
        self.login("org")
        self.agir("present"), self.agir("absent", ib)
        r = self.client.get(reverse("participants:presences", args=[self.e.pk]))
        self.assertEqual(r.context["compte"], {"total": 2, "presents": 1, "absents": 1, "attendus": 0})
        self.assertEqual([x.participant for x in self.client.get(reverse("participants:presences", args=[self.e.pk]), {"etat": "absent"}).context["inscriptions"]], [self.b])

    def test_permissions(self):
        for nom, code in (("org2", 404), ("a", 403)):
            self.login(nom)
            self.assertEqual(self.agir("present").status_code, code)
        self.assertEqual(self.client.get(reverse("participants:presences", args=[self.e.pk])).status_code, 403)
        self.login("org2")
        self.assertEqual(self.client.get(reverse("participants:presences", args=[self.e.pk])).status_code, 403)
        self.i.refresh_from_db()
        self.assertFalse(self.i.present)

    def test_reservation_non_confirmee_non_pointable(self):
        self.i.annuler()
        self.login("org")
        self.agir("present")
        self.i.refresh_from_db()
        self.assertFalse(self.i.present)

    def test_checkin_efface_l_absence_et_empeche_la_double_validation(self):
        Inscription.objects.filter(pk=self.i.pk).update(absent=True)
        self.login("org")
        url = reverse("participants:checkin", args=[self.e.pk])
        self.client.post(url, {"code": str(self.i.code_billet)})
        self.i.refresh_from_db()
        self.assertEqual((self.i.present, self.i.absent), (True, False))
        r = self.client.post(url, {"code": str(self.i.code_billet)}, follow=True)
        self.assertContains(r, "déjà entré")


# ---------------------------------------------------------------- 07 avis
class M07AvisTests(MetiersBase):
    def test_cycle_complet_avis(self):
        i = Inscription.inscrire(self.e, self.a, self.std)
        self.login("a")
        url = reverse("participants:avis", args=[i.pk])
        self.assertEqual(self.client.get(url).status_code, 404)              # avant l'événement
        self.termine()
        self.assertEqual(self.client.get(url).status_code, 404)              # terminé mais présence non enregistrée
        Inscription.objects.filter(pk=i.pk).update(present=True)
        self.assertEqual(self.client.post(url, {"note": 6, "commentaire": "x"}).status_code, 200)   # note invalide
        self.client.post(url, {"note": 5, "commentaire": "Superbe"})
        avis = Avis.objects.get()
        self.assertEqual((avis.note, avis.commentaire), (5, "Superbe"))
        self.assertEqual(self.client.get(url).status_code, 404)              # un seul avis
        self.client.post(reverse("participants:avis_modifier", args=[avis.pk]), {"note": 3, "commentaire": "Bien"})
        avis.refresh_from_db()
        self.assertEqual(avis.note, 3)
        self.login("b")
        self.assertEqual(self.client.get(reverse("participants:avis_modifier", args=[avis.pk])).status_code, 403)
        self.login("a")
        self.client.post(reverse("participants:avis_supprimer", args=[avis.pk]))
        self.assertFalse(Avis.objects.exists())

    def test_avis_refuse_pour_reservation_annulee_ou_autre_participant(self):
        i = Inscription.inscrire(self.e, self.a, self.std)
        self.termine()
        self.login("b")
        self.assertEqual(self.client.post(reverse("participants:avis", args=[i.pk]), {"note": 5}).status_code, 404)
        i.annuler()
        self.login("a")
        self.assertEqual(self.client.post(reverse("participants:avis", args=[i.pk]), {"note": 5}).status_code, 404)


# ---------------------------------------------------------------- 08 badges
class M08BadgeTests(MetiersBase):
    def setUp(self):
        super().setUp()
        self.a.first_name, self.a.last_name = "Amel", "Ben Salah"
        self.a.save()
        self.i = Inscription.inscrire(self.e, self.a, self.vip, categorie="INTERVENANT")
        # la pièce d'identité est obligatoire : sans elle le badge du titulaire est verrouillé
        Document.objects.create(inscription=self.i, type_document="IDENTITE", fichier=pdf(), nom_original="cin.pdf")

    def test_badge_affiche_nom_prenom_categorie_evenement_et_qr(self):
        self.login("a")
        r = self.client.get(reverse("participants:badge", args=[self.i.pk]))
        for texte in ("Amel", "Ben Salah", "Intervenant", "Festival", self.i.code_court, str(self.i.code_billet)):
            self.assertContains(r, texte)
        self.assertContains(r, 'class="bg-card intervenant"')

    def test_personnalisation_par_le_titulaire_seulement(self):
        self.login("a")
        self.client.post(reverse("participants:badge", args=[self.i.pk]), {"badge_nom": "Dr Amel", "badge_organisation": "ISI"})
        self.i.refresh_from_db()
        self.assertEqual((self.i.badge_nom, self.i.badge_organisation), ("Dr Amel", "ISI"))
        self.assertContains(self.client.get(reverse("participants:badge", args=[self.i.pk])), "Dr Amel")
        self.login("org")
        self.assertEqual(self.client.post(reverse("participants:badge", args=[self.i.pk]), {"badge_nom": "Hack"}).status_code, 404)
        self.i.refresh_from_db()
        self.assertEqual(self.i.badge_nom, "Dr Amel")

    def test_acces_organisateur_admin_refus_autres(self):
        url = reverse("participants:badge", args=[self.i.pk])
        for nom, code in (("org", 200), ("adm", 200), ("org2", 404), ("b", 404)):
            self.login(nom)
            self.assertEqual(self.client.get(url).status_code, code, nom)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_badge_non_disponible_si_reservation_annulee(self):
        self.i.annuler()
        self.login("a")
        r = self.client.get(reverse("participants:badge", args=[self.i.pk]))
        self.assertNotContains(r, 'class="bg-card')

    def test_planche_de_badges_par_categorie(self):
        Inscription.inscrire(self.e, self.b, self.std)
        self.login("org")
        url = reverse("participants:badges_evenement", args=[self.e.pk])
        self.assertEqual(len(self.client.get(url).context["badges"]), 2)
        self.assertEqual([x.participant for x in self.client.get(url, {"categorie": "INTERVENANT"}).context["badges"]], [self.a])
        self.login("org2")
        self.assertEqual(self.client.get(url).status_code, 403)


# ---------------------------------------------------------------- 09 documents
class M09DocumentTests(MetiersBase):
    def setUp(self):
        super().setUp()
        self._racine = tempfile.mkdtemp(prefix="evz_docs_")
        self._ov = override_settings(PARTICIPANTS_DOCUMENTS_ROOT=self._racine)
        self._ov.enable()
        self.addCleanup(self._ov.disable)
        self.addCleanup(shutil.rmtree, self._racine, ignore_errors=True)
        self.i = Inscription.inscrire(self.e, self.a, self.std)
        self.url = reverse("participants:documents", args=[self.i.pk])

    def deposer(self, fichier=None, type_document="IDENTITE"):
        return self.client.post(self.url, {"type_document": type_document, "fichier": fichier or pdf()})

    def test_depot_consultation_telechargement_par_le_titulaire(self):
        self.login("a")
        self.assertRedirects(self.deposer(), self.url)
        d = Document.objects.get()
        self.assertEqual((d.nom_original, d.statut), ("piece.pdf", "EN_ATTENTE"))
        self.assertContains(self.client.get(self.url), "piece.pdf")
        r = self.client.get(reverse("participants:document_telecharger", args=[d.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(b"".join(r.streaming_content), PDF)
        self.assertIn("attachment", r["Content-Disposition"])
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")

    def test_validation_type_taille_et_contenu(self):
        self.login("a")
        for fichier in (SimpleUploadedFile("virus.exe", b"MZ" + b"0" * 10), SimpleUploadedFile("faux.pdf", b"pas un pdf"),
                        SimpleUploadedFile("gros.pdf", PDF + b"0" * (5 * 1024 * 1024 + 1)), SimpleUploadedFile("s.html", b"<script>")):
            self.assertEqual(self.deposer(fichier).status_code, 400, fichier.name)
        self.assertFalse(Document.objects.exists())
        self.assertEqual(self.deposer(SimpleUploadedFile("photo.png", PNG)).status_code, 302)

    def test_aucune_url_publique_et_acces_proteges(self):
        self.login("a")
        self.deposer()
        d = Document.objects.get()
        with self.assertRaises(ValueError):
            d.fichier.url
        tele = reverse("participants:document_telecharger", args=[d.pk])
        for nom, code in (("org", 200), ("adm", 200), ("org2", 404), ("b", 404)):
            self.login(nom)
            self.assertEqual(self.client.get(tele).status_code, code, nom)
            self.assertEqual(self.client.get(self.url).status_code, code, nom)
        self.client.logout()
        self.assertEqual(self.client.get(tele).status_code, 302)

    def test_depot_refuse_pour_un_autre_et_pour_reservation_annulee(self):
        self.login("b")
        self.assertEqual(self.deposer().status_code, 404)
        self.login("org")
        self.assertEqual(self.deposer().status_code, 404)                       # l'organisateur ne dépose pas à la place du participant
        self.login("a")
        self.i.annuler()
        self.assertEqual(self.deposer().status_code, 404)
        self.assertFalse(Document.objects.exists())

    def test_remplacer_et_supprimer_efface_les_fichiers(self):
        self.login("a")
        self.deposer()
        d = Document.objects.get()
        ancien = d.fichier.path
        import os
        self.assertTrue(os.path.exists(ancien))
        self.client.post(reverse("participants:document_remplacer", args=[d.pk]), {"type_document": "AUTRE", "fichier": pdf("neuf.pdf")})
        d.refresh_from_db()
        self.assertEqual((d.nom_original, d.type_document), ("neuf.pdf", "AUTRE"))
        self.assertFalse(os.path.exists(ancien))
        nouveau = d.fichier.path
        self.client.post(reverse("participants:document_supprimer", args=[d.pk]))
        self.assertFalse(Document.objects.exists())
        self.assertFalse(os.path.exists(nouveau))

    def test_verification_par_l_organisateur_verrouille_le_document(self):
        self.login("a")
        self.deposer()
        d = Document.objects.get()
        verif = reverse("participants:document_verifier", args=[d.pk])
        self.assertEqual(self.client.post(verif, {"statut": "VALIDE"}).status_code, 404)   # le participant ne se valide pas
        self.login("org2")
        self.assertEqual(self.client.post(verif, {"statut": "VALIDE"}).status_code, 404)
        self.login("org")
        self.client.post(verif, {"statut": "VALIDE", "remarque": "ok"})
        d.refresh_from_db()
        self.assertEqual(d.statut, "VALIDE")
        self.login("a")
        self.client.post(reverse("participants:document_supprimer", args=[d.pk]))
        self.assertTrue(Document.objects.filter(pk=d.pk).exists())              # validé : plus supprimable
        self.assertContains(self.client.get(reverse("participants:document_remplacer", args=[d.pk]), follow=True), "validé")

    def test_csrf_obligatoire(self):
        from django.test import Client
        c = Client(enforce_csrf_checks=True)
        c.login(username="a", password=MDP)
        self.assertEqual(c.post(self.url, {"type_document": "IDENTITE", "fichier": pdf()}).status_code, 403)


# ---------------------------------------------------------------- 10 favoris
class M10FavoriTests(MetiersBase):
    def basculer(self, e, **kw):
        return self.client.post(reverse("participants:favori_basculer", args=[e.pk]), kw)

    def test_ajout_retrait_sans_doublon(self):
        self.login("a")
        self.basculer(self.e)
        self.assertEqual(Favori.objects.filter(utilisateur=self.a).count(), 1)
        self.basculer(self.e)
        self.assertEqual(Favori.objects.count(), 0)
        self.basculer(self.e), self.basculer(self.e), self.basculer(self.e)
        self.assertEqual(Favori.objects.count(), 1)

    def test_reponse_json_et_redirection_sure(self):
        self.login("a")
        r = self.client.post(reverse("participants:favori_basculer", args=[self.e.pk]), HTTP_ACCEPT="application/json")
        self.assertEqual(r.json(), {"favori": True, "titre": "Festival"})
        r = self.basculer(self.e, next="https://evil.example/")
        self.assertRedirects(r, reverse("participants:favoris"))
        r = self.basculer(self.e, next=reverse("participants:decouvrir"))
        self.assertRedirects(r, reverse("participants:decouvrir"))

    def test_chacun_ne_voit_que_ses_favoris(self):
        self.login("a")
        self.basculer(self.e)
        self.login("b")
        self.basculer(self.e2)
        r = self.client.get(reverse("participants:favoris"))
        self.assertEqual([f.evenement for f in r.context["object_list"]], [self.e2])
        self.assertNotIn(self.e, [f.evenement for f in r.context["object_list"]])
        self.assertNotContains(r, "/favoris/%d/basculer/" % self.e.pk)

    def test_decouvrir_etat_du_bouton_et_exclusions(self):
        brouillon = self.evenement("Brouillon")
        Evenement.objects.filter(pk=brouillon.pk).update(statut="BROUILLON")
        self.termine(self.e2)
        self.login("a")
        self.basculer(self.e)
        r = self.client.get(reverse("participants:decouvrir"))
        self.assertEqual([e for e in r.context["object_list"]], [self.e])
        self.assertContains(r, 'aria-pressed="true"')
        self.assertContains(self.client.get(reverse("participants:decouvrir"), {"q": "zzz"}), "Aucun événement")

    def test_ne_favorise_pas_un_brouillon_et_exige_connexion(self):
        brouillon = self.evenement("Brouillon")
        Evenement.objects.filter(pk=brouillon.pk).update(statut="BROUILLON")
        self.login("a")
        self.assertEqual(self.basculer(brouillon).status_code, 404)
        self.client.logout()
        self.assertEqual(self.basculer(self.e).status_code, 302)
        self.assertFalse(Favori.objects.exists())

    def test_get_interdit(self):
        self.login("a")
        self.assertEqual(self.client.get(reverse("participants:favori_basculer", args=[self.e.pk])).status_code, 405)


# ---------------------------------------------------------------- 11 réclamations
class M11ReclamationTests(MetiersBase):
    def setUp(self):
        super().setUp()
        Inscription.inscrire(self.e, self.a, self.std)

    def deposer(self):
        self.login("a")
        return self.client.post(reverse("participants:reclamation_creer"),
                                {"evenement": self.e.pk, "objet": "Son trop fort", "message": "Détails…"})

    def test_depot_et_consultation(self):
        r = self.deposer()
        rec = Reclamation.objects.get()
        self.assertRedirects(r, reverse("participants:reclamation_detail", args=[rec.pk]))
        self.assertEqual((rec.auteur, rec.statut), (self.a, "OUVERTE"))
        self.assertContains(self.client.get(reverse("participants:mes_reclamations")), "Son trop fort")
        self.assertContains(self.client.get(reverse("participants:reclamation_detail", args=[rec.pk])), "Pas encore de réponse")

    def test_evenement_limite_a_ceux_du_participant(self):
        self.login("a")
        r = self.client.post(reverse("participants:reclamation_creer"), {"evenement": self.e2.pk, "objet": "x", "message": "y"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Reclamation.objects.exists())

    def test_traitement_par_l_organisateur_et_reponse_visible(self):
        self.deposer()
        rec = Reclamation.objects.get()
        self.login("org")
        url = reverse("participants:reclamation_detail", args=[rec.pk])
        self.assertContains(self.client.get(reverse("participants:reclamations_gestion")), "Son trop fort")
        self.assertContains(self.client.post(url, {"statut": "RESOLUE", "reponse": ""}), "Écrivez une réponse", status_code=400)
        self.client.post(url, {"statut": "RESOLUE", "reponse": "Corrigé, merci."})
        rec.refresh_from_db()
        self.assertEqual((rec.statut, rec.traitee_par), ("RESOLUE", self.org))
        self.login("a")
        self.assertContains(self.client.get(url), "Corrigé, merci.")
        self.assertEqual(self.client.post(url, {"statut": "REJETEE", "reponse": "hack"}).status_code, 404)   # l'auteur ne se répond pas
        rec.refresh_from_db()
        self.assertEqual(rec.statut, "RESOLUE")

    def test_confidentialite(self):
        self.deposer()
        rec = Reclamation.objects.get()
        url = reverse("participants:reclamation_detail", args=[rec.pk])
        for nom, code in (("b", 404), ("org2", 404), ("c", 404), ("org", 200), ("adm", 200), ("a", 200)):
            self.login(nom)
            self.assertEqual(self.client.get(url).status_code, code, nom)
        self.login("org2")
        self.assertNotContains(self.client.get(reverse("participants:reclamations_gestion")), "Son trop fort")
        self.login("a")
        self.assertEqual(self.client.get(reverse("participants:reclamations_gestion")).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)


# ---------------------------------------------------------------- 12 historique
class M12HistoriqueTests(MetiersBase):
    def test_distingue_assiste_confirme_attente_annule(self):
        passe = self.evenement("Passé")
        Evenement.objects.filter(pk=passe.pk).update(date_debut=timezone.now() - timedelta(days=9), date_fin=timezone.now() - timedelta(days=8))
        petit = self.evenement("Petit", capacite=1, debut=timezone.now() + timedelta(days=20))
        i_passe = Inscription.inscrire(passe, self.a)
        Inscription.objects.filter(pk=i_passe.pk).update(present=True)
        Inscription.inscrire(self.e, self.a, self.std)
        Inscription.inscrire(petit, self.b)
        Inscription.inscrire(petit, self.a)                                # en attente
        annule = self.evenement("Annulé", debut=timezone.now() + timedelta(days=40))
        Inscription.inscrire(annule, self.a).annuler()
        self.login("a")
        r = self.client.get(reverse("participants:historique"))
        self.assertEqual(r.context["compte"], {"total": 4, "assistes": 1, "confirmees": 2, "attente": 1, "annulees": 1})
        for filtre, titres in (("assistes", ["Passé"]), ("attente", ["Petit"]), ("annulees", ["Annulé"])):
            liste = self.client.get(reverse("participants:historique"), {"filtre": filtre}).context["inscriptions"]
            self.assertEqual([x.evenement.titre for x in liste], titres)
        self.assertContains(r, "Assisté")

    def test_chacun_son_historique_sauf_admin(self):
        Inscription.inscrire(self.e, self.a, self.std)
        self.login("b")
        self.assertEqual(len(self.client.get(reverse("participants:historique")).context["inscriptions"]), 0)
        self.assertEqual(self.client.get(reverse("participants:historique"), {"participant": self.a.pk}).status_code, 404)
        self.login("org")
        self.assertEqual(self.client.get(reverse("participants:historique"), {"participant": self.a.pk}).status_code, 404)
        self.login("adm")
        r = self.client.get(reverse("participants:historique"), {"participant": self.a.pk})
        self.assertEqual(len(r.context["inscriptions"]), 1)
        self.assertContains(r, "consultation administrateur")

    def test_reinscription_conserve_l_historique(self):
        premiere = Inscription.inscrire(self.e, self.a, self.std)
        premiere.annuler()
        seconde = Inscription.inscrire(self.e, self.a, self.std)
        self.assertNotEqual(premiere.pk, seconde.pk)
        self.assertEqual(Inscription.objects.filter(evenement=self.e, participant=self.a).count(), 2)
        premiere.refresh_from_db()
        self.assertEqual((premiere.statut, seconde.statut), ("ANNULEE", "CONFIRMEE"))
        self.assertIsNotNone(premiere.date_annulation)
        self.login("a")
        self.assertEqual(self.client.get(reverse("participants:historique")).context["compte"]["total"], 2)


# ---------------------------------------------------------------- 13 annulations
class M13AnnulationTests(MetiersBase):
    def test_confirmation_puis_annulation_libere_la_place_et_promeut(self):
        petit = self.evenement("Petit", capacite=1)
        ia = Inscription.inscrire(petit, self.a)
        ib = Inscription.inscrire(petit, self.b)
        self.login("a")
        url = reverse("participants:annuler", args=[ia.pk])
        self.assertContains(self.client.get(url), "nnuler")
        ia.refresh_from_db()
        self.assertEqual(ia.statut, "CONFIRMEE")                           # GET = confirmation seulement
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url)
        ia.refresh_from_db(), ib.refresh_from_db()
        self.assertEqual((ia.statut, ib.statut), ("ANNULEE", "CONFIRMEE"))
        self.assertEqual(petit.places_restantes, 0)

    def test_annulation_non_autorisee(self):
        ia = Inscription.inscrire(self.e, self.a, self.std)
        self.login("b")
        self.assertEqual(self.client.post(reverse("participants:annuler", args=[ia.pk])).status_code, 404)
        self.login("org2")
        self.assertEqual(self.client.post(reverse("participants:inscription_annuler", args=[ia.pk])).status_code, 404)
        ia.refresh_from_db()
        self.assertEqual(ia.statut, "CONFIRMEE")

    def test_billet_annule_refuse_au_checkin_et_reinscription(self):
        ia = Inscription.inscrire(self.e, self.a, self.std)
        code = str(ia.code_billet)
        ia.annuler()
        self.demarre()
        self.login("org")
        r = self.client.post(reverse("participants:checkin", args=[self.e.pk]), {"code": code}, follow=True)
        self.assertContains(r, "non confirmé")
        ia.refresh_from_db()
        self.assertFalse(ia.present)
        nouvelle = Inscription.inscrire(self.e, self.a, self.std)
        self.assertEqual(nouvelle.statut, "CONFIRMEE")
        self.assertNotEqual(nouvelle.code_billet, ia.code_billet)
        r = self.client.post(reverse("participants:checkin", args=[self.e.pk]), {"code": str(nouvelle.code_billet)}, follow=True)
        self.assertContains(r, "Entrée enregistrée")

    def test_annulation_apres_le_debut_refusee_et_double_annulation(self):
        ia = Inscription.inscrire(self.e, self.a, self.std)
        self.login("a")
        self.client.post(reverse("participants:annuler", args=[ia.pk]))
        self.client.post(reverse("participants:annuler", args=[ia.pk]))     # déjà annulée : sans effet ni erreur
        ia.refresh_from_db()
        self.assertEqual(ia.statut, "ANNULEE")
        ib = Inscription.inscrire(self.e, self.a, self.std)
        Evenement.objects.filter(pk=self.e.pk).update(date_debut=timezone.now() - timedelta(hours=1))
        self.client.post(reverse("participants:annuler", args=[ib.pk]))
        ib.refresh_from_db()
        self.assertEqual(ib.statut, "CONFIRMEE")

    def test_mes_billets_garde_les_reservations_annulees(self):
        ia = Inscription.inscrire(self.e, self.a, self.std)
        ia.annuler()
        self.login("a")
        r = self.client.get(reverse("participants:mes_inscriptions"))
        self.assertContains(r, "Annulée")
        self.assertContains(r, "Découvrir")                               # menu « Mon espace »


# ---------------------------------------------------------------- règle temporelle des présences
class PresenceTemporelleTests(MetiersBase):
    """Aucun pointage avant le début ; « assisté » = confirmée + présence enregistrée + événement commencé."""

    def setUp(self):
        super().setUp()
        self.futur = self.e                                                            # début dans 3 jours
        self.en_cours = self.evenement("En cours", debut=timezone.now() - timedelta(hours=1))
        self.termine_e = self.evenement("Terminé", debut=timezone.now() - timedelta(days=3))
        self.ia = Inscription.inscrire(self.futur, self.a, self.std)
        self.ib = Inscription.inscrire(self.en_cours, self.a)
        self.ic = Inscription.inscrire(self.termine_e, self.a)

    def url_checkin(self, e):
        return reverse("participants:checkin", args=[e.pk])

    def pointer(self, insc, action):
        return self.client.post(reverse("participants:presence_action", args=[insc.pk]), {"action": action}, follow=True)

    # --- états affichés ---
    def test_etat_presence_futur_en_cours_termine_annule(self):
        self.assertEqual(self.ia.etat_presence, "a_venir")
        self.assertEqual(self.ib.etat_presence, "en_cours")
        self.assertEqual(self.ic.etat_presence, "non_pointe")                          # terminé, ni présent ni absent
        Inscription.objects.filter(pk=self.ic.pk).update(present=True)
        self.assertEqual(Inscription.objects.get(pk=self.ic.pk).etat_presence, "assiste")
        Inscription.objects.filter(pk=self.ic.pk).update(present=False, absent=True)
        self.assertEqual(Inscription.objects.get(pk=self.ic.pk).etat_presence, "absent")
        self.ic.annuler()
        Inscription.objects.filter(pk=self.ic.pk).update(present=True)                 # donnée incohérente
        self.assertIsNone(Inscription.objects.get(pk=self.ic.pk).etat_presence)
        self.assertFalse(Inscription.objects.get(pk=self.ic.pk).assiste)

    def test_drapeau_present_sur_evenement_futur_ignore(self):
        Inscription.objects.filter(pk=self.ia.pk).update(present=True)                 # incohérent : événement à venir
        i = Inscription.objects.get(pk=self.ia.pk)
        self.assertEqual(i.etat_presence, "a_venir")
        self.assertFalse(i.assiste)
        self.assertFalse(Inscription.objects.assistees().filter(pk=i.pk).exists())

    def test_assistees_exclut_annulees_et_futur(self):
        for i in (self.ia, self.ib, self.ic):
            Inscription.objects.filter(pk=i.pk).update(present=True)
        self.ic.annuler()
        self.assertEqual(sorted(Inscription.objects.assistees().values_list("pk", flat=True)), [self.ib.pk])

    # --- check-in (saisie manuelle et JSON/QR) ---
    def test_checkin_refuse_avant_le_debut(self):
        self.login("org")
        r = self.client.post(self.url_checkin(self.futur), {"code": self.ia.code_court}, follow=True)
        self.assertContains(r, "pas encore commencé")
        j = self.client.post(self.url_checkin(self.futur), {"code": str(self.ia.code_billet)}, HTTP_ACCEPT="application/json").json()
        self.assertEqual((j["resultat"], j["niveau"], j["presents"]), ("non_commence", "error", 0))
        self.assertFalse(Inscription.objects.get(pk=self.ia.pk).present)

    def test_checkin_accepte_en_cours_et_termine(self):
        self.login("org")
        for e, i in ((self.en_cours, self.ib), (self.termine_e, self.ic)):
            j = self.client.post(self.url_checkin(e), {"code": str(i.code_billet)}, HTTP_ACCEPT="application/json").json()
            self.assertEqual(j["resultat"], "valide")
            self.assertTrue(Inscription.objects.get(pk=i.pk).present)

    def test_checkin_refuse_reservation_annulee_meme_commence(self):
        self.ib.annuler()
        self.login("org")
        j = self.client.post(self.url_checkin(self.en_cours), {"code": self.ib.code_court}, HTTP_ACCEPT="application/json").json()
        self.assertEqual(j["resultat"], "non_confirme")
        self.assertFalse(Inscription.objects.get(pk=self.ib.pk).present)

    def test_page_checkin_evenement_futur_affiche_la_date_de_debut(self):
        self.login("org")
        self.assertContains(self.client.get(self.url_checkin(self.futur)), "sera possible à partir de cette heure")
        self.assertNotContains(self.client.get(self.url_checkin(self.en_cours)), "sera possible à partir de cette heure")

    # --- page Présences ---
    def test_presences_refusees_avant_le_debut(self):
        self.login("org")
        for action in ("present", "absent"):
            r = self.pointer(self.ia, action)
            self.assertContains(r, "pas encore commencé")
        i = Inscription.objects.get(pk=self.ia.pk)
        self.assertEqual((i.present, i.absent), (False, False))

    def test_presences_acceptees_en_cours_et_refusees_si_annulee(self):
        self.login("org")
        self.pointer(self.ib, "present")
        self.assertTrue(Inscription.objects.get(pk=self.ib.pk).present)
        self.pointer(self.ic, "absent")
        self.assertTrue(Inscription.objects.get(pk=self.ic.pk).absent)
        self.ib.refresh_from_db()
        Inscription.objects.filter(pk=self.ib.pk).update(present=False)
        self.ib.annuler()
        self.assertContains(self.pointer(self.ib, "present"), "Seule une réservation confirmée")

    def test_page_presences_futur_neutralise_compteurs_et_boutons(self):
        Inscription.objects.filter(pk=self.ia.pk).update(present=True)                 # incohérence en base
        self.login("org")
        r = self.client.get(reverse("participants:presences", args=[self.futur.pk]))
        self.assertEqual((r.context["compte"]["presents"], r.context["compte"]["absents"]), (0, 0))
        self.assertContains(r, "À venir")
        self.assertNotContains(r, 'value="present"')
        self.assertEqual(len(self.client.get(reverse("participants:presences", args=[self.futur.pk]), {"etat": "present"}).context["inscriptions"]), 0)

    def test_reinitialisation_toujours_possible(self):
        Inscription.objects.filter(pk=self.ia.pk).update(present=True)                 # permet de corriger une incohérence
        self.login("org")
        self.pointer(self.ia, "reset")
        self.assertFalse(Inscription.objects.get(pk=self.ia.pk).present)

    def test_validation_modele_refuse_present_avant_le_debut(self):
        i = Inscription.objects.get(pk=self.ia.pk)
        i.present = True
        with self.assertRaises(ValidationError):
            i.full_clean()
        j = Inscription.objects.get(pk=self.ib.pk)
        j.present = True
        j.full_clean()                                                                  # événement commencé : accepté

    # --- historique, compteurs, tableaux de bord ---
    def test_historique_etats_et_compteurs(self):
        Inscription.objects.filter(pk=self.ia.pk).update(present=True)                 # incohérent : futur
        Inscription.objects.filter(pk=self.ib.pk).update(present=True)                 # en cours : assisté
        annulee = Inscription.objects.create(evenement=self.termine_e, participant=self.b, statut="ANNULEE", present=True)
        self.login("a")
        r = self.client.get(reverse("participants:historique"))
        self.assertEqual(r.context["compte"]["assistes"], 1)
        self.assertEqual([x.evenement.titre for x in
                          self.client.get(reverse("participants:historique"), {"filtre": "assistes"}).context["inscriptions"]], ["En cours"])
        self.assertContains(r, "À venir")
        self.assertContains(r, "Non pointé")
        self.login("adm")
        r = self.client.get(reverse("participants:historique"), {"participant": self.b.pk})
        self.assertEqual(r.context["compte"]["assistes"], 0)                           # annulée : jamais assistée
        self.assertNotContains(r, "Assisté</span>")

    def test_tableau_de_bord_et_synthese_ignorent_les_presences_futures(self):
        Inscription.objects.filter(pk=self.ia.pk).update(present=True)
        Inscription.objects.filter(pk=self.ib.pk).update(present=True)
        self.login("org")
        k = self.client.get(reverse("participants:tableau_de_bord", args=[self.futur.pk])).context["indicateurs"]
        self.assertEqual(k["presents"], 0)
        k = self.client.get(reverse("participants:tableau_de_bord", args=[self.en_cours.pk])).context["indicateurs"]
        self.assertEqual((k["presents"], k["taux_presence"]), (1, 100))
        r = self.client.get(reverse("participants:index"))
        self.assertEqual(r.context["totaux"]["presents"], 1)
        par = {e.titre: e.nb_presents for e in r.context["evenements"]}
        self.assertEqual((par["En cours"], par["Festival"]), (1, 0))

    def test_billet_et_listes_n_affichent_pas_presence_future(self):
        Inscription.objects.filter(pk=self.ia.pk).update(present=True)
        self.login("a")
        self.assertNotContains(self.client.get(reverse("participants:mes_inscriptions")), ">Présent<")
        self.assertNotContains(self.client.get(self.ia.get_absolute_url()), "Entrée validée")

    # --- avis ---
    def test_avis_reserve_aux_presents_d_un_evenement_termine(self):
        self.login("a")
        for i in (self.ia, self.ib, self.ic):                                           # futur, en cours, terminé non pointé
            self.assertEqual(self.client.post(reverse("participants:avis", args=[i.pk]), {"note": 5}).status_code, 404)
        Inscription.objects.filter(pk=self.ia.pk).update(present=True)                 # présent mais à venir
        Inscription.objects.filter(pk=self.ib.pk).update(present=True)                 # présent mais pas terminé
        for i in (self.ia, self.ib):
            self.assertEqual(self.client.post(reverse("participants:avis", args=[i.pk]), {"note": 5}).status_code, 404)
        Inscription.objects.filter(pk=self.ic.pk).update(absent=True)                  # terminé, absent
        self.assertEqual(self.client.post(reverse("participants:avis", args=[self.ic.pk]), {"note": 5}).status_code, 404)
        Inscription.objects.filter(pk=self.ic.pk).update(absent=False, present=True)   # terminé et présent
        self.assertEqual(self.client.post(reverse("participants:avis", args=[self.ic.pk]), {"note": 5, "commentaire": "ok"}).status_code, 302)
        self.assertTrue(Avis.objects.filter(inscription=self.ic).exists())
