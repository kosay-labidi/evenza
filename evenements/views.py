from django.contrib import messages
from django.db.models import Count, DecimalField, F, IntegerField, OuterRef, Prefetch, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views import View
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from core.mixins import OrganisateurRequiredMixin, ProprietaireEvenementMixin

from participants.models import Inscription, TypeBillet

from .forms import EvenementForm, LieuForm
from .models import Categorie, Evenement, Lieu


class EvenementListView(ListView):
    """Agenda public « chemin doré en S » : événements publiés à venir, triés par date (groupés par mois dans le gabarit).
    Filtres GET : q, categorie, ville, prix=0 (gratuit), prix_max (prix le plus bas inférieur à X DT) ;
    restent acceptés pour les liens existants : lieu, date, statut (annulés / terminés : sans limite de date).
    30 événements par page (« Voir plus loin »). Les cartes sont rendues ici ; static/js/chemin.js ne fait qu'animer."""
    model = Evenement
    paginate_by = 30
    UNE_PARMI = 5   # « À la une » : le plus grand (capacité) parmi les 5 prochains de la page

    def get_queryset(self):
        # Sans filtre de statut : événements publiés pas encore terminés. Un statut public (publié, annulé, terminé)
        # peut être demandé explicitement. Un brouillon n'est jamais listé ici.
        get = self.request.GET
        statuts_publics = {Evenement.Statut.PUBLIE, Evenement.Statut.ANNULE, Evenement.Statut.TERMINE}
        statut = (get.get("statut") or "").strip().upper()
        qs = Evenement.objects.select_related("lieu", "categorie").prefetch_related("types_billet")
        qs = qs.filter(statut=statut) if statut in statuts_publics else qs.publies()
        if statut not in (Evenement.Statut.ANNULE, Evenement.Statut.TERMINE):
            qs = qs.filter(date_fin__gte=timezone.now())   # « à venir » (ou en cours)
        q = get.get("q", "").strip()
        if q:
            qs = qs.filter(Q(titre__icontains=q) | Q(description__icontains=q) | Q(lieu__ville__icontains=q)
                           | Q(lieu__nom__icontains=q))
        cat = get.get("categorie")
        if cat and str(cat).isdigit():
            qs = qs.filter(categorie_id=int(cat))
        ville = get.get("ville", "").strip()
        if ville:
            qs = qs.filter(lieu__ville__iexact=ville)
        lieu = (get.get("lieu") or "").strip()
        if lieu.isdigit():
            qs = qs.filter(lieu_id=int(lieu))
        quand = parse_date(get.get("date", "") or "")
        if quand:  # événements à partir de cette date
            qs = qs.filter(date_debut__date__gte=quand)
        # Sous-requêtes (pas de jointures qui fausseraient les sommes) :
        # prix le plus bas (types de billet, sinon prix de base) et places confirmées.
        prix_type = TypeBillet.objects.filter(evenement=OuterRef("pk")).order_by("prix").values("prix")[:1]
        places = (Inscription.objects.filter(evenement=OuterRef("pk"), statut=Inscription.Statut.CONFIRMEE)
                  .values("evenement").annotate(n=Sum("quantite")).values("n"))
        qs = qs.annotate(prix_bas=Coalesce(Subquery(prix_type), F("prix")),
                         inscrits_n=Coalesce(Subquery(places, output_field=IntegerField()), 0))
        if get.get("prix") == "0":
            qs = qs.filter(prix_bas=0)
        prix_max = (get.get("prix_max") or "").strip()
        if prix_max.isdigit():
            qs = qs.filter(prix_bas__lt=int(prix_max))
        return qs.order_by("date_debut", "pk")

    def _url(self, **changes):
        """URL de l'agenda avec les paramètres GET actuels, modifiés par ``changes`` (None = paramètre retiré)."""
        params = self.request.GET.copy()
        params.pop("page", None)
        for cle, valeur in changes.items():
            params.pop(cle, None)
            if valeur not in (None, ""):
                params[cle] = valeur
        texte = params.urlencode()
        return f"{self.request.path}?{texte}" if texte else self.request.path

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        get = self.request.GET
        cat_active = get.get("categorie") if str(get.get("categorie") or "").isdigit() else ""
        ctx["villes"] = Lieu.objects.values_list("ville", flat=True).distinct().order_by("ville")
        ctx["q"] = get.get("q", "").strip()
        ctx["ville"] = get.get("ville", "")
        ctx["tarif"] = "0" if get.get("prix") == "0" else ("100" if get.get("prix_max") == "100" else "")
        # paramètres à conserver tels quels dans le formulaire de la barre (non modifiables depuis la barre)
        ctx["conserves"] = [(k, get.get(k)) for k in ("categorie", "lieu", "date", "statut") if get.get(k)]
        if get.get("prix_max") and get.get("prix_max") != "100":
            ctx["conserves"].append(("prix_max", get.get("prix_max")))
        ctx["filtres_actifs"] = any(get.get(k) for k in ("q", "categorie", "ville", "prix", "prix_max", "date", "statut", "lieu"))
        ctx["reinitialiser"] = self.request.path
        ctx["total"] = ctx["paginator"].count if ctx.get("paginator") else len(ctx["object_list"])
        # vignettes des univers : « Tous » + une par catégorie (photo Categorie.image_url), les autres filtres gardés
        ctx["univers"] = [{"nom": "Tous", "url": self._url(categorie=None), "active": not cat_active, "image": None}] + [
            {"nom": c.nom, "url": self._url(categorie=c.pk), "active": cat_active == str(c.pk), "image": c.image_url}
            for c in Categorie.objects.all()]
        evenements = list(ctx["object_list"])
        for e in evenements:
            e.pct_reserve = min(100, round(e.inscrits_n * 100 / e.capacite)) if e.capacite else 0
            e.ring_off = round(113.1 * (100 - e.pct_reserve) / 100, 1)   # cercle « % réservé » (r = 18 → 113,1)
        # « À la une » : le plus grand (capacité) des prochains événements publiés de la page ; à égalité, le plus proche
        prochains = [e for e in evenements if e.statut == Evenement.Statut.PUBLIE][:self.UNE_PARMI]
        une = max(prochains, key=lambda e: (e.capacite, -evenements.index(e)), default=None)
        ctx["une_pk"] = une.pk if une else None
        ctx["evenements"] = evenements
        page = ctx.get("page_obj")
        ctx["page_suivante"] = self._url(page=page.next_page_number()) if page and page.has_next() else None
        ctx["page_precedente"] = (self._url(page=page.previous_page_number() if page.previous_page_number() > 1 else None)
                                  if page and page.has_previous() else None)
        u = self.request.user
        ctx["proposer_url"] = reverse("evenements:creer") if u.is_authenticated and u.est_organisateur else reverse("core:contact")
        return ctx


