from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Case, Count, IntegerField, OuterRef, Q, Subquery, Sum, Value, When
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.templatetags.static import static
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.views import View
from django.views.generic import CreateView, DeleteView, DetailView, FormView, ListView, TemplateView, UpdateView

from core.mixins import (AdminRequiredMixin, OrganisateurRequiredMixin, PermissionRequiseMixin,
                         PrestataireRequiredMixin, ProprietaireEvenementMixin,
                         SuppressionDiffereeMixin)
from core.permissions import (est_administrateur, est_prestataire, evenements_geres, fiche_prestataire,
                              invitation_en_attente, peut_inviter_prestataire, peut_organiser,
                              peut_renvoyer_invitation, peut_traiter_reservation, reservations_prestataire)
from evenements.models import Evenement

from . import espace
from .fiche import completude_fiche
from .forms import (AvisForm, FichePrestataireForm, InvitationPrestataireForm, OffreForm, PrestataireForm,
                    RefusPrestataireForm, ReservationForm, TarifForm)
from .models import (SERVICES_MAX, Avis, Formule, Prestataire, PrestataireMasque, PrestataireService, Reservation,
                     Service, Tarif, desactiver_comptes, image_prestataires)


def _event_return_url(request, evenement):
    url = evenement.get_absolute_url()
    return f"{url}?sans_programmes=1" if request.GET.get("sans_programmes") == "1" else url


def _next_sur(request):
    """URL « next » (POST ou GET) si elle reste sur ce site, sinon None."""
    url = request.POST.get("next") or request.GET.get("next")
    if url and url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()},
                                               require_https=request.is_secure()):
        return url
    return None


def peut_reserver(user, evenement=None):
    """Réserver un prestataire : seulement un organisateur (pas l'admin), et pour ses propres événements.

    L'admin consulte, crée, modifie, supprime et valide les prestataires, et supervise les réservations
    (US 4.7), mais ne réserve pas : il reçoit 403, même en tapant l'URL.
    """
    if not peut_organiser(user) or est_administrateur(user):
        return False
    return evenement is None or evenement.organisateur_id == user.id


def evenement_du_parametre(request):
    """?evenement=PK, s'il fait partie des événements que l'utilisateur gère (sinon None) : il est gardé
    dans les liens du parcours liste → fiche → réservation."""
    pk = request.GET.get("evenement", "")
    if not pk.isdigit():
        return None
    return evenements_geres(request.user).filter(pk=pk).first()


class ReservationOrganisateurMixin(OrganisateurRequiredMixin):
    """Vues qui créent une réservation : organisateur propriétaire de l'événement uniquement (admin → 403)."""

    def get_evenement(self):
        return None

    def test_func(self):
        return super().test_func() and peut_reserver(self.request.user, self.get_evenement())


# ---- Prestataires : liste, détail, ajout, modification, suppression ----
EN_COURS = (Reservation.Statut.DEMANDEE, Reservation.Statut.CONFIRMEE)


# Liste : tri proposé (?tri=), ordre des statuts de disponibilité, unités du prix de départ.
TRIS = (("dispo", "Disponibles d'abord"), ("match", "Meilleur match"), ("note", "Mieux notés"),
        ("prix", "Moins chers"), ("pop", "Les plus réservés"))
ORDRE_STATUT = {"libre": 0, "option": 1, "complet": 2}
ORDRE_VALIDATION = {Prestataire.Validation.APPROUVE: 0, Prestataire.Validation.EN_ATTENTE: 1,
                    Prestataire.Validation.REFUSE: 2}
UNITE_PRIX = {"PAR_PERSONNE": "/ pers.", "PAR_AGENT": "/ agent", "PAR_HEURE": "/ heure"}
NB_BILLETS = 6
NB_FAVORIS_MAX = 100
# Photos d'ambiance hors du module (lecture seule) pour qu'aucune carte d'une page ne répète la couverture.
PHOTOS_EN_PLUS = ("img/categories/mariage.jpg", "img/categories/concert.jpg", "img/categories/festival.jpg",
                  "img/categories/gala.jpg", "img/categories/conference.jpg", "img/hero/terrasse.jpg",
                  "img/hero/mer.jpg")


def photos_ambiance():
    """Réserve de couvertures : d'abord des photos d'ambiance générales, puis celles des autres services
    (une photo de décor sur la carte d'un photographe induirait en erreur : elle ne vient qu'en dernier)."""
    # (le bandeau du module est exclu : c'est déjà la photo d'en-tête, et la même scène que « traiteur »)
    urls = [static(c) for c in PHOTOS_EN_PLUS]
    urls += [image_prestataires(f"services/{t.lower()}") for t in Service.Type.values]
    return list(dict.fromkeys(urls))


def attribuer_couvertures(prestataires):
    """Couverture de chaque carte, sans doublon sur la page : la photo d'un de ses services si elle est encore libre,
    sinon une photo d'ambiance générale, sinon celle d'un autre service."""
    reserve, prises = photos_ambiance(), set()
    for i, p in enumerate(prestataires):
        siennes = [s.couverture_url for s in p.services.all()] or [p.couverture_url]   # ses propres services d'abord
        url = next((u for u in siennes + reserve if u not in prises), reserve[i % len(reserve)])
        prises.add(url)
        p.couverture_carte = url


def avec_donnees_carte(qs):
    # Prix de départ : la formule la moins chère d'un service actif, sinon le tarif de base le moins cher.
    formules = Formule.objects.filter(prestataire=OuterRef("pk"), service__offres__prestataire=OuterRef("pk"),
                                      service__offres__actif=True).order_by("prix")
    tarifs = Tarif.objects.filter(prestataire_service__prestataire=OuterRef("pk"),
                                  prestataire_service__actif=True).order_by("prix_base")
    return (espace.avec_stats_avis(
              qs.annotate(nb_reservations=Count("reservations", distinct=True),
                          nb_en_cours=Count("reservations", filter=Q(reservations__statut__in=EN_COURS),
                                            distinct=True),
                          prix_formule=Subquery(formules.values("prix")[:1]),
                          unite_formule=Subquery(formules.values("unite")[:1]),
                          prix_tarif=Subquery(tarifs.values("prix_base")[:1]),
                          unite_tarif=Subquery(tarifs.values("unite")[:1])))
          .prefetch_related("services").order_by("nom"))


def renseigner_prix_carte(p):
    if p.prix_formule is not None:
        p.prix_depart, p.prix_unite = p.prix_formule, UNITE_PRIX.get(p.unite_formule, "")
    else:
        p.prix_depart, p.prix_unite = p.prix_tarif, UNITE_PRIX.get(p.unite_tarif, "")


