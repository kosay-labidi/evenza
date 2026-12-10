from datetime import datetime, time, timedelta

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404
from django.db.models import Count, DecimalField, F, IntegerField, OuterRef, Prefetch, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from core import permissions
from core.mixins import (ClientRequiredMixin, DemandesAgenceAccesMixin, OrganisateurRequiredMixin,
                         ProprietaireEvenementMixin, SuppressionDiffereeMixin)
from core.permissions import peut_reserver_billet

from participants.models import Inscription, TypeBillet

from .forms import DemandeEvenementForm, DevisForm, EvenementForm, LieuForm, MotifForm
from .models import Categorie, DemandeEvenement, Evenement, Lieu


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
            visibles |= Q(organisateur=u) | Q(client=u)   # le client commanditaire voit aussi son brouillon
        return qs.filter(visibles)

    def get_context_data(self, **kwargs):
        # Page publique, en lecture seule : les outils de l'organisateur sont sur EvenementGestionView.
        ctx = super().get_context_data(**kwargs)
        e, u = self.object, self.request.user
        ctx["seances"] = e.seances.order_by("date")
        ctx["billets"] = e.types_billet.all()
        ctx["mon_inscription"] = e.inscriptions.filter(participant=u).first() if u.is_authenticated else None
        ctx["peut_reserver_billet"] = peut_reserver_billet(u)   # client et prestataire : pas de billetterie
        if permissions.est_client(u) and permissions.peut_suivre_evenement(u, e):
            ctx["suivi_url"] = reverse("evenements:suivi", args=[e.pk])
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


class EvenementDeleteView(ProprietaireEvenementMixin, SuppressionDiffereeMixin, DeleteView):
    model = Evenement
    success_url = reverse_lazy("evenements:mes_evenements")
    success_message = "Événement supprimé."

    def reservations_actives(self):
        return self.object.inscriptions.exclude(statut=Inscription.Statut.ANNULEE).count()

    def motif_confirmation(self):
        actives = self.reservations_actives()
        return f"{actives} réservation(s) active(s)" if actives else None

    def get_url_si_protege(self):
        return reverse("evenements:gestion", args=[self.object.pk])

    def form_valid(self, form):
        # Garde-fou : supprimer l'événement effacerait en cascade les billets déjà réservés.
        actives = self.reservations_actives()
        if actives:
            messages.error(self.request, f"Impossible de supprimer « {self.object} » : {actives} réservation(s) "
                                         f"active(s). Annulez plutôt l'événement.")
            return redirect("evenements:gestion", pk=self.object.pk)
        return super().form_valid(form)   # SuppressionMixin : message « Événement supprimé. »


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


# ---- Demandes d'organisation : espace client ----
def _next_sur(request):
    """URL « next » (POST ou GET) si elle reste sur ce site, sinon None."""
    url = request.POST.get("next") or request.GET.get("next")
    if url and url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()},
                                               require_https=request.is_secure()):
        return url
    return None


class MesDemandesView(ClientRequiredMixin, ListView):
    """« Mes demandes » : les demandes du client (toutes pour l'admin, en supervision)."""
    template_name = "evenements/mes_demandes.html"
    context_object_name = "demandes"
    paginate_by = 10

    def get_queryset(self):
        return permissions.demandes_visibles(self.request.user)

    def get_context_data(self, **kwargs):
        return super().get_context_data(peut_creer=permissions.peut_creer_demande(self.request.user), **kwargs)


class DemandeCreateView(ClientRequiredMixin, CreateView):
    """Nouvelle demande d'organisation : réservée au client (l'admin reçoit 403)."""
    model = DemandeEvenement
    form_class = DemandeEvenementForm
    template_name = "evenements/demande_form.html"
    permission = permissions.peut_creer_demande

    def form_valid(self, form):
        form.instance.client = self.request.user
        messages.success(self.request, "Votre demande a été envoyée à l'agence. Vous serez informé de son avancement.")
        return super().form_valid(form)


