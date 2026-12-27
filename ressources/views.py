import json

from django.contrib import messages
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import Count, ProtectedError, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, DetailView, ListView, TemplateView, UpdateView

from .forms import AffectationForm, RessourceForm
from .models import AffectationRessource, Categorie, Etat, Ressource

STATUTS = [("disponible", "Disponible"), ("affecte", "Affecté"), ("maintenance", "Maintenance")]


class RessourceListView(ListView):
    """R – lister, rechercher et filtrer les ressources."""

    model = Ressource
    template_name = "ressources/ressource_list.html"
    context_object_name = "ressources"
    paginate_by = 12

    def get_queryset(self):
        qs = Ressource.objects.annotate(
            nb_affectations_actives=Count(
                "affectations",
                filter=Q(affectations__evenement__date_fin__gte=timezone.now())
                & ~Q(affectations__evenement__statut="ANNULE"),
                distinct=True,
            )
        )
        # ia_ids prend la priorité sur q (mutuellement exclusifs)
        if "ia_ids" in self.request.GET:
            raw = self.request.GET["ia_ids"]
            id_list = [int(x) for x in raw.split(",") if x.strip().isdigit()]
            qs = qs.filter(pk__in=id_list)
        else:
            q = self.request.GET.get("q", "").strip()
            if q:
                qs = qs.filter(Q(nom__icontains=q) | Q(description__icontains=q))
        categorie = self.request.GET.get("categorie", "")
        statut = self.request.GET.get("statut", "")
        if categorie:
            qs = qs.filter(categorie=categorie)
        if statut == "maintenance":
            qs = qs.exclude(etat=Etat.BON)
        elif statut == "affecte":
            qs = qs.filter(etat=Etat.BON, nb_affectations_actives__gt=0)
        elif statut == "disponible":
            qs = qs.filter(etat=Etat.BON, nb_affectations_actives=0)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        params = self.request.GET.copy()
        params.pop("page", None)
        qs = params.urlencode()
        ctx.update(
            q=self.request.GET.get("q", ""),
            categorie=self.request.GET.get("categorie", ""),
            statut=self.request.GET.get("statut", ""),
            categories=Categorie.choices,
            statuts=STATUTS,
            querystring=qs + "&" if qs else "",
            ia_active="ia_ids" in self.request.GET,
        )
        all_qs = Ressource.objects.annotate(
            _nb_aff=Count(
                "affectations",
                filter=Q(affectations__evenement__date_fin__gte=timezone.now())
                & ~Q(affectations__evenement__statut="ANNULE"),
                distinct=True,
            )
        )
        ctx["total_ressources"] = all_qs.count()
        ctx["nb_disponibles"] = all_qs.filter(etat=Etat.BON, _nb_aff=0).count()
        ctx["nb_affectees"] = all_qs.filter(etat=Etat.BON, _nb_aff__gt=0).count()
        ctx["nb_maintenance"] = all_qs.exclude(etat=Etat.BON).count()
        return ctx


class EspaceVirtuelView(TemplateView):
    """Visualisation 3D interactive du parc de ressources."""

    template_name = "ressources/espace_3d.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ressources = Ressource.objects.filter(etat=Etat.BON).order_by("categorie", "nom")
        ctx["ressources_json"] = json.dumps(
            [
                {
                    "pk": r.pk,
                    "nom": r.nom,
                    "categorie": r.categorie,
                    "cat_label": r.get_categorie_display(),
                    "quantite": r.quantite_totale,
                }
                for r in ressources
            ],
            ensure_ascii=False,
        )
        try:
            from evenements.models import Evenement

            ctx["evenements_json"] = json.dumps(
                [
                    {"pk": e.pk, "titre": e.titre}
                    for e in Evenement.objects.exclude(statut="ANNULE").order_by("-date_debut")[:40]
                ],
                ensure_ascii=False,
            )
        except Exception:
            ctx["evenements_json"] = "[]"
        return ctx


def _contexte_detail(ressource, form):
    return {
        "ressource": ressource,
        "object": ressource,
        "affectations": ressource.affectations.select_related("evenement"),
        "pic": ressource.pic_affectation(),
        "form": form,
    }


class RessourceDetailView(DetailView):
    """R – fiche d'une ressource, avec ses affectations et le formulaire d'affectation."""

    model = Ressource
    template_name = "ressources/ressource_detail.html"
    context_object_name = "ressource"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(_contexte_detail(self.object, AffectationForm(ressource=self.object)))
        return ctx


class RessourceCreateView(SuccessMessageMixin, CreateView):
    """C – ajouter une ressource."""

    model = Ressource
    form_class = RessourceForm
    template_name = "ressources/ressource_form.html"
    success_message = "La ressource « %(nom)s » a été ajoutée."


class RessourceUpdateView(SuccessMessageMixin, UpdateView):
    """U – modifier une ressource."""

    model = Ressource
    form_class = RessourceForm
    template_name = "ressources/ressource_form.html"
    success_message = "La ressource « %(nom)s » a été modifiée."


class RessourceDeleteView(DeleteView):
    """D – supprimer une ressource (refusé si elle est affectée)."""

    model = Ressource
    template_name = "ressources/ressource_confirm_delete.html"
    success_url = reverse_lazy("ressources:liste")

    def form_valid(self, form):
        nom = self.object.nom
        try:
            response = super().form_valid(form)
        except ProtectedError:
            messages.error(
                self.request,
                "Suppression impossible : cette ressource est affectée à des événements. "
                "Annulez d'abord ses affectations.",
            )
            return redirect(self.object)
        messages.success(self.request, f"La ressource « {nom} » a été supprimée.")
        return response


@require_POST
def affecter(request, pk):
    """Affecter une ressource à un événement (avec détection de conflit)."""
    ressource = get_object_or_404(Ressource, pk=pk)
    form = AffectationForm(request.POST, ressource=ressource)
    if form.is_valid():
        form.save()
        messages.success(request, "Ressource affectée à l'événement.")
        return redirect(ressource)
    return render(request, "ressources/ressource_detail.html", _contexte_detail(ressource, form))


@require_POST
def annuler_affectation(request, pk):
    """Annuler une affectation : la quantité redevient disponible."""
    affectation = get_object_or_404(
        AffectationRessource.objects.select_related("ressource"), pk=pk
    )
    ressource = affectation.ressource
    if affectation.sorti_le:
        messages.error(
            request,
            "Annulation impossible : ce lot est déjà sorti (on garde la trace de son mouvement).",
        )
        return redirect(ressource)
    affectation.delete()
    messages.success(request, "Affectation annulée.")
    return redirect(ressource)
