from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Case, Count, IntegerField, Q, Sum, Value, When
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.views import View
from django.views.generic import CreateView, DeleteView, DetailView, FormView, ListView, TemplateView, UpdateView

from core.mixins import (AdminRequiredMixin, OrganisateurRequiredMixin, PermissionRequiseMixin,
                         PrestataireRequiredMixin, ProprietaireEvenementMixin,
                         SuppressionDiffereeMixin)
from core.permissions import (acces_catalogue_prestataires, est_administrateur, est_prestataire, evenements_geres, fiche_prestataire,
                              invitation_en_attente, peut_inviter_prestataire, peut_organiser,
                              peut_renvoyer_invitation, peut_traiter_reservation, reservations_prestataire)
from evenements.models import Evenement

from .forms import (FichePrestataireForm, InvitationPrestataireForm, PrestataireForm, RefusPrestataireForm,
                    ReservationForm)
from .models import Prestataire, Reservation, Service, desactiver_comptes, image_prestataires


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


class ReservationOrganisateurMixin(OrganisateurRequiredMixin):
    """Vues qui créent une réservation : organisateur propriétaire de l'événement uniquement (admin → 403)."""

    def get_evenement(self):
        return None

    def test_func(self):
        return super().test_func() and peut_reserver(self.request.user, self.get_evenement())


# ---- Prestataires : liste, détail, ajout, modification, suppression ----
EN_COURS = (Reservation.Statut.DEMANDEE, Reservation.Statut.CONFIRMEE)


class PrestataireListView(OrganisateurRequiredMixin, ListView):
    """Liste en cartes : recherche (?q=), filtre par type de service (?service=), 9 cartes par page."""
    model = Prestataire
    paginate_by = 9

    def get_filtres(self):
        q = self.request.GET.get("q", "").strip()
        service = self.request.GET.get("service", "")
        if service not in Service.Type.values:
            service = ""
        return q, service

    def get_queryset(self):
        q, service = self.get_filtres()
        # Catalogue : les prestataires approuvés + ceux que l'utilisateur a proposés (badge en attente / refusé).
        qs = Prestataire.objects.visibles_pour(self.request.user)
        if q:
            qs = qs.filter(Q(nom__icontains=q) | Q(email__icontains=q) | Q(telephone__icontains=q))
        if service:
            # Sous-requête : évite les doublons de lignes dus à la jointure sur les services.
            qs = qs.filter(pk__in=Prestataire.objects.filter(services__type=service).values("pk"))
        return (qs.annotate(nb_reservations=Count("reservations", distinct=True),
                            nb_en_cours=Count("reservations", filter=Q(reservations__statut__in=EN_COURS),
                                              distinct=True))
                .prefetch_related("services").order_by("nom"))

    def get_context_data(self, **kwargs):
        q, service = self.get_filtres()
        filtres = urlencode({k: v for k, v in (("q", q), ("service", service)) if v})
        stats = {
            "nb_prestataires": Prestataire.objects.approuves().count(),
            "nb_types": Service.objects.values("type").distinct().count(),
            "nb_demandees": Reservation.objects.filter(statut=Reservation.Statut.DEMANDEE,
                                                       evenement__in=evenements_geres(self.request.user)).count(),
        }
        nb_en_attente = Prestataire.objects.en_attente().count() if est_administrateur(self.request.user) else 0
        return super().get_context_data(q=q, service_actif=service, types_service=Service.Type.choices,
                                        filtres=filtres, stats=stats, bandeau_url=image_prestataires("bandeau"),
                                        nb_en_attente=nb_en_attente, **kwargs)


class PrestataireDetailView(OrganisateurRequiredMixin, DetailView):
    """Fiche : l'admin voit tout ; l'organisateur, les approuvés et ceux qu'il a proposés (sinon 404)."""
    model = Prestataire

    def get_queryset(self):
        qs = Prestataire.objects.all() if est_administrateur(self.request.user) else             Prestataire.objects.visibles_pour(self.request.user)
        return qs.select_related("compte").prefetch_related("services")

    def get_context_data(self, **kwargs):
        # L'admin voit toutes les réservations du prestataire ; l'organisateur, celles de ses événements.
        resas = (self.object.reservations.select_related("evenement", "service")
                 .filter(evenement__in=evenements_geres(self.request.user))
                 .order_by("-evenement__date_debut", "-date_demande"))
        total = resas.filter(statut=Reservation.Statut.CONFIRMEE).aggregate(t=Sum("montant"))["t"] or 0
        nb = resas.count()
        nb_confirmees = resas.filter(statut=Reservation.Statut.CONFIRMEE).count()
        taux = round(100 * nb_confirmees / nb) if nb else 0
        u = self.request.user
        return super().get_context_data(reservations=resas, total_confirme=total, nb_confirmees=nb_confirmees,
                                        taux_confirmation=taux,
                                        peut_inviter=peut_inviter_prestataire(u, self.object),
                                        peut_renvoyer=peut_renvoyer_invitation(u, self.object),
                                        invitation_en_attente=invitation_en_attente(self.object), **kwargs)


