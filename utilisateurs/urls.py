from django.contrib.auth.views import LogoutView
from django.urls import path

from . import (actions_groupees, carte_membre, consentements_vues, consultation_vues, statistiques_vues, cles_acces, double_auth, droits_vues, export_donnees, google, lien_magique, sessions_actives,
               views)

app_name = "utilisateurs"
urlpatterns = [
    path("connexion/", views.ConnexionView.as_view(), name="login"),
    path("connexion/apercu/", views.apercu_photo, name="apercu_photo"),
    # Tâche 17 : double authentification (code à 6 chiffres par e-mail)
    path("connexion/verification/", double_auth.VerificationDeuxEtapesView.as_view(), name="verification_deux_etapes"),
    path("connexion/renforcer/", double_auth.RenforcerConnexionView.as_view(), name="renforcer_connexion"),
    path("profil/double-authentification/activer/", double_auth.activer, name="double_auth_activer"),
    path("profil/double-authentification/confirmer/", double_auth.ConfirmerActivationView.as_view(),
         name="double_auth_confirmer"),
    path("profil/double-authentification/desactiver/", double_auth.DesactiverView.as_view(),
         name="double_auth_desactiver"),
    # Tâche 17 : connexion par lien magique
    path("connexion/lien/", lien_magique.DemanderLienView.as_view(), name="lien_demander"),
    path("connexion/lien/<str:jeton>/", lien_magique.OuvrirLienView.as_view(), name="lien_ouvrir"),
    # Tâche 17 : télécharger mes données
    path("profil/mes-donnees/telecharger/", export_donnees.telecharger, name="donnees_telecharger"),
    path("profil/mes-donnees/face-id/options/", export_donnees.options_face_id, name="donnees_face_id_options"),
    path("profil/mes-donnees/face-id/verifier/", export_donnees.verifier_face_id, name="donnees_face_id_verifier"),
    # Tâche 17 : compte Google (l'association passe par /accounts/google/login/?process=connect)
    path("profil/google/dissocier/", google.dissocier, name="google_dissocier"),
    # Tâche 19 : carte de membre 3D
    path("profil/carte/", carte_membre.CarteView.as_view(), name="carte_membre"),
    path("carte/verifier/<str:jeton>/", carte_membre.VerifierCarteView.as_view(), name="carte_verifier"),
    # Tâche 17 : sessions actives
    path("profil/sessions/<int:pk>/fermer/", sessions_actives.fermer, name="session_fermer"),
    path("profil/sessions/fermer-les-autres/", sessions_actives.fermer_autres, name="sessions_fermer_autres"),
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
    # Tâche 27 : « Voir en tant que »
    path("utilisateurs/<int:pk>/voir-en-tant-que/", consultation_vues.ConsultationDebutView.as_view(),
         name="consultation_debut"),
    path("consultation/fin/", consultation_vues.ConsultationFinView.as_view(), name="consultation_fin"),
    # Tâche 26 : documents légaux et consentements
    path("conditions-utilisation/", consentements_vues.DocumentPublicView.as_view(type_document="CGU"),
         name="conditions_utilisation"),
    path("confidentialite/", consentements_vues.DocumentPublicView.as_view(type_document="CONFIDENTIALITE"),
         name="confidentialite"),
    path("conditions/mise-a-jour/", consentements_vues.ConditionsMajView.as_view(), name="conditions_maj"),
    path("utilisateurs/documents-legaux/", consentements_vues.DocumentsLegauxView.as_view(), name="documents_legaux"),
    # Tâche 24 : statistiques
    path("utilisateurs/statistiques/", statistiques_vues.StatistiquesView.as_view(), name="statistiques"),
    # Tâche 23 : actions groupées, export et import CSV
    path("utilisateurs/actions-groupees/", actions_groupees.ActionsGroupeesView.as_view(),
         name="utilisateur_actions_groupees"),
    path("utilisateurs/exporter/", actions_groupees.ExportView.as_view(), name="utilisateur_export"),
    path("utilisateurs/importer/", actions_groupees.ImportView.as_view(), name="utilisateur_import"),
    path("utilisateurs/importer/modele.csv", actions_groupees.ModeleImportView.as_view(),
         name="utilisateur_import_modele"),
    # Tâche 22 : droits fins (matrice des rôles, droits individuels)
    path("utilisateurs/roles-et-droits/", droits_vues.RolesDroitsView.as_view(), name="roles_droits"),
    path("utilisateurs/roles-et-droits/retablir/", droits_vues.RolesDroitsReinitialiserView.as_view(),
         name="roles_droits_reinitialiser"),
    path("utilisateurs/<int:pk>/droits/accorder/", droits_vues.AccorderDroitView.as_view(),
         name="utilisateur_droit_accorder"),
    path("utilisateurs/<int:pk>/droits/<int:accord>/retirer/", droits_vues.RetirerDroitView.as_view(),
         name="utilisateur_droit_retirer"),
    # Tâche 16 : clés d'accès (Face ID, WebAuthn)
    path("utilisateurs/<int:pk>/revoquer-cles/", views.RevoquerClesView.as_view(), name="utilisateur_revoquer_cles"),
    path("cles-acces/enregistrement/options/", cles_acces.options_enregistrement, name="cle_options_enregistrement"),
    path("cles-acces/enregistrement/verifier/", cles_acces.verifier_enregistrement, name="cle_verifier_enregistrement"),
    path("cles-acces/connexion/options/", cles_acces.options_connexion, name="cle_options_connexion"),
    path("cles-acces/connexion/verifier/", cles_acces.verifier_connexion, name="cle_verifier_connexion"),
    path("cles-acces/<int:pk>/renommer/", cles_acces.renommer, name="cle_renommer"),
    path("cles-acces/<int:pk>/retirer/", cles_acces.retirer, name="cle_retirer"),
]
