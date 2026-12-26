"""Vues IA du module Ressources : description, recherche intelligente, conseil conflit."""
import json

from django.http import JsonResponse
from django.views.decorators.http import require_POST, require_GET

from .models import AffectationRessource, Categorie, Etat, Ressource
from . import services_ia


def _json_err(msg, status=400):
    return JsonResponse({"error": msg}, status=status)


@require_POST
def generer_description(request):
    """POST {nom, categorie} → {description: '...'}"""
    nom = request.POST.get("nom", "").strip()
    categorie_val = request.POST.get("categorie", "").strip()
    if not nom:
        return _json_err("nom requis")
    # Convertit la valeur interne en libellé lisible
    categorie_display = dict(Categorie.choices).get(categorie_val, categorie_val)
    try:
        description = services_ia.generer_description(nom, categorie_display)
        return JsonResponse({"description": description})
    except services_ia.IaIndisponible:
        return _json_err("Service IA non configuré (GROQ_API_KEY_RESSOURCES manquant).", status=503)
    except services_ia.IaErreur:
        return _json_err("Le service IA a rencontré une erreur. Réessayez.", status=502)


@require_GET
def recherche_intelligente(request):
    """GET ?q=... → {ids: [...], indisponible: bool}"""
    question = request.GET.get("q", "").strip()
    if not question:
        return _json_err("q requis")

    ressources = Ressource.objects.all()
    candidats = [
        {
            "id": r.pk,
            "nom": r.nom,
            "categorie": r.get_categorie_display(),
            "description": r.description[:300] if r.description else "",
        }
        for r in ressources
    ]

    try:
        ids = services_ia.recherche_intelligente(question, candidats)
        return JsonResponse({"ids": ids, "indisponible": False})
    except services_ia.IaIndisponible:
        return JsonResponse({"ids": [], "indisponible": True})
    except services_ia.IaErreur:
        return _json_err("Erreur IA lors de la recherche.", status=502)


@require_POST
def conseiller_conflit(request):
    """POST {ressource_pk, affectation_pks: [...], type} → {conseil: '...'}"""
    try:
        body = json.loads(request.body)
    except (json.JSONDecodeError, ValueError):
        return _json_err("Corps JSON invalide")

    ressource_pk = body.get("ressource_pk")
    aff_pks = body.get("affectation_pks", [])
    type_conflit = body.get("type", "")

    if not ressource_pk or not aff_pks:
        return _json_err("ressource_pk et affectation_pks requis")

    try:
        ressource = Ressource.objects.get(pk=ressource_pk)
    except Ressource.DoesNotExist:
        return _json_err("Ressource introuvable", status=404)

    affectations = AffectationRessource.objects.filter(
        pk__in=aff_pks
    ).select_related("evenement")

    evenements_data = [
        {
            "titre": a.evenement.titre,
            "debut": a.evenement.date_debut.strftime("%d/%m/%Y %H:%M"),
            "fin": a.evenement.date_fin.strftime("%d/%m/%Y %H:%M"),
            "quantite_demandee": a.quantite,
        }
        for a in affectations
    ]

    total_demande = sum(a.quantite for a in affectations)
    conflit_data = {
        "type": type_conflit,
        "ressource_nom": ressource.nom,
        "ressource_categorie": ressource.get_categorie_display(),
        "etat_ressource": ressource.get_etat_display(),
        "quantite_totale_en_stock": ressource.quantite_totale,
        "total_demande": total_demande,
        "manque": max(total_demande - ressource.quantite_totale, 0) if type_conflit == "quantite" else 0,
        "evenements": evenements_data,
    }

    try:
        conseil = services_ia.conseiller_conflit(conflit_data)
        return JsonResponse({"conseil": conseil})
    except services_ia.IaIndisponible:
        return _json_err("Service IA non configuré (GROQ_API_KEY_RESSOURCES manquant).", status=503)
    except services_ia.IaErreur:
        return _json_err("Le service IA a rencontré une erreur. Réessayez.", status=502)
