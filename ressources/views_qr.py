"""QR code des lots : un lot = une affectation (une quantité de matériel pour un événement)."""
from io import BytesIO

import qrcode
import qrcode.image.svg
from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .models import AffectationRessource, Etat, Ressource


def _lot(code):
    return get_object_or_404(
        AffectationRessource.objects.select_related("ressource", "evenement"), code_qr=code
    )


def image_qr(request, code):
    """L'image du QR : elle contient l'adresse de la page de scan du lot."""
    _lot(code)
    url = request.build_absolute_uri(reverse("ressources:lot", args=[code]))
    tampon = BytesIO()
    qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, box_size=12).save(tampon)
    return HttpResponse(tampon.getvalue(), content_type="image/svg+xml")


def etiquette(request, code):
    return render(request, "ressources/lot_etiquette.html", {"lot": _lot(code)})


def scanner(request):
    return render(request, "ressources/scanner.html")


def enregistrer_sortie(lot):
    """Retourne un message d'erreur, ou None si la sortie est enregistrée."""
    with transaction.atomic():
        # verrou : deux scans simultanés ne doivent pas sortir deux fois le même stock
        ressource = Ressource.objects.select_for_update().get(pk=lot.ressource_id)
        lot.refresh_from_db()
        if lot.sorti_le:
            return "Ce lot est déjà sorti."
        if ressource.etat != Etat.BON:
            return "Sortie refusée : ressource en maintenance."
        if lot.evenement.statut == "ANNULE":
            return "Sortie refusée : l'événement est annulé."
        if lot.quantite > ressource.stock_theorique:
            return (
                f"Sortie refusée : {lot.quantite} unités demandées, "
                f"{max(ressource.stock_theorique, 0)} au dépôt."
            )
        lot.sorti_le = timezone.now()
        lot.save(update_fields=["sorti_le"])
    return None


def enregistrer_retour(lot, quantite):
    """Retourne un message d'erreur, ou None si le retour est enregistré."""
    with transaction.atomic():
        ressource = Ressource.objects.select_for_update().get(pk=lot.ressource_id)
        lot.refresh_from_db()
        if not lot.sorti_le:
            return "Ce lot n'est pas encore sorti."
        if lot.retourne_le:
            return "Le retour de ce lot est déjà enregistré."
        if quantite is None or not 0 <= quantite <= lot.quantite:
            return f"La quantité retournée doit être entre 0 et {lot.quantite}."
        lot.retourne_le = timezone.now()
        lot.quantite_retournee = quantite
        lot.save(update_fields=["retourne_le", "quantite_retournee"])
        ressource.save()  # applique le blocage si le seuil de révision est atteint
    return None


def lot(request, code):
    """Page ouverte par le scan. Le GET ne modifie rien : il faut confirmer (POST)."""
    affectation = _lot(code)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "sortie":
            erreur = enregistrer_sortie(affectation)
            succes = "Sortie enregistrée."
        elif action == "retour":
            try:
                quantite = int(request.POST.get("quantite_retournee", ""))
            except ValueError:
                quantite = None
            erreur = enregistrer_retour(affectation, quantite)
            succes = "Retour enregistré."
        else:
            erreur, succes = "Action inconnue.", ""
        if erreur:
            messages.error(request, erreur)
        else:
            messages.success(request, succes)
        return redirect("ressources:lot", code=code)
    return render(request, "ressources/lot.html", {"lot": affectation})
