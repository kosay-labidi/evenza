from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect, render

from . import services
from .forms_avance import BesoinForm, PeriodeForm
from .models import AffectationRessource


def disponibilites(request):
    """Quelles ressources sont libres sur une période donnée ?"""
    lignes = None
    if request.GET:
        form = PeriodeForm(request.GET)
        if form.is_valid():
            c = form.cleaned_data
            lignes = services.disponibilites(c["debut"], c["fin"], c["categorie"])
    else:
        form = PeriodeForm()
    return render(request, "ressources/disponibilites.html", {"form": form, "lignes": lignes})


def conflits(request):
    """Tous les conflits actuellement présents dans les affectations."""
    return render(request, "ressources/conflits.html", {"conflits": services.detecter_conflits()})


def auto_affectation(request):
    """L'organisateur donne un besoin, le système propose un plan, puis il confirme."""
    lignes, manque, propose = [], 0, False
    if request.method == "POST":
        form = BesoinForm(request.POST)
        if form.is_valid():
            c = form.cleaned_data
            lignes, manque = services.proposer_plan(c["evenement"], c["categorie"], c["quantite"])
            if request.POST.get("action") == "confirmer":
                if not lignes:
                    messages.error(request, "Aucune ressource disponible : rien à affecter.")
                else:
                    with transaction.atomic():
                        for ligne in lignes:
                            AffectationRessource.objects.create(
                                ressource=ligne["ressource"],
                                evenement=c["evenement"],
                                quantite=ligne["quantite"],
                            )
                    texte = "Plan appliqué : les ressources ont été affectées."
                    if manque:
                        texte += f" Il reste {manque} unité(s) à trouver chez un fournisseur externe."
                    messages.success(request, texte)
                    return redirect("ressources:liste")
            else:
                propose = True
    else:
        form = BesoinForm()
    return render(
        request,
        "ressources/auto_affectation.html",
        {"form": form, "lignes": lignes, "manque": manque, "propose": propose},
    )
