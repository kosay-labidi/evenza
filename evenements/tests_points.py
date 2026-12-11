"""Points 1 à 5 du formulaire « Nouvel événement » : accès sur invitation, codes promo, early-bird,
ouverture des ventes, places max. par réservation, couleur d'accent."""
from datetime import timedelta
from decimal import Decimal

from django.core import mail
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from participants.models import Inscription

from .models import CodePromo, Evenement
from .tests_atelier import AJAX, AtelierBase


def fmt(d):
    return timezone.localtime(d).strftime("%Y-%m-%dT%H:%M")


class FormulairePointsTests(AtelierBase):
    def donnees(self, **extra):
        d = timezone.localtime(timezone.now() + timedelta(days=20)).replace(second=0, microsecond=0)
        self.debut = d
        return {"titre": "Gala", "description": "Soirée.", "categorie": self.cat.pk, "lieu": self.lieu.pk,
                "date_debut": fmt(d), "date_fin": fmt(d + timedelta(hours=4)), "capacite": 200, "prix": "30",
                "pc_present": "1", **extra}

    def creer(self, **extra):
        self.client.force_login(self.org)
        return self.client.post(reverse("evenements:creer"), self.donnees(**extra))

    def test_tous_les_champs_enregistres(self):
        d = self.donnees()
        r = self.creer(acces="invitation", age_min="18", ouverture="date",
                       ventes_debut=fmt(timezone.now() + timedelta(days=2)), groupe_max="4",
                       early_bird="on", prix_early="20", early_jusqu_au=(self.debut - timedelta(days=5)).date().isoformat(),
                       couleur="autre", couleur_perso="#3f5e8c",
                       pc_code=["vip20", "MOINS5"], pc_val=["20", "5"], pc_type=["%", "DT"], pc_limite=["50", ""])
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        e = Evenement.objects.get(titre="Gala")
        self.assertEqual((e.acces, e.age_min, e.groupe_max, e.prix_early, e.couleur),
                         ("invitation", 18, 4, Decimal("20"), "#3F5E8C"))
        self.assertIsNotNone(e.ventes_debut)
        self.assertEqual(sorted(e.codes_promo.values_list("code", "type", "limite")),
                         [("MOINS5", "DT", None), ("VIP20", "%", 50)])

    def test_interrupteurs_desactives_ne_sont_pas_enregistres(self):
        self.creer(ouverture="publication", ventes_debut=fmt(timezone.now() + timedelta(days=2)),
                   prix_early="20", early_jusqu_au="2030-01-01")          # case early-bird non cochée
        e = Evenement.objects.get(titre="Gala")
        self.assertIsNone(e.ventes_debut)
        self.assertIsNone(e.prix_early)

    def test_ancien_formulaire_garde_les_valeurs_par_defaut(self):
        self.client.force_login(self.org)
        d = self.donnees()
        d.pop("pc_present")
        self.client.post(reverse("evenements:creer"), d)
        e = Evenement.objects.get(titre="Gala")
        self.assertEqual((e.acces, e.groupe_max, e.couleur), ("ouvert", 10, "#B8996F"))

    def test_early_bird_plus_cher_refuse(self):
        r = self.creer(early_bird="on", prix_early="40", early_jusqu_au=(timezone.now() + timedelta(days=3)).date().isoformat())
        self.assertEqual(r.status_code, 200)
        self.assertIn("prix_early", r.context["form"].errors)

    def test_ventes_apres_le_debut_refusees(self):
        r = self.creer(ouverture="date", ventes_debut=fmt(timezone.now() + timedelta(days=40)))
        self.assertIn("ventes_debut", r.context["form"].errors)

    def test_code_promo_invalide_refuse(self):
        r = self.creer(pc_code=["AB"], pc_val=["10"], pc_type=["%"], pc_limite=[""])
        self.assertEqual(r.status_code, 200)
        r = self.creer(pc_code=["TROP"], pc_val=["150"], pc_type=["%"], pc_limite=[""])
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Evenement.objects.filter(titre="Gala").exists())

    def test_modification_synchronise_les_codes_et_garde_le_compteur(self):
        CodePromo.objects.create(evenement=self.e, code="GARDE", valeur=10, utilisations=3)
        CodePromo.objects.create(evenement=self.e, code="RETIRE", valeur=10)
        self.client.force_login(self.org)
        d = self.donnees(titre=self.e.titre, pc_code=["GARDE", "NOUVEAU"], pc_val=["15", "5"], pc_type=["%", "DT"],
                         pc_limite=["", "2"])
        r = self.client.post(reverse("evenements:modifier", args=[self.e.pk]), d)
        self.assertEqual(r.status_code, 302)
        codes = {c.code: c for c in self.e.codes_promo.all()}
        self.assertEqual(set(codes), {"GARDE", "NOUVEAU"})
        self.assertEqual((codes["GARDE"].valeur, codes["GARDE"].utilisations), (Decimal("15"), 3))

    def test_page_modification_preremplie(self):
        self.e.acces, self.e.groupe_max = "invitation", 4
        self.e.save()
        CodePromo.objects.create(evenement=self.e, code="ETE", valeur=10)
        self.client.force_login(self.org)
        r = self.client.get(reverse("evenements:modifier", args=[self.e.pk]))
        j = r.context["formulaire_json"]
        self.assertEqual((j["valeurs"]["acces"], j["valeurs"]["groupe_max"]), ("invitation", "4"))
        self.assertEqual(j["pc"][0][0], "ETE")