class PrestataireListView(OrganisateurRequiredMixin, ListView):
    """Liste en cartes : recherche (?q=), type de service (?service=), tri (?tri=), disponibilités pour un
    événement de l'organisateur (?evenement=PK), 9 cartes par page. Les prestataires non approuvés (proposés
    par l'utilisateur) passent toujours en dernier."""
    model = Prestataire
    template_name = "prestataires/prestataire_list.html"
    paginate_by = 9

    def get_filtres(self):
        q = self.request.GET.get("q", "").strip()
        service = self.request.GET.get("service", "")
        if service not in Service.Type.values:
            service = ""
        tri = self.request.GET.get("tri", "")
        if tri not in dict(TRIS):
            tri = "dispo"
        return q, service, tri

    def get_vue(self):
        """?vue=carte : la carte + « Meilleurs matchs » ; sinon la grille."""
        return "carte" if self.request.GET.get("vue") == "carte" else "grille"

    def get_favoris(self):
        """?favoris=3,8,12 (envoyé par liste.js depuis localStorage) : None si le filtre n'est pas demandé."""
        if "favoris" not in self.request.GET:
            return None
        ids = [int(x) for x in self.request.GET["favoris"].split(",") if x.strip().isdigit()]
        return ids[:NB_FAVORIS_MAX]

    # ---- événement choisi (« Disponibilités pour ») ----
    def get_evenements(self):
        if not hasattr(self, "_evenements"):
            from . import vitrine
            evts = vitrine.evenements_vitrine(evenements_geres(self.request.user))
            demande = self.request.GET.get("evenement", "")
            actif = next((e for e in evts if str(e.pk) == demande), evts[0] if evts else None)
            billets = evts[:NB_BILLETS]
            if actif is not None and actif not in billets:
                billets = billets[:NB_BILLETS - 1] + [actif]
            self._evenements = (billets, actif)
        return self._evenements

    def get_statuts(self):
        """{pk: libre | option | complet} de tous les prestataires approuvés, pour l'événement choisi."""
        if not hasattr(self, "_statuts"):
            from . import vitrine
            actif = self.get_evenements()[1]
            pids = list(Prestataire.objects.approuves().values_list("pk", flat=True))
            self._statuts = vitrine.statuts_pour(actif, pids) if actif is not None and pids else {}
        return self._statuts

    def get_queryset(self):
        q, service, tri = self.get_filtres()
        # Catalogue : les prestataires approuvés + ceux que l'utilisateur a proposés (badge en attente / refusé).
        qs = Prestataire.objects.visibles_pour(self.request.user)
        if q:
            types = [code for code, libelle in Service.Type.choices if q.lower() in libelle.lower()]
            qs = qs.filter(Q(nom__icontains=q) | Q(email__icontains=q) | Q(telephone__icontains=q)
                           | Q(ville__icontains=q)
                           | Q(pk__in=Prestataire.objects.filter(services__type__in=types).values("pk")))
        if service:
            # Sous-requête : évite les doublons de lignes dus à la jointure sur les services.
            qs = qs.filter(pk__in=Prestataire.objects.filter(services__type=service).values("pk"))
        favoris = self.get_favoris()
        if favoris is not None:
            qs = qs.filter(pk__in=favoris)
        # Liste noire de l'organisateur (« Masquer » dans « Mon événement »)
        qs = qs.exclude(pk__in=PrestataireMasque.objects.filter(organisateur=self.request.user)
                        .values("prestataire_id"))
        qs = avec_donnees_carte(qs)
        statuts = self.get_statuts()
        actif = self.get_evenements()[1]
        # Réservations déjà faites pour l'événement choisi : « Demande envoyée » / « Confirmé » au lieu de Réserver.
        deja = dict(Reservation.objects.filter(evenement=actif, statut__in=EN_COURS)
                    .values_list("prestataire_id", "statut")) if actif is not None else {}
        prestataires = list(qs)
        scores = {}
        if tri == "match":
            from . import matching
            scores = matching.scores_pour_liste(actif, self.request.user)
        for p in prestataires:
            p.score_match = scores.get(p.pk)
            p.statut = statuts.get(p.pk) if p.est_approuve else None
            p.deja = deja.get(p.pk)
            renseigner_prix_carte(p)

        def cle(p):
            note = p.note_moyenne
            ordre = {"dispo": (ORDRE_STATUT.get(p.statut, 0),),
                     "note": (note is None, -(note or 0)),
                     "prix": (p.prix_depart is None, p.prix_depart or 0),
                     "pop": (-p.nb_en_cours,),
                     "match": (p.score_match is None, -(p.score_match or 0))}[tri]
            return (ORDRE_VALIDATION.get(p.statut_validation, 3),) + ordre + (p.nom.lower(), p.pk)
        return sorted(prestataires, key=cle)

    def get_context_data(self, **kwargs):
        from . import vitrine
        q, service, tri = self.get_filtres()
        billets, actif = self.get_evenements()
        # Paramètres gardés par les pastilles et la pagination (seulement s'ils ont été choisis).
        evt_choisi = str(actif.pk) if actif and self.request.GET.get("evenement") else ""
        vue = self.get_vue()
        en_plus = urlencode({k: v for k, v in (("evenement", evt_choisi), ("tri", "" if tri == "dispo" else tri),
                                               ("vue", "carte" if vue == "carte" else "")) if v})
        filtres = "&".join(x for x in (urlencode({k: v for k, v in (("q", q), ("service", service)) if v}),
                                       en_plus) if x)
        # Billets « Disponibilités pour » : changer d'événement garde la recherche, le service et le tri.
        filtres_billet = urlencode({k: v for k, v in (("q", q), ("service", service),
                                                      ("tri", "" if tri == "dispo" else tri),
                                                      ("vue", "carte" if vue == "carte" else "")) if v})
        statuts = self.get_statuts()
        favoris = self.get_favoris()
        if favoris is not None:   # le filtre « Mes favoris » suit les pastilles, le tri, les billets et les pages
            fav = urlencode({"favoris": ",".join(map(str, favoris))})
            en_plus, filtres, filtres_billet = ("&".join(x for x in (base, fav) if x)
                                                for base in (en_plus, filtres, filtres_billet))
        # Nombre de prestataires libres à la date de chaque billet.
        pids = list(statuts) or list(Prestataire.objects.approuves().values_list("pk", flat=True))
        libres = {e.pk: (sum(1 for v in (statuts if e == actif else vitrine.statuts_pour(e, pids)).values()
                             if v == "libre") if pids else 0) for e in billets}
        stats = {
            "nb_prestataires": Prestataire.objects.approuves().count(),
            "nb_types": Service.objects.values("type").distinct().count(),
            "nb_demandees": Reservation.objects.filter(statut=Reservation.Statut.DEMANDEE,
                                                       evenement__in=evenements_geres(self.request.user)).count(),
            "nb_libres": sum(1 for s in statuts.values() if s == "libre") if actif else None,
        }
        nb_en_attente = Prestataire.objects.en_attente().count() if est_administrateur(self.request.user) else 0
        context = super().get_context_data(
            q=q, service_actif=service, types_service=Service.Type.choices, tri=tri, tris=TRIS, filtres=filtres,
            en_plus=en_plus, filtres_billet=filtres_billet, stats=stats, bandeau_url=image_prestataires("bandeau"),
            nb_en_attente=nb_en_attente,
            evenement_actif=actif, evenement_date=vitrine.date_courte(actif.date_debut) if actif else "",
            billets=[{"evt": e, "date": vitrine.date_courte(e.date_debut), "actif": e == actif,
                      "libres": libres[e.pk]} for e in billets],
            seul_favoris=favoris is not None, vue=vue,
            liens_vue=self.liens_vue(),
            carte=self.carte(actif) if vue == "carte" else None,
            peut_reserver=peut_reserver(self.request.user), **kwargs)
        attribuer_couvertures(context["object_list"])
        return context

    def liens_vue(self):
        """Liens du bouton segmenté Grille | Carte : mêmes paramètres, seule « vue » change (et pas de page)."""
        params = self.request.GET.copy()
        params.pop("page", None)
        params.pop("vue", None)
        grille = params.urlencode()
        params["vue"] = "carte"
        return {"grille": f"?{grille}" if grille else "?", "carte": f"?{params.urlencode()}"}

    def carte(self, evenement):
        """Réglages de la vue Carte (passés au JS par json_script). Seulement l'organisateur propriétaire."""
        from evenements.models import Lieu

        from . import geo, matching
        u = self.request.user
        if evenement is None or est_administrateur(u) or evenement.organisateur_id != u.id:
            return {"disponible": False}
        q, service, _ = self.get_filtres()
        salles = []
        for lieu in Lieu.objects.order_by("nom")[:40]:                 # lecture seule
            c = geo.coord_ville(lieu.ville) or geo.coord_ville(lieu.adresse)
            if c:
                salles.append({"nom": lieu.nom, "ville": lieu.ville, "lat": c[0], "lng": c[1]})
        return {"disponible": True, "evenement": evenement.pk, "lieu": geo.position_evenement(evenement),
                "budget": matching.budget_par_defaut(evenement), "service": service, "q": q,
                "favoris": self.request.GET.get("favoris") if self.get_favoris() is not None else None,
                "matching": reverse("prestataires:matching"),
                "enregistrer": reverse("prestataires:lieu_evenement", args=[evenement.pk]),
                "reserver": reverse("prestataires:reserver_prestataire", args=[0]),
                "fiche": reverse("prestataires:detail", args=[0]),
                "salles": salles[:8], "titre": evenement.titre}


