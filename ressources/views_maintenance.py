"""Maintenance préventive : enregistrer une révision débloque la ressource."""
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from .models import Etat, Ressource, Revision


@require_POST
def enregistrer_revision(request, pk):
    note = request.POST.get("note", "").strip()
    with transaction.atomic():
        ressource = get_object_or_404(Ressource.objects.select_for_update(), pk=pk)
        if not note:
            messages.error(request, "Décrivez les travaux effectués.")
            return redirect(ressource)
        Revision.objects.create(ressource=ressource, note=note[:200])
        if ressource.etat == Etat.A_REPARER:
            ressource.etat = Etat.BON
        ressource.save()
    messages.success(request, "Révision enregistrée.")
    return redirect(ressource)