class ReservationPointsTests(AtelierBase):
    def setUp(self):
        super().setUp()
        self.e.publier()
        self.client.force_login(self.part)

    def reserver(self, **data):
        url = reverse("participants:reserver", args=[self.e.pk])
        return self.client.post(url, {"quantite": 1, "etape": "confirmer", **data})

    def test_ventes_pas_encore_ouvertes(self):
        self.e.ventes_debut = timezone.now() + timedelta(days=2)
        self.e.save()
        self.reserver()
        self.assertFalse(Inscription.objects.exists())
        with self.assertRaises(ValidationError):
            Inscription.inscrire(self.e, self.part)

    def test_groupe_max(self):
        self.e.groupe_max = 2
        self.e.save()
        r = self.reserver(quantite=3)
        self.assertEqual(r.status_code, 200)             # 3 n'est pas proposé : refusé par le formulaire
        self.assertFalse(Inscription.objects.exists())
        with self.assertRaises(ValidationError):
            Inscription.inscrire(self.e, self.part, quantite=3)

    def test_early_bird_applique(self):
        self.e.prix_early, self.e.early_jusqu_au = Decimal("12"), timezone.localdate() + timedelta(days=2)
        self.e.save()
        self.reserver(quantite=2)
        self.assertEqual(Inscription.objects.get().montant, Decimal("24"))

    def test_early_bird_termine(self):
        self.e.prix_early, self.e.early_jusqu_au = Decimal("12"), timezone.localdate() - timedelta(days=1)
        self.e.save()
        self.reserver()
        self.assertEqual(Inscription.objects.get().montant, Decimal("20"))

    def test_code_promo_pourcentage_et_compteur(self):
        c = CodePromo.objects.create(evenement=self.e, code="DIX", valeur=10, limite=1)
        self.reserver(quantite=2, code_promo="dix")
        insc = Inscription.objects.get()
        self.assertEqual((insc.montant, insc.code_promo_id), (Decimal("36.00"), c.pk))
        c.refresh_from_db()
        self.assertEqual(c.utilisations, 1)

    def test_code_promo_epuise_ou_inconnu(self):
        CodePromo.objects.create(evenement=self.e, code="FINI", valeur=5, type="DT", limite=1, utilisations=1)
        r = self.reserver(code_promo="FINI")
        self.assertContains(r, "nombre de fois prévu")
        r = self.reserver(code_promo="INCONNU")
        self.assertContains(r, "existe pas")
        self.assertFalse(Inscription.objects.exists())

    def test_code_promo_en_dinars_jamais_negatif(self):
        CodePromo.objects.create(evenement=self.e, code="GROS", valeur=50, type="DT")
        self.reserver(code_promo="GROS")
        self.assertEqual(Inscription.objects.get().montant, Decimal("0"))

    def test_sur_invitation_devient_une_demande(self):
        self.e.acces = "invitation"
        self.e.save()
        self.reserver()
        self.assertEqual(Inscription.objects.get().statut, Inscription.Statut.ATTENTE)


