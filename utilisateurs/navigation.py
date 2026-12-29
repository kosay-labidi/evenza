"""Module « Utilisateurs » dans la barre latérale (fichier propre à la gestion des utilisateurs).

La page « Mon profil » relève de l'espace personnel : voir ``core.navigation.ESPACE_PERSONNEL``.
Tâche 22 : l'accès suit le droit « utilisateurs.voir » (core.permissions.a_droit), la page « Rôles et droits » le droit
« utilisateurs.gerer_droits ».
"""
from core.navigation import Lien, Module
from core.permissions import (acces_documents_legaux, acces_gestion_utilisateurs, acces_roles_droits,
                              acces_statistiques)

MODULE = Module(
    cle="utilisateurs",
    label="Utilisateurs",
    url_name="utilisateurs:utilisateur_liste",
    icone="utilisateurs",
    acces=acces_gestion_utilisateurs,
    namespace="utilisateurs",
    description="Comptes, rôles et accès de toute la plateforme.",
    sous_liens=(
        Lien("Comptes", "utilisateurs:utilisateur_liste",
             ("utilisateur_liste", "utilisateur_creer", "utilisateur_detail", "utilisateur_historique",
              "utilisateur_modifier", "utilisateur_desactiver", "utilisateur_reactiver", "utilisateur_supprimer",
              "utilisateur_droit_accorder", "utilisateur_droit_retirer", "utilisateur_actions_groupees",
              "utilisateur_import")),
        Lien("Statistiques", "utilisateurs:statistiques", ("statistiques",), acces=acces_statistiques),
        Lien("Rôles et droits", "utilisateurs:roles_droits", ("roles_droits", "roles_droits_reinitialiser"),
             acces=acces_roles_droits),
        Lien("Documents légaux", "utilisateurs:documents_legaux", ("documents_legaux",), acces=acces_documents_legaux),
    ),
)