class MesEvenementsView(OrganisateurRequiredMixin, ListView):
    """Espace organisateur : tous ses événements, quel que soit le statut."""
    model = Evenement
    template_name = "evenements/mes_evenements.html"

    def get_queryset(self):
        u = self.request.user
        conf = Q(inscriptions__statut="CONFIRMEE")
        qs = (Evenement.objects.select_related("lieu", "categorie")
              .prefetch_related(
                  "seances",
                  Prefetch("types_billet", queryset=TypeBillet.objects.annotate(
                      vendus_n=Coalesce(Sum("inscriptions__quantite", filter=Q(inscriptions__statut="CONFIRMEE")), 0))))
              .annotate(inscrits_n=Coalesce(Sum("inscriptions__quantite", filter=conf), 0),
                        recettes_n=Coalesce(Sum("inscriptions__montant", filter=conf), Value(0, output_field=DecimalField())),
                        presents_n=Count("inscriptions", filter=Q(inscriptions__present=True), distinct=True))
              .order_by("date_debut"))
        return qs if u.est_admin else qs.filter(organisateur=u)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        # L'app « social » (archives) n'est pas dans ce dépôt : liste vide, le template reste valide.
        ctx["archives_ids"] = set()
        try:
            from social.models import Interaction
        except ImportError:
            return ctx
        ctx["archives_ids"] = set(Interaction.objects.filter(
            utilisateur=self.request.user, type="ARCHIVE").values_list("evenement_id", flat=True))
        return ctx