class DemandesTests(AtelierBase):
    def setUp(self):
        super().setUp()
        self.e.acces, self.e.capacite = "invitation", 3
        self.e.save()
        self.e.publier()
        self.part.email = "p@exemple.tn"
        self.part.save()
        self.d = Inscription.inscrire(self.e, self.part, quantite=2)
        self.url = reverse("evenements:demandes", args=[self.e.pk])

    def test_accepter_envoie_un_email(self):
        self.client.force_login(self.org)
        with self.captureOnCommitCallbacks(execute=True):
            r = self.ajax_post(self.url, {"decision": "ok", "ids": str(self.d.pk)})
        self.assertEqual(r.json()["ok"], True)
        self.d.refresh_from_db()
        self.assertEqual(self.d.statut, Inscription.Statut.CONFIRMEE)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("invitation", mail.outbox[0].subject.lower())

    def test_refuser_envoie_un_email(self):
        self.client.force_login(self.org)
        with self.captureOnCommitCallbacks(execute=True):
            self.ajax_post(self.url, {"decision": "non", "ids": str(self.d.pk)})
        self.d.refresh_from_db()
        self.assertEqual(self.d.statut, Inscription.Statut.ANNULEE)
        self.assertEqual(len(mail.outbox), 1)

    def test_accepter_sans_place_refuse(self):
        Inscription.objects.create(evenement=self.e, participant=self.autre, quantite=2,
                                   statut=Inscription.Statut.CONFIRMEE)
        self.client.force_login(self.org)
        r = self.ajax_post(self.url, {"decision": "tout"})
        self.assertEqual(r.status_code, 409)
        self.d.refresh_from_db()
        self.assertEqual(self.d.statut, Inscription.Statut.ATTENTE)

    def test_pas_de_promotion_automatique(self):
        autre = Inscription.objects.create(evenement=self.e, participant=self.autre, quantite=1,
                                           statut=Inscription.Statut.CONFIRMEE)
        autre.annuler()
        self.d.refresh_from_db()
        self.assertEqual(self.d.statut, Inscription.Statut.ATTENTE)   # c'est l'organisateur qui décide

    def test_autre_organisateur_interdit(self):
        self.client.force_login(self.autre)
        r = self.ajax_post(self.url, {"decision": "ok", "ids": str(self.d.pk)})
        self.assertEqual(r.status_code, 403)

    def test_donnees_programme(self):
        self.client.force_login(self.org)
        ev = self.client.get(reverse("evenements:mes_evenements")).context["programme_json"]["events"][0]
        self.assertEqual((ev["acces"], ev["ins"][0][6]), ("invitation", self.d.pk))


class CodesPromoFicheTests(AtelierBase):
    def test_creer_et_supprimer(self):
        self.client.force_login(self.org)
        url = reverse("evenements:promos", args=[self.e.pk])
        r = self.ajax_post(url, {"code": "NOEL", "type": "%", "valeur": "15", "limite": ""})
        self.assertEqual(r.json()["ok"], True)
        r = self.ajax_post(url, {"code": "NOEL", "type": "%", "valeur": "15"})
        self.assertEqual(r.status_code, 400)                         # doublon
        r = self.ajax_post(url, {"code": "MAX", "type": "%", "valeur": "150"})
        self.assertEqual(r.status_code, 400)                         # > 100 %
        r = self.ajax_post(reverse("evenements:promo_supprimer", args=[self.e.pk]), {"code": "NOEL"})
        self.assertEqual(r.json()["ok"], True)
        self.assertFalse(self.e.codes_promo.exists())

    def test_autre_organisateur_interdit(self):
        self.client.force_login(self.autre)
        r = self.ajax_post(reverse("evenements:promos", args=[self.e.pk]), {"code": "NOEL", "type": "%", "valeur": "5"})
        self.assertEqual(r.status_code, 403)


