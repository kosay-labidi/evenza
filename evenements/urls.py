from django.urls import path

from . import views

app_name = "evenements"
urlpatterns = [
    path("", views.EvenementListView.as_view(), name="liste"),
    path("mes-evenements/", views.MesEvenementsView.as_view(), name="mes_evenements"),
    path("nouveau/", views.EvenementCreateView.as_view(), name="creer"),
    path("<int:pk>/", views.EvenementDetailView.as_view(), name="detail"),
    path("<int:pk>/gerer/", views.EvenementGestionView.as_view(), name="gestion"),
    path("<int:pk>/modifier/", views.EvenementUpdateView.as_view(), name="modifier"),
    path("<int:pk>/supprimer/", views.EvenementDeleteView.as_view(), name="supprimer"),
    path("<int:pk>/publier/", views.ChangerStatutView.as_view(action="publier"), name="publier"),
    path("<int:pk>/annuler/", views.ChangerStatutView.as_view(action="annuler"), name="annuler"),
    path("lieux/", views.LieuListView.as_view(), name="lieux"),
    path("lieux/nouveau/", views.LieuCreateView.as_view(), name="lieu_creer"),
    path("<int:pk>/suivi/", views.SuiviEvenementView.as_view(), name="suivi"),
    # demandes d'organisation : espace client
    path("demandes/", views.MesDemandesView.as_view(), name="mes_demandes"),
    path("demandes/nouvelle/", views.DemandeCreateView.as_view(), name="demande_creer"),
    path("demandes/<int:pk>/", views.DemandeDetailView.as_view(), name="demande_detail"),
    # avant « demandes/<pk>/<action>/ », qui l'intercepterait sinon
    path("demandes/<int:pk>/creer-evenement/", views.EvenementDepuisDemandeView.as_view(),
         name="demande_creer_evenement"),
    path("demandes/<int:pk>/<slug:action>/", views.DemandeClientActionView.as_view(), name="demande_action"),
    # demandes d'organisation : côté agence
    path("agence/demandes/", views.DemandesAgenceView.as_view(), name="demandes_agence"),
    path("agence/demandes/<int:pk>/<slug:action>/", views.DemandeAgenceActionView.as_view(),
         name="demande_agence_action"),
]
