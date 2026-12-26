"""Pages « atelier » du module Événements : programme, formulaire, lieux, et leurs routes JSON."""
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from participants.models import Inscription, TypeBillet
from utilisateurs.models import Utilisateur

from .models import Categorie, Evenement, Lieu

AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


class AtelierBase(TestCase):
    def setUp(self):
        self.admin = Utilisateur.objects.create_user("adm", password="Test12345!", role="ADMIN")
        self.org = Utilisateur.objects.create_user("org", password="Test12345!", role="ORGANISATEUR")
        self.autre = Utilisateur.objects.create_user("org2", password="Test12345!", role="ORGANISATEUR")
        self.part = Utilisateur.objects.create_user("part", password="Test12345!", role="PARTICIPANT")
        self.cat = Categorie.objects.create(nom="Concert")
        self.lieu = Lieu.objects.create(nom="Théâtre", adresse="Av. 1", ville="Tunis", capacite=400)
        self.vide = Lieu.objects.create(nom="Salle vide", adresse="Rue 2", ville="Sousse", capacite=100)
        d = timezone.now() + timedelta(days=10)
        self.e = Evenement.objects.create(titre="Nuit du Malouf", description="Concert.", categorie=self.cat, lieu=self.lieu,
                                          organisateur=self.org, date_debut=d, date_fin=d + timedelta(hours=3),
                                          capacite=300, prix=Decimal("20"))

    def ajax_post(self, url, data=None):
        return self.client.post(url, data or {}, **AJAX)


class ProgrammeTests(AtelierBase):
    def test_organisateur_ne_voit_que_ses_evenements(self):
        Evenement.objects.create(titre="Autre", categorie=self.cat, lieu=self.lieu, organisateur=self.autre,
                                 date_debut=self.e.date_debut, date_fin=self.e.date_fin, capacite=10)
        self.client.force_login(self.org)
        ids = [e["id"] for e in self.client.get(reverse("evenements:mes_evenements")).context["programme_json"]["events"]]
        self.assertEqual(ids, [self.e.pk])

    def test_donnees_sans_coordonnees_des_participants(self):
        self.e.publier()
        self.part.email = "secret@exemple.tn"
        self.part.save()
        Inscription.objects.create(evenement=self.e, participant=self.part, quantite=1, montant=20)
        self.client.force_login(self.org)
        r = self.client.get(reverse("evenements:mes_evenements"))
        self.assertNotContains(r, "secret@exemple.tn")

    def test_titre_echappe(self):
        self.e.titre = "</script><script>alert(1)</script>"
        self.e.save()
        self.client.force_login(self.org)
        r = self.client.get(reverse("evenements:mes_evenements"))
        self.assertNotContains(r, "</script><script>alert(1)")


class StatutTests(AtelierBase):
    def test_publier_en_json(self):
        self.client.force_login(self.org)
        r = self.ajax_post(reverse("evenements:publier", args=[self.e.pk]))
        self.assertEqual(r.json(), {"ok": True, "statut": "PUBLIE"})

    def test_republier_un_evenement_annule_est_refuse(self):
        self.e.publier(); self.e.annuler()
        self.client.force_login(self.org)
        r = self.ajax_post(reverse("evenements:publier", args=[self.e.pk]))
        self.assertEqual(r.status_code, 409)
        self.e.refresh_from_db()
        self.assertEqual(self.e.statut, Evenement.Statut.ANNULE)

    def test_publier_un_evenement_passe_est_refuse(self):
        Evenement.objects.filter(pk=self.e.pk).update(date_debut=timezone.now() - timedelta(days=1))
        self.client.force_login(self.org)
        self.assertEqual(self.ajax_post(reverse("evenements:publier", args=[self.e.pk])).status_code, 409)

    def test_annuler_un_brouillon_est_refuse(self):
        self.client.force_login(self.org)
        self.assertEqual(self.ajax_post(reverse("evenements:annuler", args=[self.e.pk])).status_code, 409)

    def test_autre_organisateur_refuse(self):
        self.client.force_login(self.autre)
        self.assertEqual(self.ajax_post(reverse("evenements:publier", args=[self.e.pk])).status_code, 403)


