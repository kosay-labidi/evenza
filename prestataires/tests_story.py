"""Story tests du module prestataires.

US-P03 — En tant qu'organisateur, je veux être bloqué si le prestataire est déjà pris sur ce créneau, afin
d'éviter les doubles réservations.

Cas 1, succès : le prestataire est libre le 16 déc. au créneau choisi. Le POST du formulaire de réservation
(formule, créneau, quantité) crée une réservation « Demandée », redirige vers « Mon événement » et affiche un
message de succès. Le conflit dépend du créneau seulement : le même jour, au MATIN, la réservation est acceptée
même si le prestataire est pris le SOIR.

Cas 2, échec : le prestataire est déjà pris le 16 déc. au créneau SOIR, par une réservation CONFIRMÉE pour un
autre événement, ou par une indisponibilité qu'il a déclarée. Le même POST ne crée rien : le formulaire est
réaffiché avec le message de conflit et la base reste inchangée.
"""
from datetime import date, datetime

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from evenements.models import Categorie, Evenement, Lieu
from utilisateurs.models import Utilisateur

from .models import Formule, Indisponibilite, Prestataire, PrestataireService, Reservation, Service, Tarif


def prochain_16_decembre():
    aujourd_hui = timezone.localdate()
    annee = aujourd_hui.year if aujourd_hui < date(aujourd_hui.year, 12, 16) else aujourd_hui.year + 1
    return date(annee, 12, 16)


def le(jour, heure, minute=0):
    return timezone.make_aware(datetime(jour.year, jour.month, jour.day, heure, minute))


class StoryTestUSP03(TestCase):
    """US-P03 : bloqué si le prestataire est déjà pris sur ce créneau."""

    @classmethod
    def setUpTestData(cls):
        cls.jour = prochain_16_decembre()
        cls.org = Utilisateur.objects.create_user("organisatrice", password="Test12345!", role="ORGANISATEUR")
        cls.autre_org = Utilisateur.objects.create_user("autre", password="Test12345!", role="ORGANISATEUR")
        lieu = Lieu.objects.create(nom="Dar Sidi Bou Saïd", adresse="rue", ville="Sidi Bou Saïd", capacite=200)
        cat = Categorie.objects.create(nom="Mariage")
        # l'événement de l'organisatrice couvre toute la journée du 16 déc. (matin, après-midi, soir)
        cls.evt = Evenement.objects.create(titre="Mariage Ines & Karim", categorie=cat, lieu=lieu, organisateur=cls.org,
                                           date_debut=le(cls.jour, 10), date_fin=le(cls.jour, 23, 30), capacite=120)
        cls.evt_autre = Evenement.objects.create(titre="Gala de l'autre", categorie=cat, lieu=lieu,
                                                 organisateur=cls.autre_org, date_debut=le(cls.jour, 19),
                                                 date_fin=le(cls.jour, 23), capacite=80)
        cls.traiteur = Service.objects.create(nom="Buffet", type="TRAITEUR")
        cls.p = Prestataire.objects.create(nom="Délices de Carthage", email="delices@ex.tn",
                                           statut_validation=Prestataire.Validation.APPROUVE)
        offre = PrestataireService.objects.create(prestataire=cls.p, service=cls.traiteur)
        Tarif.objects.create(prestataire_service=offre, prix_base=40)
        cls.formule = Formule.objects.create(prestataire=cls.p, service=cls.traiteur, nom="Buffet prestige",
                                             prix=45, unite=Formule.Unite.PAR_PERSONNE)

    def setUp(self):
        self.client.force_login(self.org)
        self.url = reverse("prestataires:reserver", args=[self.evt.pk])
        self.suivi = reverse("prestataires:evenement_suivi", args=[self.evt.pk])

    def reserver(self, creneau="SOIR"):
        """Action : POST du formulaire de réservation (formule, créneau, quantité)."""
        return self.client.post(self.url, {"prestataire": self.p.pk, "service": self.traiteur.pk,
                                           "formule": self.formule.pk, "quantite": 120, "creneau": creneau,
                                           "montant": ""}, follow=True)

    def deja_pris_le_soir(self):
        return Reservation.objects.create(evenement=self.evt_autre, prestataire=self.p, service=self.traiteur,
                                          montant=3000, statut=Reservation.Statut.CONFIRMEE, creneau="SOIR")

    def etat_base(self):
        return list(Reservation.objects.order_by("pk").values_list("pk", "evenement_id", "statut", "creneau", "montant"))

    def verifier_succes(self, r, creneau):
        resa = Reservation.objects.get(evenement=self.evt, prestataire=self.p)
        self.assertEqual((resa.statut, resa.creneau, resa.service), (Reservation.Statut.DEMANDEE, creneau, self.traiteur))
        self.assertEqual(resa.montant, 45 * 120)                      # formule par personne × quantité
        self.assertRedirects(r, self.suivi)                           # « Mon événement »
        self.assertIn("Demande de réservation envoyée au prestataire.", [str(m) for m in r.context["messages"]])

    def verifier_echec(self, r, avant, message):
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.redirect_chain, [])                        # pas de redirection : formulaire réaffiché
        self.assertTemplateUsed(r, "prestataires/reservation_form.html")
        self.assertIn(message, r.context["form"].errors["prestataire"])
        self.assertContains(r, message.split(" (")[0])                  # visible dans la page
        self.assertFalse(Reservation.objects.filter(evenement=self.evt).exists())
        self.assertEqual(self.etat_base(), avant)                    # base inchangée

    # ---- succès ----
    def test_succes_prestataire_libre(self):
        self.assertFalse(Reservation.objects.filter(prestataire=self.p).exists())
        self.assertFalse(Indisponibilite.objects.filter(prestataire=self.p, date=self.jour).exists())
        self.verifier_succes(self.reserver("SOIR"), "SOIR")

    def test_succes_autre_creneau(self):
        self.deja_pris_le_soir()
        self.verifier_succes(self.reserver("MATIN"), "MATIN")

    # ---- échec ----
    def test_echec_creneau_deja_pris(self):
        self.deja_pris_le_soir()
        avant = self.etat_base()
        r = self.reserver("SOIR")
        self.verifier_echec(r, avant, f"Délices de Carthage est déjà réservé le {self.jour:%d/%m/%Y} "
                                      f"(soir, événement « Gala de l'autre »).")

    def test_echec_indisponibilite(self):
        Indisponibilite.objects.create(prestataire=self.p, date=self.jour, creneau="SOIR", motif="Congé")
        avant = self.etat_base()
        r = self.reserver("SOIR")
        self.verifier_echec(r, avant, f"Délices de Carthage est indisponible le {self.jour:%d/%m/%Y} (soir).")