class PrestataireDetailView(OrganisateurRequiredMixin, DetailView):
    """Fiche : l'admin voit tout ; l'organisateur, les approuvés et ceux qu'il a proposés (sinon 404)."""
    model = Prestataire

    def get_queryset(self):
        qs = Prestataire.objects.all() if est_administrateur(self.request.user) else             Prestataire.objects.visibles_pour(self.request.user)
        return qs.select_related("compte").prefetch_related("services")

    def get_context_data(self, **kwargs):
        # L'admin voit toutes les réservations du prestataire ; l'organisateur, celles de ses événements.
        resas = (self.object.reservations.select_related("evenement", "service", "avis")
                 .filter(evenement__in=evenements_geres(self.request.user))
                 .order_by("-evenement__date_debut", "-date_demande"))
        total = resas.filter(statut=Reservation.Statut.CONFIRMEE).aggregate(t=Sum("montant"))["t"] or 0
        nb = resas.count()
        nb_confirmees = resas.filter(statut=Reservation.Statut.CONFIRMEE).count()
        taux = round(100 * nb_confirmees / nb) if nb else 0
        u = self.request.user
        avis = (Avis.objects.filter(reservation__prestataire=self.object)
                .select_related("reservation__evenement", "reservation__evenement__organisateur"))
        kwargs.update(espace.calendrier_organisateur(self.object, self.request.GET.get("mois")))
        return super().get_context_data(evenement_choisi=evenement_du_parametre(self.request),
                                        reservations=resas, total_confirme=total, nb_confirmees=nb_confirmees,
                                        taux_confirmation=taux, avis_liste=avis,
                                        peut_inviter=peut_inviter_prestataire(u, self.object),
                                        peut_renvoyer=peut_renvoyer_invitation(u, self.object),
                                        invitation_en_attente=invitation_en_attente(self.object), **kwargs)


class PrestataireReserverView(ReservationOrganisateurMixin, DetailView):
    """Bouton « Réserver » d'une carte : choisir l'événement, puis le formulaire est pré-rempli."""
    model = Prestataire
    template_name = "prestataires/prestataire_reserver.html"

    def get_queryset(self):
        return Prestataire.objects.approuves()   # non approuvé → 404, même en tapant l'URL

    def evenements_choix(self):
        return evenements_geres(self.request.user).exclude(statut=Evenement.Statut.ANNULE).order_by("-date_debut")

    def get(self, request, *args, **kwargs):
        """?evenement=PK (événement déjà choisi sur la liste) : directement au formulaire pré-rempli."""
        pk = request.GET.get("evenement", "")
        if pk.isdigit():
            p = self.get_object()
            evt = self.evenements_choix().filter(pk=pk).first()
            if evt is not None:
                return redirect(reverse("prestataires:reserver", args=[evt.pk]) + "?" + urlencode({"prestataire": p.pk}))
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        return super().get_context_data(evenements_choix=self.evenements_choix(), **kwargs)


class ApercuCarteMixin:
    """Image de couverture par défaut de l'aperçu en direct (aucun service coché)."""

    def get_context_data(self, **kwargs):
        return super().get_context_data(couverture_defaut=image_prestataires("bandeau"), **kwargs)


class PrestataireCreateView(OrganisateurRequiredMixin, ApercuCarteMixin, SuccessMessageMixin, CreateView):
    """Création par l'admin → APPROUVE directement ; par un organisateur → EN_ATTENTE de validation."""
    model = Prestataire
    form_class = PrestataireForm
    success_message = "Le prestataire « %(nom)s » a été ajouté."
    message_en_attente = ("Le prestataire « %(nom)s » a été envoyé à l'administrateur pour validation. "
                          "Il pourra être réservé dès qu'il sera approuvé.")

    def form_valid(self, form):
        p, user = form.instance, self.request.user
        p.cree_par = user
        if est_administrateur(user):
            p.statut_validation = Prestataire.Validation.APPROUVE
            p.valide_par, p.date_validation = user, timezone.now()
        else:
            p.statut_validation = Prestataire.Validation.EN_ATTENTE
        return super().form_valid(form)

    def get_success_message(self, cleaned_data):
        modele = self.success_message if self.object.est_approuve else self.message_en_attente
        return modele % cleaned_data

    def get_success_url(self):
        return self.object.get_absolute_url()


class PrestataireUpdateView(AdminRequiredMixin, ApercuCarteMixin, SuccessMessageMixin, UpdateView):
    model = Prestataire
    form_class = PrestataireForm
    success_message = "Le prestataire « %(nom)s » a été modifié."

    def get_success_url(self):
        return self.object.get_absolute_url()


class SuppressionAvecCompteMixin:
    """Placé APRÈS SuppressionMixin : la suppression et la désactivation du compte rattaché forment une seule
    transaction ; si la suppression est refusée (réservations protégées), la transaction est annulée avant que
    SuppressionMixin n'intercepte l'erreur : rien ne change, le compte reste actif."""

    def form_valid(self, form):
        with transaction.atomic():
            desactiver_comptes([self.object], self.request.user)
            return super().form_valid(form)


class PrestataireDeleteView(AdminRequiredMixin, SuppressionDiffereeMixin, SuppressionAvecCompteMixin, DeleteView):
    """Suppression avec page de confirmation ; refusée avec un message clair si des réservations existent.
    Une fiche rattachée à un compte : le compte est désactivé (aucun compte prestataire sans fiche)."""
    model = Prestataire
    success_url = reverse_lazy("prestataires:liste")
    success_message = "Le prestataire « {objet} » a été supprimé."
    protege_message = ("Impossible de supprimer « {objet} » : ce prestataire a encore des réservations "
                       "({liens}). Annulez-les ou supprimez-les d'abord.")

    def get_url_si_protege(self):
        return self.object.get_absolute_url()

    def motif_confirmation(self):
        # La page de confirmation annonce la désactivation du compte rattaché : elle reste obligatoire.
        return "compte rattaché" if self.object.compte_id else None

    def get_context_data(self, **kwargs):
        liees = self.object.reservations.select_related("evenement", "service").order_by("-date_demande")
        return super().get_context_data(nb_reservations=liees.count(), reservations_liees=liees[:8],
                                        compte_lie=self.object.compte, **kwargs)


# ---- Invitation : compte créé par l'agence pour une fiche existante ----
class InvitationMixin(AdminRequiredMixin):
    """Fiche concernée ; si la règle refuse l'action (déjà rattachée, refusée…), retour à la fiche avec un message."""
    regle, refus = None, ""

    def dispatch(self, request, *args, **kwargs):
        self.fiche = get_object_or_404(Prestataire.objects.select_related("compte"), pk=kwargs["pk"])
        if request.user.is_authenticated and est_administrateur(request.user) \
                and not type(self).regle(request.user, self.fiche):
            messages.error(request, self.refus.format(fiche=self.fiche))
            return redirect(self.fiche.get_absolute_url())
        return super().dispatch(request, *args, **kwargs)


class InviterPrestataireView(InvitationMixin, FormView):
    """« Inviter le prestataire » : crée le compte PRESTATAIRE (sans mot de passe utilisable), le rattache à la fiche
    et envoie le lien d'activation après la validation de la transaction. Sans adresse publique de confiance, rien
    n'est créé ; si l'envoi échoue, le compte reste créé et l'admin utilise « Renvoyer l'invitation »."""
    template_name = "prestataires/inviter_prestataire.html"
    form_class = InvitationPrestataireForm
    regle = staticmethod(peut_inviter_prestataire)
    refus = "« {fiche} » ne peut pas être invité : la fiche a déjà un compte ou a été refusée."

    def get_initial(self):
        return {"email": self.fiche.email}

    def get_context_data(self, **kwargs):
        return super().get_context_data(fiche=self.fiche, **kwargs)

    def form_valid(self, form):
        from utilisateurs.identifiants import enregistrer_nouveau_compte
        from utilisateurs.invitations import MSG_ENVOI_ECHOUE, envoyer_invitation, invitation_impossible
        from utilisateurs.journal import journaliser
        from utilisateurs.models import Utilisateur

        d = form.cleaned_data
        impossible = invitation_impossible(self.request)
        if impossible:                                  # aucun lien possible : rien n'est créé
            form.add_error(None, impossible)
            return self.form_invalid(form)
        try:
            with transaction.atomic():
                fiche = Prestataire.objects.select_for_update().get(pk=self.fiche.pk)   # relue : déjà invitée ?
                if not peut_inviter_prestataire(self.request.user, fiche):
                    messages.error(self.request, self.refus.format(fiche=fiche))
                    return redirect(fiche.get_absolute_url())
                compte = Utilisateur(email=Utilisateur.objects.normalize_email(d["email"]),
                                     role=Utilisateur.Role.PRESTATAIRE,
                                     first_name=d["first_name"], last_name=d["last_name"])
                compte.set_unusable_password()                  # choisi par le prestataire via l'invitation
                enregistrer_nouveau_compte(compte)              # Tâche 20 : identifiant généré
                fiche.compte = compte
                fiche.save(update_fields=["compte"])
                journaliser(self.request.user, compte, "CREATION", role=compte.role, fiche=fiche.nom)
                envoi = envoyer_invitation(self.request, compte, fiche)
                journaliser(self.request.user, compte, "INVITATION")
        except IntegrityError:                          # e-mail pris au même instant
            from utilisateurs.forms import MSG_EMAIL_PRIS
            form.add_error("email", MSG_EMAIL_PRIS)
            return self.form_invalid(form)
        if envoi.echoue:
            messages.error(self.request, MSG_ENVOI_ECHOUE)
        else:
            messages.success(self.request, f"Invitation envoyée à {compte.email} : le compte « {compte.username} » "
                                           "sera actif dès que le prestataire aura choisi son mot de passe.")
        return redirect(fiche.get_absolute_url())


