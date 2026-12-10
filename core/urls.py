from django.urls import path

from . import comptabilite, views

app_name = "core"
urlpatterns = [
    path("", views.HomeView.as_view(), name="home"),
    path("tableau-de-bord/", views.DashboardView.as_view(), name="dashboard"),
    path("a-propos/", views.AProposView.as_view(), name="a_propos"),
    path("contact/", views.ContactView.as_view(), name="contact"),
    path("faq/", views.FaqView.as_view(), name="faq"),
    # Tâche 16 : comptabilité (lecture seule, exports)
    path("comptabilite/", comptabilite.ComptabiliteView.as_view(), name="comptabilite"),
    path("comptabilite/export.csv", comptabilite.ComptabiliteCsvView.as_view(), name="comptabilite_csv"),
    path("comptabilite/export.pdf", comptabilite.ComptabilitePdfView.as_view(), name="comptabilite_pdf"),
    path("apercu/", views.ApercuView.as_view(), name="apercu"),   # APERÇU TEMPORAIRE (à retirer à l'étape 2)
]
