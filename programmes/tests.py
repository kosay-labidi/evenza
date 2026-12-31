import json
from types import SimpleNamespace
from datetime import timedelta

from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from unittest.mock import patch

from evenements.models import Categorie, Evenement, Lieu
from utilisateurs.models import Utilisateur

from .models import Seance


class ProgrammesAccueilTests(TestCase):
    """Page d'entrée du module Programmes : accessible directement, limitée aux événements gérés."""

    @classmethod
    def setUpTestData(cls):
        cls.orga = Utilisateur.objects.create_user("orga", password="Mdp-12345!", role="ORGANISATEUR")
        autre = Utilisateur.objects.create_user("autre", password="Mdp-12345!", role="ORGANISATEUR")
        lieu = Lieu.objects.create(nom="L", adresse="a", ville="Tunis", capacite=100)
        cat = Categorie.objects.create(nom="Conférence")
        d = timezone.now() + timedelta(days=2)
        kw = dict(categorie=cat, lieu=lieu, date_debut=d, date_fin=d + timedelta(hours=4), capacite=50)
        cls.e = Evenement.objects.create(titre="Forum IA", organisateur=cls.orga, **kw)
        e2 = Evenement.objects.create(titre="Forum voisin", organisateur=autre, **kw)
        Seance.objects.create(evenement=cls.e, titre="Ouverture", date=d)
        Seance.objects.create(evenement=e2, titre="Séance cachée", date=d)

    def test_accueil_liste_mes_evenements_et_seances(self):
        self.client.force_login(self.orga)
        r = self.client.get(reverse("programmes:index"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Forum IA"); self.assertContains(r, "Ouverture")
        self.assertNotContains(r, "Forum voisin"); self.assertNotContains(r, "Séance cachée")
        self.assertContains(r, reverse("programmes:seance_creer", args=[self.e.pk]))

    def test_recherche(self):
        self.client.force_login(self.orga)
        r = self.client.get(reverse("programmes:index"), {"q": "rien"})
        self.assertNotContains(r, reverse("programmes:seance_creer", args=[self.e.pk]))


class ProgrammesPdfPermissionsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Utilisateur.objects.create_user("pdf-admin", password="Mdp-12345!", role="ADMIN")
        cls.orga = Utilisateur.objects.create_user("pdf-orga", password="Mdp-12345!", role="ORGANISATEUR")
        cls.participant = Utilisateur.objects.create_user("pdf-participant", password="Mdp-12345!", role="PARTICIPANT")
        cls.prestataire = Utilisateur.objects.create_user("pdf-prestataire", password="Mdp-12345!", role="PRESTATAIRE")
        cls.client_user = Utilisateur.objects.create_user("pdf-client", password="Mdp-12345!", role="CLIENT")
        lieu = Lieu.objects.create(nom="Salle PDF", adresse="1 rue", ville="Tunis", capacite=100)
        categorie = Categorie.objects.create(nom="PDF")
        debut = timezone.now() + timedelta(days=3)
        cls.evenement = Evenement.objects.create(
            titre="Programme public", categorie=categorie, lieu=lieu, organisateur=cls.orga,
            date_debut=debut, date_fin=debut + timedelta(hours=2), capacite=50,
            statut=Evenement.Statut.PUBLIE,
        )
        Seance.objects.create(evenement=cls.evenement, titre="Ouverture", date=debut, description="Lancement")
        cls.brouillon = Evenement.objects.create(
            titre="Programme privé", categorie=categorie, lieu=lieu, organisateur=cls.orga,
            date_debut=debut, date_fin=debut + timedelta(hours=2), capacite=50,
        )

    def test_pdf_public_exportable_par_tous_les_roles_et_visiteur(self):
        url = reverse("programmes:export_pdf", args=[self.evenement.pk])
        for user in (None, self.admin, self.orga, self.participant, self.prestataire, self.client_user):
            if user:
                self.client.force_login(user)
            else:
                self.client.logout()
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, getattr(user, "role", "visiteur"))
            self.assertEqual(response["Content-Type"], "application/pdf")
            self.assertTrue(response.content.startswith(b"%PDF-"))
            self.assertTrue(response.content.rstrip().endswith(b"%%EOF"))

    def test_brouillon_reste_limite_a_son_organisateur_et_a_l_admin(self):
        url = reverse("programmes:export_pdf", args=[self.brouillon.pk])
        for user in (self.admin, self.orga):
            self.client.force_login(user)
            self.assertEqual(self.client.get(url).status_code, 200)
        for user in (self.participant, self.prestataire, self.client_user):
            self.client.force_login(user)
            self.assertEqual(self.client.get(url).status_code, 404)


class ProgrammeSummaryApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = Utilisateur.objects.create_user("summary-owner", password="x", role="ORGANISATEUR")
        cls.other = Utilisateur.objects.create_user("summary-other", password="x", role="ORGANISATEUR")
        lieu = Lieu.objects.create(nom="Salle résumé", adresse="1 rue", ville="Tunis", capacite=100)
        categorie = Categorie.objects.create(nom="Résumé")
        cls.start = timezone.now() + timedelta(days=4)
        cls.event = Evenement.objects.create(
            titre="Forum complet", description="Rencontre", organisateur=cls.owner,
            lieu=lieu, categorie=categorie, date_debut=cls.start,
            date_fin=cls.start + timedelta(hours=3), capacite=50,
            statut=Evenement.Statut.PUBLIE,
        )
        cls.first = Seance.objects.create(evenement=cls.event, titre="Ouverture", description="Accueil",
                                          date=cls.start + timedelta(minutes=10))
        cls.second = Seance.objects.create(evenement=cls.event, titre="Atelier final", description="Synthèse",
                                           date=cls.start + timedelta(hours=2))
        cls.draft = Evenement.objects.create(
            titre="Brouillon privé", organisateur=cls.owner, lieu=lieu, categorie=categorie,
            date_debut=cls.start, date_fin=cls.start + timedelta(hours=1), capacite=10,
        )

    def test_sends_database_event_and_all_sessions_in_chronological_order(self):
        self.client.force_login(self.owner)
        url = reverse("programmes:resume_programme", args=[self.event.pk])
        with patch("programmes.services.summarize_event_programme", return_value="Résumé bref") as summarize:
            response = self.client.post(url, data=json.dumps({"language": "fr"}), content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"summary": "Résumé bref", "language": "fr"})
        data, language = summarize.call_args.args
        self.assertEqual(language, "fr")
        self.assertEqual(data["evenement"]["titre"], "Forum complet")
        self.assertEqual([s["titre"] for s in data["seances"]], ["Ouverture", "Atelier final"])

    def test_language_is_validated_and_no_session_is_supported(self):
        self.client.force_login(self.owner)
        url = reverse("programmes:resume_programme", args=[self.draft.pk])
        bad = self.client.post(url, data=json.dumps({"language": "de"}), content_type="application/json")
        self.assertEqual(bad.status_code, 400)
        with patch("programmes.services.summarize_event_programme", return_value="A concise event summary") as summarize:
            response = self.client.post(url, data=json.dumps({"language": "en"}), content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(summarize.call_args.args[0]["seances"], [])

    def test_draft_permissions_match_pdf_export(self):
        url = reverse("programmes:resume_programme", args=[self.draft.pk])
        response = self.client.post(url, data=json.dumps({"language": "ar"}), content_type="application/json")
        self.assertEqual(response.status_code, 404)
        self.client.force_login(self.other)
        response = self.client.post(url, data=json.dumps({"language": "ar"}), content_type="application/json")
        self.assertEqual(response.status_code, 404)


class ProgrammeSummaryPromptTests(SimpleTestCase):
    @override_settings(GROQ_API_KEY_SEARCH="PRIVATE_API_KEY_SENTINEL", GROQ_SEARCH_MODEL="qwen/qwen3.8-27b")
    @patch("groq.Groq")
    def test_prompt_guides_short_synthesis_for_simple_and_complex_programmes_in_all_languages(self, groq_client):
        from programmes.services import summarize_event_programme

        groq_client.return_value.chat.completions.create.return_value = SimpleNamespace(choices=[SimpleNamespace(
            finish_reason="stop", message=SimpleNamespace(content="Résumé synthétique du programme.")
        )])
        programmes = [
            {"evenement": {"titre": "Petit concert", "description": "Musique acoustique"},
             "seances": [{"titre": "Concert", "description": "Set acoustique", "date": "18:00"}]},
            {"evenement": {"titre": "Forum scientifique", "description": "Sciences et innovation"},
             "seances": [
                 {"titre": "Conférence", "description": "Recherche récente", "date": "09:00", "lieu": "Auditorium"},
                 {"titre": "Atelier A", "description": "Exercices en groupe", "date": "10:00", "lieu": "Salle B"},
                 {"titre": "Atelier B", "description": "Pratique collaborative", "date": "11:00", "lieu": "Salle B"},
                 {"titre": "Présentation finale", "description": "Démonstrations", "date": "14:00", "lieu": "Auditorium"},
             ]},
        ]

        for programme in programmes:
            for language, language_name in (("fr", "French"), ("en", "English"), ("ar", "Modern Standard Arabic")):
                with self.subTest(programme=programme["evenement"]["titre"], language=language):
                    summarize_event_programme(programme, language)
                    kwargs = groq_client.return_value.chat.completions.create.call_args.kwargs
                    system_prompt = kwargs["messages"][0]["content"]
                    user_payload = kwargs["messages"][1]["content"]
                    self.assertIn("exactly one short", system_prompt)
                    self.assertIn("40-70 words at most", system_prompt)
                    self.assertIn("grouping similar sessions", system_prompt)
                    self.assertIn("chronological order", system_prompt)
                    self.assertIn("no language mixing", system_prompt)
                    self.assertIn(language_name, system_prompt)
                    self.assertIn(programme["evenement"]["titre"], user_payload)
                    self.assertEqual(kwargs["max_completion_tokens"], 350)


class ProgrammeSearchApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.organizer = Utilisateur.objects.create_user("search-owner", password="Mdp-12345!", role="ORGANISATEUR")
        cls.other_organizer = Utilisateur.objects.create_user("search-other", password="Mdp-12345!", role="ORGANISATEUR")
        lieu = Lieu.objects.create(nom="Lieu recherche", adresse="1 rue", ville="Tunis", capacite=100)
        categorie = Categorie.objects.create(nom="Recherche")
        cls.event_start = timezone.now() + timedelta(days=5)
        cls.event_end = cls.event_start + timedelta(hours=4)
        cls.event = Evenement.objects.create(
            titre="Programme public recherche", organisateur=cls.organizer, lieu=lieu, categorie=categorie,
            date_debut=cls.event_start, date_fin=cls.event_end, capacite=50,
            statut=Evenement.Statut.PUBLIE,
        )
        cls.in_period = Seance.objects.create(
            evenement=cls.event, titre="Pause déjeuner", description="Repas", date=cls.event_start + timedelta(minutes=5)
        )
        cls.out_of_period = Seance.objects.create(
            evenement=cls.event, titre="Retour", description="Retour à l'hôtel", date=cls.event_start + timedelta(hours=2)
        )
        cls.other_event = Evenement.objects.create(
            titre="Autre programme", organisateur=cls.other_organizer, lieu=lieu, categorie=categorie,
            date_debut=cls.event_start, date_fin=cls.event_end, capacite=50,
            statut=Evenement.Statut.PUBLIE,
        )
        cls.foreign_session = Seance.objects.create(
            evenement=cls.other_event, titre="Séance étrangère", date=cls.event_start + timedelta(minutes=5)
        )
        cls.draft = Evenement.objects.create(
            titre="Brouillon recherche", organisateur=cls.organizer, lieu=lieu, categorie=categorie,
            date_debut=cls.event_start, date_fin=cls.event_end, capacite=50,
        )
        cls.draft_session = Seance.objects.create(
            evenement=cls.draft, titre="Séance brouillon", date=cls.event_start + timedelta(minutes=5)
        )

    def setUp(self):
        cache.clear()
        self.client.defaults["REMOTE_ADDR"] = "203.0.113.10"
        self.url = reverse("programmes:recherche_intelligente")

    @staticmethod
    def local_minute(value):
        return timezone.localtime(value).replace(second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M")

    def payload(self, event=None, session_ids=None, start=None, end=None):
        event = event or self.event
        return {
            "question": "Où allons-nous manger ?",
            "event_id": event.pk,
            "seance_ids": session_ids if session_ids is not None else [self.in_period.pk],
            "date_debut": start or self.local_minute(event.date_debut),
            "date_fin": end or self.local_minute(event.date_debut + timedelta(minutes=10)),
        }

    def post_search(self, payload):
        return self.client.post(self.url, json.dumps(payload), content_type="application/json")

    def test_candidate_hors_periode_est_rejetee_avant_appel_groq(self):
        payload = self.payload(session_ids=[self.out_of_period.pk])
        with patch("programmes.services.find_relevant_sessions") as search:
            response = self.post_search(payload)
        self.assertEqual(response.status_code, 400)
        search.assert_not_called()

    def test_id_d_un_autre_evenement_est_rejete(self):
        payload = self.payload(session_ids=[self.foreign_session.pk])
        with patch("programmes.services.find_relevant_sessions") as search:
            response = self.post_search(payload)
        self.assertEqual(response.status_code, 400)
        search.assert_not_called()

    def test_dates_inversees_et_bornes_hors_evenement_sont_rejetees(self):
        start = self.local_minute(self.event_start)
        equal_dates = self.post_search(self.payload(start=start, end=start))
        outside_dates = self.post_search(self.payload(
            start=self.local_minute(self.event_start - timedelta(minutes=1)),
            end=self.local_minute(self.event_start + timedelta(minutes=10)),
        ))
        self.assertEqual(equal_dates.status_code, 400)
        self.assertEqual(outside_dates.status_code, 400)

    def test_borne_datetime_local_a_la_minute_accepte_les_seances_visibles(self):
        with patch("programmes.services.find_relevant_sessions", return_value=[self.in_period.pk]) as search:
            response = self.post_search(self.payload())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"seance_ids": [self.in_period.pk]})
        search.assert_called_once()

    def test_corps_reel_trop_volumineux_refuse_meme_avec_content_length_fausse(self):
        from . import views

        request = RequestFactory().generic(
            "POST", self.url, data=b" " * (views.SEARCH_MAX_REQUEST_BYTES + 1), content_type="application/json"
        )
        request.META["CONTENT_LENGTH"] = "1"
        request.user = AnonymousUser()
        response = views.recherche_intelligente(request)
        self.assertEqual(response.status_code, 413)

    @override_settings(GROQ_SEARCH_RATE_LIMIT=1, GROQ_SEARCH_RATE_WINDOW=60)
    def test_limite_ip_evenement_renvoie_429_apres_une_recherche_valide(self):
        with patch("programmes.services.find_relevant_sessions", return_value=[self.in_period.pk]) as search:
            first = self.post_search(self.payload())
            second = self.post_search(self.payload())
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 429)
        search.assert_called_once()

    @override_settings(GROQ_SEARCH_RATE_LIMIT=1, GROQ_SEARCH_RATE_WINDOW=60)
    def test_limite_compte_connecte_survit_a_un_changement_d_ip(self):
        self.client.force_login(self.organizer)
        with patch("programmes.services.find_relevant_sessions", return_value=[self.in_period.pk]) as search:
            first = self.post_search(self.payload())
            self.client.defaults["REMOTE_ADDR"] = "198.51.100.22"
            second = self.post_search(self.payload())
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 429)
        search.assert_called_once()

    @override_settings(GROQ_SEARCH_RATE_LIMIT=1, GROQ_SEARCH_RATE_WINDOW=60)
    def test_requete_invalide_ne_consomme_pas_le_compteur(self):
        invalid = self.payload(session_ids=[self.out_of_period.pk])
        with patch("programmes.services.find_relevant_sessions", return_value=[self.in_period.pk]) as search:
            rejected = self.post_search(invalid)
            accepted = self.post_search(self.payload())
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(accepted.status_code, 200)
        search.assert_called_once()

    def test_acces_evenement_public_et_brouillon_conforme_aux_pages(self):
        from programmes.services import GroqSearchProviderError

        with patch("programmes.services.find_relevant_sessions", return_value=[self.in_period.pk]):
            public_response = self.post_search(self.payload())
        self.assertEqual(public_response.status_code, 200)

        draft_payload = self.payload(event=self.draft, session_ids=[self.draft_session.pk])
        with patch("programmes.services.find_relevant_sessions", return_value=[self.draft_session.pk]) as search:
            anonymous_response = self.post_search(draft_payload)
        self.assertEqual(anonymous_response.status_code, 404)
        search.assert_not_called()

        self.client.force_login(self.other_organizer)
        with patch("programmes.services.find_relevant_sessions") as search:
            outsider_response = self.post_search(draft_payload)
        self.assertEqual(outsider_response.status_code, 404)
        search.assert_not_called()

        self.client.force_login(self.organizer)
        with patch("programmes.services.find_relevant_sessions", return_value=[self.draft_session.pk]):
            owner_response = self.post_search(draft_payload)
        self.assertEqual(owner_response.status_code, 200)
        self.client.logout()

        with patch("programmes.services.find_relevant_sessions", side_effect=GroqSearchProviderError("private marker")):
            provider_error = self.post_search(self.payload())
        self.assertEqual(provider_error.status_code, 503)
        self.assertNotContains(provider_error, "private marker", status_code=503)

    def test_erreur_inattendue_est_journalisee_sans_message_sensible_ni_reponse_interne(self):
        with patch("programmes.services.find_relevant_sessions", side_effect=RuntimeError("private marker")):
            with self.assertLogs("programmes.views", level="ERROR") as captured:
                response = self.post_search(self.payload())
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("private marker", response.content.decode())
        self.assertNotIn("private marker", " ".join(captured.output))