class EvenementDetailView(DetailView):
    model = Evenement

    def get_queryset(self):
        qs = Evenement.objects.select_related("lieu", "categorie", "organisateur")
        u = self.request.user
        if u.is_authenticated and u.est_admin:
            return qs
        # Un brouillon n'est visible que par son organisateur (et l'admin).
        visibles = ~Q(statut=Evenement.Statut.BROUILLON)
        if u.is_authenticated:
            visibles |= Q(organisateur=u)
        return qs.filter(visibles)

    def get_context_data(self, **kwargs):
        # Page publique, en lecture seule : les outils de l'organisateur sont sur EvenementGestionView.
        ctx = super().get_context_data(**kwargs)
        e, u = self.object, self.request.user
        ctx["seances"] = e.seances.order_by("date")
        ctx["billets"] = e.types_billet.all()
        ctx["mon_inscription"] = e.inscriptions.filter(participant=u).first() if u.is_authenticated else None
        # titre : le dernier mot est composé à part (Bodoni Moda italique bronze)
        debut, _, fin = e.titre.strip().rpartition(" ")
        ctx["titre_debut"], ctx["titre_fin"] = debut, fin
        ctx["multi_jours"] = timezone.localdate(e.date_debut) != timezone.localdate(e.date_fin)
        return ctx


class EvenementGestionView(ProprietaireEvenementMixin, DetailView):
    """Page de gestion d'un événement (organisateur propriétaire ou admin) : statut, billets, participants,
    check-in, programme (édition), prestataires et ressources. Mêmes droits que la modification."""
    model = Evenement
    template_name = "evenements/evenement_gestion.html"

    def get_queryset(self):
        return Evenement.objects.select_related("lieu", "categorie", "organisateur")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        e = self.object
        ctx["seances"] = e.seances.order_by("date")
        ctx["billets"] = e.types_billet.all()
        ctx["peut_modifier"] = True
        ctx["reservations"] = e.reservations.select_related("prestataire", "service")
        ctx["affectations"] = e.affectations.select_related("ressource")
        return ctx


class EvenementCreateView(OrganisateurRequiredMixin, CreateView):
    model = Evenement
    form_class = EvenementForm
    success_url = reverse_lazy("evenements:mes_evenements")

    def form_valid(self, form):
        form.instance.organisateur = self.request.user
        messages.success(self.request, "Événement créé (brouillon). Publiez-le quand il est prêt.")
        return super().form_valid(form)


class EvenementUpdateView(ProprietaireEvenementMixin, UpdateView):
    model = Evenement
    form_class = EvenementForm

    def form_valid(self, form):
        messages.success(self.request, "Événement mis à jour.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("evenements:gestion", args=[self.object.pk])


class EvenementDeleteView(ProprietaireEvenementMixin, DeleteView):
    model = Evenement
    success_url = reverse_lazy("evenements:mes_evenements")

    def form_valid(self, form):
        # Garde-fou : supprimer l'événement effacerait en cascade les billets déjà réservés.
        actives = self.object.inscriptions.exclude(statut=Inscription.Statut.ANNULEE).count()
        if actives:
            messages.error(self.request, f"Impossible de supprimer « {self.object} » : {actives} réservation(s) "
                                         f"active(s). Annulez plutôt l'événement.")
            return redirect("evenements:gestion", pk=self.object.pk)
        messages.success(self.request, "Événement supprimé.")
        return super().form_valid(form)


class ChangerStatutView(ProprietaireEvenementMixin, View):
    """POST uniquement : publier ou annuler un événement."""
    action = None

    def get_object(self):
        return get_object_or_404(Evenement, pk=self.kwargs["pk"])

    def post(self, request, pk):
        e = self.get_object()
        if self.action == "publier":
            e.publier()
            messages.success(request, f"« {e} » est publié.")
        else:
            e.annuler()
            messages.warning(request, f"« {e} » est annulé.")
        return redirect("evenements:gestion", pk=e.pk)


class LieuListView(OrganisateurRequiredMixin, ListView):
    model = Lieu


class LieuCreateView(OrganisateurRequiredMixin, CreateView):
    model = Lieu
    form_class = LieuForm
    success_url = reverse_lazy("evenements:lieux")