# ---- Corrections : code promo libéré, modifier() et groupe_max, early-bird + types, inscription simple, admin ----
class CodePromoLibereTests(AtelierBase):
    """1. Une réservation annulée (participant, organisateur, demande refusée) rend son utilisation du code promo."""

    def setUp(self):
        super().setUp()
        self.e.publier()
        self.code = CodePromo.objects.create(evenement=self.e, code="UNE", valeur=10, limite=1)

    def test_annuler_libere_le_code(self):
        insc = Inscription.inscrire(self.e, self.part, code_promo=self.code)
        self.code.refresh_from_db()
        self.assertEqual(self.code.utilisations, 1)
        self.client.force_login(self.part)
        self.client.post(reverse("participants:annuler", args=[insc.pk]))
        insc.refresh_from_db()
        self.code.refresh_from_db()
        self.assertEqual((insc.statut, self.code.utilisations), (Inscription.Statut.ANNULEE, 0))

    def test_annulation_par_organisateur_libere_le_code(self):
        insc = Inscription.inscrire(self.e, self.part, code_promo=self.code)
        self.client.force_login(self.org)
        self.client.post(reverse("participants:inscription_annuler", args=[insc.pk]))
        self.code.refresh_from_db()
        self.assertEqual(self.code.utilisations, 0)

    def test_refuser_une_demande_libere_le_code(self):
        self.e.acces = "invitation"
        self.e.save()
        d = Inscription.inscrire(self.e, self.part, code_promo=self.code)
        self.client.force_login(self.org)
        self.ajax_post(reverse("evenements:demandes", args=[self.e.pk]), {"decision": "non", "ids": str(d.pk)})
        d.refresh_from_db()
        self.code.refresh_from_db()
        self.assertEqual((d.statut, self.code.utilisations), (Inscription.Statut.ANNULEE, 0))

    def test_code_limite_a_un_redevient_utilisable(self):
        insc = Inscription.inscrire(self.e, self.part, code_promo=self.code)
        self.code.refresh_from_db()
        self.assertTrue(self.code.epuise)
        insc.annuler()
        self.code.refresh_from_db()
        self.assertFalse(self.code.epuise)
        autre = Inscription.inscrire(self.e, self.autre, code_promo=self.code)   # un autre peut maintenant l'utiliser
        self.assertEqual(autre.code_promo_id, self.code.pk)

    def test_jamais_en_dessous_de_zero(self):
        insc = Inscription.objects.create(evenement=self.e, participant=self.part, code_promo=self.code)
        insc.annuler()                                     # utilisations déjà à 0
        insc.annuler()                                     # deuxième annulation : rien à rendre
        self.code.refresh_from_db()
        self.assertEqual(self.code.utilisations, 0)


class ModifierGroupeMaxTests(AtelierBase):
    """2. modifier() respecte groupe_max, et le formulaire ne propose que 1..groupe_max."""

    def setUp(self):
        super().setUp()
        self.e.groupe_max = 4
        self.e.save()
        self.e.publier()
        self.insc = Inscription.inscrire(self.e, self.part, quantite=2)

    def test_modifier_au_dela_de_groupe_max_refuse(self):
        with self.assertRaises(ValidationError) as cm:
            self.insc.modifier(None, 10)
        self.assertIn("4 place(s) au maximum", " ".join(cm.exception.messages))
        self.insc.refresh_from_db()
        self.assertEqual(self.insc.quantite, 2)

    def test_formulaire_ne_propose_que_groupe_max(self):
        from participants.forms import ModificationReservationForm
        form = ModificationReservationForm(inscription=self.insc)
        self.assertEqual([c[0] for c in form.fields["quantite"].choices], [1, 2, 3, 4])
        self.client.force_login(self.part)
        r = self.client.post(reverse("participants:inscription_modifier", args=[self.insc.pk]), {"quantite": 10})
        self.assertEqual(r.status_code, 200)               # 10 n'est pas un choix valide
        self.insc.refresh_from_db()
        self.assertEqual(self.insc.quantite, 2)


