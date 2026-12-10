"""Logique métier réutilisable : détection des conflits de ressources."""
from django.core.exceptions import ValidationError
from django.db.models import Sum


def verifier_conflit(affectation):
    """Refuse l'affectation si la ressource est déjà trop utilisée sur le même créneau."""
    chevauchent = (affectation.ressource.affectations
                   .filter(debut__lt=affectation.fin, fin__gt=affectation.debut)
                   .exclude(pk=affectation.pk))
    deja = chevauchent.aggregate(total=Sum("quantite"))["total"] or 0
    dispo = affectation.ressource.quantite - deja
    if affectation.quantite > dispo:
        raise ValidationError(
            f"Conflit : « {affectation.ressource.nom} » n'a que {max(dispo, 0)} unité(s) libre(s) sur ce créneau."
        )


def conflits_a_venir(evenements=None, maintenant=None):
    """Conflits sur les affectations à venir (Tâche 16), sans rien modifier :
    - « surréservation » : la ressource est affectée au-delà de sa quantité sur un même créneau (possible si sa
      quantité a été réduite après coup) ;
    - « indisponible » : la ressource est en maintenance ou hors service alors qu'elle est affectée.
    ``evenements`` limite l'analyse (QuerySet d'événements visibles). Retourne une liste de dict triée par date.
    """
    from django.utils import timezone

    from .models import Affectation, Ressource

    maintenant = maintenant or timezone.now()
    qs = (Affectation.objects.filter(fin__gte=maintenant).select_related("ressource", "evenement")
          .order_by("ressource_id", "debut"))
    if evenements is not None:
        qs = qs.filter(evenement__in=evenements)
    conflits, par_ressource = [], {}
    for a in qs:
        par_ressource.setdefault(a.ressource_id, []).append(a)
    for affectations in par_ressource.values():
        ressource = affectations[0].ressource
        for a in affectations:
            if ressource.etat != Ressource.Etat.DISPONIBLE:
                conflits.append({"type": "indisponible", "ressource": ressource, "affectation": a,
                                 "message": f"« {ressource.nom} » est {ressource.get_etat_display().lower()} "
                                            f"mais reste affectée à « {a.evenement} »."})
                continue
            # quantité totale demandée sur le créneau de cette affectation (elle comprise)
            total = sum(b.quantite for b in affectations if b.debut < a.fin and b.fin > a.debut)
            if total > ressource.quantite:
                conflits.append({"type": "surreservation", "ressource": ressource, "affectation": a,
                                 "message": f"« {ressource.nom} » : {total} unité(s) demandée(s) pour "
                                            f"{ressource.quantite} disponible(s) pendant « {a.evenement} »."})
    return sorted(conflits, key=lambda c: c["affectation"].debut)