class RenvoyerInvitationView(InvitationMixin, View):
    """POST : renvoie le lien d'activation tant que le prestataire n'a pas choisi son mot de passe."""
    http_method_names = ["post"]
    regle = staticmethod(peut_renvoyer_invitation)
    refus = "Aucune invitation en attente pour « {fiche} » : le compte est déjà activé ou n'existe pas."

    def post(self, request, pk):
        from utilisateurs.invitations import envoyer_invitation, invitation_impossible

        erreur = invitation_impossible(request)
        envoi = None if erreur else envoyer_invitation(request, self.fiche.compte, self.fiche)
        if envoi is not None and not envoi.echoue:
            from utilisateurs.journal import journaliser
            journaliser(request.user, self.fiche.compte, "INVITATION_RENVOYEE")
        if erreur or envoi.echoue:
            messages.error(request, erreur or "L'invitation n'a pas pu être envoyée. Réessayez dans un instant.")
        else:
            messages.success(request, f"Invitation renvoyée à {self.fiche.compte.email}.")
        return redirect(self.fiche.get_absolute_url())


# ---- Réservations ----
class ReservationCreateView(ReservationOrganisateurMixin, CreateView):
    model = Reservation
    form_class = ReservationForm

    def get_evenement(self):
        if not hasattr(self, "_evenement"):
            self._evenement = get_object_or_404(Evenement, pk=self.kwargs["evenement_pk"])
        return self._evenement

    def get_initial(self):
        """Prestataire (et service) passés dans l'URL ; montant pré-rempli avec Tarif.prix_pour()."""
        initial = super().get_initial()
        pk = self.request.GET.get("prestataire", "")
        if pk.isdigit():
            initial["prestataire"] = pk
            offres = PrestataireService.objects.filter(prestataire_id=pk, actif=True)
            svc = self.request.GET.get("service", "")
            if svc.isdigit():
                offre = offres.filter(service_id=svc).first()
            else:
                offre = offres.first() if offres.count() == 1 else None
            if offre:
                initial["service"] = offre.service_id
                prix = espace.prix_evenement(offre, self.get_evenement())
                if prix is not None:
                    initial["montant"] = prix
        return initial

    def get_form_kwargs(self):
        """L'événement est connu AVANT la validation : Reservation.clean() vérifie les disponibilités."""
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = Reservation(evenement=self.get_evenement(), statut=Reservation.Statut.DEMANDEE)
        return kwargs

    def get_context_data(self, **kwargs):
        evt = self.get_evenement()
        suivi = reverse("prestataires:evenement_suivi", args=[evt.pk])
        return super().get_context_data(evenement=evt, tarifs_evenement=espace.tarifs_pour_evenement(evt),
                                        retour=_next_sur(self.request) or suivi, suivi_url=suivi, **kwargs)

    def form_valid(self, form):
        form.instance.evenement = self.get_evenement()
        form.instance.statut = Reservation.Statut.DEMANDEE
        messages.success(self.request, "Demande de réservation envoyée au prestataire.")
        return super().form_valid(form)

    def get_success_url(self):
        """Après la réservation : « next » s'il est sûr, sinon la page « Mon événement » de l'événement."""
        return _next_sur(self.request) or reverse("prestataires:evenement_suivi", args=[self.object.evenement_id])


class ReservationsEvenementView(ProprietaireEvenementMixin, ListView):
    """Réservations d'un événement, avec les boutons Confirmer / Annuler (US 4.4.1)."""
    model = Reservation
    template_name = "prestataires/reservations_evenement.html"

    def get_evenement(self):
        if not hasattr(self, "_evenement"):
            self._evenement = get_object_or_404(Evenement, pk=self.kwargs["evenement_pk"])
        return self._evenement

    def get_queryset(self):
        return (self.get_evenement().reservations.select_related("prestataire", "service", "evenement", "avis")
                .prefetch_related("prestataire__services"))

    def get_context_data(self, **kwargs):
        """Kanban : une colonne par statut, dans l'ordre Demandées → Confirmées → Annulées."""
        resas = list(self.object_list)
        colonnes = [{"code": code, "libelle": f"{libelle}s", "reservations": [r for r in resas if r.statut == code]}
                    for code, libelle in Reservation.Statut.choices]
        total = sum((r.montant for r in resas if r.statut == Reservation.Statut.CONFIRMEE), 0)
        return super().get_context_data(evenement=self.get_evenement(), colonnes=colonnes, total_confirme=total,
                                        **kwargs)


class ReservationStatutView(LoginRequiredMixin, UserPassesTestMixin, View):
    """POST : fait évoluer le statut d'une réservation selon ``Reservation.TRANSITIONS``.

    Droits : ``peut_traiter_reservation`` (organisateur de l'événement, admin, ou prestataire concerné pour
    confirmer / refuser une réservation encore demandée). Redirige vers « next » s'il est sûr, sinon vers
    « Mes réservations » (prestataire) ou « Réservations de l'événement ».
    """
    http_method_names = ["post"]

    def test_func(self):
        r = get_object_or_404(Reservation, pk=self.kwargs["pk"])
        return peut_traiter_reservation(self.request.user, r, self.kwargs["statut"])

    def post(self, request, pk, statut):
        r = get_object_or_404(Reservation, pk=pk)
        par = Reservation.AnnuleePar.PRESTATAIRE if est_prestataire(request.user) else Reservation.AnnuleePar.ORGANISATEUR
        try:
            r.changer_statut(statut, par=par)
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
        else:
            messages.success(request, f"Réservation de « {r.prestataire} » : {r.get_statut_display().lower()}.")
        defaut = (reverse("prestataires:mes_reservations") if est_prestataire(request.user)
                  else reverse("prestataires:reservations_evenement", args=[r.evenement_id]))
        return redirect(_next_sur(request) or defaut)


# ---- Espace du prestataire (compte rattaché à une fiche) ----
class MesReservationsPrestataireView(PrestataireRequiredMixin, ListView):
    """« Mes réservations » : celles de la fiche rattachée au compte (toutes pour l'admin, en supervision),
    les « Demandée » d'abord. Filtre GET : statut. Sans fiche rattachée : état vide explicatif."""
    template_name = "prestataires/mes_reservations.html"
    context_object_name = "reservations"
    paginate_by = 20

    def get_statut(self):
        statut = self.request.GET.get("statut", "")
        return statut if statut in Reservation.Statut.values else ""

    def get_queryset(self):
        qs = (reservations_prestataire(self.request.user)
              .select_related("evenement", "evenement__lieu", "service", "prestataire")
              .annotate(rang=Case(When(statut=Reservation.Statut.DEMANDEE, then=Value(0)), default=Value(1),
                                  output_field=IntegerField()))
              .order_by("rang", "evenement__date_debut", "pk"))
        statut = self.get_statut()
        return qs.filter(statut=statut) if statut else qs

    def get_context_data(self, **kwargs):
        u = self.request.user
        toutes = reservations_prestataire(u)
        compteurs = {code: toutes.filter(statut=code).count() for code in Reservation.Statut.values}
        statut = self.get_statut()
        fiche = fiche_prestataire(u)
        onglets = [{"code": code, "libelle": f"{libelle}s", "nb": compteurs[code]}
                   for code, libelle in Reservation.Statut.choices]
        return super().get_context_data(fiche=fiche, sans_fiche=est_prestataire(u) and fiche is None,
                                        onglets=onglets, statut_actif=statut, nb_total=sum(compteurs.values()),
                                        filtres=f"statut={statut}" if statut else "", **kwargs)


