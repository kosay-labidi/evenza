from django.contrib import admin

from .models import AffectationRessource, Inventaire, Ressource


@admin.register(Ressource)
class RessourceAdmin(admin.ModelAdmin):
    list_display = ("nom", "categorie", "quantite_totale", "etat")
    list_filter = ("categorie", "etat")
    search_fields = ("nom",)


@admin.register(AffectationRessource)
class AffectationAdmin(admin.ModelAdmin):
    list_display = ("ressource", "evenement", "quantite", "sorti_le", "retourne_le")


@admin.register(Inventaire)
class InventaireAdmin(admin.ModelAdmin):
    list_display = ("ressource", "stock_theorique", "stock_compte", "motif", "compte_par", "compte_le")
    list_filter = ("motif",)
