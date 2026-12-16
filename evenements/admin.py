from django.contrib import admin

from .models import Categorie, CodePromo, DemandeEvenement, Evenement, Lieu

admin.site.register(Categorie)


@admin.register(Lieu)
class LieuAdmin(admin.ModelAdmin):
    list_display = ("nom", "ville", "capacite")
    search_fields = ("nom", "ville")


class CodePromoInline(admin.TabularInline):
    model = CodePromo
    extra = 0
    fields = ("code", "type", "valeur", "limite", "utilisations")


@admin.register(Evenement)
class EvenementAdmin(admin.ModelAdmin):
    list_display = ("titre", "categorie", "lieu", "date_debut", "statut", "organisateur", "client")
    list_filter = ("statut", "categorie")
    search_fields = ("titre",)
    date_hierarchy = "date_debut"
    inlines = [CodePromoInline]
    fieldsets = (
        (None, {"fields": ("titre", "description", "categorie", "lieu", "organisateur", "client",
                           "date_debut", "date_fin", "capacite", "prix", "statut", "affiche")}),
        ("Accès et ventes", {"fields": ("acces", "age_min", "ventes_debut", "groupe_max",
                                        "prix_early", "early_jusqu_au", "couleur")}),
    )


@admin.register(CodePromo)
class CodePromoAdmin(admin.ModelAdmin):
    list_display = ("code", "evenement", "type", "valeur", "limite", "utilisations")
    list_filter = ("type",)
    search_fields = ("code", "evenement__titre")


@admin.register(DemandeEvenement)
class DemandeEvenementAdmin(admin.ModelAdmin):
    list_display = ("titre", "client", "date_souhaitee", "nb_invites", "statut", "responsable", "montant_devis")
    list_filter = ("statut", "type_evenement")
    search_fields = ("titre", "client__username", "client__email")
    raw_id_fields = ("client", "responsable", "evenement")
    readonly_fields = ("date_creation", "date_maj")
