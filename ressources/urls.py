from django.urls import path

from . import views, views_avance, views_calendrier, views_ia, views_inventaire, views_maintenance, views_qr

app_name = "ressources"

urlpatterns = [
    path("", views.RessourceListView.as_view(), name="liste"),
    path("nouvelle/", views.RessourceCreateView.as_view(), name="creer"),
    path("<int:pk>/", views.RessourceDetailView.as_view(), name="detail"),
    path("<int:pk>/modifier/", views.RessourceUpdateView.as_view(), name="modifier"),
    path("<int:pk>/supprimer/", views.RessourceDeleteView.as_view(), name="supprimer"),
    path("<int:pk>/affecter/", views.affecter, name="affecter"),
    path("affectations/<int:pk>/annuler/", views.annuler_affectation, name="annuler_affectation"),
    # métiers avancés
    path("disponibilites/", views_avance.disponibilites, name="disponibilites"),
    path("conflits/", views_avance.conflits, name="conflits"),
    path("affectation-automatique/", views_avance.auto_affectation, name="auto_affectation"),
    path("calendrier/", views_calendrier.calendrier_global, name="calendrier"),
    path("<int:pk>/calendrier/", views_calendrier.calendrier_ressource, name="calendrier_ressource"),
    # QR code des lots
    path("scanner/", views_qr.scanner, name="scanner"),
    path("lots/<uuid:code>/", views_qr.lot, name="lot"),
    path("lots/<uuid:code>/qr.svg", views_qr.image_qr, name="lot_qr"),
    path("lots/<uuid:code>/etiquette/", views_qr.etiquette, name="lot_etiquette"),
    # inventaire physique
    path("inventaire/", views_inventaire.liste, name="inventaire"),
    path("<int:pk>/inventaire/", views_inventaire.compter, name="inventaire_compter"),
    # maintenance préventive
    path("<int:pk>/revision/", views_maintenance.enregistrer_revision, name="revision"),
    # espace 3D
    path("espace-3d/", views.EspaceVirtuelView.as_view(), name="espace_3d"),
    # IA
    path("ia/description/", views_ia.generer_description, name="ia_description"),
    path("ia/recherche/", views_ia.recherche_intelligente, name="ia_recherche"),
    path("ia/conflit/", views_ia.conseiller_conflit, name="ia_conflit"),
]
