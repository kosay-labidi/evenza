import json
import logging
from datetime import datetime, timedelta

from django.contrib import messages
from django.core.exceptions import RequestDataTooBig
from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.http import Http404, HttpResponse
from django.http import JsonResponse
from django.views.generic import CreateView, DeleteView, ListView, TemplateView, UpdateView

from core import permissions
from core.mixins import ModuleRequiredMixin, ProprietaireEvenementMixin
from core.permissions import evenements_geres
from evenements.models import Evenement

from .forms import SeanceForm
from .models import Seance

logger = logging.getLogger(__name__)
SEARCH_MAX_REQUEST_BYTES = 64 * 1024
SEARCH_MAX_CANDIDATES = 120
SUMMARY_MAX_REQUEST_BYTES = 4096


def _ajax(request):
    return request.headers.get("X-Requested-With") == "XMLHttpRequest"


def _seance_payload(seance):
    from django.utils import timezone as django_timezone

    local_date = django_timezone.localtime(seance.date)
    return {
        "id": seance.pk,
        "titre": seance.titre,
        "description": seance.description,
        "date": local_date.strftime("%Y-%m-%dT%H:%M"),
        "date_label": local_date.strftime("%d/%m/%Y · %H:%M"),
        "detail_date": local_date.strftime("%A %d %B %Y à %H:%M"),
    }


def _url_planning(evenement_pk):
    return f"{reverse('programmes:planning')}?evenement={evenement_pk}"


class ProgrammesAccueilView(ModuleRequiredMixin, ListView):
    """« Mes programmes » : les événements gérés, avec leurs dates, statut et séances."""
    module = "programmes"
    template_name = "programmes/index.html"
    context_object_name = "evenements"
    paginate_by = 12
    PERIODES = (("a_venir", "À venir"), ("en_cours", "En cours"), ("passes", "Passés"))
    CONTENUS = (("avec", "Avec séances"), ("sans", "Sans séance"))

    def filtre(self, nom, valeurs):
        valeur = self.request.GET.get(nom, "")
        return valeur if valeur in valeurs else ""

    def get_queryset(self):
        qs = (evenements_geres(self.request.user).annotate(nb_seances=Count("seances"))
              .prefetch_related(Prefetch("seances", queryset=Seance.objects.order_by("date", "pk"),
                                         to_attr="seances_triees"))
              .order_by("-date_debut"))
        q = self.request.GET.get("q", "").strip()
        if q:
            # sous-requête : un filtre direct sur les séances fausserait le compteur ci-dessus
            trouves = Evenement.objects.filter(Q(titre__icontains=q) | Q(seances__titre__icontains=q))
            qs = qs.filter(pk__in=trouves.values("pk"))
        statut = self.filtre("statut", Evenement.Statut.values)
        if statut:
            qs = qs.filter(statut=statut)
        maintenant = timezone.now()
        periode = self.filtre("periode", dict(self.PERIODES))
        if periode == "a_venir":
            qs = qs.filter(date_debut__gt=maintenant)
        elif periode == "en_cours":
            qs = qs.filter(date_debut__lte=maintenant, date_fin__gte=maintenant)
        elif periode == "passes":
            qs = qs.filter(date_fin__lt=maintenant)
        contenu = self.filtre("contenu", dict(self.CONTENUS))
        if contenu:
            qs = qs.filter(nb_seances__gt=0) if contenu == "avec" else qs.filter(nb_seances=0)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        params = self.request.GET.copy()
        params.pop("page", None)
        ctx.update(q=self.request.GET.get("q", ""), filtres=params.urlencode(),
                   statut=self.filtre("statut", Evenement.Statut.values), statuts=Evenement.Statut.choices,
                   periode=self.filtre("periode", dict(self.PERIODES)), periodes=self.PERIODES,
                   contenu=self.filtre("contenu", dict(self.CONTENUS)), contenus=self.CONTENUS)
        return ctx


class EvenementChoisiView(ModuleRequiredMixin, TemplateView):
    """Page portant sur UN événement géré, choisi par ``?evenement=<pk>`` (404 s'il n'est pas géré).
    Sans choix : le prochain événement, sinon le plus récent."""
    module = "programmes"

    def evenement_choisi(self, geres):
        choix = self.request.GET.get("evenement")
        if choix:
            if not (choix.isascii() and choix.isdigit() and len(choix) < 19):
                raise Http404
            return get_object_or_404(geres, pk=choix)
        return (geres.filter(date_fin__gte=timezone.now()).order_by("date_debut").first()
                or geres.order_by("-date_debut").first())

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        geres = evenements_geres(self.request.user)
        evenement = self.evenement_choisi(geres)
        ctx.update(evenements_choix=geres.order_by("-date_debut"), evenement=evenement,
                   seances=evenement.seances.order_by("date", "pk") if evenement else [])
        return ctx


