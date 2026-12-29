from django.urls import reverse


def completude_fiche(fiche):
    """Six critères de même poids, calculés à partir des données de l'espace prestataire."""
    offres = list(fiche.offres.select_related("tarif"))
    points = (
        ("Coordonnées", bool(fiche.email.strip() and fiche.telephone.strip()), "ma_fiche_modifier"),
        ("Au moins un service actif", any(offre.actif for offre in offres), "espace_services"),
        ("Photo de couverture", bool(fiche.photo), "ma_fiche_modifier"),
        ("Description d’un service", any(offre.description.strip() for offre in offres), "espace_services"),
        ("Au moins un tarif", any(offre.tarif_existant is not None for offre in offres), "espace_tarifs"),
        ("Disponibilités renseignées", fiche.indisponibilites.exists(), "espace_disponibilites"),
    )
    return {
        "checklist": [
            {"libelle": libelle, "complet": complet, "url": reverse(f"prestataires:{route}")}
            for libelle, complet, route in points
        ],
        "pourcentage": round(100 * sum(complet for _, complet, _ in points) / len(points)),
    }
