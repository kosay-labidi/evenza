"""Vitrine 3D des prestataires (consultation par l'organisateur) : données JSON et envoi de la sélection.

Toutes les règles métier sont calculées ici, côté serveur :
- seuls les prestataires APPROUVÉS (et leurs services actifs, avec au moins une formule) apparaissent ;
- statut pour la date de l'événement : « complet » (réservation CONFIRMÉE ce jour-là ou indisponibilité déclarée),
  « option » (seulement une réservation DEMANDÉE ce jour-là), sinon « libre » ;
- quantité par défaut : capacité (par personne), max(2, capacité // 50) (par agent), 1 (forfait) ;
- « Mieux noté » : meilleure note moyenne des avis dans chaque service ;
- « Parce que tu regardes X » : prestataires d'autres services réservés sur les mêmes événements que X.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from evenements.models import Evenement

from . import espace
from .models import (Formule, Indisponibilite, Prestataire, PrestataireMasque, PrestataireService, Reservation,
                     Service, Tarif, creneaux_occupes, image_prestataires)

# Présentation de chaque type de service dans la vitrine (textes de la maquette).
PRESENTATION = {
    "TRAITEUR": {"id": "traiteur", "nom": "Traiteur", "titre": "Traiteurs", "sur": "La salle à manger",
                 "phrase": "Chaque plat est la signature d'un traiteur. Clique pour goûter.", "niche": "#E2CDB6",
                 "creneaux": ["Déjeuner", "Cocktail", "Dîner"]},
    "SON": {"id": "son", "nom": "Son", "titre": "Son", "sur": "Le salon de musique",
            "phrase": "DJ, orchestres, sonos : chaque instrument est un prestataire.", "niche": "#D9C6B2",
            "creneaux": ["Matin", "Aprèm", "Soir"]},
    "LUMIERE": {"id": "lumiere", "nom": "Lumière", "titre": "Lumière", "sur": "La galerie des lumières",
                "phrase": "Bougies, lustres, lanternes : passe en mode Soir pour les voir briller.",
                "niche": "#DCCAB4", "creneaux": ["Matin", "Aprèm", "Soir"]},
    "DECOR": {"id": "decor", "nom": "Décor", "titre": "Décor", "sur": "L'atelier des fleurs",
              "phrase": "Arches, bouquets, miroirs dorés : choisis le décor de ta fête.", "niche": "#E4D0C2",
              "creneaux": ["Matin", "Aprèm", "Soir"]},
    "PHOTO": {"id": "photo", "nom": "Photo", "titre": "Photo", "sur": "Le studio",
              "phrase": "Photographes et vidéastes : chaque appareil raconte une façon de filmer.",
              "niche": "#DDCDBB", "creneaux": ["Matin", "Aprèm", "Soir"]},
    "SECURITE": {"id": "securite", "nom": "Sécurité", "titre": "Sécurité", "sur": "L'accueil",
                 "phrase": "Agents, contrôle des entrées, voituriers : pour une fête sereine.", "niche": "#D8CBBE",
                 "creneaux": ["Matin", "Aprèm", "Soir"]},
}
ORDRE_TYPES = ["TRAITEUR", "SON", "LUMIERE", "DECOR", "PHOTO", "SECURITE"]
CRENEAUX = [c for c, _ in Indisponibilite.Creneau.choices]          # MATIN, APRES_MIDI, SOIR
QTE_NOM = {Formule.Unite.PAR_PERSONNE: "Invités", Formule.Unite.PAR_AGENT: "Agents", Formule.Unite.FORFAIT: ""}
JOURS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]
MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
QTE_MAX = 10000
ACTIFS = (Reservation.Statut.DEMANDEE, Reservation.Statut.CONFIRMEE)


def date_courte(dt):
    """« sam. 19 déc. » (heure locale)."""
    d = timezone.localtime(dt) if timezone.is_aware(dt) else dt
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]}"


def jours_evenement(evenement):
    """Dates (locales) couvertes par l'événement."""
    debut = timezone.localtime(evenement.date_debut).date()
    fin = timezone.localtime(evenement.date_fin).date()
    if fin < debut:
        fin = debut
    return [debut + timedelta(days=i) for i in range((fin - debut).days + 1)]


