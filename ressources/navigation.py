
from core.navigation import Lien, Module
from core.permissions import peut_organiser

MODULE = Module(
    cle="ressources",
    label="Ressources",
    url_name="ressources:liste",
    icone="ressources",
    acces=peut_organiser,
    namespace="ressources",
    description="Gérez le matériel, les disponibilités et les affectations.",
    sous_liens=(
        Lien(
            "Liste des ressources",
            "ressources:liste",
            ("liste", "detail", "modifier", "supprimer")
        ),
        Lien(
            "Nouvelle ressource",
            "ressources:creer",
            ("creer",)
        ),
        Lien(
            "Disponibilités",
            "ressources:disponibilites",
            ("disponibilites",)
        ),
        Lien(
            "Conflits",
            "ressources:conflits",
            ("conflits",)
        ),
        Lien(
            "Affectation automatique",
            "ressources:auto_affectation",
            ("auto_affectation",)
        ),
        Lien(
            "Calendrier d'occupation",
            "ressources:calendrier",
            ("calendrier", "calendrier_ressource")
        ),
        Lien(
            "Scanner un lot",
            "ressources:scanner",
            ("scanner", "lot", "lot_etiquette")
        ),
        Lien(
            "Inventaire physique",
            "ressources:inventaire",
            ("inventaire", "inventaire_compter")
        ),
    ),
)