class GroqSearchServiceTests(SimpleTestCase):
    @override_settings(GROQ_API_KEY_SEARCH="PRIVATE_API_KEY_SENTINEL", GROQ_SEARCH_MODEL="qwen/qwen3.8-27b")
    @patch("groq.Groq")
    def test_reponse_tronquee_est_journalisee_sans_contenu_et_budget_proportionnel(self, groq_client):
        from programmes.services import GroqSearchResponseError, find_relevant_sessions

        client = groq_client.return_value
        client.chat.completions.create.return_value = SimpleNamespace(choices=[SimpleNamespace(
            finish_reason="length", message=SimpleNamespace(content="PRIVATE_RESPONSE_SENTINEL")
        )])
        candidates = [{"id": 7, "titre": "Ouverture", "description": ""}]
        with self.assertLogs("programmes.services", level="WARNING") as captured:
            with self.assertRaises(GroqSearchResponseError):
                find_relevant_sessions("PRIVATE_QUERY_SENTINEL", candidates)
        self.assertNotIn("PRIVATE_API_KEY_SENTINEL", " ".join(captured.output))
        self.assertNotIn("PRIVATE_QUERY_SENTINEL", " ".join(captured.output))
        self.assertNotIn("PRIVATE_RESPONSE_SENTINEL", " ".join(captured.output))
        self.assertEqual(client.chat.completions.create.call_args.kwargs["max_completion_tokens"], 80)

    @override_settings(GROQ_API_KEY_SEARCH="PRIVATE_API_KEY_SENTINEL", GROQ_SEARCH_MODEL="qwen/qwen3.8-27b")
    @patch("groq.Groq")
    def test_json_invalide_est_journalise_sans_enregistrer_le_corps(self, groq_client):
        from programmes.services import GroqSearchResponseError, find_relevant_sessions

        groq_client.return_value.chat.completions.create.return_value = SimpleNamespace(choices=[SimpleNamespace(
            finish_reason="stop", message=SimpleNamespace(content="PRIVATE_INVALID_JSON_SENTINEL")
        )])
        with self.assertLogs("programmes.services", level="WARNING") as captured:
            with self.assertRaises(GroqSearchResponseError):
                find_relevant_sessions("PRIVATE_QUERY_SENTINEL", [{"id": 1, "titre": "Titre", "description": ""}])
        self.assertNotIn("PRIVATE_INVALID_JSON_SENTINEL", " ".join(captured.output))
        self.assertNotIn("PRIVATE_QUERY_SENTINEL", " ".join(captured.output))

    @override_settings(GROQ_API_KEY_SEARCH="PRIVATE_API_KEY_SENTINEL", GROQ_SEARCH_MODEL="qwen/qwen3.8-27b")
    @patch("groq.Groq")
    def test_delai_depasse_est_journalise_sans_details_de_requete(self, groq_client):
        import httpx
        from groq import APITimeoutError
        from programmes.services import GroqSearchProviderError, find_relevant_sessions

        groq_client.return_value.chat.completions.create.side_effect = APITimeoutError(
            httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        )
        with self.assertLogs("programmes.services", level="WARNING") as captured:
            with self.assertRaises(GroqSearchProviderError):
                find_relevant_sessions("PRIVATE_QUERY_SENTINEL", [{"id": 1, "titre": "Titre", "description": ""}])
        output = " ".join(captured.output)
        self.assertNotIn("PRIVATE_API_KEY_SENTINEL", output)
        self.assertNotIn("PRIVATE_QUERY_SENTINEL", output)