class EarlyBirdTypesTests(AtelierBase):
    """3. Early-bird + types de billets : erreur sur prix_early (l'early-bird ne vaut que pour le prix de base)."""
    donnees, creer = FormulairePointsTests.donnees, FormulairePointsTests.creer

    def setUp(self):
        super().setUp()
        self.donnees()                                     # fixe self.debut (date de début du formulaire)

    def test_early_bird_avec_type_de_billet_refuse(self):
        r = self.creer(early_bird="on", prix_early="20",
                       early_jusqu_au=(self.debut - timedelta(days=5)).date().isoformat(),
                       tk_nom=["VIP"], tk_prix=["50"], tk_quota=[""])
        self.assertEqual(r.status_code, 200)
        self.assertIn("chaque type garde son prix", " ".join(r.context["form"].errors["prix_early"]))
        self.assertFalse(Evenement.objects.filter(titre="Gala").exists())

    def test_early_bird_sans_type_accepte(self):
        r = self.creer(early_bird="on", prix_early="20",
                       early_jusqu_au=(self.debut - timedelta(days=5)).date().isoformat())
        self.assertEqual(r.status_code, 302)


class InscriptionSimpleCodePromoTests(AtelierBase):
    """4. Inscription simple : redirige vers la réservation en 3 étapes si l'événement a un code promo."""

    def setUp(self):
        super().setUp()
        self.e.publier()
        self.client.force_login(self.part)

    def test_redirige_vers_reserver_si_code_promo(self):
        CodePromo.objects.create(evenement=self.e, code="ETE", valeur=10)
        r = self.client.post(reverse("participants:inscrire", args=[self.e.pk]))
        self.assertRedirects(r, reverse("participants:reserver", args=[self.e.pk]), fetch_redirect_response=False)
        self.assertFalse(Inscription.objects.exists())

    def test_sans_code_promo_inchange(self):
        self.client.post(reverse("participants:inscrire", args=[self.e.pk]))
        self.assertEqual(Inscription.objects.get().statut, Inscription.Statut.CONFIRMEE)


class AdminCodePromoTests(AtelierBase):
    """5. Admin : CodePromo enregistré, inline dans Evenement, fieldset « Accès et ventes »."""

    def test_admin(self):
        from django.contrib import admin
        self.assertIn(CodePromo, admin.site._registry)
        ea = admin.site._registry[Evenement]
        self.assertIn("CodePromoInline", [i.__name__ for i in ea.inlines])
        acces = dict(ea.fieldsets)["Accès et ventes"]["fields"]
        self.assertEqual(set(acces), {"acces", "age_min", "ventes_debut", "groupe_max", "prix_early",
                                      "early_jusqu_au", "couleur"})
        self.client.force_login(self.admin)
        self.admin.is_staff = self.admin.is_superuser = True
        self.admin.save()
        self.assertEqual(self.client.get(reverse("admin:evenements_evenement_change", args=[self.e.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin:evenements_codepromo_changelist")).status_code, 200)


class GroupeMaxMenuTests(AtelierBase):
    """6. Le menu « Places max. par réservation » propose 1 à 10."""

    def test_options_1_a_10(self):
        import re
        self.client.force_login(self.org)
        html = self.client.get(reverse("evenements:creer")).content.decode()
        select = re.search(r'<select id="groupe_max".*?</select>', html, re.S).group(0)
        self.assertEqual(re.findall(r"<option[^>]*>(\d+)</option>", select), [str(i) for i in range(1, 11)])