class ReservationPrestataireDetailView(PrestataireRequiredMixin, DetailView):
    """Détail d'une réservation dans l'espace du prestataire : Confirmer / Refuser, puis retour à
    « Mes réservations » (le filtre ?statut= est gardé). Une réservation d'un autre prestataire → 404."""
    template_name = "prestataires/reservation_prestataire.html"
    context_object_name = "r"

    def get_queryset(self):
        return reservations_prestataire(self.request.user).select_related("evenement", "evenement__lieu",
                                                                           "service", "prestataire")

    def get_context_data(self, **kwargs):
        statut = self.request.GET.get("statut", "")
        retour = reverse("prestataires:mes_reservations")
        if statut in Reservation.Statut.values:
            retour += "?" + urlencode({"statut": statut})
        return super().get_context_data(fiche=fiche_prestataire(self.request.user), retour=retour, **kwargs)


class MaFichePrestataireView(PrestataireRequiredMixin, TemplateView):
    """« Ma fiche » : la fiche rattachée au compte, son statut de validation et le bouton « Modifier ma fiche » ;
    sans fiche, une invitation à la créer (l'admin, en supervision, voit un simple état vide)."""
    template_name = "prestataires/ma_fiche.html"

    def get_context_data(self, **kwargs):
        user = self.request.user
        fiche = avec_donnees_carte(Prestataire.objects.filter(compte=user)).first() if est_prestataire(user) else None
        contexte = {"fiche": fiche, "peut_creer": est_prestataire(user) and fiche is None}
        if fiche:
            renseigner_prix_carte(fiche)
            contexte.update(
                nom_affiche=fiche.nom.title() if fiche.nom.islower() else fiche.nom,
                services=[offre.service for offre in fiche.offres.filter(actif=True).select_related("service")],
                **completude_fiche(fiche),
            )
        return super().get_context_data(**contexte, **kwargs)


class RenvoyerMaFicheView(PermissionRequiseMixin, View):
    permission = est_prestataire
    http_method_names = ["post"]

    def post(self, request, pk):
        # Le statut et le propriétaire sont contrôlés dans la requête qui effectue la transition.
        modifiees = Prestataire.objects.filter(
            pk=pk, compte=request.user, statut_validation=Prestataire.Validation.REFUSE,
        ).update(statut_validation=Prestataire.Validation.EN_ATTENTE,
                 valide_par=None, date_validation=None, motif_refus="")
        if not modifiees:
            raise PermissionDenied
        messages.success(request, "Votre fiche a été renvoyée pour validation.")
        return redirect("prestataires:ma_fiche")


class MaFicheMixin(PermissionRequiseMixin):
    """Le prestataire lui-même, et seulement sur SA fiche (jamais d'identifiant dans l'URL)."""
    permission = est_prestataire
    model = Prestataire
    form_class = FichePrestataireForm
    template_name = "prestataires/ma_fiche_form.html"
    success_url = reverse_lazy("prestataires:ma_fiche")

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "email_par_defaut": self.request.user.email}


class MaFicheUpdateView(MaFicheMixin, UpdateView):
    """« Modifier ma fiche ». Un changement de nom ou de services sur une fiche approuvée ou refusée la renvoie
    en validation (EN_ATTENTE) : elle n'est plus réservable d'ici là. Les réservations existantes ne changent pas."""
    CHAMPS_VALIDES = ("nom", "services")
    MSG_REVALIDATION = ("Votre fiche a été modifiée. Le nom ou les services ont changé : elle repasse en "
                        "validation par l'agence et n'est plus réservable d'ici là. Vos réservations en cours "
                        "ne changent pas.")

    # get / post : appelés après le contrôle d'accès ; sans fiche, on propose de la créer
    def get(self, request, *args, **kwargs):
        if fiche_prestataire(request.user) is None:
            return redirect("prestataires:ma_fiche_creer")
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        if fiche_prestataire(request.user) is None:
            return redirect("prestataires:ma_fiche_creer")
        return super().post(request, *args, **kwargs)

    def get_object(self, queryset=None):
        return fiche_prestataire(self.request.user)

    def form_valid(self, form):
        fiche = form.instance
        revalider = not fiche.est_en_attente and any(c in form.changed_data for c in self.CHAMPS_VALIDES)
        if revalider:
            fiche.statut_validation = Prestataire.Validation.EN_ATTENTE
            fiche.valide_par, fiche.date_validation, fiche.motif_refus = None, None, ""
        reponse = super().form_valid(form)
        messages.success(self.request, self.MSG_REVALIDATION if revalider else "Votre fiche a été modifiée.")
        return reponse


class MaFicheCreateView(MaFicheMixin, CreateView):
    """« Créer ma fiche » : pour un compte prestataire sans fiche (anciens comptes). Fiche EN_ATTENTE de validation."""

    def get(self, request, *args, **kwargs):
        if fiche_prestataire(request.user) is not None:   # une seule fiche par compte
            return redirect("prestataires:ma_fiche_modifier")
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        if fiche_prestataire(request.user) is not None:
            return redirect("prestataires:ma_fiche_modifier")
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        fiche = form.instance
        fiche.compte = fiche.cree_par = self.request.user
        fiche.statut_validation = Prestataire.Validation.EN_ATTENTE
        reponse = super().form_valid(form)
        messages.success(self.request, "Votre fiche est créée. Elle est en attente de validation par l'agence : "
                                       "vous apparaîtrez dans le catalogue dès qu'elle sera approuvée.")
        return reponse


# ---- Validation des prestataires par l'administrateur ----
class PrestatairesAValiderView(AdminRequiredMixin, ListView):
    """Page « Prestataires à valider » : les propositions des organisateurs, les plus anciennes d'abord."""
    template_name = "prestataires/prestataires_a_valider.html"
    context_object_name = "prestataires"

    def get_queryset(self):
        return (Prestataire.objects.en_attente().select_related("cree_par").prefetch_related("services")
                .order_by("pk"))

    def get_context_data(self, **kwargs):
        refuses = (Prestataire.objects.filter(statut_validation=Prestataire.Validation.REFUSE)
                   .select_related("valide_par").order_by("-date_validation")[:5])
        return super().get_context_data(form_refus=RefusPrestataireForm(), refuses_recents=refuses, **kwargs)


class PrestataireValidationView(AdminRequiredMixin, View):
    """POST : approuver ou refuser un prestataire en attente (motif obligatoire pour refuser)."""
    http_method_names = ["post"]
    decision = None   # "approuver" ou "refuser"

    def post(self, request, pk):
        p = get_object_or_404(Prestataire, pk=pk)
        retour = _next_sur(request) or reverse("prestataires:a_valider")
        if not p.est_en_attente:
            messages.error(request, f"« {p} » a déjà été traité ({p.get_statut_validation_display().lower()}).")
            return redirect(retour)
        from utilisateurs.notifications import envoyer_decision_fiche   # import tardif
        if self.decision == "approuver":
            p.approuver(request.user)
            envoyer_decision_fiche(request, p)              # fiche rattachée à un compte : e-mail au prestataire
            messages.success(request, f"« {p} » est approuvé : il apparaît maintenant dans le catalogue.")
            return redirect(retour)
        form = RefusPrestataireForm(request.POST)
        if not form.is_valid():
            messages.error(request, f"Refus de « {p} » non enregistré : le motif est obligatoire.")
            return redirect(retour)
        p.refuser(request.user, form.cleaned_data["motif"])
        envoyer_decision_fiche(request, p)                  # avec le motif et le lien pour corriger la fiche
        messages.success(request, f"« {p} » est refusé. L'organisateur verra le motif sur sa fiche.")
        return redirect(retour)



# =====================================================================================================
#  Espace du prestataire : Mes services, Mes tarifs, Mes disponibilités
# =====================================================================================================
def _ajax(request):
    return request.headers.get("x-requested-with") == "XMLHttpRequest" or \
        "application/json" in request.headers.get("accept", "")


class EspacePrestataireMixin(PrestataireRequiredMixin):
    """Pages « Mon espace » : le prestataire connecté, sur SA fiche (jamais d'identifiant de fiche dans l'URL).
    Participant, client, organisateur → 403 (PrestataireRequiredMixin). Sans fiche → « Ma fiche »."""
    onglet = ""

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and self.test_func():
            self.fiche = fiche_prestataire(request.user)
            if self.fiche is None:
                messages.info(request, "Votre espace s'ouvre dès que votre fiche prestataire existe.")
                return redirect("prestataires:ma_fiche")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        return super().get_context_data(fiche=self.fiche, onglet=self.onglet, **kwargs)


