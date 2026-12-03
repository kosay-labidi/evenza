from django.contrib import admin

from .models import Categorie, DemandeEvenement, Evenement, Lieu

admin.site.register(Categorie)


@admin.register(Lieu)
class LieuAdmin(admin.ModelAdmin):
    list_display = ("nom", "ville", "capacite")
    search_fields = ("nom", "ville")


@admin.register(Evenement)
class EvenementAdmin(admin.ModelAdmin):
    list_display = ("titre", "categorie", "lieu", "date_debut", "statut", "organisateur", "client")
    list_filter = ("statut", "categorie")
    search_fields = ("titre",)
    date_hierarchy = "date_debut"


@admin.register(DemandeEvenement)
class DemandeEvenementAdmin(admin.ModelAdmin):
    list_display = ("titre", "client", "date_souhaitee", "nb_invites", "statut", "responsable", "montant_devis")
    list_filter = ("statut", "type_evenement")
    search_fields = ("titre", "client__username", "client__email")
    raw_id_fields = ("client", "responsable", "evenement")
    readonly_fields = ("date_creation", "date_maj")