class PrestataireReserverView(ReservationOrganisateurMixin, DetailView):
    """Bouton « Réserver » d'une carte : choisir l'événement, puis le formulaire est pré-rempli."""
    model = Prestataire
    template_name = "prestataires/prestataire_reserver.html"

    def get_queryset(self):
        return Prestataire.objects.approuves()   # non approuvé → 404, même en tapant l'URL

    def get_context_data(self, **kwargs):
        evts = evenements_geres(self.request.user).exclude(statut=Evenement.Statut.ANNULE).order_by("-date_debut")
        return super().get_context_data(evenements_choix=evts, **kwargs)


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
        from utilisateurs.invitations import (MSG_ENVOI_ECHOUE, envoyer_invitation, identifiant_unique,
                                              invitation_impossible)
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
                compte = Utilisateur.objects.create_user(       # password=None → mot de passe inutilisable
                    identifiant_unique(fiche.nom), d["email"], None, role=Utilisateur.Role.PRESTATAIRE,
                    first_name=d["first_name"], last_name=d["last_name"])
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
        return get_object_or_404(Evenement, pk=self.kwargs["evenement_pk"])

    def get_context_data(self, **kwargs):
        return super().get_context_data(evenement=self.get_evenement(), **kwargs)

    def get_initial(self):
        initial = super().get_initial()
        pk = self.request.GET.get("prestataire", "")
        if pk.isdigit():
            initial["prestataire"] = pk
        return initial

    def form_valid(self, form):
        form.instance.evenement = self.get_evenement()
        form.instance.statut = Reservation.Statut.DEMANDEE
        messages.success(self.request, "Demande de réservation envoyée au prestataire.")
        return super().form_valid(form)

    def get_success_url(self):
        return _next_sur(self.request) or _event_return_url(self.request, self.object.evenement)


class ReservationsEvenementView(ProprietaireEvenementMixin, ListView):
    """Réservations d'un événement, avec les boutons Confirmer / Annuler (US 4.4.1)."""
    model = Reservation
    template_name = "prestataires/reservations_evenement.html"

    def get_evenement(self):
        if not hasattr(self, "_evenement"):
            self._evenement = get_object_or_404(Evenement, pk=self.kwargs["evenement_pk"])
        return self._evenement

    def get_queryset(self):
        return (self.get_evenement().reservations.select_related("prestataire", "service")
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
        try:
            r.changer_statut(statut)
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


class MaFichePrestataireView(PrestataireRequiredMixin, TemplateView):
    """« Ma fiche » : la fiche rattachée au compte, son statut de validation et le bouton « Modifier ma fiche » ;
    sans fiche, une invitation à la créer (l'admin, en supervision, voit un simple état vide)."""
    template_name = "prestataires/ma_fiche.html"

    def get_context_data(self, **kwargs):
        u = self.request.user
        fiche = fiche_prestataire(u)
        services = fiche.services.all() if fiche else []
        return super().get_context_data(fiche=fiche, services=services, peut_creer=est_prestataire(u) and not fiche,
                                        **kwargs)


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


# ---- Catalogue en lecture seule (Tâche 16 : chargé de clientèle) ----
class CatalogueLectureView(PermissionRequiseMixin, ListView):
    """Prestataires APPROUVÉS, en lecture seule : nom, services et contact professionnel. Aucun montant, aucune
    action (ni réservation, ni modification). Lien de menu déclaré dans prestataires/navigation.py."""
    permission = acces_catalogue_prestataires
    template_name = "prestataires/catalogue_lecture.html"
    context_object_name = "prestataires"
    paginate_by = 20

    def get_queryset(self):
        qs = Prestataire.objects.approuves().prefetch_related("services").order_by("nom")
        q = self.request.GET.get("q", "").strip()
        if q:
            qs = qs.filter(Q(nom__icontains=q) | Q(services__nom__icontains=q)).distinct()
        service = self.request.GET.get("service", "")
        if service in Service.Type.values:
            qs = qs.filter(pk__in=Prestataire.objects.filter(services__type=service).values("pk"))
        return qs

    def get_context_data(self, **kwargs):
        service = self.request.GET.get("service", "")
        return super().get_context_data(q=self.request.GET.get("q", "").strip(), types_service=Service.Type.choices,
                                        service_actif=service if service in Service.Type.values else "",
                                        filtres=urlencode({k: v for k, v in self.request.GET.items() if k != "page"}),
                                        **kwargs)
