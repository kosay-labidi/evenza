"""Module « Événements » dans la barre latérale (fichier propre à la gestion des événements),
et page personnelle du client (« Mes demandes »)."""
from core.navigation import Lien, Module
from core.permissions import est_client, est_commercial, peut_organiser

MODULE = Module(
    cle="evenements",
    label="Événements",
    url_name="evenements:mes_evenements",
    icone="evenements",
    acces=peut_organiser,
    namespace="evenements",
    description="Créez, publiez et pilotez vos événements et leurs lieux.",
    sous_liens=(
        Lien("Mes événements", "evenements:mes_evenements", ("mes_evenements", "modifier", "supprimer")),
        Lien("Nouvel événement", "evenements:creer", ("creer",)),
        Lien("Lieux", "evenements:lieux", ("lieux", "lieu_creer")),
        Lien("Demandes clients", "evenements:demandes_agence", ("demandes_agence", "demande_creer_evenement")),
    ),
)

# Espace personnel du client. Lien affiché au client seulement (l'admin garde l'accès aux pages, pour la
# supervision, via ClientRequiredMixin, sans encombrer son menu).
ESPACE = (
    Module("demandes", "Mes demandes", "evenements:mes_demandes", "evenements", est_client, namespace="evenements",
           urls_actives=("mes_demandes", "demande_creer", "demande_detail", "suivi")),
    # Tâche 16 : le chargé de clientèle traite les demandes sans avoir le module Événements.
    Module("demandes_clients", "Demandes clients", "evenements:demandes_agence", "demandes", est_commercial,
           namespace="evenements", urls_actives=("demandes_agence",)),
)
