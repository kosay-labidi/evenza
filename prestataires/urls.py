from django.urls import path

from . import views

app_name = "prestataires"
urlpatterns = [
    path("", views.PrestataireListView.as_view(), name="liste"),
    path("nouveau/", views.PrestataireCreateView.as_view(), name="creer"),
    # vitrine 3D (consultation par l'organisateur)
    path("vitrine/", views.VitrineView.as_view(), name="vitrine"),
    path("vitrine/donnees/", views.VitrineDonneesView.as_view(), name="vitrine_donnees"),
    path("vitrine/envoyer/", views.VitrineEnvoyerView.as_view(), name="vitrine_envoyer"),
    path("a-valider/", views.PrestatairesAValiderView.as_view(), name="a_valider"),
    path("<int:pk>/approuver/", views.PrestataireValidationView.as_view(decision="approuver"), name="approuver"),
    path("<int:pk>/refuser/", views.PrestataireValidationView.as_view(decision="refuser"), name="refuser"),
    path("<int:pk>/", views.PrestataireDetailView.as_view(), name="detail"),
    path("<int:pk>/modifier/", views.PrestataireUpdateView.as_view(), name="modifier"),
    path("<int:pk>/supprimer/", views.PrestataireDeleteView.as_view(), name="supprimer"),
    path("<int:pk>/reserver/", views.PrestataireReserverView.as_view(), name="reserver_prestataire"),
    path("matching/", views.MatchingView.as_view(), name="matching"),
    path("evenement/<int:evenement_pk>/lieu/", views.LieuEvenementView.as_view(), name="lieu_evenement"),
    path("evenement/<int:evenement_pk>/", views.EvenementSuiviView.as_view(), name="evenement_suivi"),
    path("evenement/<int:evenement_pk>/budget/", views.SuiviBudgetView.as_view(), name="suivi_budget"),
    path("evenement/<int:evenement_pk>/remplacer/", views.SuiviRemplacerView.as_view(), name="suivi_remplacer"),
    path("evenement/<int:evenement_pk>/relancer/<int:pk>/", views.SuiviRelancerView.as_view(), name="suivi_relancer"),
    path("evenement/<int:evenement_pk>/devis/<int:pk>/", views.SuiviDevisView.as_view(), name="suivi_devis"),
    path("evenement/<int:evenement_pk>/avis/<int:pk>/", views.SuiviAvisView.as_view(), name="suivi_avis"),
    path("evenement/<int:evenement_pk>/note/<int:prestataire_pk>/", views.SuiviNoteView.as_view(),
         name="suivi_note"),
    path("evenement/<int:evenement_pk>/masquer/<int:prestataire_pk>/", views.SuiviMasquerView.as_view(),
         name="suivi_masquer"),
    path("evenement/<int:evenement_pk>/reafficher/<int:prestataire_pk>/",
         views.SuiviMasquerView.as_view(masquer=False), name="suivi_reafficher"),
    path("evenement/<int:evenement_pk>/reserver/", views.ReservationCreateView.as_view(), name="reserver"),
    path("evenement/<int:evenement_pk>/reservations/", views.ReservationsEvenementView.as_view(),
         name="reservations_evenement"),
    # évaluation (avant reservation_statut, qui capterait « evaluer ») par l'organisateur de l'événement
    path("reservation/<int:pk>/", views.ReservationPrestataireDetailView.as_view(), name="reservation_detail"),
    path("reservation/<int:pk>/evaluer/", views.EvaluerPrestataireView.as_view(), name="evaluer"),
    path("reservation/<int:pk>/<str:statut>/", views.ReservationStatutView.as_view(), name="reservation_statut"),
    # espace du prestataire
    path("mes-reservations/", views.MesReservationsPrestataireView.as_view(), name="mes_reservations"),
    path("ma-fiche/", views.MaFichePrestataireView.as_view(), name="ma_fiche"),
    path("ma-fiche/modifier/", views.MaFicheUpdateView.as_view(), name="ma_fiche_modifier"),
    path("ma-fiche/<int:pk>/renvoyer/", views.RenvoyerMaFicheView.as_view(), name="ma_fiche_renvoyer"),
    path("ma-fiche/creer/", views.MaFicheCreateView.as_view(), name="ma_fiche_creer"),
    path("espace/services/", views.MesServicesView.as_view(), name="espace_services"),
    path("espace/tarifs/", views.MesTarifsView.as_view(), name="espace_tarifs"),
    path("espace/disponibilites/", views.MesDisponibilitesView.as_view(), name="espace_disponibilites"),
    path("espace/disponibilites/basculer/", views.BasculerCreneauView.as_view(), name="espace_basculer"),
    # invitation d'une fiche existante (administrateur)
    path("<int:pk>/inviter/", views.InviterPrestataireView.as_view(), name="inviter"),
    path("<int:pk>/renvoyer-invitation/", views.RenvoyerInvitationView.as_view(), name="renvoyer_invitation"),
]
