"""« Mon événement » : suivi des prestataires d'un événement, côté organisateur.

Toutes les règles sont calculées ici, côté serveur :
- une ligne par type de service ; la réservation affichée est la confirmée, sinon la demandée, sinon l'annulée
  (la plus récente à statut égal) ;
- « Sans réponse · N j » : réservation DEMANDÉE depuis plus de 48 h ; « Relancer » au plus une fois par 24 h ;
- « Refusé » : réservation ANNULÉE par le PRESTATAIRE (Reservation.annulee_par) ; annulée par l'organisateur,
  ou avant l'ajout du champ : « Annulé », sans secours ;
- secours d'un refus : deux prestataires du même service, approuvés, sans réservation sur cet événement, non
  masqués, libres ce jour-là (pas d'indisponibilité, pas de conflit_disponibilite), les moins chers d'abord ;
- planning : le créneau enregistré sur la réservation (Reservation.creneau) ; s'il manque (réservations plus
  anciennes, formulaire classique), le premier créneau de l'événement (1er jour) où le prestataire est libre.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from . import vitrine
from .models import (Avis, BudgetEvenement, Formule, NotePrivee, Prestataire, PrestataireMasque,
                     PrestataireService, Reservation, Service, creneaux_occupes)

S = Reservation.Statut
SANS_REPONSE = timedelta(hours=48)
DELAI_RELANCE = timedelta(hours=24)
NB_SECOURS = 2
HEURES = {"MATIN": "09:00", "APRES_MIDI": "14:00", "SOIR": "18:00"}
LIBELLES_CRENEAU = {"MATIN": "Matin", "APRES_MIDI": "Après-midi", "SOIR": "Soir"}
PRIORITE = {S.CONFIRMEE: 0, S.DEMANDEE: 1, S.ANNULEE: 2}
NOMS_TYPES = dict(Service.Type.choices)
UNITES = {"PAR_PERSONNE": "invité", "PAR_AGENT": "agent"}
MONTANT_MAX = Decimal("9999999999.99")


def centimes(x):
    return Decimal(x).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def montant_fr(x):
    """12000 → « 12 000 », 12.5 → « 12,50 » (espace fine insécable pour les milliers)."""
    texte = f"{centimes(x):,.2f}".replace(",", "\u202f").replace(".", ",")
    return texte[:-3] if texte.endswith(",00") else texte


def masques_de(user):
    """Ids des prestataires masqués par cet organisateur (liste noire)."""
    if not (user and user.is_authenticated):
        return set()
    return set(PrestataireMasque.objects.filter(organisateur=user).values_list("prestataire_id", flat=True))


def jours_restants(evenement):
    return (timezone.localtime(evenement.date_debut).date() - timezone.localdate()).days


def est_passe(evenement):
    return evenement.date_fin <= timezone.now()


# ------------------------------------------------------------------------------------------------ statuts
def statut_ligne(r, maintenant=None):
    """{code, libelle} : confirme / attente / sans_reponse / refuse / vide."""
    if r is None:
        return {"code": "vide", "libelle": "À trouver"}
    if r.statut == S.CONFIRMEE:
        return {"code": "confirme", "libelle": "Confirmé"}
    if r.statut == S.ANNULEE:
        if r.annulee_par == Reservation.AnnuleePar.PRESTATAIRE:
            return {"code": "refuse", "libelle": "Refusé"}          # le prestataire a dit non : secours proposés
        return {"code": "annule", "libelle": "Annulé"}              # annulée par l'organisateur (ou inconnu)
    attente = (maintenant or timezone.now()) - r.date_demande
    if attente > SANS_REPONSE:
        return {"code": "sans_reponse", "libelle": f"Sans réponse · {attente.days} j", "jours": attente.days}
    return {"code": "attente", "libelle": "En attente"}


def prochaine_relance(r):
    """Moment à partir duquel on peut relancer à nouveau (None : tout de suite)."""
    return r.date_relance + DELAI_RELANCE if r.date_relance else None


def peut_relancer(r, maintenant=None):
    maintenant = maintenant or timezone.now()
    if r.statut != S.DEMANDEE or maintenant - r.date_demande <= SANS_REPONSE:
        return False
    suite = prochaine_relance(r)
    return suite is None or maintenant >= suite


def relancer(reservation):
    """Enregistre la relance (une seule par 24 h). Renvoie (ok, message)."""
    with transaction.atomic():
        r = Reservation.objects.select_for_update().select_related("prestataire").get(pk=reservation.pk)
        maintenant = timezone.now()
        if r.statut != S.DEMANDEE:
            return False, "Cette demande a déjà reçu une réponse."
        if maintenant - r.date_demande <= SANS_REPONSE:
            return False, "On peut relancer une demande restée sans réponse plus de 48 h."
        if not peut_relancer(r, maintenant):
            reste = prochaine_relance(r) - maintenant
            heures = max(1, int(reste.total_seconds() // 3600) + (1 if reste.total_seconds() % 3600 else 0))
            return False, f"Déjà relancé : nouvelle relance possible dans {heures} h."
        r.date_relance = maintenant
        r.save(update_fields=["date_relance"])
    # Aucun système de notification dans le module : la relance est enregistrée (voir le rapport).
    return True, f"{r.prestataire} est relancé."


# ------------------------------------------------------------------------------------------------ prix
def offres_et_formules(paires):
    """{(prestataire_id, service_id): offre} et {(prestataire_id, service_id): [formules]} en 2 requêtes."""
    pids = {p for p, _ in paires}
    offres = {(o.prestataire_id, o.service_id): o
              for o in PrestataireService.objects.filter(prestataire_id__in=pids).select_related("tarif", "service")
              if (o.prestataire_id, o.service_id) in paires}
    formules = defaultdict(list)
    for f in Formule.objects.filter(prestataire_id__in=pids).order_by("ordre", "pk"):
        formules[(f.prestataire_id, f.service_id)].append(f)
    return offres, formules


def unite_offre(offre, formules):
    tarif = offre.tarif_existant if offre else None
    if tarif is not None:
        return tarif.unite
    return formules[0].unite if formules else Formule.Unite.FORFAIT


def detail_prix(r, offre, formules):
    """Prix unitaire × quantité = montant de la réservation (la quantité vient de l'unité du tarif)."""
    unite = unite_offre(offre, formules)
    quantite = vitrine.quantite_defaut(unite, r.evenement)
    mot = UNITES.get(str(unite))
    if not mot:
        quantite = 1
    unitaire = centimes(r.montant / quantite) if quantite else r.montant
    return {"unitaire": unitaire, "quantite": quantite,
            "quantite_txt": f"{quantite} {mot}{'s' if quantite > 1 else ''}" if mot else "forfait",
            "total": r.montant}


def prix_offre(offre, formules, evenement):
    """Prix pour l'événement (tarif, sinon formule la moins chère × quantité par défaut), ou None."""
    fs = vitrine.formules_offre(offre, formules, evenement)
    if not fs:
        return None
    for f in fs:
        f["quantite"] = vitrine.quantite_defaut(f["unite"], evenement)
    return centimes(Decimal(str(vitrine.prix_des(offre, fs, evenement))))


# ------------------------------------------------------------------------------------------------ secours
def secours(evenement, type_service, user, nb=NB_SECOURS):
    """Prestataires de remplacement pour un service refusé (les moins chers d'abord)."""
    deja = set(evenement.reservations.values_list("prestataire_id", flat=True))
    exclus = deja | masques_de(user)
    offres = [o for o in PrestataireService.objects.filter(
                  actif=True, service__type=type_service,
                  prestataire__statut_validation=Prestataire.Validation.APPROUVE)
              .exclude(prestataire_id__in=exclus).select_related("service", "prestataire", "tarif")]
    if not offres:
        return []
    pids = {o.prestataire_id for o in offres}
    statuts = vitrine.statuts_pour(evenement, pids)                # « complet » : indisponible ou pris ce jour
    formules = defaultdict(list)
    for f in Formule.objects.filter(prestataire_id__in=pids, service__type=type_service).order_by("ordre", "pk"):
        formules[(f.prestataire_id, f.service_id)].append(f)
    candidats = []
    for o in offres:
        if statuts.get(o.prestataire_id) == "complet":
            continue
        prix = prix_offre(o, formules[(o.prestataire_id, o.service_id)], evenement)
        if prix is None or prix <= 0:
            continue
        candidats.append((prix, o.prestataire.nom.lower(), o.pk, o, prix))
    choisis, vus = [], set()
    for _, _, _, o, prix in sorted(candidats, key=lambda c: c[:3]):
        if o.prestataire_id in vus:
            continue
        essai = Reservation(evenement=evenement, prestataire=o.prestataire, service=o.service, montant=prix)
        if essai.conflit_disponibilite():                           # même règle que Reservation.clean
            continue
        vus.add(o.prestataire_id)
        choisis.append({"prestataire": o.prestataire, "service": o.service, "prix": prix})
        if len(choisis) == nb:
            break
    return choisis


def remplacer(evenement, user, prestataire_id, service_id):
    """Crée la réservation DEMANDÉE d'un secours proposé. Renvoie (réservation, None) ou (None, erreur)."""
    service = Service.objects.filter(pk=service_id).first()
    if service is None:
        return None, "Service introuvable."
    proposes = {s["prestataire"].pk: s for s in secours(evenement, service.type, user)}
    choix = proposes.get(prestataire_id)
    if choix is None or choix["service"].pk != service.pk:
        return None, "Ce prestataire n'est plus proposé en remplacement (déjà pris, masqué ou indisponible)."
    refusee = (evenement.reservations.filter(service__type=service.type, statut=S.ANNULEE)
               .order_by("-date_demande").first())               # le secours reprend le créneau du refus
    r = Reservation(evenement=evenement, prestataire=choix["prestataire"], service=service,
                    montant=choix["prix"], statut=S.DEMANDEE, creneau=refusee.creneau if refusee else None)
    try:
        r.full_clean()
    except ValidationError as e:
        return None, " ".join(e.messages)
    r.save()
    return r, None


# ------------------------------------------------------------------------------------------------ budget
def lire_montant(valeur):
    try:
        m = Decimal(str(valeur).replace(" ", "").replace(" ", "").replace(",", "."))
    except (InvalidOperation, ValueError):
        return None
    if not m.is_finite() or m < 0 or m > MONTANT_MAX:
        return None
    return centimes(m)


def enregistrer_budget(evenement, user, montant):
    budget, _ = BudgetEvenement.objects.update_or_create(evenement=evenement,
                                                         defaults={"organisateur": user, "montant_max": montant})
    return budget


def calcul_budget(resas, budget):
    confirme = sum((r.montant for r in resas if r.statut == S.CONFIRMEE), Decimal(0))
    demande = sum((r.montant for r in resas if r.statut == S.DEMANDEE), Decimal(0))
    total = confirme + demande
    maxi = budget.montant_max if budget else None
    base = max(maxi or 0, total) or Decimal(1)
    depasse = maxi is not None and total > maxi
    return {"confirme": confirme, "demande": demande, "total": total, "max": maxi,
            "pc_confirme": float(round(confirme * 100 / base, 1)), "pc_demande": float(round(demande * 100 / base, 1)),
            "depasse": depasse, "depassement": total - maxi if depasse else Decimal(0),
            "reste": maxi - total if maxi is not None and not depasse else None}


# ------------------------------------------------------------------------------------------------ notes, masque
def enregistrer_note(user, prestataire, texte):
    texte = (texte or "")[:3000]
    note, _ = NotePrivee.objects.update_or_create(organisateur=user, prestataire=prestataire,
                                                  defaults={"texte": texte})
    return note


def masquer(user, prestataire, raison=""):
    m, _ = PrestataireMasque.objects.update_or_create(organisateur=user, prestataire=prestataire,
                                                      defaults={"raison": (raison or "").strip()[:200]})
    return m


def reafficher(user, prestataire):
    PrestataireMasque.objects.filter(organisateur=user, prestataire=prestataire).delete()


# ------------------------------------------------------------------------------------------------ avis
def publier_avis(reservation, note, commentaire):
    """Un avis par réservation (Avis.clean : confirmée, événement terminé, pas encore d'avis).
    La note unique (1 à 5 étoiles) est reportée sur les trois critères du modèle."""
    try:
        note = int(note)
    except (TypeError, ValueError):
        return None, "Choisissez une note de 1 à 5 étoiles."
    if not 1 <= note <= 5:
        return None, "Choisissez une note de 1 à 5 étoiles."
    avis = Avis(reservation=reservation, note_qualite=note, note_ponctualite=note, note_elegance=note,
                commentaire=(commentaire or "").strip()[:1500])
    try:
        avis.full_clean()
        with transaction.atomic():
            avis.save()
    except ValidationError as e:
        return None, " ".join(e.messages)
    except IntegrityError:
        return None, "Cette réservation a déjà été évaluée."
    return avis, None


# ------------------------------------------------------------------------------------------------ page
def tableau(evenement, user):
    """Tout ce que la page affiche, en un nombre de requêtes constant (hors secours des lignes refusées)."""
    maintenant = timezone.now()
    resas = list(evenement.reservations.select_related("prestataire", "service", "avis")
                 .order_by("date_demande", "pk"))
    paires = {(r.prestataire_id, r.service_id) for r in resas}
    offres, formules = offres_et_formules(paires) if paires else ({}, {})
    pids = {r.prestataire_id for r in resas}
    notes = dict(NotePrivee.objects.filter(organisateur=user, prestataire_id__in=pids)
                 .values_list("prestataire_id", "texte")) if pids else {}
    historique = defaultdict(list)
    for h in (Reservation.objects.filter(prestataire_id__in=pids, evenement__organisateur=user, statut=S.CONFIRMEE,
                                         evenement__date_fin__lt=maintenant)
              .select_related("evenement", "avis").order_by("-evenement__date_debut")) if pids else []:
        a = h.avis_existant
        historique[h.prestataire_id].append({"titre": h.evenement.titre,
                                             "date": vitrine.date_courte(h.evenement.date_debut),
                                             "note": a.note_moyenne if a else None})
    masques = list(PrestataireMasque.objects.filter(organisateur=user).select_related("prestataire"))
    ids_masques = {m.prestataire_id for m in masques}

    # créneaux du 1er jour de l'événement, et ceux où chaque prestataire est libre
    jour = vitrine.jours_evenement(evenement)[0]
    creneaux_evt = [c for c in vitrine.CRENEAUX
                    if (jour, c) in creneaux_occupes(evenement.date_debut, evenement.date_fin)] or ["MATIN"]
    libres = vitrine.creneaux_bloques(evenement, pids) if pids else {}

    def creneau_de(r):
        if r.creneau in HEURES:
            return r.creneau
        ok = libres.get(r.prestataire_id, [True, True, True])
        return next((c for c in creneaux_evt if ok[vitrine.CRENEAUX.index(c)]), creneaux_evt[0])

    # une ligne par type de service
    par_type = defaultdict(list)
    for r in resas:
        par_type[r.service.type].append(r)
    lignes, fiches = [], {}
    for t in vitrine.ORDRE_TYPES:
        candidates = sorted(par_type.get(t, []), key=lambda r: (PRIORITE[r.statut], -r.date_demande.timestamp()))
        r = candidates[0] if candidates else None
        st = statut_ligne(r, maintenant)
        ligne = {"type": t, "nom": NOMS_TYPES[t], "r": r, "statut": st,
                 "autres": max(0, len([x for x in candidates if x.statut != S.ANNULEE]) - 1),
                 "relance_ok": bool(r and peut_relancer(r, maintenant)),
                 "relance_le": r.date_relance if r else None, "secours": []}
        if st["code"] == "refuse":
            ligne["secours"] = secours(evenement, t, user)
        lignes.append(ligne)

    # fiches du tiroir (une par réservation affichée ou en cours)
    for r in resas:
        offre = offres.get((r.prestataire_id, r.service_id))
        fs = formules.get((r.prestataire_id, r.service_id), [])
        prix = detail_prix(r, offre, fs)
        c = creneau_de(r)
        fiches[r.pk] = {
            "id": r.pk, "prestataire": r.prestataire_id, "nom": r.prestataire.nom, "service": r.service.nom,
            "type": NOMS_TYPES.get(r.service.type, ""), "statut": statut_ligne(r, maintenant)["libelle"], "statut_code": statut_ligne(r, maintenant)["code"],
            "evenement": evenement.titre, "date": vitrine.date_courte(evenement.date_debut),
            "creneau": f"{LIBELLES_CRENEAU[c]} · {HEURES[c]}",
            "unitaire": montant_fr(prix["unitaire"]), "quantite": prix["quantite_txt"], "total": montant_fr(prix["total"]),
            "note": notes.get(r.prestataire_id, ""), "historique": historique.get(r.prestataire_id, []),
            "masque": r.prestataire_id in ids_masques,
        }
        r.prix = prix
        r.creneau = c

    # planning du jour J : les réservations en cours, triées par créneau, puis les services à trouver
    ordre_c = {c: i for i, c in enumerate(vitrine.CRENEAUX)}
    planning = [{"heure": HEURES[l["r"].creneau], "creneau": LIBELLES_CRENEAU[l["r"].creneau], "ligne": l}
                for l in lignes if l["r"] is not None and l["r"].statut != S.ANNULEE]
    planning.sort(key=lambda p: (ordre_c[p["ligne"]["r"].creneau], vitrine.ORDRE_TYPES.index(p["ligne"]["type"])))
    manquants = [l["nom"] for l in lignes if l["r"] is None or l["r"].statut == S.ANNULEE]

    # chiffres
    budget = BudgetEvenement.objects.filter(evenement=evenement).first()
    confirmes = {l["type"] for l in lignes if l["statut"]["code"] == "confirme"}
    sans_reponse = sum(1 for r in resas if r.statut == S.DEMANDEE and maintenant - r.date_demande > SANS_REPONSE)
    demandes = {"total": len(resas), "repondues": sum(1 for r in resas if r.statut != S.DEMANDEE),
                "sans_reponse": sans_reponse}
    segments = [{"nom": l["nom"], "code": l["statut"]["code"]} for l in lignes]

    apres = [r for r in resas if r.statut == S.CONFIRMEE]
    return {
        "lignes": lignes, "fiches": fiches, "planning": planning, "manquants": manquants,
        "budget": calcul_budget(resas, budget), "services": {"confirmes": len(confirmes), "total": len(lignes),
                                                             "segments": segments},
        "demandes": demandes, "apres": apres, "passe": est_passe(evenement), "masques": masques,
        "jours": jours_restants(evenement),
    }
