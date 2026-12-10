from django.contrib.auth.views import LogoutView
from django.urls import path

from . import cles_acces, views

app_name = "utilisateurs"
urlpatterns = [
    path("connexion/", views.ConnexionView.as_view(), name="login"),
    path("connexion/apercu/", views.apercu_photo, name="apercu_photo"),
    path("deconnexion/", LogoutView.as_view(), name="logout"),
    path("inscription/", views.InscriptionCompteView.as_view(), name="register"),
    path("profil/", views.ProfilView.as_view(), name="profil"),
    path("profil/photo/", views.ProfilPhotoView.as_view(), name="profil_photo"),
    path("profil/mot-de-passe/", views.MotDePasseChangeView.as_view(), name="password_change"),
    path("profil/supprimer-mon-compte/", views.SupprimerMonCompteView.as_view(), name="supprimer_mon_compte"),
    # mot de passe oublié
    path("mot-de-passe/oublie/", views.MotDePasseOublieView.as_view(), name="password_reset"),
    path("mot-de-passe/envoye/", views.MotDePasseEnvoyeView.as_view(), name="password_reset_done"),
    path("mot-de-passe/<uidb64>/<token>/", views.NouveauMotDePasseView.as_view(), name="password_reset_confirm"),
    path("mot-de-passe/modifie/", views.MotDePasseModifieView.as_view(), name="password_reset_complete"),
    # gestion des utilisateurs (administrateur)
    path("utilisateurs/", views.UtilisateurListView.as_view(), name="utilisateur_liste"),
    path("utilisateurs/nouveau/", views.UtilisateurCreateView.as_view(), name="utilisateur_creer"),
    path("utilisateurs/<int:pk>/", views.UtilisateurDetailView.as_view(), name="utilisateur_detail"),
    path("utilisateurs/<int:pk>/historique/", views.UtilisateurHistoriqueView.as_view(),
         name="utilisateur_historique"),
    path("utilisateurs/<int:pk>/panneau/", views.UtilisateurPanneauView.as_view(), name="utilisateur_panneau"),
    path("utilisateurs/<int:pk>/modifier/", views.UtilisateurUpdateView.as_view(), name="utilisateur_modifier"),
    path("utilisateurs/<int:pk>/desactiver/", views.UtilisateurStatutView.as_view(activer=False),
         name="utilisateur_desactiver"),
    path("utilisateurs/<int:pk>/reactiver/", views.UtilisateurStatutView.as_view(activer=True),
         name="utilisateur_reactiver"),
    path("utilisateurs/<int:pk>/supprimer/", views.UtilisateurDeleteView.as_view(), name="utilisateur_supprimer"),
    path("utilisateurs/<int:pk>/renvoyer-invitation/", views.RenvoyerInvitationCompteView.as_view(),
         name="utilisateur_renvoyer_invitation"),
    path("utilisateurs/<int:pk>/lien-reinitialisation/", views.LienReinitialisationView.as_view(),
         name="utilisateur_lien_reinitialisation"),
    # Tâche 16 : invitation d'un client (chargé de clientèle) et clés d'accès (Face ID, WebAuthn)
    path("clients/inviter/", views.InviterClientView.as_view(), name="inviter_client"),
    path("utilisateurs/<int:pk>/revoquer-cles/", views.RevoquerClesView.as_view(), name="utilisateur_revoquer_cles"),
    path("cles-acces/enregistrement/options/", cles_acces.options_enregistrement, name="cle_options_enregistrement"),
    path("cles-acces/enregistrement/verifier/", cles_acces.verifier_enregistrement, name="cle_verifier_enregistrement"),
    path("cles-acces/connexion/options/", cles_acces.options_connexion, name="cle_options_connexion"),
    path("cles-acces/connexion/verifier/", cles_acces.verifier_connexion, name="cle_verifier_connexion"),
    path("cles-acces/<int:pk>/renommer/", cles_acces.renommer, name="cle_renommer"),
    path("cles-acces/<int:pk>/retirer/", cles_acces.retirer, name="cle_retirer"),
]