class DupliquerEtRapideTests(AtelierBase):
    def test_dupliquer_cree_un_brouillon_avec_billets_sans_reservations(self):
        TypeBillet.objects.create(evenement=self.e, nom="VIP", prix=80, quota=50)
        self.e.publier()
        Inscription.objects.create(evenement=self.e, participant=self.part, quantite=1, montant=20)
        self.client.force_login(self.org)
        r = self.ajax_post(reverse("evenements:dupliquer", args=[self.e.pk]))
        copie = Evenement.objects.get(pk=r.json()["id"])
        self.assertEqual((copie.statut, copie.titre), (Evenement.Statut.BROUILLON, "Nuit du Malouf (copie)"))
        self.assertEqual(list(copie.types_billet.values_list("nom", flat=True)), ["VIP"])
        self.assertEqual(copie.inscriptions.count(), 0)

    def test_modification_rapide_valide(self):
        self.client.force_login(self.org)
        debut = timezone.localtime(self.e.date_debut + timedelta(days=1))
        r = self.ajax_post(reverse("evenements:modifier_rapide", args=[self.e.pk]), {
            "date_debut": debut.strftime("%Y-%m-%dT%H:%M"), "date_fin": (debut + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M"),
            "capacite": 350, "prix": "25"})
        self.assertEqual(r.json(), {"ok": True})
        # mêmes champs que la fiche du programme (debut / fin)
        r = self.ajax_post(reverse("evenements:modifier_rapide", args=[self.e.pk]), {
            "debut": debut.strftime("%Y-%m-%dT%H:%M"), "fin": (debut + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M"),
            "capacite": 360, "prix": "26"})
        self.assertEqual(r.json(), {"ok": True})
        self.e.refresh_from_db()
        self.assertEqual((self.e.capacite, self.e.prix), (360, Decimal("26")))

    def test_modification_rapide_respecte_la_capacite_du_lieu(self):
        self.client.force_login(self.org)
        d = timezone.localtime(self.e.date_debut)
        r = self.ajax_post(reverse("evenements:modifier_rapide", args=[self.e.pk]), {
            "date_debut": d.strftime("%Y-%m-%dT%H:%M"), "date_fin": (d + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M"),
            "capacite": 999, "prix": "20"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("capacite", r.json()["erreurs"])

    def test_export_csv(self):
        self.client.force_login(self.org)
        r = self.client.get(reverse("evenements:export_csv"))
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("Nuit du Malouf", r.content.decode("utf-8"))


class FormulaireTests(AtelierBase):
    def donnees(self, **extra):
        d = timezone.localtime(timezone.now() + timedelta(days=20)).replace(second=0, microsecond=0)
        return {"titre": "Gala", "description": "Soirée.", "categorie": self.cat.pk, "lieu": self.lieu.pk,
                "date_debut": d.strftime("%Y-%m-%dT%H:%M"), "date_fin": (d + timedelta(hours=4)).strftime("%Y-%m-%dT%H:%M"),
                "capacite": 200, "prix": "30", **extra}

    def test_page_creation_et_prerempli_par_lieu(self):
        self.client.force_login(self.org)
        r = self.client.get(reverse("evenements:creer") + f"?lieu={self.lieu.pk}")
        self.assertContains(r, 'id="pg-form"')
        self.assertEqual(r.context["formulaire_json"]["valeurs"]["lieu"], self.lieu.pk)

    def test_creation_avec_types_de_billets(self):
        self.client.force_login(self.org)
        r = self.client.post(reverse("evenements:creer"), {**self.donnees(), "tk_nom": ["Standard", "VIP"],
                                                           "tk_prix": ["30", "90"], "tk_quota": ["", "20"]})
        self.assertRedirects(r, reverse("evenements:mes_evenements"), fetch_redirect_response=False)
        e = Evenement.objects.get(titre="Gala")
        self.assertEqual(list(e.types_billet.order_by("prix").values_list("nom", "quota")), [("Standard", None), ("VIP", 20)])

    def test_billet_invalide_bloque_la_creation(self):
        self.client.force_login(self.org)
        r = self.client.post(reverse("evenements:creer"), {**self.donnees(), "tk_nom": ["VIP"], "tk_prix": ["-5"], "tk_quota": [""]})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Evenement.objects.filter(titre="Gala").exists())
        self.assertContains(r, "prix invalide")

    def test_erreurs_serveur_affichees(self):
        self.client.force_login(self.org)
        r = self.client.post(reverse("evenements:creer"), self.donnees(capacite=5000))
        self.assertContains(r, "data-server")

    def test_creer_et_ajouter_un_autre(self):
        self.client.force_login(self.org)
        r = self.client.post(reverse("evenements:creer"), {**self.donnees(), "_ensuite": "autre"})
        self.assertRedirects(r, reverse("evenements:creer"), fetch_redirect_response=False)

    def test_page_modification(self):
        self.client.force_login(self.org)
        r = self.client.get(reverse("evenements:modifier", args=[self.e.pk]))
        self.assertContains(r, 'value="Nuit du Malouf"')
        self.assertEqual(r.context["formulaire_json"]["valeurs"]["categorie"], self.cat.pk)


class LieuxTests(AtelierBase):
    def test_page_lieux(self):
        self.client.force_login(self.org)
        d = self.client.get(reverse("evenements:lieux")).context["lieux_json"]
        theatre = next(l for l in d["lieux"] if l["id"] == self.lieu.pk)
        self.assertEqual((theatre["nb_evenements"], len(theatre["evs"]), d["peut_gerer"]), (1, 1, False))

    def test_creation_json_et_doublon(self):
        self.client.force_login(self.org)
        r = self.ajax_post(reverse("evenements:lieu_creer"), {"nom": "Dar Ennejma", "adresse": "Sidi Bou", "ville": "Tunis", "capacite": 120})
        self.assertTrue(r.json()["ok"])
        r = self.ajax_post(reverse("evenements:lieu_creer"), {"nom": "dar ennejma", "adresse": "x", "ville": "tunis", "capacite": 10})
        self.assertEqual(r.status_code, 400)
        self.assertIn("nom", r.json()["erreurs"])

    def test_modifier_et_supprimer_reserves_a_l_admin(self):
        self.client.force_login(self.org)
        self.assertEqual(self.ajax_post(reverse("evenements:lieu_supprimer", args=[self.vide.pk])).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.ajax_post(reverse("evenements:lieu_supprimer", args=[self.lieu.pk])).status_code, 409)   # utilisé
        self.assertEqual(self.ajax_post(reverse("evenements:lieu_supprimer", args=[self.vide.pk])).json(), {"ok": True})
        r = self.ajax_post(reverse("evenements:lieu_modifier", args=[self.lieu.pk]), {"nom": "Théâtre", "adresse": "Av. 1", "ville": "Tunis", "capacite": 100})
        self.assertEqual(r.status_code, 400)   # un événement à venir prévoit 300 places
