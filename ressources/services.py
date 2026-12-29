"""Métiers avancés du module Ressources : disponibilités, conflits, affectation automatique."""
from collections import defaultdict

from django.utils import timezone

from .models import AffectationRessource, Etat, Ressource


# ---------------------------------------------------------------- disponibilités
def disponibilites(debut, fin, categorie=""):
    """Pour chaque ressource : quantité affectée et disponible sur la période [debut, fin]."""
    ressources = Ressource.objects.all()
    if categorie:
        ressources = ressources.filter(categorie=categorie)
    lignes = []
    for r in ressources:
        affectee = r.quantite_affectee(debut, fin)
        utilisable = r.etat == Etat.BON
        disponible = max(r.quantite_totale - affectee, 0) if utilisable else 0
        lignes.append(
            {"ressource": r, "affectee": affectee, "disponible": disponible, "utilisable": utilisable}
        )
    return lignes


def alternatives(ressource, quantite, debut, fin):
    """Autres ressources de la même catégorie qui ont assez de stock sur la période."""
    resultat = []
    autres = Ressource.objects.filter(categorie=ressource.categorie, etat=Etat.BON).exclude(
        pk=ressource.pk
    )
    for autre in autres:
        dispo = autre.quantite_disponible(debut, fin)
        if dispo >= quantite:
            resultat.append((autre, dispo))
    return resultat


# ---------------------------------------------------------------- détection des conflits
def _solutions_quantite(ressource, concernees, manque):
    debut = min(b.evenement.date_debut for b in concernees)
    fin = max(b.evenement.date_fin for b in concernees)
    solutions = [f"Réduire de {manque} unité(s) l'une des affectations ci-dessous."]
    for autre, dispo in alternatives(ressource, manque, debut, fin):
        solutions.append(f"Reporter {manque} unité(s) sur « {autre.nom} » ({dispo} disponibles).")
    solutions.append(f"Louer {manque} unité(s) chez un fournisseur externe.")
    return solutions


def _solutions_etat(ressource, affectations):
    solutions = ["Réparer la ressource et la remettre en bon état."]
    for a in affectations:
        alts = alternatives(ressource, a.quantite, a.evenement.date_debut, a.evenement.date_fin)
        if alts:
            autre, dispo = alts[0]
            solutions.append(f"Pour « {a.evenement} » : utiliser « {autre.nom} » ({dispo} disponibles).")
        else:
            solutions.append(
                f"Pour « {a.evenement} » : louer {a.quantite} unité(s) chez un fournisseur externe."
            )
    return solutions


def detecter_conflits():
    """Conflits sur les affectations en cours ou à venir.

    Ils apparaissent après coup : date d'événement modifiée, ressource passée « à réparer »…
    Deux types : 'quantite' (plus demandé que le stock) et 'etat' (ressource inutilisable).
    """
    affectations = (
        AffectationRessource.objects.filter(evenement__date_fin__gte=timezone.now())
        .exclude(evenement__statut="ANNULE")
        .select_related("ressource", "evenement")
    )

    par_ressource = defaultdict(list)
    for a in affectations:
        par_ressource[a.ressource_id].append(a)

    conflits = []
    for liste in par_ressource.values():
        ressource = liste[0].ressource

        if ressource.etat != Etat.BON:
            conflits.append(
                {
                    "type": "etat",
                    "ressource": ressource,
                    "affectations": liste,
                    "titre": f"« {ressource.nom} » est « {ressource.get_etat_display()} » "
                    "mais reste affectée à des événements.",
                    "solutions": _solutions_etat(ressource, liste),
                }
            )

        deja_vus = set()
        for a in liste:
            instant = a.evenement.date_debut
            concernees = [
                b for b in liste if b.evenement.date_debut <= instant < b.evenement.date_fin
            ]
            total = sum(b.quantite for b in concernees)
            cle = frozenset(b.pk for b in concernees)
            if total > ressource.quantite_totale and cle not in deja_vus:
                deja_vus.add(cle)
                manque = total - ressource.quantite_totale
                conflits.append(
                    {
                        "type": "quantite",
                        "ressource": ressource,
                        "affectations": concernees,
                        "manque": manque,
                        "titre": f"« {ressource.nom} » : {total} unités demandées en même temps, "
                        f"{ressource.quantite_totale} en stock (il en manque {manque}).",
                        "solutions": _solutions_quantite(ressource, concernees, manque),
                    }
                )
    return conflits


# ---------------------------------------------------------------- affectation automatique
def proposer_plan(evenement, categorie, quantite):
    """Propose comment couvrir `quantite` unités d'une catégorie pour un événement.

    Stratégie :
      1. si une seule ressource suffit, on prend celle dont le stock libre est le plus juste
         (on garde les gros stocks pour les gros besoins) ;
      2. sinon, on répartit sur plusieurs ressources, en commençant par les plus fournies.
    Retourne (lignes, manque) : lignes = [{ressource, quantite, disponible}], manque = unités non couvertes.
    """
    candidats = []
    for r in Ressource.objects.filter(categorie=categorie, etat=Etat.BON):
        if AffectationRessource.objects.filter(ressource=r, evenement=evenement).exists():
            continue
        dispo = r.quantite_disponible(evenement.date_debut, evenement.date_fin)
        if dispo > 0:
            candidats.append((r, dispo))

    suffisants = [c for c in candidats if c[1] >= quantite]
    if suffisants:
        r, dispo = min(suffisants, key=lambda c: c[1])
        return [{"ressource": r, "quantite": quantite, "disponible": dispo}], 0

    lignes = []
    restant = quantite
    for r, dispo in sorted(candidats, key=lambda c: -c[1]):
        if restant <= 0:
            break
        prise = min(dispo, restant)
        lignes.append({"ressource": r, "quantite": prise, "disponible": dispo})
        restant -= prise
    return lignes, max(restant, 0)