class MesServicesView(EspacePrestataireMixin, TemplateView):
    """Mes services : ajouter (3 au maximum, pas deux fois le même), modifier la description,
    activer / désactiver (interrupteur, AJAX), supprimer s'il n'y a aucune réservation à venir."""
    template_name = "prestataires/espace_services.html"
    onglet = "services"
    MSG_REVALIDATION = (" Un nouveau service doit être vérifié par l'agence : votre fiche repasse en validation "
                        "et n'est plus réservable d'ici là.")

    def offres(self):
        return self.fiche.offres.select_related("service", "tarif")

    def get_context_data(self, form_ajout=None, **kwargs):
        offres = list(self.offres())
        for o in offres:
            o.nb_futures = o.reservations_futures().count()
        complet = len(offres) >= SERVICES_MAX
        if form_ajout is None and not complet:
            form_ajout = OffreForm(prestataire=self.fiche)
        return super().get_context_data(offres=offres, form_ajout=form_ajout, complet=complet,
                                        services_max=SERVICES_MAX, places=range(SERVICES_MAX - len(offres)),
                                        **kwargs)

    def post(self, request, *args, **kwargs):
        action = request.POST.get("action", "")
        if action == "ajouter":
            return self.ajouter()
        offre = get_object_or_404(self.fiche.offres.select_related("service"), pk=request.POST.get("offre") or 0)
        if action == "basculer":
            return self.basculer(offre)
        if action == "modifier":
            form = OffreForm(request.POST, instance=offre, prestataire=self.fiche)
            if form.is_valid():
                form.save()
                messages.success(request, f"« {offre.service.nom} » : description enregistrée.")
            else:
                messages.error(request, " ".join(e for errs in form.errors.values() for e in errs))
        elif action == "supprimer":
            self.supprimer(offre)
        return redirect("prestataires:espace_services")

    def ajouter(self):
        form = OffreForm(self.request.POST, prestataire=self.fiche)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form_ajout=form, ouvrir_ajout=True))
        form.save()
        message = f"« {form.instance.service.nom} » est ajouté à vos services."
        fiche = self.fiche
        if fiche.est_approuve or fiche.est_refuse:
            fiche.statut_validation = Prestataire.Validation.EN_ATTENTE
            fiche.valide_par, fiche.date_validation, fiche.motif_refus = None, None, ""
            fiche.save(update_fields=["statut_validation", "valide_par", "date_validation", "motif_refus"])
            message += self.MSG_REVALIDATION
        messages.success(self.request, message)
        return redirect("prestataires:espace_services")

    def basculer(self, offre):
        valeur = self.request.POST.get("actif")
        offre.actif = (valeur == "1") if valeur in ("0", "1") else not offre.actif
        offre.save(update_fields=["actif"])
        texte = (f"« {offre.service.nom} » est actif : les organisateurs peuvent le réserver." if offre.actif else
                 f"« {offre.service.nom} » est désactivé : il n'est plus proposé (les réservations en cours restent).")
        if _ajax(self.request):
            return JsonResponse({"ok": True, "actif": offre.actif, "message": texte})
        messages.success(self.request, texte)
        return redirect("prestataires:espace_services")

    def supprimer(self, offre):
        if not offre.peut_etre_supprime:
            messages.error(self.request, f"« {offre.service.nom} » a une réservation à venir : il ne peut pas être "
                                         "supprimé. Désactivez-le à la place.")
        elif self.fiche.offres.count() <= 1:
            messages.error(self.request, "Gardez au moins un service : désactivez-le plutôt que de le supprimer.")
        else:
            nom = offre.service.nom
            offre.delete()
            messages.success(self.request, f"« {nom} » est retiré de vos services.")


class MesTarifsView(EspacePrestataireMixin, TemplateView):
    """Mes tarifs : un tarif par service (prix de base, unité, majoration du vendredi et du samedi).
    Chaque changement de prix est historisé ; les réservations déjà enregistrées gardent leur montant."""
    template_name = "prestataires/espace_tarifs.html"
    onglet = "tarifs"

    def get_offre(self):
        offres = self.fiche.offres.select_related("service")
        pk = self.request.POST.get("offre") or self.request.GET.get("service") or ""
        return (offres.filter(pk=pk).first() if str(pk).isdigit() else None) or offres.first()

    def get_context_data(self, form=None, **kwargs):
        offre = self.get_offre()
        ctx = {"offres": self.fiche.offres.select_related("service", "tarif"), "offre": offre}
        if offre is not None:
            tarif = offre.tarif_existant
            form = form or TarifForm(instance=tarif or Tarif(prestataire_service=offre))
            premier = espace.lire_mois(self.request.GET.get("mois"))
            precedent, suivant = espace.mois_voisins(premier)
            prix = form["prix_base"].value() if form.is_bound else (tarif.prix_base if tarif else None)
            maj = form["majoration_weekend"].value() if form.is_bound else (tarif.majoration_weekend if tarif else 0)
            try:
                prix_dec = Decimal(str(prix)) if prix not in (None, "") else Decimal(0)
                maj_int = max(0, min(50, int(maj or 0)))
            except (ArithmeticError, ValueError):
                prix_dec, maj_int = Decimal(0), 0
            ctx.update(form=form, tarif=tarif, mois=premier, mois_nom=espace.nom_mois(premier),
                       mois_precedent=precedent, mois_suivant=suivant, jours_noms=espace.JOURS_COURTS,
                       semaines=espace.calendrier_prix(tarif, premier, prix_dec, maj_int),
                       historique=list(reversed(tarif.historique.all()[:8])) if tarif else [],
                       prix_apercu=prix_dec, majoration_apercu=maj_int)
        return super().get_context_data(**ctx, **kwargs)

    def post(self, request, *args, **kwargs):
        offre = self.get_offre()
        if offre is None:
            return redirect("prestataires:espace_services")
        tarif = offre.tarif_existant
        form = TarifForm(request.POST, instance=tarif or Tarif(prestataire_service=offre))
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        form.save()
        messages.success(request, f"Tarif de « {offre.service.nom} » enregistré. Les réservations déjà "
                                  "enregistrées gardent leur montant.")
        return redirect(f"{reverse('prestataires:espace_tarifs')}?service={offre.pk}")


class MesDisponibilitesView(EspacePrestataireMixin, TemplateView):
    """Mes créneaux : planning d'une semaine (matin / après-midi / soir). POST « copier » : la semaine sur le mois."""
    template_name = "prestataires/espace_disponibilites.html"
    onglet = "disponibilites"

    def get_context_data(self, **kwargs):
        lundi = espace.lire_lundi(self.request.GET.get("semaine"))
        dimanche = lundi + timedelta(days=6)
        return super().get_context_data(
            planning=espace.planning_semaine(self.fiche, lundi), lundi=lundi, dimanche=dimanche,
            semaine_precedente=lundi - timedelta(days=7), semaine_suivante=lundi + timedelta(days=7),
            cette_semaine=espace.lire_lundi(""), mois_nom=espace.nom_mois(lundi), **kwargs)

    def post(self, request, *args, **kwargs):
        lundi = espace.lire_lundi(request.POST.get("semaine"))
        if request.POST.get("action") == "copier":
            with transaction.atomic():
                nb_jours, ignores = espace.copier_semaine_sur_mois(self.fiche, lundi)
            texte = f"Semaine copiée : {nb_jours} jour{'s' if nb_jours > 1 else ''} de {espace.nom_mois(lundi)} mis à jour."
            if ignores:
                texte += f" {ignores} créneau{'x' if ignores > 1 else ''} réservé{'s' if ignores > 1 else ''} laissé{'s' if ignores > 1 else ''} tel{'s' if ignores > 1 else ''} quel{'s' if ignores > 1 else ''}."
            messages.success(request, texte)
        return redirect(f"{reverse('prestataires:espace_disponibilites')}?semaine={lundi.isoformat()}")


