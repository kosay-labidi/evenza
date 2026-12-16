import re
import csv
from datetime import datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404, HttpResponse, JsonResponse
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
from core.mixins import (AdminRequiredMixin, AgenceDemandesMixin, ClientRequiredMixin, OrganisateurRequiredMixin,
                         ProprietaireEvenementMixin, SuppressionDiffereeMixin)
from core.permissions import peut_reserver_billet

from participants.models import Inscription, TypeBillet

from . import atelier
from .forms import (CodePromoForm, DemandeEvenementForm, DevisForm, EvenementForm, LieuForm, ModificationRapideForm,
                    MotifForm)
from .models import Categorie, CodePromo, DemandeEvenement, Evenement, Lieu


def veut_json(request):
    """Requête envoyée par fetch() depuis les pages « atelier » (réponse JSON attendue)."""
    h = request.headers
    return h.get("X-Requested-With") == "XMLHttpRequest" or "application/json" in h.get("Accept", "")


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
    # Page « programme » (événements par mois + fiche invitation). L'ancien gabarit mes_evenements.html est conservé.
    template_name = "evenements/programme.html"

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
        ctx["programme_json"] = atelier.donnees_programme(self.request.user)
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


class TypesBilletMixin:
    """Types de billets saisis dans le formulaire « atelier » (champs répétés tk_nom / tk_prix / tk_quota).
    Validés ici, enregistrés avec l'événement dans la même transaction."""

    def types_billet_saisis(self, form):
        p = self.request.POST
        noms, prix, quotas = p.getlist("tk_nom"), p.getlist("tk_prix"), p.getlist("tk_quota")
        lignes = []
        for i, nom in enumerate(noms):
            nom = nom.strip()
            px = (prix[i] if i < len(prix) else "").strip().replace(",", ".")
            qt = (quotas[i] if i < len(quotas) else "").strip()
            if not nom and not px and not qt:
                continue                                   # ligne laissée vide : ignorée
            if not nom:
                form.add_error(None, f"Type de billet n° {i + 1} : le nom est obligatoire.")
                continue
            try:
                px = Decimal(px or "0")
                if px < 0:
                    raise InvalidOperation
            except InvalidOperation:
                form.add_error(None, f"Billet « {nom} » : prix invalide.")
                continue
            if qt and (not qt.isdigit() or int(qt) < 1):
                form.add_error(None, f"Billet « {nom} » : le quota doit être un entier d'au moins 1.")
                continue
            lignes.append(TypeBillet(nom=nom[:60], prix=px, quota=int(qt) if qt else None))
        return lignes

    MESSAGE_EARLY_TYPES = ("Avec des types de billets, chaque type garde son prix : "
                           "l'early-bird ne s'applique qu'au prix de base.")

    def verifier_early_et_types(self, form, billets):
        """Early-bird et types de billets ne se combinent pas : Evenement.prix_unitaire() applique l'early-bird
        au prix de base seulement. Erreur sur prix_early si les deux sont remplis (types saisis ou déjà enregistrés)."""
        if form.cleaned_data.get("prix_early") is None:
            return
        obj = form.instance
        if billets or (obj.pk and obj.types_billet.exists()):
            form.add_error("prix_early", self.MESSAGE_EARLY_TYPES)

    def codes_promo_saisis(self, form):
        """Lignes « codes promo » (pc_code / pc_val / pc_type / pc_limite). None si le formulaire n'en envoie pas
        (ancien formulaire) : les codes existants restent alors tels quels."""
        p = self.request.POST
        if "pc_present" not in p:
            return None
        codes, vals, types, limites = (p.getlist(k) for k in ("pc_code", "pc_val", "pc_type", "pc_limite"))
        lignes, vus = [], set()
        for i, code in enumerate(codes):
            code = code.strip().upper()
            val = (vals[i] if i < len(vals) else "").strip().replace(",", ".")
            typ = types[i] if i < len(types) else "%"
            lim = (limites[i] if i < len(limites) else "").strip()
            if not code and not val:
                continue
            if not re.fullmatch(r"[A-Z0-9-]{3,20}", code):
                form.add_error(None, f"Code promo n° {i + 1} : 3 à 20 lettres, chiffres ou tirets.")
                continue
            if code in vus:
                form.add_error(None, f"Le code {code} est saisi deux fois.")
                continue
            try:
                val = Decimal(val)
                if val <= 0 or (typ == "%" and val > 100) or typ not in ("%", "DT"):
                    raise InvalidOperation
            except InvalidOperation:
                form.add_error(None, f"Code {code} : réduction entre 1 et 100 %, ou un montant en DT.")
                continue
            if lim and (not lim.isdigit() or int(lim) < 1):
                form.add_error(None, f"Code {code} : utilisations max. = un entier d'au moins 1.")
                continue
            vus.add(code)
            lignes.append({"code": code, "type": typ, "valeur": val, "limite": int(lim) if lim else None})
        return lignes

    def enregistrer_codes(self, lignes):
        """Synchronise les codes : modifie ceux qui existent (le compteur d'utilisations est gardé), crée les
        nouveaux, supprime ceux retirés du formulaire."""
        if lignes is None:
            return
        e = self.object
        existants = {c.code: c for c in e.codes_promo.all()}
        for l in lignes:
            c = existants.pop(l["code"], None) or CodePromo(evenement=e, code=l["code"])
            c.type, c.valeur, c.limite = l["type"], l["valeur"], l["limite"]
            c.full_clean()
            c.save()
        for c in existants.values():
            c.delete()

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "auto_id": "%s"}   # id HTML = nom du champ (utilisé par le JS)

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields["titre"].widget.attrs.update(placeholder="Ex. Nuit du Malouf au théâtre municipal", autocomplete="off")
        form.fields["description"].widget.attrs.update(rows=5, placeholder="Le programme, l'ambiance, ce qui est inclus…")
        form.fields["capacite"].widget.attrs.update(min=1, inputmode="numeric")
        form.fields["prix"].widget.attrs.update(min=0, step="0.5", inputmode="decimal")
        return form

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        form, obj, p = ctx["form"], getattr(self, "object", None), self.request.POST
        donnees = atelier.donnees_formulaire()
        def v(nom):
            x = form[nom].value()
            return "" if x is None else str(x)
        ventes = form["ventes_debut"].value()
        if hasattr(ventes, "strftime"):
            ventes = timezone.localtime(ventes).strftime("%Y-%m-%dT%H:%M")
        early = form["early_jusqu_au"].value()
        donnees["valeurs"] = {"categorie": form["categorie"].value(), "lieu": form["lieu"].value(),
                              "acces": v("acces") or "ouvert", "age_min": v("age_min"),
                              "ouverture": "date" if ventes else "publication", "ventes_debut": ventes or "",
                              "groupe_max": v("groupe_max") or "10", "prix_early": v("prix_early"),
                              "early_jusqu_au": early.isoformat() if hasattr(early, "isoformat") else (early or ""),
                              "couleur": v("couleur") or "#B8996F"}
        if p:
            donnees["pc"] = list(zip(p.getlist("pc_code"), p.getlist("pc_val"), p.getlist("pc_type"), p.getlist("pc_limite")))
        elif obj and obj.pk:
            donnees["pc"] = [[c.code, float(c.valeur), c.type, c.limite or ""] for c in obj.codes_promo.all()]
        else:
            donnees["pc"] = []
        donnees["tk"] = list(zip(p.getlist("tk_nom"), p.getlist("tk_prix"), p.getlist("tk_quota"))) if p else []
        donnees["types_existants"] = obj.types_billet.count() if obj and obj.pk else 0   # note early-bird (JS)
        donnees["affiche_actuelle"] =obj.affiche.url if obj and obj.pk and obj.affiche else None
        donnees["cle"] = f"evz-evenement-{obj.pk}" if obj and obj.pk else "evz-nouvel-evenement"
        donnees["pas_de_reprise"] = bool(p) or bool(obj and obj.pk)   # pas de « reprendre la saisie » ici
        ctx["formulaire_json"] = donnees
        return ctx


