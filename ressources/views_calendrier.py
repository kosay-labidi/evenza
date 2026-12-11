from datetime import date, timedelta

from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from . import calendrier
from .models import Ressource

CHOIX_JOURS = (14, 30, 60, 90)


def _fenetre(request, defaut):
    """Période affichée : ?debut=AAAA-MM-JJ&jours=30 (par défaut : aujourd'hui)."""
    try:
        nb_jours = int(request.GET.get("jours", defaut))
    except ValueError:
        nb_jours = defaut
    if nb_jours not in CHOIX_JOURS:
        nb_jours = defaut
    try:
        debut = date.fromisoformat(request.GET.get("debut", ""))
    except ValueError:
        debut = timezone.localdate()
    return debut, nb_jours


def _navigation(debut, nb_jours):
    return {
        "debut": debut,
        "fin": debut + timedelta(days=nb_jours - 1),
        "nb": nb_jours,
        "precedent": debut - timedelta(days=nb_jours),
        "suivant": debut + timedelta(days=nb_jours),
        "aujourdhui": timezone.localdate(),
        "choix_jours": CHOIX_JOURS,
    }


def calendrier_ressource(request, pk):
    """Calendrier d'occupation d'une ressource : restant par jour et date de rupture."""
    ressource = get_object_or_404(Ressource, pk=pk)
    debut, nb_jours = _fenetre(request, 60)
    jours = calendrier.occupation(ressource, debut, nb_jours)
    cap = calendrier.capacite(ressource)
    contexte = {
        "ressource": ressource,
        "semaines": calendrier.semaines(jours),
        "synthese": calendrier.synthese(jours, cap),
        "affectations": calendrier.affectations_periode(ressource, debut, nb_jours),
        **_navigation(debut, nb_jours),
    }
    return render(request, "ressources/calendrier_ressource.html", contexte)


def calendrier_global(request):
    """Vue d'ensemble : toutes les ressources, les plus proches de la rupture en premier."""
    debut, nb_jours = _fenetre(request, 30)
    lignes = calendrier.apercu_global(Ressource.objects.all(), debut, nb_jours)
    return render(
        request,
        "ressources/calendrier_global.html",
        {"lignes": lignes, **_navigation(debut, nb_jours)},
    )
