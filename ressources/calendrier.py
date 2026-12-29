"""Calendrier d'occupation et date de rupture d'une ressource.

Règles (sans IA, uniquement des calculs sur les affectations existantes) :
  - pour chaque jour, « affectée » = quantité maximale utilisée EN MÊME TEMPS ce jour-là ;
  - restant = capacité utilisable - affectée ;
  - date de rupture = premier jour où restant <= 0 (0 : stock épuisé, < 0 : stock dépassé).
"""
from datetime import datetime, time, timedelta

from django.utils import timezone

from .models import Etat

SEUIL_CHARGE = 0.5  # à partir de 50 % d'occupation, le jour passe en « chargé »


def _debut_du_jour(jour):
    return timezone.make_aware(datetime.combine(jour, time.min))


def _affectations_actives(ressource):
    """Affectations qui immobilisent du matériel (événements annulés ignorés)."""
    methode = getattr(ressource, "_affectations_actives", None)
    if methode:
        return methode()
    return ressource.affectations.exclude(evenement__statut="ANNULE")


def capacite(ressource):
    """Unités utilisables : 0 si la ressource n'est pas en bon état."""
    if ressource.etat != Etat.BON:
        return 0
    return getattr(ressource, "quantite_utilisable", ressource.quantite_totale)


def affectations_periode(ressource, debut, nb_jours):
    fenetre_debut = _debut_du_jour(debut)
    fenetre_fin = _debut_du_jour(debut + timedelta(days=nb_jours))
    return list(
        _affectations_actives(ressource)
        .filter(evenement__date_debut__lt=fenetre_fin, evenement__date_fin__gt=fenetre_debut)
        .select_related("evenement")
        .order_by("evenement__date_debut")
    )


def _pic(affectations, d0, d1):
    """Quantité maximale utilisée au même instant entre d0 et d1."""
    pic = 0
    for a in affectations:
        instant = max(a.evenement.date_debut, d0)
        total = sum(
            b.quantite
            for b in affectations
            if max(b.evenement.date_debut, d0) <= instant < min(b.evenement.date_fin, d1)
        )
        pic = max(pic, total)
    return pic


def _niveau(pic, cap):
    if cap == 0:
        return "indisponible"
    if pic > cap:
        return "sur"
    if pic == cap:
        return "plein"
    if pic / cap >= SEUIL_CHARGE:
        return "charge"
    return "libre"


def occupation(ressource, debut, nb_jours):
    """Liste de dicts, un par jour : date, affectee, restant, taux, niveau, evenements, tooltip."""
    cap = capacite(ressource)
    affectations = affectations_periode(ressource, debut, nb_jours)
    jours = []
    for i in range(nb_jours):
        jour = debut + timedelta(days=i)
        d0 = _debut_du_jour(jour)
        d1 = _debut_du_jour(jour + timedelta(days=1))
        du_jour = [a for a in affectations if a.evenement.date_debut < d1 and a.evenement.date_fin > d0]
        pic = _pic(du_jour, d0, d1)
        restant = cap - pic
        titres = []
        for a in du_jour:
            if a.evenement.titre not in titres:
                titres.append(a.evenement.titre)
        if cap == 0:
            tooltip = f"{jour:%d/%m/%Y} — ressource non utilisable"
        else:
            tooltip = f"{jour:%d/%m/%Y} — {pic} affectée(s), {restant} restante(s)"
        if titres:
            tooltip += " — " + ", ".join(titres)
        jours.append(
            {
                "date": jour,
                "affectee": pic,
                "restant": restant,
                "taux": round(pic * 100 / cap) if cap else None,
                "niveau": _niveau(pic, cap),
                "evenements": titres,
                "tooltip": tooltip,
            }
        )
    return jours


def synthese(jours, cap):
    """Chiffres clés : date de rupture, restant minimum, taux moyen…"""
    rupture = None
    if cap > 0:
        rupture = next((j for j in jours if j["restant"] <= 0), None)
    minimum = min(jours, key=lambda j: j["restant"]) if jours else None
    taux = [j["taux"] for j in jours if j["taux"] is not None]
    return {
        "capacite": cap,
        "utilisable": cap > 0,
        "rupture": rupture,
        "rupture_type": None if rupture is None else ("conflit" if rupture["restant"] < 0 else "epuise"),
        "restant_min": minimum,
        "taux_moyen": round(sum(taux) / len(taux)) if taux else None,
        "jours_pleins": sum(1 for j in jours if cap > 0 and j["restant"] <= 0),
        "jours_libres": sum(1 for j in jours if j["affectee"] == 0),
    }


def semaines(jours):
    """Découpe en semaines (lundi → dimanche) pour l'affichage en grille ; None = case vide."""
    if not jours:
        return []
    cases = [None] * jours[0]["date"].weekday() + list(jours)
    while len(cases) % 7:
        cases.append(None)
    return [cases[i : i + 7] for i in range(0, len(cases), 7)]


def apercu_global(ressources, debut, nb_jours):
    """Une ligne par ressource ; les ressources qui arrivent le plus tôt en rupture passent en premier."""
    lignes = []
    for r in ressources:
        jours = occupation(r, debut, nb_jours)
        lignes.append({"ressource": r, "jours": jours, "synthese": synthese(jours, capacite(r))})
    lignes.sort(
        key=lambda l: (
            l["synthese"]["rupture"] is None,
            l["synthese"]["rupture"]["date"] if l["synthese"]["rupture"] else debut,
            l["ressource"].nom,
        )
    )
    return lignes