class EvenementCreateView(OrganisateurRequiredMixin, TypesBilletMixin, CreateView):
    model = Evenement
    form_class = EvenementForm
    template_name = "evenements/evenement_atelier_form.html"   # l'ancien evenement_form.html est conservé
    success_url = reverse_lazy("evenements:mes_evenements")

    def get_initial(self):
        # Préremplissage depuis la page Lieux (« + Événement ici ») : ?lieu=3, ?categorie=2
        initial = super().get_initial()
        for champ, modele in (("lieu", Lieu), ("categorie", Categorie)):
            v = self.request.GET.get(champ, "")
            if v.isdigit() and modele.objects.filter(pk=v).exists():
                initial[champ] = int(v)
                if champ == "lieu" and "capacite" not in initial:
                    initial["capacite"] = Lieu.objects.get(pk=v).capacite
        return initial

    def form_valid(self, form):
        form.instance.organisateur = self.request.user
        billets = self.types_billet_saisis(form)
        self.verifier_early_et_types(form, billets)
        codes = self.codes_promo_saisis(form)
        if form.errors:
            return self.form_invalid(form)
        with transaction.atomic():
            response = super().form_valid(form)
            for t in billets:
                t.evenement = self.object
                t.full_clean()
                t.save()
            self.enregistrer_codes(codes)
        messages.success(self.request, "Événement créé (brouillon). Publiez-le quand il est prêt.")
        if self.request.POST.get("_ensuite") == "autre":
            return redirect("evenements:creer")
        return response


