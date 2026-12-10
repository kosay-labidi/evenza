from django.urls import path

from . import views, views_metiers as vm

app_name = "participants"
urlpatterns = [
    path("", views.ParticipantsAccueilView.as_view(), name="index"),          # page d'entrée du module
    path("mes-inscriptions/", views.MesInscriptionsView.as_view(), name="mes_inscriptions"),
    path("evenement/<int:evenement_pk>/inscrire/", views.InscrireView.as_view(), name="inscrire"),
    path("evenement/<int:evenement_pk>/reserver/", views.ReservationView.as_view(), name="reserver"),
    path("inscriptions/", views.InscriptionListView.as_view(), name="inscription_liste"),
    path("inscription/<int:pk>/", views.InscriptionDetailView.as_view(), name="inscription_detail"),
    path("inscription/<int:pk>/annuler-organisateur/", views.InscriptionAnnulerGestionView.as_view(), name="inscription_annuler"),
    path("inscription/<int:pk>/annuler-checkin/", views.InscriptionCheckinAnnulerView.as_view(), name="inscription_checkin_annuler"),
    path("billets/", views.TypeBilletListView.as_view(), name="typebillet_liste"),
    path("billets/<int:pk>/", views.TypeBilletDetailView.as_view(), name="typebillet_detail"),
    path("billets/<int:pk>/modifier/", views.TypeBilletUpdateView.as_view(), name="typebillet_modifier"),
    path("billets/<int:pk>/supprimer/", views.TypeBilletDeleteView.as_view(), name="typebillet_supprimer"),
    path("evenement/<int:evenement_pk>/billets/nouveau/", views.TypeBilletCreateView.as_view(), name="type_creer"),
    path("evenement/<int:evenement_pk>/liste/", views.ParticipantsEvenementView.as_view(), name="liste"),
    path("evenement/<int:evenement_pk>/checkin/", views.CheckinView.as_view(), name="checkin"),
    # Tâche 16 : espace de l'agent d'accueil
    path("accueil/", views.AccueilAgentView.as_view(), name="accueil"),
    path("accueil/evenement/<int:evenement_pk>/", views.AccueilListeView.as_view(), name="accueil_liste"),
    path("inscription/<int:pk>/modifier/", views.ModifierInscriptionView.as_view(), name="inscription_modifier"),
    path("inscription/<int:pk>/annuler/", views.AnnulerInscriptionView.as_view(), name="annuler"),
    path("inscription/<int:pk>/avis/", views.AvisCreateView.as_view(), name="avis"),
    path("avis/", views.AvisListView.as_view(), name="avis_liste"),
    path("avis/<int:pk>/", views.AvisDetailView.as_view(), name="avis_detail"),
    path("avis/<int:pk>/modifier/", views.AvisUpdateView.as_view(), name="avis_modifier"),
    path("avis/<int:pk>/supprimer/", views.AvisDeleteView.as_view(), name="avis_supprimer"),
    path("billet/<uuid:code_billet>/", views.BilletView.as_view(), name="billet"),
    path("billet/<uuid:code_billet>/calendrier.ics", views.BilletIcsView.as_view(), name="billet_ics"),
    path("inscription/<int:pk>/transferer/", views.TransfertInscriptionView.as_view(), name="inscription_transferer"),
    path("inscriptions/export.csv", views.InscriptionExportCsvView.as_view(), name="inscription_export"),
    path("evenement/<int:evenement_pk>/tableau-de-bord/", views.TableauBordView.as_view(), name="tableau_de_bord"),
    # participation (organisateur)
    path("evenement/<int:evenement_pk>/participants/ajouter/", vm.ParticipationAjouterView.as_view(), name="participation_ajouter"),
    path("inscription/<int:pk>/participation/", vm.ParticipationModifierView.as_view(), name="participation_modifier"),
    # présences
    path("evenement/<int:evenement_pk>/presences/", vm.PresencesView.as_view(), name="presences"),
    path("inscription/<int:pk>/presence/", vm.PresenceActionView.as_view(), name="presence_action"),
    # badges
    path("inscription/<int:pk>/badge/", vm.BadgeView.as_view(), name="badge"),
    path("inscription/<int:pk>/badge/photo/", vm.BadgePhotoView.as_view(), name="badge_photo"),
    path("evenement/<int:evenement_pk>/badges/", vm.BadgesEvenementView.as_view(), name="badges_evenement"),
    # invitations
    path("invitations/", vm.InvitationListeView.as_view(), name="invitation_liste"),
    path("evenement/<int:evenement_pk>/invitations/envoyer/", vm.InvitationEnvoyerView.as_view(), name="invitation_envoyer"),
    path("mes-invitations/", vm.MesInvitationsView.as_view(), name="mes_invitations"),
    path("invitation/<int:pk>/repondre/", vm.InvitationReponseView.as_view(), name="invitation_repondre"),
    # documents
    path("inscription/<int:pk>/documents/", vm.DocumentsView.as_view(), name="documents"),
    path("documents/<int:pk>/telecharger/", vm.DocumentTelechargerView.as_view(), name="document_telecharger"),
    path("documents/<int:pk>/remplacer/", vm.DocumentRemplacerView.as_view(), name="document_remplacer"),
    path("documents/<int:pk>/supprimer/", vm.DocumentSupprimerView.as_view(), name="document_supprimer"),
    path("documents/<int:pk>/verifier/", vm.DocumentVerifierView.as_view(), name="document_verifier"),
    # favoris
    path("decouvrir/", vm.DecouvrirView.as_view(), name="decouvrir"),
    path("favoris/", vm.FavorisListeView.as_view(), name="favoris"),
    path("favoris/<int:evenement_pk>/basculer/", vm.FavoriBasculerView.as_view(), name="favori_basculer"),
    # réclamations
    path("reclamations/", vm.MesReclamationsView.as_view(), name="mes_reclamations"),
    path("reclamations/nouvelle/", vm.ReclamationCreerView.as_view(), name="reclamation_creer"),
    path("reclamations/gestion/", vm.ReclamationsGestionView.as_view(), name="reclamations_gestion"),
    path("reclamations/<int:pk>/", vm.ReclamationDetailView.as_view(), name="reclamation_detail"),
    # historique
    path("historique/", vm.HistoriqueView.as_view(), name="historique"),
]
