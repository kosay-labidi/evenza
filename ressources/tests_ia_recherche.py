"""Tests pour le filtre ia_ids sur la liste des ressources."""
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from .models import Categorie, Etat, Ressource

URL = reverse("ressources:liste")


def creer_ressource(nom, categorie=Categorie.MOBILIER, etat=Etat.BON, quantite=10):
    return Ressource.objects.create(
        nom=nom, categorie=categorie, quantite_totale=quantite, etat=etat
    )


class IaIdsFiltrageTests(TestCase):
    """Le param ?ia_ids= filtre la liste côté serveur (produit par la vue IA)."""

    def setUp(self):
        self.minibus = creer_ressource(
            "Minibus 20 places", categorie=Categorie.VEHICULE, quantite=3
        )
        self.chaises = creer_ressource("Chaises Bistrot", quantite=150)
        self.projecteur = creer_ressource(
            "Projecteur lyre", categorie=Categorie.SON_LUMIERE
        )

    # ── cas 1 : un seul ID → une seule carte ──────────────────────────────────
    def test_ia_vehicule_affiche_minibus(self):
        """IA 'un grand vehicule' → seul le Minibus doit apparaître."""
        resp = self.client.get(URL + f"?ia_ids={self.minibus.pk}")
        self.assertEqual(resp.status_code, 200)
        ressources = list(resp.context["ressources"])
        self.assertEqual(len(ressources), 1)
        self.assertEqual(ressources[0].pk, self.minibus.pk)

    # ── cas 2 : ia_ids vide → liste vide (IA a renvoyé 0 résultats) ──────────
    def test_ia_sans_resultat_liste_vide(self):
        resp = self.client.get(URL + "?ia_ids=")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(list(resp.context["ressources"]), [])

    # ── cas 3 : ia_ids ignore le paramètre q ─────────────────────────────────
    def test_ia_ids_prime_sur_q(self):
        """Quand ia_ids est présent, ?q= est ignoré (pas de double filtrage)."""
        resp = self.client.get(URL + f"?ia_ids={self.minibus.pk}&q=chaises")
        ressources = list(resp.context["ressources"])
        self.assertEqual(len(ressources), 1)
        self.assertEqual(ressources[0].pk, self.minibus.pk)

    # ── cas 4 : filtre catégorie s'applique sur les IDs IA ───────────────────
    def test_ia_ids_avec_filtre_categorie(self):
        """ia_ids + categorie : seuls les IDs dont la catégorie correspond."""
        ids = f"{self.minibus.pk},{self.chaises.pk}"
        resp = self.client.get(URL + f"?ia_ids={ids}&categorie=vehicule")
        ressources = list(resp.context["ressources"])
        self.assertEqual(len(ressources), 1)
        self.assertEqual(ressources[0].pk, self.minibus.pk)

    # ── cas 5 : recherche classique fonctionne toujours ──────────────────────
    def test_recherche_classique_minibus(self):
        resp = self.client.get(URL + "?q=minibus")
        ressources = list(resp.context["ressources"])
        self.assertEqual(len(ressources), 1)
        self.assertEqual(ressources[0].pk, self.minibus.pk)

    # ── cas 6 : effacer → toutes les ressources reviennent ───────────────────
    def test_effacer_revient_a_liste_complete(self):
        resp = self.client.get(URL)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["ressources"].count(), 3)

    # ── cas 7 : contexte ia_active positionné correctement ───────────────────
    def test_ia_active_dans_contexte(self):
        resp = self.client.get(URL + f"?ia_ids={self.minibus.pk}")
        self.assertTrue(resp.context["ia_active"])

    def test_ia_active_absent_sans_param(self):
        resp = self.client.get(URL)
        self.assertFalse(resp.context["ia_active"])

    # ── cas 8 : intégration end-to-end avec mock de l'IA ─────────────────────
    @patch("ressources.services_ia.recherche_intelligente", return_value=[])
    def test_ia_endpoint_vehicule_renvoie_minibus_id(self, mock_ia):
        """L'endpoint /ia/recherche/ renvoie bien l'ID du Minibus."""
        mock_ia.return_value = [self.minibus.pk]
        resp = self.client.get(
            reverse("ressources:ia_recherche") + "?q=un+grand+vehicule"
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data["indisponible"])
        self.assertIn(self.minibus.pk, data["ids"])
