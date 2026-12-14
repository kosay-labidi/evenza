"""Score de « matching » entre un événement et les prestataires (vue Carte et tri « Meilleur match »).

score sur 100 = 35 % distance (1 - d / rayon) + 30 % disponibilité à la date (statuts_pour : libre 1,
option 0,5, complet 0) + 20 % budget (prix pour l'événement ≤ budget : 1, sinon décroît) + 15 % note moyenne.
Sans budget (ou sans prix), le critère est ignoré et les poids restants sont redistribués. Sans avis : note
neutre (0,5). Hors rayon ou complet : score plafonné à 35.
"""
from collections import defaultdict

from django.db.models import Q

from . import espace, geo, vitrine
from .models import (BudgetEvenement, Formule, Prestataire, PrestataireMasque, PrestataireService, Service)

POIDS = {"distance": 35, "dispo": 30, "budget": 20, "note": 15}
DISPO = {"libre": 1.0, "option": 0.5, "complet": 0.0}
PLAFOND = 35
NOTE_NEUTRE = 0.5
DISTANCE_INCONNUE = 0.5
RAYON_MIN, RAYON_MAX = 10, 250


def km(d):
    return f"{d:.0f}" if d >= 10 else f"{d:.1f}".replace(".", ",")


def score_match(distance_km, rayon_km, statut, prix=None, budget=None, note=None, jour=""):
    """Score (0 à 100) et raisons. Fonction pure : aucune requête.

    distance_km : None si la position est inconnue ; statut : libre / option / complet ; prix, budget : DT ou
    None ; note : moyenne sur 5 ou None ; jour : « sam. 19 déc. » pour les raisons."""
    rayon = max(float(rayon_km or RAYON_MIN), 1.0)
    c = {"distance": DISTANCE_INCONNUE if distance_km is None else max(0.0, 1 - distance_km / rayon),
         "dispo": DISPO.get(statut, 1.0),
         "note": NOTE_NEUTRE if note is None else max(0.0, min(1.0, float(note) / 5))}
    if budget and prix is not None:
        prix, budget = float(prix), float(budget)
        c["budget"] = 1.0 if prix <= budget else max(0.0, 1 - (prix - budget) / budget)
    total = sum(POIDS[k] * v for k, v in c.items()) / sum(POIDS[k] for k in c) * 100
    hors = distance_km is not None and distance_km > rayon
    complet = statut == "complet"
    if hors or complet:
        total = min(total, PLAFOND)

    raisons = []
    if distance_km is None:
        raisons.append({"texte": "position inconnue", "ton": "neutre"})
    else:
        raisons.append({"texte": f"à {km(distance_km)} km" + (" · hors rayon" if hors else ""),
                        "ton": "moins" if hors else "plus"})
    libelle = {"libre": "libre", "option": "en option", "complet": "complet"}.get(statut, "libre")
    raisons.append({"texte": f"{libelle} le {jour}".strip() if jour else libelle,
                    "ton": {"libre": "plus", "option": "neutre"}.get(statut, "moins")})
    if "budget" in c:
        dedans = c["budget"] == 1.0
        raisons.append({"texte": "dans ton budget" if dedans else "au-dessus du budget",
                        "ton": "plus" if dedans else "moins"})
    if note is not None:
        raisons.append({"texte": f"★ {float(note):.1f}".replace(".", ","), "ton": "plus" if note >= 4 else "neutre"})
    else:
        raisons.append({"texte": "nouveau", "ton": "neutre"})
    return {"score": int(round(total)), "hors_rayon": hors, "complet": complet, "composantes": c,
            "raisons": raisons}


def lire_float(valeur, defaut=None, mini=None, maxi=None):
    try:
        x = float(str(valeur).replace(",", "."))
    except (TypeError, ValueError):
        return defaut
    if x != x or x in (float("inf"), float("-inf")):
        return defaut
    if mini is not None:
        x = max(mini, x)
    if maxi is not None:
        x = min(maxi, x)
    return x


