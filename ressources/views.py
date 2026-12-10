from django.contrib import messages
from django.contrib.messages.views import SuccessMessageMixin
from django.shortcuts import get_object_or_404
from django.urls import reverse_lazy
from django.views.generic import CreateView, DeleteView, DetailView, ListView, TemplateView, UpdateView

from core import permissions
from core.mixins import ModuleRequiredMixin, ProprietaireEvenementMixin, SuppressionDiffereeMixin
from evenements.models import Evenement

from .forms import AffectationForm, RessourceForm
from .models import Affectation, Ressource


class RessourcesModuleMixin(ModuleRequiredMixin):
    """Tâche 16 : accès au module selon ressources/navigation.py (organisateur et admin comme avant, plus le
    responsable logistique)."""
    module = "ressources"


class AffectationAccesMixin(ProprietaireEvenementMixin):
    """Affecter, modifier ou retirer une ressource : organisateur propriétaire et admin (règle d'origine), plus
    le responsable logistique pour tous les événements (core.permissions.peut_affecter_ressources)."""

    def test_func(self):
        u = self.request.user
        # le rôle est vérifié avant de charger l'événement : un rôle sans le module reçoit 403, jamais 404
        return (permissions.acces_module_ressources(u)
                and permissions.peut_affecter_ressources(u, self.get_evenement()))


def _event_return_url(request, evenement):
    url = evenement.get_absolute_url()
    return f"{url}?sans_programmes=1" if request.GET.get("sans_programmes") == "1" else url


class RessourceListView(RessourcesModuleMixin, ListView):
    """Catalogue : recherche par nom, filtres par type et par état."""
    model = Ressource
    paginate_by = 20

    def get_queryset(self):
        qs = super().get_queryset()
        q = self.request.GET.get("q", "").strip()
        type_ = self.request.GET.get("type", "")
        etat = self.request.GET.get("etat", "")
        if q:
            qs = qs.filter(nom__icontains=q)
        if type_ in Ressource.Type.values:
            qs = qs.filter(type=type_)
        if etat in Ressource.Etat.values:
            qs = qs.filter(etat=etat)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["q"] = self.request.GET.get("q", "").strip()
        ctx["types"] = Ressource.Type.choices
        ctx["etats"] = Ressource.Etat.choices
        params = self.request.GET.copy(); params.pop("page", None)
        ctx["filtres"] = params.urlencode()
        return ctx


class RessourceCreateView(RessourcesModuleMixin, SuccessMessageMixin, CreateView):
    model = Ressource
    form_class = RessourceForm
    success_url = reverse_lazy("ressources:liste")
    success_message = "La ressource « %(nom)s » a été ajoutée."


class AffectationCreateView(AffectationAccesMixin, CreateView):
    model = Affectation
    form_class = AffectationForm

    def get_evenement(self):
        return get_object_or_404(Evenement, pk=self.kwargs["evenement_pk"])

    def get_initial(self):
        e = self.get_evenement()
        return {"debut": e.date_debut, "fin": e.date_fin}

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.instance.evenement = self.get_evenement()
        return form

    def get_context_data(self, **kwargs):
        return super().get_context_data(evenement=self.get_evenement(), **kwargs)

    def get_success_url(self):
        messages.success(self.request, "Ressource affectée sans conflit.")
        return _event_return_url(self.request, self.object.evenement)


# ---- Ressource : détail, modification, suppression ----
class RessourceDetailView(RessourcesModuleMixin, DetailView):
    model = Ressource

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["affectations"] = self.object.affectations.select_related("evenement", "evenement__lieu")
        return ctx


class RessourceUpdateView(RessourcesModuleMixin, SuccessMessageMixin, UpdateView):
    model = Ressource
    form_class = RessourceForm
    success_message = "La ressource « %(nom)s » a été modifiée."

    def get_success_url(self):
        return reverse_lazy("ressources:detail", args=[self.object.pk])


class RessourceDeleteView(RessourcesModuleMixin, SuppressionDiffereeMixin, DeleteView):
    model = Ressource
    success_url = reverse_lazy("ressources:liste")
    protege_message = ("Impossible de supprimer « {objet} » : cette ressource est encore affectée à des événements "
                       "({liens}). Supprimez d'abord ses affectations.")

    def get_url_si_protege(self):
        return reverse_lazy("ressources:detail", args=[self.object.pk])

    def get_context_data(self, **kwargs):
        return super().get_context_data(nb_affectations=self.object.affectations.count(), **kwargs)


# ---- Affectation : liste, modification, suppression ----
class AffectationListView(RessourcesModuleMixin, ListView):
    """Affectations des événements de l'organisateur (toutes pour l'admin)."""
    model = Affectation
    paginate_by = 20

    def get_queryset(self):
        u = self.request.user
        qs = Affectation.objects.select_related("ressource", "evenement", "evenement__lieu")
        if not permissions.voit_toute_la_logistique(u):     # admin et responsable logistique : tout
            qs = qs.filter(evenement__organisateur=u)
        evt = self.request.GET.get("evenement")
        if evt:
            qs = qs.filter(evenement_id=evt)
        res = self.request.GET.get("ressource")
        if res:
            qs = qs.filter(ressource_id=res)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        u = self.request.user
        ctx["evenements"] = (Evenement.objects.all() if permissions.voit_toute_la_logistique(u)
                             else Evenement.objects.filter(organisateur=u))
        ctx["evenements_choix"] = ctx["evenements"].exclude(statut=Evenement.Statut.ANNULE).order_by("-date_debut")
        ctx["ressources"] = Ressource.objects.all()
        params = self.request.GET.copy(); params.pop("page", None)
        ctx["filtres"] = params.urlencode()
        return ctx


class AffectationUpdateView(AffectationAccesMixin, SuccessMessageMixin, UpdateView):
    model = Affectation
    form_class = AffectationForm
    success_message = "Affectation modifiée sans conflit."

    def get_evenement(self):
        return self.get_object().evenement

    def get_context_data(self, **kwargs):
        return super().get_context_data(evenement=self.object.evenement, **kwargs)

    def get_success_url(self):
        return _event_return_url(self.request, self.object.evenement)


class AffectationDeleteView(AffectationAccesMixin, SuppressionDiffereeMixin, DeleteView):
    model = Affectation
    success_message = "L'affectation « {objet} » a été supprimée."

    def get_evenement(self):
        return self.get_object().evenement

    def get_success_url(self):
        return _event_return_url(self.request, self.object.evenement)


# ---- Planning logistique (Tâche 16) : événements, programmes et affectations, en lecture seule ----
class PlanningView(RessourcesModuleMixin, TemplateView):
    """Événements à venir avec leur programme (séances) et leurs ressources, et les conflits détectés.
    Lecture seule : le responsable logistique ne modifie ni les événements ni les programmes."""
    template_name = "ressources/planning.html"

    def get_context_data(self, **kwargs):
        from django.db.models import Prefetch
        from django.utils import timezone

        from programmes.models import Seance

        from .services import conflits_a_venir

        u = self.request.user
        evenements = (permissions.evenements_logistique(u).filter(date_fin__gte=timezone.now())
                      .exclude(statut=Evenement.Statut.ANNULE).order_by("date_debut")
                      .prefetch_related(Prefetch("seances", queryset=Seance.objects.order_by("date")),
                                        Prefetch("affectations",
                                                 queryset=Affectation.objects.select_related("ressource"))))
        conflits = conflits_a_venir(evenements=permissions.evenements_logistique(u))
        return super().get_context_data(evenements=evenements[:30], conflits=conflits, **kwargs)