class EvenementUpdateView(ProprietaireEvenementMixin, TypesBilletMixin, UpdateView):
    model = Evenement
    form_class = EvenementForm
    template_name = "evenements/evenement_atelier_form.html"

    def form_valid(self, form):
        billets = self.types_billet_saisis(form)
        self.verifier_early_et_types(form, billets)
        codes = self.codes_promo_saisis(form)
        if form.errors:
            return self.form_invalid(form)
        with transaction.atomic():
            response = super().form_valid(form)
            for t in billets:   # en modification, les lignes saisies AJOUTENT des types (les existants restent)
                t.evenement = self.object
                t.full_clean()
                t.save()
            self.enregistrer_codes(codes)
        messages.success(self.request, "Événement mis à jour.")
        return response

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

    def refus(self, e):
        """Règles de passage d'un statut à l'autre (les boutons sont masqués, mais le POST doit aussi être refusé)."""
        if self.action == "publier":
            if e.statut != Evenement.Statut.BROUILLON:
                return "Seul un brouillon peut être publié."
            if e.date_debut <= timezone.now():
                return "La date de début est passée : modifiez-la avant de publier."
        elif e.statut != Evenement.Statut.PUBLIE:
            return "Seul un événement publié peut être annulé."
        return None

    def post(self, request, pk):
        e = self.get_object()
        refus = self.refus(e)
        if refus:
            if veut_json(request):
                return JsonResponse({"ok": False, "erreur": refus}, status=409)
            messages.error(request, refus)
            return redirect("evenements:gestion", pk=e.pk)
        if self.action == "publier":
            e.publier()
            texte = f"« {e} » est publié."
        else:
            e.annuler()
            texte = f"« {e} » est annulé."
        if veut_json(request):
            return JsonResponse({"ok": True, "statut": e.statut})
        (messages.success if self.action == "publier" else messages.warning)(request, texte)
        return redirect("evenements:gestion", pk=e.pk)


