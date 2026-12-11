from django.contrib import admin, messages
from django.contrib.admin import helpers
from django.db import transaction
from django.template.response import TemplateResponse
from django.utils import timezone

from .forms import PrestataireAdminForm, RefusPrestataireForm
from .models import (Avis, Formule, HistoriqueTarif, Indisponibilite, Prestataire, PrestataireService, Reservation, Service,
                     Tarif, desactiver_comptes)


def _prevenir(request, fiche):
    from utilisateurs.notifications import envoyer_decision_fiche   # import tardif
    envoyer_decision_fiche(request, fiche)                          # fiche sans compte : rien n'est envoyé


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    """Catalogue des services (US 4.5) : traiteur, son, lumière, décoration, photo, sécurité."""
    list_display = ("nom", "type", "nb_prestataires")
    list_filter = ("type",)
    search_fields = ("nom",)

    @admin.display(description="Prestataires")
    def nb_prestataires(self, obj):
        return obj.prestataires.count()


class PrestataireServiceInline(admin.TabularInline):
    """Services du prestataire (modèle intermédiaire : actif / inactif, description courte)."""
    model = PrestataireService
    extra = 0
    max_num = 3
    fields = ("service", "actif", "description")


class FormuleInline(admin.TabularInline):
    """Formules de la vitrine 3D (en général 3 par service)."""
    model = Formule
    extra = 0
    fields = ("service", "nom", "description", "prix", "unite", "ordre")


@admin.register(Prestataire)
class PrestataireAdmin(admin.ModelAdmin):
    """US 4.6 : liste, filtre par service, sélection des services ; e-mail unique (formulaire).

    Validation : filtre par statut de validation, actions groupées Approuver / Refuser (motif obligatoire,
    saisi sur une page intermédiaire). Seuls les prestataires « En attente » sont traités par ces actions.
    """
    form = PrestataireAdminForm
    list_display = ("nom", "telephone", "email", "statut_validation", "cree_par", "date_validation")
    list_filter = ("statut_validation", "services__type", "services")
    search_fields = ("nom", "email", "telephone")
    inlines = (PrestataireServiceInline, FormuleInline)
    # compte : rattaché seulement par l'inscription publique ou « Inviter le prestataire » (jamais à la main,
    # pour qu'aucun compte prestataire ne se retrouve sans fiche)
    readonly_fields = ("compte", "cree_par", "valide_par", "date_validation")
    list_select_related = ("cree_par",)
    actions = ("approuver", "refuser")
    fieldsets = (
        (None, {"fields": ("nom", "photo", "telephone", "email", "compte")}),
        ("Vitrine 3D", {"fields": ("ville", "specialite", "objet_signature")}),
        ("Validation", {"fields": ("statut_validation", "motif_refus", "cree_par", "valide_par", "date_validation")}),
    )

    def save_model(self, request, obj, form, change):
        """Création dans l'admin : créé par l'admin (APPROUVE par défaut). Statut modifié à la main : on trace qui."""
        if not change:
            obj.cree_par = request.user
        if not change or "statut_validation" in form.changed_data:
            if obj.statut_validation == Prestataire.Validation.EN_ATTENTE:
                obj.valide_par, obj.date_validation = None, None
            else:
                obj.valide_par, obj.date_validation = request.user, timezone.now()
            if obj.statut_validation != Prestataire.Validation.REFUSE:
                obj.motif_refus = ""
        super().save_model(request, obj, form, change)

    def delete_model(self, request, obj):
        """Suppression d'une fiche rattachée à un compte : le compte est désactivé dans la même transaction."""
        with transaction.atomic():
            desactiver_comptes([obj], request.user)
            super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        with transaction.atomic():
            desactiver_comptes(queryset, request.user)
            super().delete_queryset(request, queryset)

    def _en_attente(self, request, queryset):
        attente = queryset.filter(statut_validation=Prestataire.Validation.EN_ATTENTE)
        ignores = queryset.count() - attente.count()
        if ignores:
            self.message_user(request, f"{ignores} prestataire(s) déjà traité(s) ignoré(s).", messages.WARNING)
        return attente

    @admin.action(description="Approuver les prestataires sélectionnés")
    def approuver(self, request, queryset):
        attente = list(self._en_attente(request, queryset))
        for p in attente:
            p.approuver(request.user)
            _prevenir(request, p)
        if attente:
            self.message_user(request, f"{len(attente)} prestataire(s) approuvé(s).", messages.SUCCESS)

    @admin.action(description="Refuser les prestataires sélectionnés (motif obligatoire)")
    def refuser(self, request, queryset):
        if "confirmer_refus" in request.POST:
            form = RefusPrestataireForm(request.POST)
            if form.is_valid():
                attente = list(self._en_attente(request, queryset))
                for p in attente:
                    p.refuser(request.user, form.cleaned_data["motif"])
                    _prevenir(request, p)
                if attente:
                    self.message_user(request, f"{len(attente)} prestataire(s) refusé(s).", messages.SUCCESS)
                return None
        else:
            form = RefusPrestataireForm()
        attente = queryset.filter(statut_validation=Prestataire.Validation.EN_ATTENTE)
        if not attente.exists():
            self.message_user(request, "Aucun prestataire « En attente » dans la sélection.", messages.WARNING)
            return None
        contexte = {**self.admin_site.each_context(request), "title": "Refuser des prestataires",
                    "opts": self.model._meta, "form": form, "prestataires": attente, "selection": queryset,
                    "action_checkbox_name": helpers.ACTION_CHECKBOX_NAME}
        return TemplateResponse(request, "admin/prestataires/prestataire/refuser.html", contexte)


@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    """US 4.7 : supervision de toutes les réservations, filtre par statut."""
    list_display = ("evenement", "prestataire", "service", "montant", "statut", "date_demande")
    list_filter = ("statut", "service__type")
    search_fields = ("evenement__titre", "prestataire__nom")
    list_select_related = ("evenement", "prestataire", "service")
    date_hierarchy = "date_demande"

    def has_add_permission(self, request):
        """Supervision seulement : l'admin ne réserve pas (la réservation est faite par l'organisateur)."""
        return False


class HistoriqueTarifInline(admin.TabularInline):
    model = HistoriqueTarif
    extra = 0
    can_delete = False
    readonly_fields = ("ancien_prix", "nouveau_prix", "date")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Tarif)
class TarifAdmin(admin.ModelAdmin):
    list_display = ("prestataire_service", "prix_base", "unite", "majoration_weekend", "date_modification")
    list_filter = ("unite",)
    search_fields = ("prestataire_service__prestataire__nom", "prestataire_service__service__nom")
    inlines = (HistoriqueTarifInline,)


@admin.register(Indisponibilite)
class IndisponibiliteAdmin(admin.ModelAdmin):
    list_display = ("prestataire", "date", "creneau", "motif")
    list_filter = ("creneau",)
    search_fields = ("prestataire__nom",)
    date_hierarchy = "date"


@admin.register(Avis)
class AvisAdmin(admin.ModelAdmin):
    """Supervision des avis : lecture seule (un avis scellé ne se modifie plus)."""
    list_display = ("reservation", "note_qualite", "note_ponctualite", "note_elegance", "date")
    search_fields = ("reservation__prestataire__nom", "reservation__evenement__titre")
    readonly_fields = ("reservation", "note_qualite", "note_ponctualite", "note_elegance", "commentaire", "date")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