class BasculerCreneauView(EspacePrestataireMixin, View):
    """POST (AJAX + CSRF) : ouvrir / fermer un ou plusieurs créneaux. Sans JavaScript : redirection et message."""
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        cles = request.POST.getlist("cases") or request.POST.getlist("case")
        fermer = (request.POST.get("etat") or request.GET.get("etat")) == "ferme"
        with transaction.atomic():
            modifies, refuses = espace.basculer_creneaux(self.fiche, cles, fermer, request.POST.get("motif", ""))
        if _ajax(request):
            return JsonResponse({"ok": bool(modifies), "modifies": modifies, "refuses": refuses})
        for r in refuses[:3]:
            messages.error(request, r["raison"])
        if modifies:
            messages.success(request, f"{len(modifies)} créneau{'x' if len(modifies) > 1 else ''} "
                                      f"{'fermé' if fermer else 'ouvert'}{'s' if len(modifies) > 1 else ''}.")
        semaine = espace.lire_lundi(request.POST.get("semaine"))
        return redirect(f"{reverse('prestataires:espace_disponibilites')}?semaine={semaine.isoformat()}")


# =====================================================================================================
#  Évaluer un prestataire (organisateur de l'événement, réservation confirmée, après la fin de l'événement)
# =====================================================================================================
def peut_evaluer(user, reservation):
    """Seul l'organisateur de l'événement évalue (pas l'admin ni un autre organisateur)."""
    return peut_organiser(user) and reservation.evenement.organisateur_id == user.id


class EvaluerPrestataireView(LoginRequiredMixin, UserPassesTestMixin, FormView):
    """« La lettre » : trois critères (1 à 5), un commentaire, « Sceller mon avis ». Un avis scellé est définitif."""
    template_name = "prestataires/evaluer.html"
    form_class = AvisForm

    def get_reservation(self):
        if not hasattr(self, "_reservation"):
            self._reservation = get_object_or_404(
                Reservation.objects.select_related("evenement", "prestataire", "service"), pk=self.kwargs["pk"])
        return self._reservation

    def test_func(self):
        return peut_evaluer(self.request.user, self.get_reservation())

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "reservation": self.get_reservation()}

    def retour(self):
        return _next_sur(self.request) or (reverse("prestataires:evenement_suivi",
                                                   args=[self.get_reservation().evenement_id]) + "?onglet=apres")

    def get_context_data(self, **kwargs):
        r = self.get_reservation()
        return super().get_context_data(reservation=r, avis=r.avis_existant, ouvert=r.peut_etre_evaluee,
                                        scelle=self.request.GET.get("scelle") == "1", retour=self.retour(),
                                        criteres=[("note_qualite", "Qualité"), ("note_ponctualite", "Ponctualité"),
                                                  ("note_elegance", "Élégance")], **kwargs)

    def post(self, request, *args, **kwargs):
        r = self.get_reservation()
        if not r.peut_etre_evaluee:
            if r.avis_existant:
                messages.error(request, "Cette réservation a déjà été évaluée : un avis scellé ne se modifie plus.")
            elif r.statut != Reservation.Statut.CONFIRMEE:
                messages.error(request, "Seule une réservation confirmée peut être évaluée.")
            else:
                messages.error(request, "L'évaluation sera possible après la fin de l'événement.")
            return redirect(request.path)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        try:
            with transaction.atomic():
                form.save()
        except IntegrityError:                     # deux envois simultanés
            messages.error(self.request, "Cette réservation a déjà été évaluée.")
            return redirect(self.request.path)
        messages.success(self.request, f"Votre avis sur « {self.get_reservation().prestataire} » est scellé.")
        return redirect(f"{self.request.path}?scelle=1")


# =====================================================================================================
#  Vitrine 3D : consulter les prestataires pour un de ses événements (organisateur ; l'admin consulte tout)
# =====================================================================================================
class VitrineMixin(OrganisateurRequiredMixin):
    """Organisateur (ses événements) ou admin (tous, en consultation). Participant, client, prestataire → 403."""

    def evenements(self):
        """Les événements de l'utilisateur : l'admin n'y voit que ceux dont il est l'organisateur."""
        from . import vitrine
        u = self.request.user
        evts = Evenement.objects.filter(organisateur=u) if est_administrateur(u) else evenements_geres(u)
        return vitrine.evenements_vitrine(evts)

    def evenement_demande(self, valeur):
        """Événement du paramètre (seulement parmi ceux de l'utilisateur), sinon le premier proposé.
        Organisateur : l'événement d'un autre → 404 ; admin non propriétaire d'un événement existant → 403."""
        evts = self.evenements()
        if str(valeur or "").isdigit():
            evt = next((e for e in evts if e.pk == int(valeur)), None)
            if evt is None and est_administrateur(self.request.user) \
                    and Evenement.objects.filter(pk=int(valeur)).exists():
                raise PermissionDenied("La vitrine est réservée à l'organisateur de l'événement.")
            return evt if evt is not None else False                     # False : pas le sien → 404
        return evts[0] if evts else None


class VitrineView(VitrineMixin, TemplateView):
    """Maison des prestataires en 3D pour un événement (?evenement=PK, sinon le prochain).
    Les données (salles, prestataires, statuts, formules, créneaux) sont passées au JS par json_script."""
    template_name = "prestataires/vitrine.html"

    def get_context_data(self, **kwargs):
        from django.http import Http404

        from . import vitrine
        evts = self.evenements()
        actif = self.evenement_demande(self.request.GET.get("evenement"))
        if actif is False:                      # l'événement d'un autre organisateur : 404, comme le JSON
            raise Http404("Événement introuvable.")
        peut_envoyer = bool(actif) and peut_reserver(self.request.user, actif)
        return super().get_context_data(
            evenements_vitrine=[{**vitrine.info_evenement(e), "actif": e == actif} for e in evts],
            evenement=actif, peut_envoyer=peut_envoyer,
            maison=vitrine.donnees_maison(actif, self.request.user, peut_envoyer) if actif else None, **kwargs)


class VitrineDonneesView(VitrineMixin, View):
    """GET ?evenement=PK → JSON : services, prestataires (statut, formules, quantité, amis), infos de l'événement."""
    http_method_names = ["get"]

    def get(self, request):
        from . import vitrine
        evt = self.evenement_demande(request.GET.get("evenement"))
        if evt is False:
            return JsonResponse({"erreur": "Événement introuvable."}, status=404)
        if evt is None:
            return JsonResponse({"erreur": "Créez d'abord un événement pour consulter les prestataires."},
                                status=404)
        return JsonResponse(vitrine.donnees(evt, peut_envoyer=peut_reserver(request.user, evt), user=request.user))


class VitrineEnvoyerView(VitrineMixin, View):
    """POST JSON (CSRF) : {"evenement": PK, "selection": [{prestataire, service, formule, quantite}]}.
    Crée les réservations DEMANDÉE des prestataires libres ; renvoie ce qui est créé / refusé (avec la raison).
    Comme partout dans le module, seul l'organisateur de l'événement réserve (l'admin : 403)."""
    http_method_names = ["post"]

    def post(self, request):
        import json

        from . import vitrine
        try:
            corps = json.loads(request.body or b"{}")
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({"erreur": "Requête illisible."}, status=400)
        if not isinstance(corps, dict):
            return JsonResponse({"erreur": "Requête illisible."}, status=400)
        evt = Evenement.objects.filter(pk=corps.get("evenement") if str(corps.get("evenement")).isdigit() else 0) \
            .select_related("lieu").first()
        if evt is None:
            return JsonResponse({"erreur": "Événement introuvable."}, status=404)
        if not peut_reserver(request.user, evt):
            return JsonResponse({"erreur": "Vous ne pouvez réserver que pour vos propres événements."}, status=403)
        if evt.statut == Evenement.Statut.ANNULE:
            return JsonResponse({"erreur": "Cet événement est annulé."}, status=400)
        crees, refuses = vitrine.envoyer(evt, corps.get("selection"))
        return JsonResponse({"ok": bool(crees), "crees": crees, "refuses": refuses,
                             "evenement": vitrine.info_evenement(evt)})


# =====================================================================================================
#  « Mon événement » : suivi des prestataires d'un événement (organisateur propriétaire seulement)
# =====================================================================================================
class SuiviEvenementMixin(OrganisateurRequiredMixin):
    """Organisateur connecté, et l'événement doit être le sien : sinon 404 (même pour l'admin)."""

    def get_evenement(self):
        if not hasattr(self, "_evenement"):
            self._evenement = get_object_or_404(Evenement.objects.select_related("lieu", "categorie"),
                                                pk=self.kwargs["evenement_pk"], organisateur=self.request.user)
        return self._evenement

    def get_reservation(self):
        return get_object_or_404(Reservation.objects.select_related("prestataire", "service", "evenement"),
                                 pk=self.kwargs["pk"], evenement=self.get_evenement())

    def get_prestataire(self):
        return get_object_or_404(Prestataire, pk=self.kwargs["prestataire_pk"])

    def page(self):
        return reverse("prestataires:evenement_suivi", args=[self.get_evenement().pk])

    def repondre(self, ok, message, statut=200, **donnees):
        """JSON pour suivi.js ; sans JavaScript, message flash et retour à la page."""
        if _ajax(self.request):
            return JsonResponse({"ok": ok, "message": message, **donnees}, status=statut if not ok else 200)
        (messages.success if ok else messages.error)(self.request, message)
        return redirect(f"{self.page()}{donnees.get('ancre', '')}")


