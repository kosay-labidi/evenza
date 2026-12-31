from django.urls import path

from . import views

app_name = "programmes"
urlpatterns = [
    path("api/evenement/<int:evenement_pk>/resume/", views.resume_programme, name="resume_programme"),
    path("api/recherche-intelligente/", views.recherche_intelligente, name="recherche_intelligente"),
    path("", views.ProgrammesAccueilView.as_view(), name="index"),            # page d'entrée du module
    path("planning/", views.PlanningView.as_view(), name="planning"),
    path("recherche/", views.RechercheView.as_view(), name="recherche"),
    path("evenement/<int:evenement_pk>/seance/nouvelle/", views.SeanceCreateView.as_view(), name="seance_creer"),
    path("seance/<int:pk>/modifier/", views.SeanceUpdateView.as_view(), name="seance_modifier"),
    path("seance/<int:pk>/supprimer/", views.SeanceDeleteView.as_view(), name="seance_supprimer"),
    path("evenement/<int:evenement_pk>/programme.pdf", views.ProgrammesPdfView.as_view(), name="export_pdf"),
]