def offres_filtrees(user, service="", q="", favoris=None):
    """Offres actives des prestataires approuvés, non masqués, filtrées comme la liste."""
    qs = (PrestataireService.objects.filter(actif=True, prestataire__statut_validation=Prestataire.Validation.APPROUVE)
          .exclude(prestataire_id__in=PrestataireMasque.objects.filter(organisateur=user).values("prestataire_id"))
          .select_related("prestataire", "service", "tarif"))
    if service in Service.Type.values:
        qs = qs.filter(service__type=service)
    if q:
        types = [code for code, libelle in Service.Type.choices if q.lower() in libelle.lower()]
        qs = qs.filter(Q(prestataire__nom__icontains=q) | Q(prestataire__ville__icontains=q)
                       | Q(prestataire__email__icontains=q) | Q(service__type__in=types))
    if favoris is not None:
        qs = qs.filter(prestataire_id__in=favoris)
    return qs


def calculer(evenement, user, lat, lng, rayon, service="", budget=None, q="", favoris=None):
    """Prestataires classés par score (le meilleur d'abord). Nombre de requêtes constant."""
    from . import suivi
    offres = list(offres_filtrees(user, service, q, favoris))
    if not offres:
        return []
    pids = {o.prestataire_id for o in offres}
    formules = defaultdict(list)
    for f in Formule.objects.filter(prestataire_id__in=pids).order_by("ordre", "pk"):
        formules[(f.prestataire_id, f.service_id)].append(f)
    # par prestataire : l'offre la moins chère (dans le service demandé, le cas échéant)
    meilleures = {}
    for o in offres:
        prix = suivi.prix_offre(o, formules[(o.prestataire_id, o.service_id)], evenement)
        actuel = meilleures.get(o.prestataire_id)
        if actuel is None or (prix is not None and (actuel[1] is None or prix < actuel[1])):
            meilleures[o.prestataire_id] = (o, prix)
    statuts = vitrine.statuts_pour(evenement, pids)
    notes = {p.pk: p.note_moyenne for p in espace.avec_stats_avis(Prestataire.objects.filter(pk__in=pids).only("pk"))}
    jour = vitrine.date_courte(evenement.date_debut)
    centre = (lat, lng)
    items = []
    for pid, (o, prix) in meilleures.items():
        p = o.prestataire
        pos = geo.position_prestataire(p)
        d = geo.haversine(centre, pos) if pos else None
        s = score_match(d, rayon, statuts.get(pid, "libre"), prix, budget, notes.get(pid), jour)
        items.append({
            "id": pid, "nom": p.nom, "service": o.service.get_type_display(), "service_type": o.service.type,
            "ville": p.ville or "", "lat": pos[0] if pos else None, "lng": pos[1] if pos else None,
            "distance": round(d, 1) if d is not None else None, "statut": statuts.get(pid, "libre"),
            "score": s["score"], "pale": s["hors_rayon"] or s["complet"], "raisons": s["raisons"],
            "prix": float(prix) if prix is not None else None,
            "photo": p.photo.url if p.photo else "", "initiales": p.initiales,
        })
    items.sort(key=lambda i: (-i["score"], i["distance"] if i["distance"] is not None else 1e9, i["nom"].lower()))
    return items


def budget_par_defaut(evenement):
    b = BudgetEvenement.objects.filter(evenement=evenement).values_list("montant_max", flat=True).first()
    return float(b) if b is not None else None


def scores_pour_liste(evenement, user):
    """{prestataire_id: score} pour le tri « Meilleur match » de la grille (lieu et rayon de l'événement)."""
    if evenement is None:
        return {}
    pos = geo.position_evenement(evenement)
    return {i["id"]: i["score"] for i in calculer(evenement, user, pos["lat"], pos["lng"], pos["rayon"],
                                                  budget=budget_par_defaut(evenement))}