class DecisionDemandesView(ProprietaireEvenementMixin, View):
    """POST (événement « sur invitation ») : accepter ou refuser des demandes en attente.
    decision = ok | tout (accepter) | non (refuser) ; ids = pk des réservations séparés par des virgules
    (« tout » sans ids : toutes les demandes). Accepter vérifie les places restantes et les quotas sous verrou ;
    chaque participant reçoit un e-mail après la validation de la transaction."""

    def get_object(self):
        return get_object_or_404(Evenement, pk=self.kwargs["pk"])

    @staticmethod
    def erreur(request, e, texte, status=409):
        if veut_json(request):
            return JsonResponse({"ok": False, "erreur": texte}, status=status)
        messages.error(request, texte)
        return redirect("evenements:mes_evenements")

    def post(self, request, pk):
        from functools import partial
        from participants.notifications import notifier_decision

        decision = request.POST.get("decision")
        if decision not in ("ok", "tout", "non"):
            return self.erreur(request, None, "Décision inconnue.", 400)
        try:
            ids = [int(x) for x in request.POST.get("ids", "").split(",") if x.strip()]
        except ValueError:
            return self.erreur(request, None, "Identifiants invalides.", 400)
        with transaction.atomic():
            e = Evenement.objects.select_for_update().get(pk=self.get_object().pk)
            if e.acces != Evenement.Acces.INVITATION:
                return self.erreur(request, e, "Cet événement n'est pas sur invitation.")
            demandes = e.inscriptions.filter(statut=Inscription.Statut.ATTENTE).select_related("type_billet")
            if ids or decision != "tout":
                demandes = demandes.filter(pk__in=ids)
            demandes = list(demandes.order_by("date_inscription", "pk"))
            if not demandes:
                return self.erreur(request, e, "Aucune demande en attente correspondante.")
            if decision == "non":
                for d in demandes:
                    d.statut = Inscription.Statut.ANNULEE
                    d.save(update_fields=["statut"])
                    d.liberer_code_promo()                  # le code promo redevient utilisable
                    transaction.on_commit(partial(notifier_decision, d.pk, False))
            else:
                besoin = sum(d.quantite for d in demandes)
                if besoin > e.places_restantes:
                    return self.erreur(request, e, f"Plus assez de places : {e.places_restantes} restante(s) "
                                                   f"pour {besoin} demandée(s).")
                par_type = {}
                for d in demandes:
                    if d.type_billet_id:
                        par_type.setdefault(d.type_billet, 0)
                        par_type[d.type_billet] += d.quantite
                for t, q in par_type.items():
                    if t.restants is not None and q > t.restants:
                        return self.erreur(request, e, f"Il ne reste que {t.restants} billet(s) « {t.nom} ».")
                for d in demandes:
                    d.statut = Inscription.Statut.CONFIRMEE
                    d.save(update_fields=["statut"])
                    transaction.on_commit(partial(notifier_decision, d.pk, True))
        statut = "ANNULEE" if decision == "non" else "CONFIRMEE"
        if veut_json(request):
            return JsonResponse({"ok": True, "statut": statut, "ids": [d.pk for d in demandes]})
        messages.success(request, f"{len(demandes)} demande(s) traitée(s).")
        return redirect("evenements:mes_evenements")


class CodePromoView(ProprietaireEvenementMixin, View):
    """POST : créer (code, type, valeur, limite) ou, avec ``supprimer=True``, supprimer (code) un code promo."""
    supprimer = False

    def get_object(self):
        return get_object_or_404(Evenement, pk=self.kwargs["pk"])

    def post(self, request, pk):
        e = self.get_object()
        if self.supprimer:
            code = e.codes_promo.filter(code=(request.POST.get("code") or "").strip().upper()).first()
            if code is None:
                return JsonResponse({"ok": False, "erreur": "Ce code n'existe pas."}, status=404)
            code.delete()                       # les réservations qui l'ont utilisé gardent leur montant
            return JsonResponse({"ok": True})
        form = CodePromoForm(request.POST, evenement=e)
        if not form.is_valid():
            return JsonResponse({"ok": False, "erreurs": form.errors}, status=400)
        c = form.save()
        return JsonResponse({"ok": True, "code": c.code, "id": c.pk})


class EvenementDupliquerView(ProprietaireEvenementMixin, View):
    """POST : copie en brouillon (mêmes informations et types de billets, sans réservations)."""

    def get_object(self):
        return get_object_or_404(Evenement, pk=self.kwargs["pk"])

    def post(self, request, pk):
        e = self.get_object()
        with transaction.atomic():
            billets = list(e.types_billet.all())
            copie = Evenement.objects.create(
                titre=f"{e.titre} (copie)"[:150], description=e.description, categorie=e.categorie, lieu=e.lieu,
                organisateur=request.user if not request.user.est_admin else e.organisateur,
                date_debut=e.date_debut, date_fin=e.date_fin, capacite=e.capacite, prix=e.prix,
                affiche=e.affiche, statut=Evenement.Statut.BROUILLON)
            for t in billets:
                TypeBillet.objects.create(evenement=copie, nom=t.nom, description=t.description, prix=t.prix, quota=t.quota)
        if veut_json(request):
            return JsonResponse({"ok": True, "id": copie.pk, "url": reverse("evenements:modifier", args=[copie.pk])})
        messages.success(request, f"Copie « {copie} » créée en brouillon.")
        return redirect("evenements:modifier", pk=copie.pk)