class PlanningView(EvenementChoisiView):
    """« Planning et séances » : frise d'un événement, ajout, modification, suppression et export PDF."""
    template_name = "programmes/planning.html"


class RechercheView(EvenementChoisiView):
    """« Recherche intelligente » : la page interroge l'API ``recherche_intelligente`` (limitation comprise)."""
    template_name = "programmes/recherche.html"

    def get_context_data(self, **kwargs):
        from .services import reglage

        return super().get_context_data(recherche_configuree=bool(reglage("GROQ_API_KEY_SEARCH")),
                                        max_candidates=SEARCH_MAX_CANDIDATES, **kwargs)


class SeanceCreateView(ProprietaireEvenementMixin, CreateView):
    model = Seance
    form_class = SeanceForm

    def get_evenement(self):
        return get_object_or_404(Evenement, pk=self.kwargs["evenement_pk"])

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.instance.evenement = self.get_evenement()
        return form

    def get_context_data(self, **kwargs):
        return super().get_context_data(evenement=self.get_evenement(), **kwargs)

    def get_success_url(self):
        if not _ajax(self.request):   # la frise ajoute sans recharger : le message surgirait sur une autre page
            messages.success(self.request, "Séance ajoutée au programme.")
        return _url_planning(self.object.evenement_id)

    def form_valid(self, form):
        response = super().form_valid(form)
        if _ajax(self.request):
            return JsonResponse({"seance": _seance_payload(self.object)}, status=201)
        return response

    def form_invalid(self, form):
        if _ajax(self.request):
            return JsonResponse({"errors": form.errors.get_json_data()}, status=400)
        return super().form_invalid(form)


class SeanceUpdateView(ProprietaireEvenementMixin, UpdateView):
    model = Seance
    form_class = SeanceForm

    def get_evenement(self):
        return self.get_object().evenement

    def get_context_data(self, **kwargs):
        return super().get_context_data(evenement=self.object.evenement, **kwargs)

    def get_success_url(self):
        return _url_planning(self.object.evenement_id)

    def form_valid(self, form):
        response = super().form_valid(form)
        if _ajax(self.request):
            return JsonResponse({"seance": _seance_payload(self.object)})
        return response

    def form_invalid(self, form):
        if _ajax(self.request):
            return JsonResponse({"errors": form.errors.get_json_data()}, status=400)
        return super().form_invalid(form)


class SeanceDeleteView(ProprietaireEvenementMixin, DeleteView):
    model = Seance

    def get_evenement(self):
        return self.get_object().evenement

    def get_success_url(self):
        return _url_planning(self.object.evenement_id)

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        evenement = self.object.evenement
        if _ajax(request):
            self.object.delete()
            return JsonResponse({"deleted": True, "id": kwargs["pk"], "evenement": evenement.pk})
        return super().post(request, *args, **kwargs)