class EvenementSuiviView(SuiviEvenementMixin, TemplateView):
    """Page « Mon événement » : onglets Préparer / Après l'événement."""
    template_name = "prestataires/evenement_suivi.html"

    def get_context_data(self, **kwargs):
        from . import suivi, vitrine
        evt = self.get_evenement()
        t = suivi.tableau(evt, self.request.user)
        onglet = "apres" if t["passe"] and self.request.GET.get("onglet") == "apres" else "preparer"
        return super().get_context_data(
            evenement=evt, date_courte=vitrine.date_courte(evt.date_debut), onglet=onglet,
            **t, **kwargs)


class SuiviBudgetView(SuiviEvenementMixin, View):
    http_method_names = ["post"]

    def post(self, request, evenement_pk):
        from . import suivi
        montant = suivi.lire_montant(request.POST.get("montant_max", ""))
        if montant is None:
            return self.repondre(False, "Indiquez un montant positif (en DT).", 400)
        evt = self.get_evenement()
        suivi.enregistrer_budget(evt, request.user, montant)
        b = suivi.tableau(evt, request.user)["budget"]
        return self.repondre(True, "Budget enregistré.", budget={
            "max": f"{b['max']:.2f}", "total": f"{b['total']:.2f}", "confirme": f"{b['confirme']:.2f}",
            "demande": f"{b['demande']:.2f}", "pc_confirme": b["pc_confirme"], "pc_demande": b["pc_demande"],
            "depasse": b["depasse"], "depassement": f"{b['depassement']:.2f}",
            "reste": f"{b['reste']:.2f}" if b["reste"] is not None else None})


class SuiviRelancerView(SuiviEvenementMixin, View):
    http_method_names = ["post"]

    def post(self, request, evenement_pk, pk):
        from . import suivi
        ok, message = suivi.relancer(self.get_reservation())
        return self.repondre(ok, message, 429 if "Déjà relancé" in message else 400)


class SuiviRemplacerView(SuiviEvenementMixin, View):
    http_method_names = ["post"]

    def post(self, request, evenement_pk):
        from . import suivi
        lire = lambda k: int(request.POST[k]) if str(request.POST.get(k, "")).isdigit() else 0  # noqa: E731
        r, erreur = suivi.remplacer(self.get_evenement(), request.user, lire("prestataire"), lire("service"))
        if erreur:
            return self.repondre(False, erreur, 400)
        return self.repondre(True, f"Demande envoyée à {r.prestataire}.", reservation=r.pk)


class SuiviNoteView(SuiviEvenementMixin, View):
    http_method_names = ["post"]

    def post(self, request, evenement_pk, prestataire_pk):
        from . import suivi
        self.get_evenement()
        p = self.get_prestataire()
        if not self.get_evenement().reservations.filter(prestataire=p).exists():
            return self.repondre(False, "Ce prestataire n'est pas lié à cet événement.", 404)
        note = suivi.enregistrer_note(request.user, p, request.POST.get("texte", ""))
        return self.repondre(True, "Note enregistrée.", maj=timezone.localtime(note.maj).strftime("%H:%M"))


class SuiviMasquerView(SuiviEvenementMixin, View):
    http_method_names = ["post"]
    masquer = True

    def post(self, request, evenement_pk, prestataire_pk):
        from . import suivi
        self.get_evenement()
        p = self.get_prestataire()
        if self.masquer:
            suivi.masquer(request.user, p, request.POST.get("raison", ""))
            return self.repondre(True, f"{p} est masqué : il n'apparaît plus dans ta liste ni ta vitrine.",
                                 prestataire=p.pk, nom=p.nom)
        suivi.reafficher(request.user, p)
        return self.repondre(True, f"{p} est de nouveau visible.", prestataire=p.pk)


class SuiviAvisView(SuiviEvenementMixin, View):
    http_method_names = ["post"]

    def post(self, request, evenement_pk, pk):
        from . import suivi
        r = self.get_reservation()
        avis, erreur = suivi.publier_avis(r, request.POST.get("note"), request.POST.get("commentaire", ""))
        if erreur:
            return self.repondre(False, erreur, 400, ancre="?onglet=apres")
        return self.repondre(True, "Merci, avis publié.", ancre="?onglet=apres")


class SuiviDevisView(SuiviEvenementMixin, View):
    """Devis PDF d'une réservation (reportlab, déjà installé)."""
    http_method_names = ["get"]

    def get(self, request, evenement_pk, pk):
        from . import suivi
        r = self.get_reservation()
        fiche = suivi.tableau(self.get_evenement(), request.user)["fiches"][r.pk]
        from .devis import devis_pdf
        return devis_pdf(r, fiche)


# =====================================================================================================
#  Vue Carte + matching (liste des prestataires, ?vue=carte)
# =====================================================================================================
class MatchingView(OrganisateurRequiredMixin, View):
    """GET JSON ?evenement=PK&lat=&lng=&rayon=&service=&budget=&q=&favoris= : prestataires classés par score.
    Seulement l'organisateur propriétaire de l'événement (sinon 404)."""
    http_method_names = ["get"]

    def get(self, request):
        from . import geo, matching
        g = request.GET
        pk = g.get("evenement", "")
        evt = get_object_or_404(Evenement, pk=pk if pk.isdigit() else 0, organisateur=request.user)
        pos = geo.position_evenement(evt)
        lat = matching.lire_float(g.get("lat"), pos["lat"], -90, 90)
        lng = matching.lire_float(g.get("lng"), pos["lng"], -180, 180)
        rayon = matching.lire_float(g.get("rayon"), pos["rayon"], matching.RAYON_MIN, matching.RAYON_MAX)
        budget = matching.lire_float(g.get("budget"), None, 0) if "budget" in g else matching.budget_par_defaut(evt)
        favoris = None
        if "favoris" in g:
            favoris = [int(x) for x in g["favoris"].split(",") if x.strip().isdigit()][:NB_FAVORIS_MAX]
        items = matching.calculer(evt, request.user, lat, lng, rayon, service=g.get("service", ""),
                                  budget=budget or None, q=g.get("q", "").strip(), favoris=favoris)
        suffixe = f"?evenement={evt.pk}"
        for i in items:
            i["url_fiche"] = reverse("prestataires:detail", args=[i["id"]]) + suffixe
            i["url_reserver"] = reverse("prestataires:reserver_prestataire", args=[i["id"]]) + suffixe
        return JsonResponse({"evenement": evt.pk, "lat": lat, "lng": lng, "rayon": rayon, "budget": budget,
                             "items": items})


class LieuEvenementView(SuiviEvenementMixin, View):
    """POST (AJAX + CSRF) lat, lng, rayon, nom : enregistre le lieu de l'événement choisi sur la carte."""
    http_method_names = ["post"]

    def post(self, request, evenement_pk):
        from . import matching
        from .models import LieuEvenement
        lat = matching.lire_float(request.POST.get("lat"))
        lng = matching.lire_float(request.POST.get("lng"))
        if lat is None or lng is None or not (-90 <= lat <= 90 and -180 <= lng <= 180):
            return JsonResponse({"ok": False, "message": "Position invalide."}, status=400)
        rayon = int(matching.lire_float(request.POST.get("rayon"), 80, matching.RAYON_MIN, matching.RAYON_MAX))
        lieu, _ = LieuEvenement.objects.update_or_create(
            evenement=self.get_evenement(),
            defaults={"latitude": Decimal(f"{lat:.6f}"), "longitude": Decimal(f"{lng:.6f}"), "rayon_km": rayon,
                      "nom": (request.POST.get("nom") or "").strip()[:120]})
        return JsonResponse({"ok": True, "message": "Lieu enregistré.", "rayon": lieu.rayon_km,
                             "nom": lieu.nom})