class ModificationRapideView(ProprietaireEvenementMixin, View):
    """POST (fetch) : dates, capacité et prix depuis la fiche du programme. Mêmes règles que le formulaire complet
    (ModificationRapideForm + Evenement.clean). Réponse : {"ok": true} ou 400 {"erreurs": {champ: message}}."""

    def get_object(self):
        return get_object_or_404(Evenement, pk=self.kwargs["pk"])

    def post(self, request, pk):
        data = request.POST.copy()
        for court, champ in (("debut", "date_debut"), ("fin", "date_fin")):   # noms utilisés par la fiche du programme
            if court in data and champ not in data:
                data[champ] = data[court]
        form = ModificationRapideForm(data, instance=self.get_object())
        if not form.is_valid():
            erreurs = {("debut" if k == "date_debut" else "fin" if k == "date_fin" else k): " ".join(v)
                       for k, v in form.errors.items()}
            return JsonResponse({"ok": False, "erreurs": erreurs}, status=400)
        form.save()
        return JsonResponse({"ok": True})


class ExportCsvView(OrganisateurRequiredMixin, View):
    """GET : export CSV (séparateur « ; », UTF-8 avec BOM pour Excel) des événements visibles, ou de ?ids=1,2,3."""

    def get(self, request):
        conf = Q(inscriptions__statut=Inscription.Statut.CONFIRMEE)
        qs = (atelier.evenements_visibles(request.user).select_related("lieu", "categorie", "organisateur")
              .annotate(inscrits_n=Coalesce(Sum("inscriptions__quantite", filter=conf), 0),
                        recettes_n=Coalesce(Sum("inscriptions__montant", filter=conf), Value(0, output_field=DecimalField())))
              .order_by("date_debut"))
        ids = [int(i) for i in request.GET.get("ids", "").split(",") if i.strip().isdigit()]
        if ids:
            qs = qs.filter(pk__in=ids)
        reponse = HttpResponse(content_type="text/csv; charset=utf-8")
        reponse["Content-Disposition"] = 'attachment; filename="evenements-evenza.csv"'
        reponse.write("\ufeff")
        w = csv.writer(reponse, delimiter=";")
        w.writerow(["Titre", "Catégorie", "Lieu", "Ville", "Début", "Fin", "Organisateur", "Statut",
                    "Places réservées", "Capacité", "Recettes (DT)"])
        for e in qs:
            w.writerow([e.titre, e.categorie, e.lieu.nom, e.lieu.ville,
                        timezone.localtime(e.date_debut).strftime("%d/%m/%Y %H:%M"),
                        timezone.localtime(e.date_fin).strftime("%d/%m/%Y %H:%M"),
                        e.organisateur.get_full_name() or e.organisateur.get_username(), e.get_statut_display(),
                        e.inscrits_n, e.capacite, e.recettes_n])
        return reponse


class LieuListView(OrganisateurRequiredMixin, ListView):
    model = Lieu
    template_name = "evenements/lieux_atelier.html"   # l'ancien lieu_list.html est conservé

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        donnees = atelier.donnees_lieux(self.request.user)
        donnees["peut_gerer"] = bool(self.request.user.est_admin)   # modifier / supprimer un lieu : admin
        ctx["lieux_json"] = donnees
        return ctx


class LieuJsonMixin:
    """Création / modification d'un lieu : réponse JSON pour fetch(), redirection habituelle sinon."""

    def form_valid(self, form):
        self.object = form.save()
        if veut_json(self.request):
            return JsonResponse({"ok": True, "id": self.object.pk})
        messages.success(self.request, f"Lieu « {self.object.nom} » enregistré.")
        return redirect(self.get_success_url())

    def form_invalid(self, form):
        if veut_json(self.request):
            return JsonResponse({"ok": False, "erreurs": {k: " ".join(v) for k, v in form.errors.items()}}, status=400)
        return super().form_invalid(form)