class ProgrammesPdfView(TemplateView):
    """Exporte un programme pour toute personne autorisée à consulter l'événement."""

    def get_evenement(self):
        evenement = get_object_or_404(Evenement, pk=self.kwargs["evenement_pk"])
        user = self.request.user
        if evenement.statut != Evenement.Statut.BROUILLON:
            return evenement
        if user.is_authenticated and (user.est_admin or evenement.organisateur_id == user.pk):
            return evenement
        from django.http import Http404
        raise Http404

    def get(self, request, *args, **kwargs):
        try:
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4
            from reportlab.lib.styles import ParagraphStyle
            from reportlab.lib.units import mm
            from reportlab.pdfbase import pdfmetrics
            from reportlab.pdfbase.ttfonts import TTFont
            from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer
            from fontTools.ttLib import TTFont as FontToolsTTFont
            from fontTools.varLib.instancer import instantiateVariableFont
        except ImportError:
            return HttpResponse("ReportLab et fontTools sont requis pour exporter le programme.", status=503)

        evenement = self.get_evenement()
        response = HttpResponse(content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="programme-{evenement.pk}.pdf"'
        from django.contrib.staticfiles import finders
        from django.utils import timezone as django_timezone
        from html import escape
        from pathlib import Path
        from tempfile import TemporaryDirectory

        # palette Champagne Luxury
        primary = colors.HexColor("#38302C")   # ink
        accent = colors.HexColor("#C5A880")    # gold
        muted = colors.HexColor("#A58A68")     # bronze
        border = colors.HexColor("#E5D5C3")    # sand
        logo_path = finders.find("img/logo-evenza.png")
        manrope_path = finders.find("fonts/Manrope.woff2")
        bodoni_path = finders.find("fonts/BodoniModa.ttf")
        if not all((logo_path, manrope_path, bodoni_path)):
            return HttpResponse("Le logo ou les polices EVENZA sont introuvables dans les fichiers statiques.", status=503)

        with TemporaryDirectory(prefix="evenza-pdf-") as font_dir:
            font_dir = Path(font_dir)

            def register_project_font(source, family, weight):
                font = FontToolsTTFont(source)
                if "fvar" in font:
                    # on fige tous les axes (graisse demandée, les autres à leur valeur par défaut)
                    axes = {a.axisTag: a.defaultValue for a in font["fvar"].axes}
                    axes["wght"] = weight
                    instantiateVariableFont(font, axes, inplace=True)
                font.flavor = None
                ttf_path = font_dir / f"{family}-{weight}.ttf"
                font.save(ttf_path)
                font.close()
                font_name = f"{family}-{weight}"
                pdfmetrics.registerFont(TTFont(font_name, str(ttf_path)))
                return font_name

            texte = register_project_font(manrope_path, "EvenzaManrope", 400)
            texte_gras = register_project_font(manrope_path, "EvenzaManrope", 600)
            display = register_project_font(bodoni_path, "EvenzaBodoni", 500)
            pdfmetrics.registerFontFamily(texte, normal=texte, bold=texte_gras, italic=texte, boldItalic=texte_gras)

            body = ParagraphStyle("EvenzaBody", fontName=texte, fontSize=10, leading=15, textColor=primary, spaceAfter=2 * mm)
            label = ParagraphStyle("EvenzaLabel", parent=body, fontName=texte_gras, textColor=primary, spaceAfter=0)
            event_title = ParagraphStyle("EvenzaEventTitle", fontName=display, fontSize=26, leading=30, textColor=primary, spaceAfter=4 * mm)
            section_title = ParagraphStyle("EvenzaSectionTitle", fontName=texte_gras, fontSize=15, leading=20, textColor=primary, spaceBefore=5 * mm, spaceAfter=3 * mm)
            session_title = ParagraphStyle("EvenzaSessionTitle", fontName=texte_gras, fontSize=11, leading=15, textColor=primary, spaceBefore=3 * mm, spaceAfter=1 * mm, keepWithNext=True)
            session_date = ParagraphStyle("EvenzaSessionDate", parent=body, fontName=texte, textColor=muted, spaceAfter=1 * mm, keepWithNext=True)
            story = [
                Paragraph(escape(evenement.titre), event_title),
                Paragraph(f"<b>Date de début :</b> {django_timezone.localtime(evenement.date_debut):%d/%m/%Y à %H:%M}", body),
                Paragraph(f"<b>Date de fin :</b> {django_timezone.localtime(evenement.date_fin):%d/%m/%Y à %H:%M}", body),
            ]
            if evenement.lieu:
                story.insert(1, Paragraph(f"<b>Lieu :</b> {escape(str(evenement.lieu))}", body))
            story.extend([
                Spacer(1, 4 * mm),
                HRFlowable(width="100%", thickness=1, color=accent, spaceBefore=1 * mm, spaceAfter=2 * mm),
                Paragraph("Au programme :", section_title),
            ])
            for seance in evenement.seances.order_by("date"):
                story.append(Paragraph(escape(seance.titre), session_title))
                story.append(Paragraph(f"<b>Date :</b> {django_timezone.localtime(seance.date):%d/%m/%Y à %H:%M}", session_date))
                description = (seance.description or "").strip()
                if description:
                    safe_description = "<br/>".join(escape(line) for line in description.splitlines())
                    story.append(Paragraph(f"<b>Description :</b> {safe_description}", body))
                story.append(HRFlowable(width="100%", thickness=0.4, color=border, spaceBefore=1 * mm, spaceAfter=1 * mm))

            doc = SimpleDocTemplate(
                response, pagesize=A4, rightMargin=20 * mm, leftMargin=20 * mm,
                topMargin=32 * mm, bottomMargin=20 * mm, title=f"Programme - {evenement.titre}",
            )

            def draw_page(canvas, document):
                self._header(canvas, document, logo_path, texte_gras, primary, accent, mm)
                self._footer(canvas, document)

            doc.build(story, onFirstPage=draw_page, onLaterPages=draw_page)
        return response

    @staticmethod
    def _header(canvas, doc, logo_path, font_name, primary, accent, mm):
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.utils import ImageReader

        canvas.saveState()
        logo = ImageReader(logo_path)
        largeur, hauteur = logo.getSize()
        logo_height = 11 * mm
        logo_width = logo_height * largeur / hauteur
        x, y = 20 * mm, A4[1] - 23 * mm
        canvas.drawImage(logo, x, y, width=logo_width, height=logo_height, mask="auto")
        canvas.setFont(font_name, 13)
        canvas.setFillColor(primary)
        canvas.drawString(x + logo_width + 3 * mm, y + 3.2 * mm, "ÉVENZA")
        canvas.setStrokeColor(accent)
        canvas.setLineWidth(0.8)
        canvas.line(20 * mm, y - 4 * mm, A4[0] - 20 * mm, y - 4 * mm)
        canvas.restoreState()

    @staticmethod
    def _footer(canvas, doc):
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import mm
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColorRGB(0.22, 0.19, 0.17)  # ink #38302C
        canvas.drawString(18 * mm, 10 * mm, "EVENZA")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()


def resume_programme(request, evenement_pk):
    """Résumé à la demande, avec les mêmes règles d'accès que l'export PDF."""
    if request.method != "POST":
        return JsonResponse({"error": "Méthode non autorisée."}, status=405)
    if request.content_type != "application/json":
        return JsonResponse({"error": "Format de requête invalide."}, status=415)
    try:
        content_length = int(request.META.get("CONTENT_LENGTH") or 0)
        if content_length > SUMMARY_MAX_REQUEST_BYTES or len(request.body) > SUMMARY_MAX_REQUEST_BYTES:
            return JsonResponse({"error": "Requête trop volumineuse."}, status=413)
        payload = json.loads(request.body)
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError, RequestDataTooBig):
        return JsonResponse({"error": "Requête invalide."}, status=400)
    if not isinstance(payload, dict) or set(payload) != {"language"}:
        return JsonResponse({"error": "Requête invalide."}, status=400)
    language = payload.get("language")
    if language not in {"fr", "en", "ar"}:
        return JsonResponse({"error": "Langue non prise en charge."}, status=400)

    evenement = get_object_or_404(Evenement.objects.select_related("categorie", "lieu"), pk=evenement_pk)
    user = request.user
    if evenement.statut == Evenement.Statut.BROUILLON and not (
        user.is_authenticated and (user.est_admin or evenement.organisateur_id == user.pk)
    ):
        raise Http404

    sessions = list(evenement.seances.order_by("date", "pk"))
    donnees = {
        "evenement": {
            "titre": evenement.titre,
            "description": evenement.description,
            "categorie": evenement.categorie.nom,
            "lieu": {"nom": evenement.lieu.nom, "adresse": evenement.lieu.adresse,
                     "ville": evenement.lieu.ville},
            "date_debut": timezone.localtime(evenement.date_debut).isoformat(),
            "date_fin": timezone.localtime(evenement.date_fin).isoformat(),
            "statut": evenement.get_statut_display(),
            "capacite": evenement.capacite,
            "prix": str(evenement.prix),
        },
        "seances": [
            {"titre": seance.titre, "description": seance.description,
             "date": timezone.localtime(seance.date).isoformat()}
            for seance in sessions
        ],
    }
    from .services import ProgrammeSummaryError, summarize_event_programme
    try:
        summary = summarize_event_programme(donnees, language)
    except ProgrammeSummaryError:
        return JsonResponse({"error": "Le résumé est momentanément indisponible. Réessayez."}, status=503)
    except Exception as exc:
        logger.error("Unexpected programme summary failure; exception_type=%s", type(exc).__name__)
        return JsonResponse({"error": "Impossible de générer le résumé. Réessayez."}, status=500)
    return JsonResponse({"summary": summary, "language": language})