class DemandeDetailView(LoginRequiredMixin, UserPassesTestMixin, DetailView):
    """Détail d'une demande : frise des statuts, devis et actions possibles selon le rôle et le statut."""
    model = DemandeEvenement
    template_name = "evenements/demande_detail.html"
    context_object_name = "demande"

    def get_queryset(self):
        return DemandeEvenement.objects.select_related("client", "responsable", "type_evenement", "evenement")

    def test_func(self):
        # Tâche 16 : + chargé de clientèle (ses demandes et les demandes libres)
        return permissions.peut_consulter_demande(self.request.user, self.get_object())

    def get_context_data(self, **kwargs):
        d, u, S = self.object, self.request.user, DemandeEvenement.Statut
        client = permissions.est_client_de_demande(u, d)
        agence = permissions.acces_demandes_agence(u) and permissions.peut_agir_sur_demande(u, d)
        actions = {
            "annuler": client and d.peut_passer_a(S.ANNULEE),
            "repondre_devis": client and d.statut == S.DEVIS_PROPOSE,
            "prendre_en_charge": agence and d.peut_passer_a(S.EN_ETUDE),
            "proposer_devis": agence and d.peut_passer_a(S.DEVIS_PROPOSE),
            "refuser": agence and d.peut_passer_a(S.REFUSEE),
            # le chargé de clientèle ne crée pas d'événement : un organisateur s'en charge
            "creer_evenement": d.statut == S.ACCEPTEE and permissions.peut_creer_evenement_depuis_demande(u, d),
        }
        suivi = d.evenement if d.evenement_id and permissions.peut_suivre_evenement(u, d.evenement) else None
        retour = (reverse("evenements:mes_demandes") if client else
                  reverse("evenements:demandes_agence") if permissions.acces_demandes_agence(u) else None)
        return super().get_context_data(actions=actions, a_une_action=any(actions.values()), vue_client=client,
                                        devis_form=DevisForm(initial={"montant_devis": d.montant_devis,
                                                                      "message_devis": d.message_devis}),
                                        motif_form=MotifForm(), evenement_suivi=suivi, retour_url=retour, **kwargs)


class DemandeClientActionView(ClientRequiredMixin, View):
    """POST : annuler la demande, accepter ou refuser le devis (client auteur uniquement, sinon 403)."""
    http_method_names = ["post"]
    ACTIONS = {"annuler": "Demande annulée.", "accepter_devis": "Devis accepté : l'agence prépare votre événement.",
               "refuser_devis": "Devis refusé. L'agence pourra vous faire une nouvelle proposition."}

    def post(self, request, pk, action):
        if action not in self.ACTIONS:
            raise Http404("Action inconnue.")
        demande = get_object_or_404(DemandeEvenement, pk=pk)
        if not permissions.est_client_de_demande(request.user, demande):
            raise PermissionDenied
        try:
            if action == "refuser_devis":
                demande.refuser_devis(request.POST.get("motif", ""))
            else:
                getattr(demande, action)()
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
        else:
            messages.success(request, self.ACTIONS[action])
        return redirect(demande)


# ---- Demandes d'organisation : côté agence (admin + organisateurs) ----
class DemandesAgenceView(DemandesAgenceAccesMixin, ListView):
    """Demandes clients : l'admin voit tout ; un organisateur, les demandes libres et celles qu'il suit.
    Filtres GET : statut, onglet=a_prendre (soumises sans responsable)."""
    template_name = "evenements/demandes_agence.html"
    context_object_name = "demandes"
    paginate_by = 15

    def get_filtres(self):
        statut = self.request.GET.get("statut", "")
        statut = statut if statut in DemandeEvenement.Statut.values else ""
        return statut, self.request.GET.get("onglet") == "a_prendre"

    def a_prendre(self, qs):
        return qs.filter(statut=DemandeEvenement.Statut.SOUMISE, responsable__isnull=True)

    def get_queryset(self):
        qs = permissions.demandes_agence_visibles(self.request.user)
        statut, a_prendre = self.get_filtres()
        if a_prendre:
            qs = self.a_prendre(qs)
        if statut:
            qs = qs.filter(statut=statut)
        return qs

    def get_context_data(self, **kwargs):
        statut, a_prendre = self.get_filtres()
        visibles = permissions.demandes_agence_visibles(self.request.user)
        filtres = "&".join(f"{k}={v}" for k, v in (("statut", statut), ("onglet", "a_prendre" if a_prendre else ""))
                           if v)
        return super().get_context_data(statuts=DemandeEvenement.Statut.choices, statut_actif=statut,
                                        onglet_a_prendre=a_prendre, nb_a_prendre=self.a_prendre(visibles).count(),
                                        nb_total=visibles.count(), filtres=filtres, **kwargs)


