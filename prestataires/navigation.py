"""Module « Prestataires » dans la barre latérale (fichier propre à la gestion des prestataires),
et pages personnelles du compte prestataire (« Mes réservations », « Ma fiche »)."""
from core.navigation import Module
from core.permissions import est_commercial, est_prestataire, peut_organiser

MODULE = Module(
    cle="prestataires",
    label="Prestataires",
    url_name="prestataires:liste",
    icone="prestataires",
    acces=peut_organiser,
    namespace="prestataires",
    description="Traiteurs, son, lumière, photo : vos partenaires et leurs réservations.",
)

# Espace personnel du prestataire. Liens affichés au prestataire seulement (l'admin garde l'accès aux pages,
# pour la supervision, via PrestataireRequiredMixin, sans encombrer son menu).
ESPACE = (
    Module("mes_reservations", "Mes réservations", "prestataires:mes_reservations", "prestataires", est_prestataire,
           namespace="prestataires", urls_actives=("mes_reservations",)),
    Module("ma_fiche", "Ma fiche", "prestataires:ma_fiche", "fiche", est_prestataire,
           namespace="prestataires", urls_actives=("ma_fiche", "ma_fiche_modifier", "ma_fiche_creer")),
    # Tâche 16 : catalogue en lecture seule pour le chargé de clientèle.
    Module("catalogue_prestataires", "Catalogue prestataires", "prestataires:catalogue", "prestataires",
           est_commercial, namespace="prestataires", urls_actives=("catalogue",)),
)
