"""Tests de la fusion : contrôle d'entrée et parcours de l'organisateur avec les règles des événements.

Le rôle « agent d'accueil » et ``Evenement.agents_accueil`` ont été retirés (Tâche 17) : le contrôle d'entrée
revient à l'organisateur de l'événement (et à l'administrateur), sans remplaçant."""
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import Client
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from evenements.models import Evenement
from utilisateurs.models import Utilisateur

from .models import Invitation, Inscription, TypeBillet
from .tests import GestionBase, MDP


class ControleEntreeFusionTests(GestionBase):
    def setUp(self):
        super().setUp()
        # Ce qu'est devenu un ancien agent d'accueil : la migration utilisateurs.0006 en a fait un participant.
        self.ancien_agent = Utilisateur.objects.create_user("agent", password=MDP, role="PARTICIPANT")
        self.demarre()
        self.insc = Inscription.objects.create(evenement=self.e, participant=self.a, type_billet=self.std)

    def url(self, nom, evenement=None):
        return reverse(f"participants:{nom}", args=[(evenement or self.e).pk])

    def scanner(self, client=None):
        """Le scan par caméra : POST du code lu, réponse JSON."""
        return (client or self.client).post(self.url("checkin"), {"code": str(self.insc.code_billet)},
                                            HTTP_ACCEPT="application/json")

    def assert_present(self, attendu):
        self.insc.refresh_from_db()
        self.assertEqual(self.insc.present, attendu)

    def test_lien_liste_du_check_in_selon_le_role(self):
        for compte in ("org", "adm"):
            with self.subTest(compte):
                self.login(compte)
                r = self.client.get(self.url("checkin"))
                self.assertContains(r, f'href="{self.url("liste")}"')
                self.assertTrue(r.context["commence"])

    def test_organisateur_pointe_et_voit_les_compteurs(self):
        self.login("org")
        self.client.post(self.url("checkin"), {"code": str(self.insc.code_billet)})
        r = self.client.get(reverse("participants:index"))
        self.assertEqual([(e.pk, e.nb_presents, e.nb_confirmes) for e in r.context["evenements"]], [(self.e.pk, 1, 1)])
        self.assertEqual(self.client.get(self.url("liste")).status_code, 200)
        self.assertEqual(self.client.get(self.url("checkin")).context["presents"], 1)

    def test_ancien_agent_sans_aucun_droit_de_controle_ni_de_gestion(self):
        self.login("agent")
        for nom in ("checkin", "liste", "presences", "badges_evenement", "invitation_envoyer",
                    "participation_ajouter", "tableau_de_bord"):
            with self.subTest(nom):
                self.assertEqual(self.client.get(self.url(nom)).status_code, 403)
        self.assertEqual(self.scanner().status_code, 403)
        self.assert_present(False)
        self.assertEqual(self.client.get(reverse("participants:inscription_detail", args=[self.insc.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("participants:badge", args=[self.insc.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("participants:documents", args=[self.insc.pk])).status_code, 404)

    def test_espace_accueil_n_existe_plus(self):
        self.assertNotIn("AGENT_ACCUEIL", Utilisateur.Role.values)
        for nom in ("accueil", "accueil_liste"):
            with self.subTest(nom), self.assertRaises(NoReverseMatch):
                reverse(f"participants:{nom}")
        for compte in ("a", "org", "adm"):
            self.login(compte)
            self.assertEqual(self.client.get("/participants/accueil/").status_code, 404)

    def test_scan_qr_reserve_a_l_organisateur_de_l_evenement(self):
        self.assertEqual(self.scanner().status_code, 302)                        # anonyme : connexion demandée
        for compte in ("a", "b", "org2"):                                        # titulaire du billet compris
            with self.subTest(compte):
                self.login(compte)
                self.assertEqual(self.scanner().status_code, 403)
        self.assert_present(False)
        self.login("org")
        self.assertEqual(self.scanner().json()["resultat"], "valide")
        self.assertEqual(self.scanner().json()["resultat"], "deja_present")
        self.assert_present(True)

    def test_scan_qr_exige_le_jeton_csrf(self):
        strict = Client(enforce_csrf_checks=True)
        self.assertTrue(strict.login(username="org", password=MDP))
        self.assertEqual(self.scanner(strict).status_code, 403)
        self.assert_present(False)


class OrganisateurEtReglesEvenementTests(GestionBase):
    """Les réglages « sur invitation » et « ouverture des ventes » visent les réservations du public : ils ne
    doivent pas bloquer les personnes que l'organisateur ajoute ou invite lui-même."""

    def regler(self, **champs):
        Evenement.objects.filter(pk=self.e.pk).update(**champs)
        self.e.refresh_from_db()

    def sur_invitation(self):
        self.regler(acces=Evenement.Acces.INVITATION)

    def ventes_fermees(self):
        self.regler(ventes_debut=timezone.now() + timedelta(days=1))

    def ajouter(self, quantite=1):
        self.login("org")
        return self.client.post(reverse("participants:participation_ajouter", args=[self.e.pk]),
                                {"destinataire": "a", "type_billet": self.std.pk, "quantite": quantite,
                                 "categorie": "STANDARD"})

    def accepter_invitation(self):
        inv = Invitation.envoyer(self.e, self.a, self.org)
        self.login("a")
        return self.client.post(reverse("participants:invitation_repondre", args=[inv.pk]), {"action": "accepter"})

    def statut_de_a(self):
        return list(Inscription.objects.filter(evenement=self.e, participant=self.a).values_list("statut", flat=True))

    def test_invitation_acceptee_sur_evenement_sur_invitation_est_confirmee(self):
        self.sur_invitation()
        self.accepter_invitation()
        self.assertEqual(self.statut_de_a(), ["CONFIRMEE"])

    def test_ajout_par_l_organisateur_sur_evenement_sur_invitation_est_confirme(self):
        self.sur_invitation()
        self.ajouter()
        self.assertEqual(self.statut_de_a(), ["CONFIRMEE"])

    def test_invitation_acceptee_avant_l_ouverture_des_ventes(self):
        self.ventes_fermees()
        self.accepter_invitation()
        self.assertEqual(self.statut_de_a(), ["CONFIRMEE"])

    def test_ajout_par_l_organisateur_avant_l_ouverture_des_ventes(self):
        self.ventes_fermees()
        self.ajouter()
        self.assertEqual(self.statut_de_a(), ["CONFIRMEE"])

    def test_capacite_toujours_respectee_pour_l_organisateur(self):
        self.sur_invitation()
        self.regler(capacite=1)
        self.ajouter(quantite=2)
        self.assertEqual(self.statut_de_a(), ["ATTENTE"])

    def test_places_maximum_toujours_appliquees_a_l_organisateur(self):
        self.regler(groupe_max=2)
        self.assertContains(self.ajouter(quantite=3), "2 place(s) au maximum")
        self.assertEqual(self.statut_de_a(), [])

    def test_reservation_du_public_toujours_soumise_a_l_accord(self):
        self.sur_invitation()
        self.login("a")
        self.client.post(reverse("participants:reserver", args=[self.e.pk]),
                         {"type_billet": self.std.pk, "quantite": 1, "etape": "confirmer"})
        self.assertEqual(self.statut_de_a(), ["ATTENTE"])

    def test_reservation_du_public_toujours_refusee_avant_les_ventes(self):
        self.ventes_fermees()
        self.login("a")
        self.client.post(reverse("participants:reserver", args=[self.e.pk]),
                         {"type_billet": self.std.pk, "quantite": 1, "etape": "confirmer"})
        self.assertEqual(self.statut_de_a(), [])


class PlacesSurInvitationTests(GestionBase):
    """Sur invitation, la quantité d'une réservation confirmée est celle que l'organisateur a accordée : le
    participant peut la réduire, seul l'organisateur peut l'augmenter."""

    def setUp(self):
        super().setUp()
        Evenement.objects.filter(pk=self.e.pk).update(acces=Evenement.Acces.INVITATION)
        self.e.refresh_from_db()
        self.insc = Inscription.objects.create(evenement=self.e, participant=self.a, type_billet=self.std,
                                               quantite=3, montant=30)

    def participant_demande(self, quantite):
        self.login("a")
        return self.client.post(reverse("participants:inscription_modifier", args=[self.insc.pk]),
                                {"type_billet": self.std.pk, "quantite": quantite}, follow=True)

    def organisateur_fixe(self, quantite, compte="org", type_billet=None):
        self.login(compte)
        return self.client.post(reverse("participants:participation_modifier", args=[self.insc.pk]),
                                {"categorie": self.insc.categorie, "type_billet": (type_billet or self.std).pk,
                                 "quantite": quantite}, follow=True)

    def assert_reservation(self, quantite, montant, statut="CONFIRMEE"):
        self.insc.refresh_from_db()
        self.assertEqual((self.insc.quantite, self.insc.montant, self.insc.statut), (quantite, montant, statut))

    # ---- succès
    def test_participant_peut_reduire(self):
        self.participant_demande(1)
        self.assert_reservation(1, 10)

    def test_organisateur_et_admin_peuvent_augmenter(self):
        self.organisateur_fixe(5)
        self.assert_reservation(5, 50)
        self.organisateur_fixe(6, compte="adm")
        self.assert_reservation(6, 60)

    def test_apres_augmentation_par_l_organisateur_la_nouvelle_quantite_fait_reference(self):
        self.organisateur_fixe(5)
        self.participant_demande(4)
        self.assert_reservation(4, 40)
        self.participant_demande(5)
        self.assert_reservation(4, 40)

    def test_demande_en_attente_reste_modifiable_et_soumise_a_l_accord(self):
        Inscription.objects.filter(pk=self.insc.pk).update(statut=Inscription.Statut.ATTENTE)
        self.participant_demande(5)
        self.assert_reservation(5, 50, "ATTENTE")

    def test_evenement_public_augmentation_libre(self):
        Evenement.objects.filter(pk=self.e.pk).update(acces=Evenement.Acces.OUVERT)
        self.participant_demande(5)
        self.assert_reservation(5, 50)

    # ---- échecs
    def test_participant_ne_peut_pas_augmenter(self):
        r = self.participant_demande(4)
        self.assertContains(r, "accord de l&#x27;organisateur")
        self.assert_reservation(3, 30)

    def test_controle_dans_le_modele(self):
        with self.assertRaisesMessage(ValidationError, "accord de l'organisateur"):
            self.insc.modifier(self.std, 4)
        self.assert_reservation(3, 30)

    def test_instance_perimee_ne_contourne_pas_le_controle(self):
        perimee = Inscription.objects.get(pk=self.insc.pk)
        self.insc.modifier(self.std, 1)
        with self.assertRaises(ValidationError):
            perimee.modifier(self.std, 3)
        self.assert_reservation(1, 10)

    def test_formulaire_participant_ne_propose_pas_plus_de_places(self):
        self.login("a")
        r = self.client.get(reverse("participants:inscription_modifier", args=[self.insc.pk]))
        self.assertEqual([v for v, _ in r.context["form"].fields["quantite"].choices], [1, 2, 3])
        self.assertContains(r, "Pour ajouter des places")

    def test_annuler_puis_reserver_davantage_redemande_l_accord(self):
        self.insc.annuler()
        self.login("a")
        self.client.post(reverse("participants:reserver", args=[self.e.pk]),
                         {"type_billet": self.std.pk, "quantite": 5, "etape": "confirmer"})
        nouvelle = Inscription.objects.exclude(pk=self.insc.pk).get(participant=self.a)
        self.assertEqual((nouvelle.quantite, nouvelle.statut), (5, "ATTENTE"))

    def test_organisateur_limite_par_la_capacite(self):
        Evenement.objects.filter(pk=self.e.pk).update(capacite=4)
        self.assertContains(self.organisateur_fixe(5), "Plus assez de places")
        self.assert_reservation(3, 30)

    def test_organisateur_limite_par_le_quota_du_billet(self):
        self.assertContains(self.organisateur_fixe(6, type_billet=self.vip), "Il ne reste que 5")
        self.assert_reservation(3, 30)

    def test_organisateur_limite_par_les_places_maximum(self):
        Evenement.objects.filter(pk=self.e.pk).update(groupe_max=4)
        self.assertContains(self.organisateur_fixe(5), "4 place(s) au maximum")
        self.assert_reservation(3, 30)

    def test_seul_l_organisateur_de_l_evenement_peut_augmenter(self):
        for compte, code in (("org2", 404), ("a", 403), ("b", 403)):
            with self.subTest(compte):
                self.assertEqual(self.organisateur_fixe(5, compte=compte).status_code, code)
        self.assert_reservation(3, 30)


class TypeBilletSurInvitationTests(GestionBase):
    """Sur invitation, le type de billet d'une réservation confirmée ne change qu'avec l'organisateur."""

    def setUp(self):
        super().setUp()
        Evenement.objects.filter(pk=self.e.pk).update(acces=Evenement.Acces.INVITATION)
        self.e.refresh_from_db()
        self.insc = Inscription.objects.create(evenement=self.e, participant=self.a, type_billet=self.std,
                                               quantite=2, montant=20)

    def participant_demande(self, type_billet, quantite=2):
        self.login("a")
        donnees = {"quantite": quantite}
        if type_billet:
            donnees["type_billet"] = type_billet.pk
        return self.client.post(reverse("participants:inscription_modifier", args=[self.insc.pk]), donnees, follow=True)

    def organisateur_change(self, type_billet, compte="org"):
        self.login(compte)
        return self.client.post(reverse("participants:participation_modifier", args=[self.insc.pk]),
                                {"categorie": self.insc.categorie, "type_billet": type_billet.pk, "quantite": 2},
                                follow=True)

    def assert_billet(self, type_billet, montant, quantite=2, statut="CONFIRMEE"):
        self.insc.refresh_from_db()
        self.assertEqual((self.insc.type_billet, self.insc.montant, self.insc.quantite, self.insc.statut),
                         (type_billet, montant, quantite, statut))

    def formulaire(self):
        self.login("a")
        return self.client.get(reverse("participants:inscription_modifier", args=[self.insc.pk]))

    # ---- succès
    def test_organisateur_et_admin_peuvent_changer_le_type(self):
        self.organisateur_change(self.vip)
        self.assert_billet(self.vip, 100)
        self.organisateur_change(self.std, compte="adm")
        self.assert_billet(self.std, 20)

    def test_demande_en_attente_change_de_type(self):
        Inscription.objects.filter(pk=self.insc.pk).update(statut=Inscription.Statut.ATTENTE)
        self.participant_demande(self.vip)
        self.assert_billet(self.vip, 100, statut="ATTENTE")

    def test_reduction_des_places_au_meme_type_toujours_possible(self):
        self.participant_demande(self.std, quantite=1)
        self.assert_billet(self.std, 10, quantite=1)

    def test_evenement_public_changement_libre(self):
        Evenement.objects.filter(pk=self.e.pk).update(acces=Evenement.Acces.OUVERT)
        self.assertEqual(set(self.formulaire().context["form"].fields["type_billet"].queryset), {self.std, self.vip})
        self.participant_demande(self.vip)
        self.assert_billet(self.vip, 100)

    def test_billet_sans_type_la_reduction_reste_possible(self):
        """Une invitation acceptée donne un billet sans type, au prix de l'événement."""
        Inscription.objects.filter(pk=self.insc.pk).update(type_billet=None, montant=40)
        self.assertNotIn("type_billet", self.formulaire().context["form"].fields)
        self.participant_demande(None, quantite=1)
        self.assert_billet(None, 20, quantite=1)

    # ---- échecs
    def test_participant_ne_change_pas_de_type(self):
        for ancien, nouveau in ((self.std, self.vip), (self.vip, self.std)):
            with self.subTest(f"{ancien.nom} vers {nouveau.nom}"):
                Inscription.objects.filter(pk=self.insc.pk).update(type_billet=ancien)
                r = self.participant_demande(nouveau)
                self.assertContains(r, "changer de type de billet demande l&#x27;accord")
                self.assert_billet(ancien, 20)

    def test_changement_de_type_controle_dans_le_modele(self):
        with self.assertRaisesMessage(ValidationError, "changer de type de billet"):
            self.insc.modifier(self.vip, 2)
        with self.assertRaisesMessage(ValidationError, "changer de type de billet"):
            self.insc.modifier(self.vip, 1)                       # même avec moins de places
        self.assert_billet(self.std, 20)

    def test_billet_sans_type_le_participant_n_en_choisit_pas(self):
        Inscription.objects.filter(pk=self.insc.pk).update(type_billet=None)
        self.insc.refresh_from_db()
        with self.assertRaisesMessage(ValidationError, "changer de type de billet"):
            self.insc.modifier(self.vip, 2)
        self.participant_demande(self.vip)                        # requête forgée : le champ n'existe pas
        self.assert_billet(None, 20)

    def test_formulaire_ne_propose_que_le_type_actuel(self):
        r = self.formulaire()
        self.assertEqual(list(r.context["form"].fields["type_billet"].queryset), [self.std])
        self.assertContains(r, "changer de type de billet")

    def test_organisateur_limite_par_le_quota(self):
        TypeBillet.objects.filter(pk=self.vip.pk).update(quota=1)
        self.assertContains(self.organisateur_change(self.vip), "Il ne reste que 1")
        self.assert_billet(self.std, 20)

    def test_type_d_un_autre_evenement_refuse(self):
        with self.assertRaisesMessage(ValidationError, "n'existe pas pour cet événement"):
            self.insc.modifier(self.autre_type, 2, par_organisateur=True)
        self.assert_billet(self.std, 20)

    def test_autres_comptes_ne_changent_pas_le_type(self):
        for compte, code in (("org2", 404), ("a", 403), ("b", 403)):
            with self.subTest(compte):
                self.assertEqual(self.organisateur_change(self.vip, compte=compte).status_code, code)
        self.assert_billet(self.std, 20)
