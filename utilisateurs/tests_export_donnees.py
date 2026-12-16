"""Tâche 17, partie 4 : « Télécharger mes données »."""
import json
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from evenements.models import Categorie, DemandeEvenement, Evenement, Lieu
from participants.models import Inscription
from prestataires.models import Prestataire

from . import cles_acces, export_donnees
from .journal import journaliser
from .models import CleAcces, JournalAction, Utilisateur
from .tests_cles_acces import CRED_ID, credential

MDP = "Mdp-12345!"
A = JournalAction.Action
URL = reverse("utilisateurs:donnees_telecharger")
RETOUR = reverse("utilisateurs:profil") + "?onglet=donnees"


@override_settings(EVENZA_URL_PUBLIQUE="http://localhost:8000", WEBAUTHN_RP_ID="localhost",
                   WEBAUTHN_ORIGINE="http://localhost:8000")
class ExportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        mk = Utilisateur.objects.create_user
        cls.sara = mk("sara", "sara@ex.tn", MDP, role="PARTICIPANT", first_name="Sara", last_name="Ben Ali",
                      telephone="+216 20 000 000")
        cls.orga = mk("orga", "orga@ex.tn", MDP, role="ORGANISATEUR")
        cls.omar = mk("omar", "omar@ex.tn", MDP, role="PARTICIPANT")
        d = timezone.now() + timedelta(days=10)
        cls.e = Evenement.objects.create(titre="Gala de printemps", categorie=Categorie.objects.create(nom="C"),
                                         lieu=Lieu.objects.create(nom="L", adresse="a", ville="Tunis", capacite=100),
                                         organisateur=cls.orga, date_debut=d, date_fin=d + timedelta(hours=2),
                                         capacite=10, statut="PUBLIE")
        cls.billet = Inscription.inscrire(cls.e, cls.sara)
        Inscription.inscrire(cls.e, cls.omar)
        DemandeEvenement.objects.create(client=cls.sara, titre="Mariage de Sara", description="x",
                                        date_souhaitee=timezone.localdate() + timedelta(days=40), nb_invites=80)
        cls.cle = CleAcces.objects.create(utilisateur=cls.sara, credential_id=CRED_ID, cle_publique=b"cle-publique",
                                          compteur=5, nom_appareil="iPhone de Sara")
        journaliser(cls.sara, cls.sara, A.MOT_DE_PASSE_MODIFIE, origine="profil")

    def setUp(self):
        cache.clear()
        self.client.force_login(self.sara)

    def telecharger(self, mdp=MDP):
        return self.client.post(URL, {"mot_de_passe": mdp})

    def test_carte_au_dessus_de_supprimer(self):
        r = self.client.get(RETOUR)
        contenu = r.content.decode()
        self.assertIn("Télécharger mes données", contenu)
        self.assertLess(contenu.index('id="t-export"'), contenu.index(reverse("utilisateurs:supprimer_mon_compte")))

    def test_fichier_json_lisible(self):
        r = self.telecharger()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/json; charset=utf-8")
        self.assertEqual(r["Content-Disposition"],
                         f'attachment; filename="evenza-mes-donnees-{timezone.localdate():%Y-%m-%d}.json"')
        texte = r.content.decode("utf-8")
        self.assertIn('\n  "profil": {', texte)                          # indenté
        self.assertIn("Évenza", texte)                                    # accents lisibles
        d = json.loads(texte)
        self.assertEqual(d["profil"]["email"], "sara@ex.tn")
        self.assertEqual(d["profil"]["telephone"], "+216 20 000 000")
        self.assertEqual(d["profil"]["role"], "Participant")
        self.assertIn("date_inscription", d["profil"])
        self.assertEqual([b["evenement"] for b in d["billets"]], ["Gala de printemps"])   # seulement les siens
        self.assertEqual([x["titre"] for x in d["demandes"]], ["Mariage de Sara"])
        self.assertIsNone(d["fiche_prestataire"])
        self.assertEqual(d["appareils_face_id"][0]["nom"], "iPhone de Sara")
        self.assertEqual(set(d["appareils_face_id"][0]), {"nom", "ajoute_le", "derniere_utilisation"})
        self.assertEqual(len(d["sessions_actives"]), 1)
        self.assertTrue(any("mot de passe" in e["description"].lower() for e in d["journal"]))

    def test_aucune_donnee_secrete(self):
        texte = self.telecharger().content.decode("utf-8")
        self.assertNotIn(self.sara.password, texte)
        self.assertNotIn("pbkdf2", texte)
        self.assertNotIn("cle-publique", texte)
        self.assertNotIn(cles_acces.b64url(CRED_ID), texte)
        self.assertNotIn(CRED_ID.decode(), texte)
        self.assertNotIn(str(self.billet.code_billet), texte)
        self.assertNotIn(self.client.session.session_key, texte)
        for mot in ('"mot_de_passe"', '"jeton', '"code"', '"cle_publique"', '"credential'):
            self.assertNotIn(mot, texte)

    def test_fiche_prestataire(self):
        Prestataire.objects.create(compte=self.sara, nom="Traiteur Sara", email="t@ex.tn")
        d = json.loads(self.telecharger().content)
        self.assertEqual(d["fiche_prestataire"]["nom"], "Traiteur Sara")

    def test_journal_sans_details_sensibles(self):
        self.telecharger()
        e = JournalAction.objects.get(action=A.EXPORT_DONNEES)
        self.assertEqual((e.acteur, e.cible, e.details), (self.sara, self.sara, {"verification": "mot_de_passe"}))

    def test_mauvais_mot_de_passe(self):
        r = self.telecharger("faux")
        self.assertRedirects(r, RETOUR, fetch_redirect_response=False)
        self.assertFalse(JournalAction.objects.filter(action=A.EXPORT_DONNEES).exists())

    def test_un_export_toutes_les_10_minutes(self):
        self.assertEqual(self.telecharger().status_code, 200)
        r = self.telecharger()
        self.assertRedirects(r, RETOUR, fetch_redirect_response=False)
        self.assertEqual(JournalAction.objects.filter(action=A.EXPORT_DONNEES).count(), 1)
        JournalAction.objects.filter(action=A.EXPORT_DONNEES).update(date=timezone.now() - timedelta(minutes=11))
        self.assertEqual(self.telecharger().status_code, 200)

    def test_get_sans_autorisation(self):
        r = self.client.get(URL)
        self.assertRedirects(r, RETOUR, fetch_redirect_response=False)
        self.assertFalse(JournalAction.objects.filter(action=A.EXPORT_DONNEES).exists())

    def test_anonyme_renvoye_a_la_connexion(self):
        self.client.logout()
        r = self.client.post(URL, {"mot_de_passe": MDP})
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("utilisateurs:login"), r["Location"])

    # ---------------------------------------------------------------- compte sans mot de passe : Face ID
    def verifier_face_id(self, compte):
        self.client.force_login(compte)
        r = self.client.post(reverse("utilisateurs:donnees_face_id_options"))
        self.assertEqual(r.status_code, 200)
        with mock.patch.object(cles_acces, "verifier_reponse_connexion",
                               return_value=SimpleNamespace(new_sign_count=9)):
            return self.client.post(reverse("utilisateurs:donnees_face_id_verifier"),
                                    json.dumps({"credential": credential()}), content_type="application/json")

    def sans_mot_de_passe(self):
        Utilisateur.objects.filter(pk=self.sara.pk).update(password="!inutilisable")
        self.sara.refresh_from_db()
        self.client.force_login(self.sara)            # le hachage de session suit le mot de passe

    def test_sans_mot_de_passe_face_id(self):
        self.sans_mot_de_passe()
        page = self.client.get(RETOUR)
        self.assertContains(page, "Vérifier avec Face ID et télécharger")
        r = self.verifier_face_id(self.sara)
        self.assertEqual(r.json(), {"ok": True, "url": URL})
        r = self.client.get(URL)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(JournalAction.objects.get(action=A.EXPORT_DONNEES).details, {"verification": "face_id"})
        # autorisation à usage unique
        self.assertEqual(self.client.get(URL).status_code, 302)

    def test_face_id_cle_d_un_autre_compte_refusee(self):
        CleAcces.objects.create(utilisateur=self.omar, credential_id=b"cle-omar", cle_publique=b"pk",
                                nom_appareil="PC d'Omar")
        r = self.verifier_face_id(self.omar)                        # la clé appartient à Sara
        self.assertEqual(r.status_code, 400)
        self.assertNotIn(export_donnees.SESSION_AUTORISATION, self.client.session)

    def test_sans_mot_de_passe_aucun_mot_de_passe_accepte(self):
        self.sans_mot_de_passe()
        self.assertRedirects(self.telecharger(MDP), RETOUR, fetch_redirect_response=False)