def evenements_vitrine(evenements):
    """Événements proposés dans le sélecteur : non annulés, les prochains d'abord, puis les passés."""
    maintenant = timezone.now()
    qs = list(evenements.exclude(statut=Evenement.Statut.ANNULE).select_related("lieu"))
    futurs = sorted((e for e in qs if e.date_fin >= maintenant), key=lambda e: e.date_debut)
    passes = sorted((e for e in qs if e.date_fin < maintenant), key=lambda e: e.date_debut, reverse=True)
    return futurs + passes


def info_evenement(evt):
    return {"id": evt.pk, "nom": evt.titre, "date": date_courte(evt.date_debut),
            "invites": evt.capacite, "ville": evt.lieu.ville if evt.lieu_id else ""}


def masques_par(user):
    """Sous-requête des prestataires masqués par l'organisateur (liste noire de « Mon événement »)."""
    if not (user and user.is_authenticated):
        return PrestataireMasque.objects.none().values("prestataire_id")
    return PrestataireMasque.objects.filter(organisateur=user).values("prestataire_id")


# ------------------------------------------------------------------------------------------------ règles
def quantite_defaut(unite, evenement):
    if unite == Formule.Unite.PAR_PERSONNE:
        return max(1, evenement.capacite or 1)
    if unite == Formule.Unite.PAR_AGENT:
        return max(2, (evenement.capacite or 0) // 50)
    return 1


def statuts_pour(evenement, prestataire_ids):
    """{prestataire_id: "complet" | "option" | "libre"} pour les jours de l'événement."""
    jours = jours_evenement(evenement)
    debut, fin = jours[0], jours[-1]
    resas = (Reservation.objects.filter(prestataire_id__in=prestataire_ids, statut__in=ACTIFS,
                                        evenement__date_debut__date__lte=fin, evenement__date_fin__date__gte=debut)
             .values_list("prestataire_id", "statut"))
    confirmes, demandes = set(), set()
    for pid, statut in resas:
        (confirmes if statut == Reservation.Statut.CONFIRMEE else demandes).add(pid)
    fermes = set(Indisponibilite.objects.filter(prestataire_id__in=prestataire_ids, date__gte=debut, date__lte=fin)
                 .values_list("prestataire_id", flat=True))
    return {pid: "complet" if (pid in confirmes or pid in fermes) else "option" if pid in demandes else "libre"
            for pid in prestataire_ids}


def creneaux_libres(prestataire, evenement):
    """[bool, bool, bool] : matin / après-midi / soir libres le premier jour de l'événement."""
    jour = jours_evenement(evenement)[0]
    occupes = set(prestataire.creneaux_reserves(jour, jour)) | set(prestataire.creneaux_fermes(jour, jour))
    return [(jour, c) not in occupes for c in CRENEAUX]


def formules_offre(offre, formules, evenement):
    """Formules d'une offre : celles du prestataire, sinon une formule déduite du Tarif (sinon aucune)."""
    if formules:
        return [{"id": f.pk, "nom": f.nom, "detail": f.description, "prix": float(f.prix), "unite": f.unite}
                for f in formules]
    tarif = offre.tarif_existant
    if tarif is None:
        return []
    if tarif.unite == Tarif.Unite.PAR_PERSONNE:
        prix, unite, detail = tarif.prix_pour(evenement.date_debut, nb_personnes=1), Formule.Unite.PAR_PERSONNE, \
            "Tarif de base, par personne"
    else:
        prix, unite = espace.prix_evenement(offre, evenement), Formule.Unite.FORFAIT
        detail = "Tarif de base pour la durée de l'événement" if tarif.unite == Tarif.Unite.PAR_HEURE \
            else "Tarif de base"
    return [{"id": "tarif", "nom": "Tarif de base", "detail": detail, "prix": float(prix), "unite": unite}]


def formule_choisie(prestataire, service, cle, evenement):
    """(nom, prix unitaire Decimal, unité) de la formule demandée, ou None."""
    if str(cle) == "tarif":
        offre = PrestataireService.objects.filter(prestataire=prestataire, service=service).first()
        if offre is None or Formule.objects.filter(prestataire=prestataire, service=service).exists():
            return None
        f = formules_offre(offre, [], evenement)
        return (f[0]["nom"], Decimal(str(f[0]["prix"])), f[0]["unite"]) if f else None
    try:
        f = Formule.objects.get(pk=int(cle), prestataire=prestataire, service=service)
    except (Formule.DoesNotExist, TypeError, ValueError):
        return None
    return f.nom, f.prix, f.unite


def amis_par_prestataire(prestataire_ids_approuves):
    """{(prestataire_id, type): [(autre_id, autre_type, nb_evenements_communs), ...]} (3 au plus).

    Requête réelle sur Reservation (hors annulées) : les prestataires d'AUTRES services réservés sur les mêmes
    événements, triés par nombre d'événements en commun."""
    lignes = (Reservation.objects.exclude(statut=Reservation.Statut.ANNULEE)
              .filter(prestataire_id__in=prestataire_ids_approuves)
              .values_list("evenement_id", "prestataire_id", "service__type").distinct())
    par_evt = defaultdict(set)
    for evt_id, pid, typ in lignes:
        par_evt[evt_id].add((pid, typ))
    communs = defaultdict(lambda: defaultdict(set))
    for evt_id, membres in par_evt.items():
        for a in membres:
            for b in membres:
                if a[0] != b[0] and a[1] != b[1]:
                    communs[a][b].add(evt_id)
    return communs


# ------------------------------------------------------------------------------------------------ données
def donnees(evenement, peut_envoyer=True, user=None):
    """Dictionnaire JSON de la vitrine pour un événement (sans les prestataires masqués par ``user``)."""
    offres = list(PrestataireService.objects.filter(actif=True, prestataire__statut_validation=
                                                    Prestataire.Validation.APPROUVE)
                  .exclude(prestataire_id__in=masques_par(user))
                  .select_related("service", "prestataire", "tarif"))
    pids = {o.prestataire_id for o in offres}
    prestataires = {p.pk: p for p in espace.avec_stats_avis(Prestataire.objects.filter(pk__in=pids))}
    nb_evts = dict(Reservation.objects.filter(prestataire_id__in=pids, statut__in=ACTIFS)
                   .order_by().values("prestataire_id").annotate(n=Count("evenement", distinct=True))
                   .values_list("prestataire_id", "n"))
    formules = defaultdict(list)
    for f in Formule.objects.filter(prestataire_id__in=pids):
        formules[(f.prestataire_id, f.service_id)].append(f)
    statuts = statuts_pour(evenement, pids)
    deja = dict(Reservation.objects.filter(evenement=evenement, statut__in=ACTIFS)
                .values_list("prestataire_id", "statut"))
    amis = amis_par_prestataire(pids)

    services = {t: {**PRESENTATION[t], "type": t, "items": []} for t in ORDRE_TYPES}
    for o in sorted(offres, key=lambda o: (o.prestataire.nom.lower(), o.pk)):
        p, t = prestataires[o.prestataire_id], o.service.type
        if t not in services:
            continue
        fs = formules_offre(o, formules[(p.pk, o.service_id)], evenement)
        if not fs:          # ni formule ni tarif : impossible d'estimer un prix
            continue
        unite = fs[0]["unite"]
        photos = [u for u in dict.fromkeys(
            ([p.photo.url] if p.photo else []) + [o.service.couverture_url, image_prestataires("bandeau")])]
        services[t]["items"].append({
            "id": p.pk, "service": o.service_id, "type": t, "nom": p.nom, "ville": p.ville or "",
            "note": p.note_moyenne, "nb_avis": p.nb_avis, "nb_evenements": nb_evts.get(p.pk, 0),
            "specialite": p.specialite or o.description or "", "photos": photos,
            "objet": p.objet_vitrine(t), "formules": fs, "unite": unite,
            "quantite": quantite_defaut(unite, evenement), "statut": statuts.get(p.pk, "libre"),
            "creneaux": creneaux_libres(p, evenement), "deja": deja.get(p.pk),
            "code": f"EVZ-{t[:2]}-{p.pk:03d}", "url": p.get_absolute_url(),
            "amis": [{"id": b[0], "type": b[1], "communs": len(evts)}
                     for b, evts in sorted(amis.get((p.pk, t), {}).items(),
                                           key=lambda kv: (-len(kv[1]), prestataires[kv[0][0]].nom.lower()))
                     if b[1] in services][:3],
        })
    for s in services.values():
        notes = [it for it in s["items"] if it["note"] is not None]
        meilleur = max(notes, key=lambda it: (it["note"], it["nb_avis"]), default=None)
        for it in s["items"]:
            it["meilleur"] = it is meilleur
        s["qteNom"] = QTE_NOM.get(s["items"][0]["unite"], "") if s["items"] else ""
    return {"evenement": info_evenement(evenement), "peut_envoyer": peut_envoyer,
            "services": [services[t] for t in ORDRE_TYPES]}


# ------------------------------------------------------------------------------------------------ maison 3D
# Une salle par type de service, autour d'un patio octogonal. « cote » : côté de l'octogone (0 à 7, 0 = +x, sens
# trigonométrique vu de haut, 2 = côté ouvert face à la caméra du patio, c'est l'entrée → Sécurité).
SALLES = {
    "TRAITEUR": {"id": "traiteur", "nom": "Traiteur", "sur": "La salle à manger", "cote": 6},
    "SON": {"id": "son", "nom": "Son", "sur": "Le salon de musique", "cote": 5},
    "LUMIERE": {"id": "lumiere", "nom": "Lumière", "sur": "La galerie", "cote": 7},
    "DECOR": {"id": "decor", "nom": "Décor", "sur": "L'atelier des fleurs", "cote": 4},
    "PHOTO": {"id": "photo", "nom": "Photo", "sur": "Le studio", "cote": 0},
    "SECURITE": {"id": "securite", "nom": "Sécurité", "sur": "L'entrée", "cote": 2},
}
LIBELLES_CRENEAUX = [lab for _, lab in Indisponibilite.Creneau.choices]      # Matin, Après-midi, Soir
CODES_CRENEAUX = {**{lab: code for code, lab in Indisponibilite.Creneau.choices},
                  **{code: code for code, _ in Indisponibilite.Creneau.choices}}


def creneaux_bloques(evenement, prestataire_ids):
    """{prestataire_id: [bool ×3]} : matin / après-midi / soir LIBRES le premier jour de l'événement.

    Même règle que Prestataire.creneaux_fermes / creneaux_reserves (indisponibilité déclarée, ou réservation
    CONFIRMÉE d'un autre événement), mais en 2 requêtes pour tous les prestataires (pas de N+1)."""
    jour = jours_evenement(evenement)[0]
    occupes = defaultdict(set)
    for pid, creneau in Indisponibilite.objects.filter(prestataire_id__in=prestataire_ids, date=jour) \
            .values_list("prestataire_id", "creneau"):
        occupes[pid].add(creneau)
    resas = (Reservation.objects.filter(prestataire_id__in=prestataire_ids, statut=Reservation.Statut.CONFIRMEE,
                                        evenement__date_debut__date__lte=jour, evenement__date_fin__date__gte=jour)
             .exclude(evenement=evenement).select_related("evenement"))
    for r in resas:
        for d, creneau in creneaux_occupes(r.evenement.date_debut, r.evenement.date_fin):
            if d == jour:
                occupes[r.prestataire_id].add(creneau)
    return {pid: [c not in occupes[pid] for c in CRENEAUX] for pid in prestataire_ids}


def prix_des(offre, fs, evenement):
    """« dès X DT » : Tarif.prix_pour avec le nombre d'invités (et la durée) de l'événement ; sans tarif, la
    formule la moins chère pour la quantité par défaut."""
    prix = espace.prix_evenement(offre, evenement)
    if prix is not None:
        return float(prix)
    return min(f["prix"] * f["quantite"] for f in fs)


def donnees_maison(evenement, user, peut_envoyer=True):
    """Données de la maison 3D (passées au JS par json_script) : une salle par Service.Type, avec les
    prestataires VALIDÉS et leurs services ACTIFS. Nombre de requêtes constant (≈ 8), quel que soit le
    nombre de prestataires."""
    visibles = (Prestataire.objects.visibles_pour(user).approuves()     # jamais ceux en attente / refusés
                .exclude(pk__in=masques_par(user)))                       # liste noire de l'organisateur
    offres = list(PrestataireService.objects.filter(actif=True, prestataire__in=visibles)
                  .select_related("service", "prestataire", "tarif"))
    pids = {o.prestataire_id for o in offres}
    stats = {p.pk: (p.note_moyenne, p.nb_avis)
             for p in espace.avec_stats_avis(Prestataire.objects.filter(pk__in=pids).only("pk"))}
    formules = defaultdict(list)
    for f in Formule.objects.filter(prestataire_id__in=pids).order_by("ordre", "pk"):
        formules[(f.prestataire_id, f.service_id)].append(f)
    statuts = statuts_pour(evenement, pids) if pids else {}
    creneaux = creneaux_bloques(evenement, pids) if pids else {}
    deja = dict(Reservation.objects.filter(evenement=evenement, statut__in=ACTIFS)
                .values_list("prestataire_id", "statut"))
    images = {}                                         # image du service, une fois par type (pas de requête)

    salles = {t: {**SALLES[t], "type": t, "items": []} for t in ORDRE_TYPES}
    for o in sorted(offres, key=lambda o: (o.prestataire.nom.lower(), o.pk)):
        p, t = o.prestataire, o.service.type
        if t not in salles:
            continue
        fs = formules_offre(o, formules[(p.pk, o.service_id)], evenement)
        if not fs:                                      # ni formule ni tarif : pas de prix à annoncer
            continue
        for f in fs:
            f["quantite"] = quantite_defaut(f["unite"], evenement)
        if t not in images:
            images[t] = o.service.couverture_url
        note, nb_avis = stats.get(p.pk, (None, 0))
        statut = statuts.get(p.pk, "libre")
        if p.pk in deja:                                 # déjà dans cet événement : « Confirmé » / « Demandé »
            statut = "confirme" if deja[p.pk] == Reservation.Statut.CONFIRMEE else "demande"
        salles[t]["items"].append({
            "id": p.pk, "service": o.service_id, "service_nom": o.service.nom, "nom": p.nom,
            "ville": p.ville or "", "specialite": p.specialite or o.description or "",
            "photo": p.photo.url if p.photo else images[t], "note": note, "nb_avis": nb_avis,
            "des": prix_des(o, fs, evenement), "formules": fs, "statut": statut,
            "creneaux": creneaux.get(p.pk, [True, True, True]),
            "url": f"{p.get_absolute_url()}?evenement={evenement.pk}",          # la fiche garde l'événement
            "code": f"EVZ-{t[:2]}-{p.pk:03d}",
        })
    for s in salles.values():
        s["libres"] = sum(1 for it in s["items"] if it["statut"] == "libre")
    jour = jours_evenement(evenement)[0]
    return {"evenement": {**info_evenement(evenement), "jour": jour.isoformat()},
            "creneaux": LIBELLES_CRENEAUX, "peut_envoyer": peut_envoyer,
            "salles": [salles[t] for t in ORDRE_TYPES]}


# ------------------------------------------------------------------------------------------------ envoi
MSG_OPTION = "{nom} est déjà en option ce jour-là : on te prévient s'il se libère."
MSG_COMPLET = "{nom} est complet ce jour-là : tu es dans la file d'attente."


def lire_quantite(valeur):
    try:
        q = int(valeur)
    except (TypeError, ValueError):
        return None
    return q if 1 <= q <= QTE_MAX else None


def envoyer(evenement, lignes):
    """Crée une Reservation DEMANDÉE par prestataire LIBRE de la sélection. Renvoie (créées, refusées)."""
    crees, refuses = [], []
    if not isinstance(lignes, list):
        return crees, [{"raison": "Sélection illisible."}]
    vus = set()
    for ligne in lignes[:50]:
        if not isinstance(ligne, dict):
            refuses.append({"raison": "Ligne illisible."})
            continue
        pid, sid = ligne.get("prestataire"), ligne.get("service")
        base = {"prestataire": pid, "service": sid}
        p = Prestataire.objects.filter(pk=pid if str(pid).isdigit() else 0).first()
        service = Service.objects.filter(pk=sid if str(sid).isdigit() else 0).first()
        if p is None or service is None:
            refuses.append({**base, "raison": "Prestataire ou service introuvable."})
            continue
        base["nom"] = p.nom
        if not p.est_approuve:
            refuses.append({**base, "raison": f"{p.nom} n'est pas approuvé par l'administrateur."})
            continue
        if (p.pk, service.pk) in vus:
            refuses.append({**base, "raison": f"{p.nom} est en double dans la sélection."})
            continue
        vus.add((p.pk, service.pk))
        if Reservation.objects.filter(evenement=evenement, prestataire=p, service=service,
                                      statut__in=ACTIFS).exists():
            refuses.append({**base, "raison": f"{p.nom} a déjà une réservation pour « {evenement.titre} »."})
            continue
        statut = statuts_pour(evenement, [p.pk])[p.pk]
        if statut != "libre":
            refuses.append({**base, "statut": statut,
                            "raison": (MSG_OPTION if statut == "option" else MSG_COMPLET).format(nom=p.nom)})
            continue
        formule = formule_choisie(p, service, ligne.get("formule"), evenement)
        if formule is None:
            refuses.append({**base, "raison": f"Formule inconnue pour {p.nom}."})
            continue
        nom_formule, prix, unite = formule
        quantite = 1 if unite == Formule.Unite.FORFAIT else lire_quantite(ligne.get("quantite"))
        if quantite is None:
            refuses.append({**base, "raison": f"Quantité invalide pour {p.nom} (de 1 à {QTE_MAX})."})
            continue
        try:
            montant = (prix * quantite).quantize(Decimal("0.01"))
        except InvalidOperation:
            refuses.append({**base, "raison": f"Montant invalide pour {p.nom}."})
            continue
        # créneau choisi sur l'étiquette (libellé « Matin » / « Après-midi » / « Soir », ou code)
        creneau = CODES_CRENEAUX.get(str(ligne.get("creneau") or "")) or None
        r = Reservation(evenement=evenement, prestataire=p, service=service, montant=montant,
                        statut=Reservation.Statut.DEMANDEE, creneau=creneau)
        try:
            with transaction.atomic():
                r.full_clean()      # règles existantes : montant > 0, service proposé et actif, disponibilités
                r.save()
        except ValidationError as e:
            refuses.append({**base, "raison": " ".join(e.messages)})
            continue
        crees.append({**base, "reservation": r.pk, "formule": nom_formule, "quantite": quantite,
                      "montant": float(montant)})
    return crees, refuses