def _parse_datetime_local(value):
    """Parse exactement le format datetime-local (YYYY-MM-DDTHH:MM) en timezone active."""
    if not isinstance(value, str):
        return None
    try:
        naive = datetime.strptime(value, "%Y-%m-%dT%H:%M")
        return timezone.make_aware(naive, timezone.get_current_timezone())
    except (TypeError, ValueError, OverflowError):
        return None


def _minute_local(value):
    local_value = timezone.localtime(value)
    return local_value.replace(second=0, microsecond=0)


def recherche_intelligente(request):
    """API de recherche sémantique sur les candidates d'un événement et d'une période."""
    if request.method != "POST":
        return JsonResponse({"error": "Méthode non autorisée."}, status=405)
    if request.content_type != "application/json":
        return JsonResponse({"error": "Format de requête invalide."}, status=415)

    try:
        content_length = int(request.META.get("CONTENT_LENGTH") or 0)
    except (TypeError, ValueError):
        return JsonResponse({"error": "Requête invalide."}, status=400)
    if content_length > SEARCH_MAX_REQUEST_BYTES:
        return JsonResponse({"error": "Requête trop volumineuse."}, status=413)
    try:
        body = request.body
    except RequestDataTooBig:
        return JsonResponse({"error": "Requête trop volumineuse."}, status=413)
    if len(body) > SEARCH_MAX_REQUEST_BYTES:
        return JsonResponse({"error": "Requête trop volumineuse."}, status=413)

    try:
        payload = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"error": "Requête invalide."}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "Requête invalide."}, status=400)

    question = payload.get("question")
    event_id = payload.get("event_id")
    session_ids = payload.get("seance_ids")
    selected_start = _parse_datetime_local(payload.get("date_debut"))
    selected_end = _parse_datetime_local(payload.get("date_fin"))
    if (not isinstance(question, str) or not question.strip() or len(question.strip()) > 500
            or type(event_id) is not int or event_id < 1
            or not isinstance(session_ids, list) or len(session_ids) > SEARCH_MAX_CANDIDATES
            or any(type(session_id) is not int or session_id < 1 for session_id in session_ids)
            or selected_start is None or selected_end is None or selected_start >= selected_end):
        return JsonResponse({"error": "Données de recherche invalides."}, status=400)

    evenement = Evenement.objects.filter(pk=event_id).first()
    if evenement is None:
        return JsonResponse({"error": "Événement introuvable."}, status=404)
    user = request.user
    visible = evenement.statut != Evenement.Statut.BROUILLON
    if user.is_authenticated:
        visible = visible or permissions.peut_gerer_evenement(user, evenement)
        visible = visible or (permissions.est_client(user) and evenement.client_id == user.pk)
    if not visible:
        return JsonResponse({"error": "Événement introuvable."}, status=404)

    # Les datetime-local et data-local-date de la timeline ont une précision à la minute.
    # On valide donc contre les bornes affichées, puis on borne la requête aux dates réelles de l'événement.
    event_start = _minute_local(evenement.date_debut)
    event_end = _minute_local(evenement.date_fin)
    if selected_start < event_start or selected_end > event_end:
        return JsonResponse({"error": "Période de recherche invalide."}, status=400)

    unique_ids = list(dict.fromkeys(session_ids))
    if not unique_ids:
        return JsonResponse({"seance_ids": []})

    # La fin du filtre de la timeline est inclusive à la minute affichée.
    end_exclusive = selected_end + timedelta(minutes=1)
    candidate_start = max(selected_start, evenement.date_debut)
    sessions = list(Seance.objects.filter(
        evenement=evenement,
        pk__in=unique_ids,
        date__gte=candidate_start,
        date__lt=end_exclusive,
        date__lte=evenement.date_fin,
    ).only("pk", "titre", "description"))
    if len(sessions) != len(unique_ids):
        return JsonResponse({"error": "Séances candidates invalides."}, status=400)

    from .services import (
        GroqSearchProviderError,
        GroqSearchResponseError,
        GroqSearchUnavailable,
        RateLimitBackendUnavailable,
        find_relevant_sessions,
        is_search_rate_limited,
    )

    try:
        rate_limited = is_search_rate_limited(
            event_id=evenement.pk,
            remote_addr=request.META.get("REMOTE_ADDR"),
            user_id=user.pk if user.is_authenticated else None,
        )
    except RateLimitBackendUnavailable:
        return JsonResponse({"error": "La recherche intelligente est momentanément indisponible."}, status=503)
    if rate_limited:
        return JsonResponse({"error": "Limite de recherche atteinte. Réessayez plus tard."}, status=429)

    candidates = [
        {"id": session.pk, "titre": session.titre, "description": session.description}
        for session in sessions
    ]
    try:
        relevant_ids = find_relevant_sessions(question.strip(), candidates)
    except (GroqSearchUnavailable, GroqSearchProviderError, GroqSearchResponseError):
        return JsonResponse({"error": "La recherche intelligente est momentanément indisponible."}, status=503)
    except RateLimitBackendUnavailable:
        return JsonResponse({"error": "La recherche intelligente est momentanément indisponible."}, status=503)
    except Exception as exc:
        logger.error("Unexpected intelligent search failure; exception_type=%s", type(exc).__name__)
        return JsonResponse({"error": "Erreur interne de recherche."}, status=500)

    candidate_ids = {session.pk for session in sessions}
    safe_ids = [session_id for session_id in relevant_ids if session_id in candidate_ids]
    return JsonResponse({"seance_ids": safe_ids})
