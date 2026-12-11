"""Inventaire physique : comptage, écart avec le stock théorique, correction justifiée."""
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render

from .forms import InventaireForm
from .models import Inventaire, Ressource


def liste(request):
    return render(
        request,
        "ressources/inventaire_liste.html",
        {
            "ressources": Ressource.objects.prefetch_related("inventaires"),
            "historique": Inventaire.objects.select_related("ressource", "compte_par")[:20],
        },
    )


def compter(request, pk):
    ecart = None
    with transaction.atomic():
        qs = Ressource.objects.select_for_update() if request.method == "POST" else Ressource.objects
        ressource = get_object_or_404(qs, pk=pk)
        theorique = ressource.stock_theorique
        form = InventaireForm(request.POST or None)

        if request.method == "POST" and form.is_valid():
            c = form.cleaned_data
            ecart = c["stock_compte"] - theorique
            justification = c["justification"].strip()
            # le stock a pu bouger (scan) entre l'affichage de l'écart et la validation
            stock_a_change = c["theorique_vu"] is not None and c["theorique_vu"] != theorique

            if ecart and not stock_a_change and c["theorique_vu"] is not None:
                if not c["motif"]:
                    form.add_error("motif", "Choisissez un motif.")
                if not justification:
                    form.add_error("justification", "La justification est obligatoire.")

            confirme = c["theorique_vu"] is not None and not stock_a_change and not form.errors
            if not ecart or confirme:
                Inventaire.objects.create(
                    ressource=ressource,
                    stock_theorique=theorique,
                    stock_compte=c["stock_compte"],
                    motif=c["motif"] if ecart else "",
                    justification=justification if ecart else "",
                    compte_par=request.user if request.user.is_authenticated else None,
                )
                if ecart:
                    ressource.quantite_totale += ecart
                    ressource.save(update_fields=["quantite_totale", "modifie_le"])
                    messages.success(request, f"Stock corrigé ({ecart:+d}).")
                else:
                    messages.success(request, "Comptage conforme au stock théorique.")
                return redirect("ressources:inventaire")

            if stock_a_change:
                messages.error(request, "Le stock a changé entre-temps : vérifiez le nouvel écart.")
            # on réaffiche avec le stock théorique que l'utilisateur est en train de justifier
            donnees = request.POST.copy()
            donnees["theorique_vu"] = theorique
            erreurs = form.errors
            form = InventaireForm(donnees)
            form._errors = erreurs

    return render(
        request,
        "ressources/inventaire_form.html",
        {"ressource": ressource, "theorique": theorique, "ecart": ecart, "form": form},
    )