class LieuCreateView(OrganisateurRequiredMixin, LieuJsonMixin, CreateView):
    model = Lieu
    form_class = LieuForm
    success_url = reverse_lazy("evenements:lieux")


class LieuUpdateView(AdminRequiredMixin, LieuJsonMixin, UpdateView):
    """Un lieu est partagé par tous les organisateurs : seul l'administrateur le modifie."""
    model = Lieu
    form_class = LieuForm
    template_name = "evenements/lieu_form.html"
    success_url = reverse_lazy("evenements:lieux")


class LieuDeleteView(AdminRequiredMixin, View):
    """POST : suppression d'un lieu, refusée s'il est utilisé par au moins un événement (ForeignKey en PROTECT)."""

    def post(self, request, pk):
        lieu = get_object_or_404(Lieu, pk=pk)
        n = lieu.evenements.count()
        if n:
            texte = f"« {lieu.nom} » est utilisé par {n} événement(s) : impossible de le supprimer."
            if veut_json(request):
                return JsonResponse({"ok": False, "erreur": texte}, status=409)
            messages.error(request, texte)
            return redirect("evenements:lieux")
        nom = lieu.nom
        lieu.delete()
        if veut_json(request):
            return JsonResponse({"ok": True})
        messages.success(request, f"Lieu « {nom} » supprimé.")
        return redirect("evenements:lieux")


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
        return permissions.peut_voir_demande(self.request.user, self.get_object())

    def get_context_data(self, **kwargs):
        d, u, S = self.object, self.request.user, DemandeEvenement.Statut
        client = permissions.est_client_de_demande(u, d)
        agence = permissions.peut_traiter_demandes(u) and permissions.peut_gerer_demande(u, d)
        actions = {
            "annuler": client and d.peut_passer_a(S.ANNULEE),
            "repondre_devis": client and d.statut == S.DEVIS_PROPOSE,
            "prendre_en_charge": agence and d.peut_passer_a(S.EN_ETUDE),
            "proposer_devis": agence and d.peut_passer_a(S.DEVIS_PROPOSE),
            "refuser": agence and d.peut_passer_a(S.REFUSEE),
            "creer_evenement": agence and d.statut == S.ACCEPTEE,
        }
        suivi = d.evenement if d.evenement_id and permissions.peut_suivre_evenement(u, d.evenement) else None
        retour = (reverse("evenements:mes_demandes") if client else
                  reverse("evenements:demandes_agence") if permissions.peut_traiter_demandes(u) else None)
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
class DemandesAgenceView(AgenceDemandesMixin, ListView):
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
        qs = permissions.demandes_visibles(self.request.user)
        statut, a_prendre = self.get_filtres()
        if a_prendre:
            qs = self.a_prendre(qs)
        if statut:
            qs = qs.filter(statut=statut)
        return qs

    def get_context_data(self, **kwargs):
        statut, a_prendre = self.get_filtres()
        visibles = permissions.demandes_visibles(self.request.user)
        filtres = "&".join(f"{k}={v}" for k, v in (("statut", statut), ("onglet", "a_prendre" if a_prendre else ""))
                           if v)
        return super().get_context_data(statuts=DemandeEvenement.Statut.choices, statut_actif=statut,
                                        onglet_a_prendre=a_prendre, nb_a_prendre=self.a_prendre(visibles).count(),
                                        nb_total=visibles.count(), filtres=filtres, **kwargs)


class DemandeAgenceActionView(AgenceDemandesMixin, View):
    """POST : prendre en charge, proposer un devis ou refuser (admin, ou organisateur responsable / demande libre)."""
    http_method_names = ["post"]

    def post(self, request, pk, action):
        if action not in ("prendre_en_charge", "proposer_devis", "refuser"):
            raise Http404("Action inconnue.")
        demande = get_object_or_404(DemandeEvenement, pk=pk)
        if not permissions.peut_gerer_demande(request.user, demande):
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
        return super().test_func() and permissions.peut_gerer_demande(self.request.user, self.get_demande())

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
        form.instance.organisateur = d.responsable or u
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
