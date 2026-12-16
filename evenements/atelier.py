"""Données des pages « atelier » du module Événements (Mes événements, Nouvel événement, Lieux).

Chaque fonction renvoie un dictionnaire simple, passé au gabarit avec ``json_script`` (échappé par Django :
aucun risque d'injection HTML). Les requêtes sont groupées : pas de requête par événement ni par lieu.
"""
from django.db.models import Count, Prefetch, Q, Sum
from django.db.models.functions import Coalesce
from django.urls import reverse
from django.utils import timezone

from participants.models import Inscription, TypeBillet

from .models import Categorie, Evenement, Lieu


def _url(nom, **kw):
    """Gabarit d'URL avec ``0`` à la place de l'identifiant (remplacé côté JavaScript)."""
    return reverse(nom, kwargs=kw) if kw else reverse(nom)


def urls_atelier():
    return {
        "creer": _url("evenements:creer"),
        "modifier": _url("evenements:modifier", pk=0),
        "gestion": _url("evenements:gestion", pk=0),
        "public": _url("evenements:detail", pk=0),
        "publier": _url("evenements:publier", pk=0),
        "annuler": _url("evenements:annuler", pk=0),
        "supprimer": _url("evenements:supprimer", pk=0),
        "dupliquer": _url("evenements:dupliquer", pk=0),
        "rapide": _url("evenements:modifier_rapide", pk=0),
        "export": _url("evenements:export_csv"),
        "participants": _url("participants:liste", evenement_pk=0),
        "lieux": _url("evenements:lieux"),
        "lieu_creer": _url("evenements:lieu_creer"),
        "lieu_modifier": _url("evenements:lieu_modifier", pk=0),
        "demandes": _url("evenements:demandes", pk=0),
        "promos": _url("evenements:promos", pk=0),
        "lieu_supprimer": _url("evenements:lieu_supprimer", pk=0),
        "catalogue": _url("evenements:liste"),
    }


def evenements_visibles(user):
    """Mêmes droits que MesEvenementsView : l'admin voit tout, l'organisateur ses événements."""
    qs = Evenement.objects.all()
    return qs if user.est_admin else qs.filter(organisateur=user)


def donnees_programme(user):
    """Événements de « Mes événements » avec billets et réservations (nom, billet, places, statut, date, montant).
    Seuls le nom affiché et la réservation sont transmis : ni e-mail, ni téléphone."""
    qs = (evenements_visibles(user)
          .select_related("lieu", "categorie", "organisateur")
          .prefetch_related(
              Prefetch("types_billet", queryset=TypeBillet.objects.order_by("prix")),
              "codes_promo",
              Prefetch("inscriptions", queryset=Inscription.objects.select_related("participant", "type_billet")
                       .order_by("date_inscription")))
          .order_by("date_debut"))
    events = []
    for e in qs:
        events.append({
            "id": e.pk, "titre": e.titre, "categorie": e.categorie.nom, "description": e.description,
            "lieu": e.lieu.nom, "ville": e.lieu.ville, "lieu_capacite": e.lieu.capacite,
            "organisateur": e.organisateur.get_full_name() or e.organisateur.get_username(),
            "debut": e.date_debut.isoformat(), "fin": e.date_fin.isoformat(), "statut": e.statut,
            "cree": e.date_creation.isoformat(),   # badge « Nouveau » (moins de 7 jours)
            "capacite": e.capacite, "prix": float(e.prix),
            "affiche": e.image_url if e.affiche else None,
            "image": e.image_url,
            "billets": [[t.nom, float(t.prix), t.quota] for t in e.types_billet.all()],
            "ins": [[i.participant.get_full_name() or i.participant.get_username(),
                     i.type_billet.nom if i.type_billet else "Billet", i.quantite, i.statut,
                     i.date_inscription.isoformat(), float(i.montant), i.pk] for i in e.inscriptions.all()],
            # accès, ouverture des ventes, codes promo (parties IV à VI du formulaire)
            "acces": e.acces, "age": e.age_min, "couleur": e.couleur,
            "ventes": e.ventes_debut.isoformat() if e.ventes_debut else None,
            "promos": [[c.code, c.type, float(c.valeur), c.limite, c.utilisations] for c in e.codes_promo.all()],
        })
    cats = list(Categorie.objects.order_by("nom"))
    return {"categories": [c.nom for c in cats], "images_categories": {c.nom: c.image_url for c in cats},
            "events": events, "urls": urls_atelier()}


def donnees_formulaire():
    """Choix du formulaire « Nouvel événement » : catégories (avec photo) et lieux (avec capacité)."""
    return {
        "categories": [{"id": c.pk, "nom": c.nom, "image": c.image_url} for c in Categorie.objects.order_by("nom")],
        "lieux": [{"id": l.pk, "nom": l.nom, "adresse": l.adresse, "ville": l.ville, "capacite": l.capacite}
                  for l in Lieu.objects.order_by("ville", "nom")],
        "urls": urls_atelier(),
    }


def donnees_lieux(user):
    """Lieux et leurs événements (titre, date, statut, places). Pour un organisateur, seuls SES événements sont
    détaillés ; le nombre total d'événements par lieu (qui bloque la suppression) reste compté pour tous."""
    visibles = evenements_visibles(user)
    lieux = (Lieu.objects.annotate(nb_evenements=Count("evenements"))
             .prefetch_related(Prefetch("evenements", queryset=visibles.annotate(
                 inscrits_n=Coalesce(Sum("inscriptions__quantite", filter=Q(inscriptions__statut=Inscription.Statut.CONFIRMEE)), 0))
                 .order_by("date_debut"), to_attr="evs_visibles"))
             .order_by("ville", "nom"))
    return {"lieux": [{
        "id": l.pk, "nom": l.nom, "adresse": l.adresse, "ville": l.ville, "capacite": l.capacite,
        "nb_evenements": l.nb_evenements,
        "evs": [{"id": e.pk, "titre": e.titre, "date": e.date_debut.isoformat(), "statut": e.statut,
                 "inscrits": e.inscrits_n, "capacite": e.capacite} for e in l.evs_visibles],
    } for l in lieux], "urls": urls_atelier(), "maintenant": timezone.now().isoformat()}