class DemandeAgenceActionView(DemandesAgenceAccesMixin, View):
    """POST : prendre en charge, proposer un devis ou refuser (admin, ou organisateur responsable / demande libre)."""
    http_method_names = ["post"]

    def post(self, request, pk, action):
        if action not in ("prendre_en_charge", "proposer_devis", "refuser"):
            raise Http404("Action inconnue.")
        demande = get_object_or_404(DemandeEvenement, pk=pk)
        if not permissions.peut_agir_sur_demande(request.user, demande):
            raise PermissionDenied
        try:
            if action == "prendre_en_charge":
                demande.prendre_en_charge(request.user)
                succes = "Demande prise en charge : vous en êtes le responsable."
            elif action == "proposer_devis":
                form = DevisForm(request.POST)
                if not form.is_valid():
                    raise ValidationError("Devis non envoyé : le montant doit être supérieur à 0.")
                demande.proposer_devis(form.cleaned_data["montant_devis"], form.cleaned_data["message_devis"])
                succes = "Devis envoyé au client."
            else:
                demande.refuser(request.POST.get("motif", ""))
                succes = "Demande refusée. Le client verra le motif."
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
        else:
            messages.success(request, succes)
        return redirect(_next_sur(request) or demande.get_absolute_url())


class EvenementDepuisDemandeView(EvenementCreateView):
    """Création de l'événement d'une demande ACCEPTEE : même formulaire que « Nouvel événement », pré-rempli.
    L'événement est rattaché au client et au responsable de la demande, qui passe EN_ORGANISATION."""

    def get_demande(self):
        if not hasattr(self, "_demande"):
            self._demande = get_object_or_404(DemandeEvenement.objects.select_related("client", "responsable"),
                                              pk=self.kwargs["pk"])
        return self._demande

    def test_func(self):
        # le rôle est vérifié avant de charger la demande : un non-organisateur reçoit 403, jamais 404
        return super().test_func() and permissions.peut_creer_evenement_depuis_demande(self.request.user,
                                                                                    self.get_demande())

    def get(self, request, *args, **kwargs):
        return self.refus_statut() or super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        return self.refus_statut() or super().post(request, *args, **kwargs)

    def refus_statut(self):
        d = self.get_demande()
        if d.statut != DemandeEvenement.Statut.ACCEPTEE:
            messages.error(self.request, "L'événement ne peut être créé que pour une demande dont le devis est accepté.")
            return redirect(d)
        return None

    def get_initial(self):
        d = self.get_demande()
        debut = timezone.make_aware(datetime.combine(d.date_souhaitee, time(18, 0)))
        return {**super().get_initial(), "titre": d.titre, "description": d.description, "categorie": d.type_evenement,
                "date_debut": debut, "date_fin": debut + timedelta(hours=5), "capacite": d.nb_invites}

    def get_context_data(self, **kwargs):
        return super().get_context_data(demande=self.get_demande(), **kwargs)

    def form_valid(self, form):
        d, u = self.get_demande(), self.request.user
        form.instance.client = d.client
        # Tâche 16 : une demande suivie par un chargé de clientèle est organisée par l'organisateur qui crée
        # l'événement (le chargé de clientèle ne gère pas d'événement).
        form.instance.organisateur = d.responsable if d.responsable and d.responsable.est_organisateur else u
        try:
            with transaction.atomic():
                self.object = form.save()
                DemandeEvenement.objects.select_for_update().get(pk=d.pk)   # verrou : pas de double création
                d.refresh_from_db()
                d.lier_evenement(self.object)
        except ValidationError as e:
            messages.error(self.request, " ".join(e.messages))
            return redirect(d)
        messages.success(self.request, f"Événement « {self.object} » créé (brouillon) pour {d.client}. "
                                       "La demande est passée en organisation.")
        return redirect(self.get_success_url())

    def get_success_url(self):
        return reverse("evenements:gestion", args=[self.object.pk])


# ---- Suivi d'un événement commandé (lecture seule) ----
class SuiviEvenementView(LoginRequiredMixin, UserPassesTestMixin, DetailView):
    """Suivi en lecture seule : le client de l'événement, l'organisateur propriétaire, l'admin.
    Aucun bouton de modification ; les montants des prestations (internes à l'agence) ne sont pas affichés."""
    model = Evenement
    template_name = "evenements/suivi_evenement.html"

    def get_queryset(self):
        return Evenement.objects.select_related("lieu", "categorie", "organisateur", "client")

    def test_func(self):
        return permissions.peut_suivre_evenement(self.request.user, self.get_object())

    def get_context_data(self, **kwargs):
        e = self.object
        return super().get_context_data(
            seances=e.seances.order_by("date"),
            reservations=e.reservations.select_related("prestataire", "service").order_by("pk"),
            affectations=e.affectations.select_related("ressource"),
            demande=DemandeEvenement.objects.filter(evenement=e).first(),
            peut_gerer=permissions.peut_gerer_evenement(self.request.user, e), **kwargs)
