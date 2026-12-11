"""Calculs de l'espace prestataire (tarifs, disponibilités) et des avis, partagés par les vues.

Aucune requête dans les gabarits : tout est préparé ici en listes / dictionnaires simples.
"""
import calendar
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Avg, Count, ExpressionWrapper, F, FloatField, OuterRef, Subquery, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import (Avis, Indisponibilite, Prestataire, Reservation, Tarif,
                     creneaux_occupes)

MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre")
JOURS_COURTS = ("Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim")
JOURS_LONGS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
CRENEAUX = list(Indisponibilite.Creneau.choices)


def aujourdhui():
    return timezone.localdate()


def nom_mois(jour):
    return f"{MOIS[jour.month - 1]} {jour.year}"


def lire_mois(valeur, defaut=None):
    """« 2026-12 » → date(2026, 12, 1) ; sinon le mois en cours."""
    try:
        annee, mois = (int(x) for x in (valeur or "").split("-")[:2])
        return date(annee, mois, 1)
    except (TypeError, ValueError):
        d = defaut or aujourdhui()
        return d.replace(day=1)


def lire_lundi(valeur):
    """« 2026-12-09 » → le lundi de cette semaine ; sinon le lundi de la semaine en cours."""
    try:
        d = date.fromisoformat(valeur or "")
    except ValueError:
        d = aujourdhui()
    return d - timedelta(days=d.weekday())


def mois_voisins(premier):
    precedent = (premier - timedelta(days=1)).replace(day=1)
    suivant = (premier + timedelta(days=32)).replace(day=1)
    return precedent, suivant


def semaines_du_mois(premier):
    """Semaines (lundi → dimanche) qui couvrent le mois ; les jours hors du mois sont inclus (cases grisées)."""
    return calendar.Calendar(firstweekday=0).monthdatescalendar(premier.year, premier.month)


# ---------------------------------------------------------------------------------------------- avis
def avec_stats_avis(qs):
    """Annote ``avis_moyenne`` et ``avis_nb`` (sous-requêtes : pas de doublons avec les autres jointures)."""
    avis = Avis.objects.filter(reservation__prestataire=OuterRef("pk")).values("reservation__prestataire")
    moyenne = ExpressionWrapper((F("note_qualite") + F("note_ponctualite") + F("note_elegance")) / 3.0,
                                output_field=FloatField())
    return qs.annotate(
        avis_nb=Coalesce(Subquery(avis.annotate(n=Count("pk")).values("n")[:1]), Value(0)),
        avis_moyenne=Subquery(avis.annotate(m=Avg(moyenne)).values("m")[:1], output_field=FloatField()),
    )


# ---------------------------------------------------------------------------------------------- tarifs
def _quantites(evenement):
    heures = Decimal(max((evenement.date_fin - evenement.date_debut).total_seconds(), 3600)) / Decimal(3600)
    return {"nb_personnes": evenement.capacite or 1, "nb_heures": heures.quantize(Decimal("0.1"))}


def prix_evenement(offre, evenement):
    """Prix d'une offre pour un événement (capacité = nombre de personnes, durée = nombre d'heures)."""
    tarif = offre.tarif_existant
    if tarif is None:
        return None
    return tarif.prix_pour(evenement.date_debut, **_quantites(evenement))


def tarifs_pour_evenement(evenement):
    """{"<prestataire>-<service>": "prix"} de toutes les offres actives tarifées des prestataires approuvés :
    le formulaire de réservation pré-remplit le montant quand on change de prestataire ou de service."""
    q = _quantites(evenement)
    tarifs = (Tarif.objects.filter(prestataire_service__actif=True,
                                   prestataire_service__prestataire__statut_validation=Prestataire.Validation.APPROUVE)
              .select_related("prestataire_service"))
    return {f"{t.prestataire_service.prestataire_id}-{t.prestataire_service.service_id}":
            str(t.prix_pour(evenement.date_debut, **q)) for t in tarifs}


def calendrier_prix(tarif, premier, prix_base=None, majoration=None):
    """Semaines du mois, chaque jour avec son prix (unité : 1 personne / 1 heure) et s'il est majoré."""
    prix_base = Decimal(prix_base if prix_base is not None else (tarif.prix_base if tarif else 0) or 0)
    majoration = int(majoration if majoration is not None else (tarif.majoration_weekend if tarif else 0) or 0)
    semaines = []
    for semaine in semaines_du_mois(premier):
        jours = []
        for j in semaine:
            majore = Tarif.est_majore(j)
            prix = prix_base * (Decimal(100 + majoration) / 100 if majore else 1)
            jours.append({"date": j, "dans_mois": j.month == premier.month, "majore": majore,
                          "prix": prix.quantize(Decimal("1")), "aujourdhui": j == aujourdhui()})
        semaines.append(jours)
    return semaines


# ---------------------------------------------------------------------------------------------- disponibilités
def etats_creneaux(prestataire, debut, fin):
    """{(date, créneau): {"etat": ouvert|ferme|reserve, "titre", "motif"}} pour chaque jour de [debut, fin]."""
    fermes = prestataire.creneaux_fermes(debut, fin)
    reserves = prestataire.creneaux_reserves(debut, fin)
    etats, jour = {}, debut
    while jour <= fin:
        for code, _ in CRENEAUX:
            cle = (jour, code)
            if cle in reserves:
                etats[cle] = {"etat": "reserve", "titre": reserves[cle], "motif": ""}
            elif cle in fermes:
                etats[cle] = {"etat": "ferme", "titre": "", "motif": fermes[cle]}
            else:
                etats[cle] = {"etat": "ouvert", "titre": "", "motif": ""}
        jour += timedelta(days=1)
    return etats


def evenements_par_jour(prestataire, debut, fin):
    """{date: nombre d'événements distincts confirmés ce jour-là}."""
    resas = (prestataire.reservations.filter(statut=Reservation.Statut.CONFIRMEE)
             .filter(evenement__date_debut__date__lte=fin, evenement__date_fin__date__gte=debut)
             .select_related("evenement"))
    par_jour = {}
    for r in resas:
        for jour, _ in creneaux_occupes(r.evenement.date_debut, r.evenement.date_fin):
            if debut <= jour <= fin:
                par_jour.setdefault(jour, set()).add(r.evenement_id)
    return {j: len(evts) for j, evts in par_jour.items()}


def planning_semaine(prestataire, lundi):
    """Planning « Mes créneaux » : 7 colonnes × 3 lignes, et les 3 chiffres du bas."""
    jours = [lundi + timedelta(days=i) for i in range(7)]
    dimanche = jours[-1]
    etats = etats_creneaux(prestataire, lundi, dimanche)
    today = aujourdhui()
    lignes = []
    for code, libelle in CRENEAUX:
        cases = []
        for j in jours:
            e = etats[(j, code)]
            cases.append({"date": j, "creneau": code, "cle": f"{j.isoformat()}|{code}", "passe": j < today,
                          "libelle": f"{JOURS_LONGS[j.weekday()]} {j.day} {MOIS[j.month - 1]}, {libelle.lower()}",
                          **e})
        lignes.append({"code": code, "libelle": libelle, "cases": cases})
    valeurs = [e["etat"] for e in etats.values()]
    par_jour = evenements_par_jour(prestataire, lundi, dimanche)
    return {
        "jours": [{"date": j, "court": JOURS_COURTS[j.weekday()], "aujourdhui": j == today} for j in jours],
        "lignes": lignes,
        "stats": {"ouverts": valeurs.count("ouvert"), "reserves": valeurs.count("reserve"),
                  "jours_charges": sum(1 for n in par_jour.values() if n >= 2)},
    }


def basculer_creneaux(prestataire, cles, fermer, motif=""):
    """Ouvre ou ferme une liste de créneaux (« AAAA-MM-JJ|CRENEAU »). Les jours passés et les créneaux réservés
    sont ignorés. Renvoie (modifiés, refusés) : listes de {"cle", "etat"} et de {"cle", "raison"}."""
    valides = set(Indisponibilite.Creneau.values)
    today = aujourdhui()
    demandes = []
    for cle in cles[:200]:
        try:
            jour_txt, code = cle.split("|")
            jour = date.fromisoformat(jour_txt)
        except ValueError:
            continue
        if code in valides:
            demandes.append((jour, code, cle))
    if not demandes:
        return [], []
    debut, fin = min(d[0] for d in demandes), max(d[0] for d in demandes)
    reserves = prestataire.creneaux_reserves(debut, fin)
    modifies, refuses = [], []
    for jour, code, cle in demandes:
        if jour < today:
            refuses.append({"cle": cle, "raison": "Ce jour est passé."})
        elif (jour, code) in reserves:
            refuses.append({"cle": cle, "raison": f"Réservé (« {reserves[(jour, code)]} ») : impossible de le fermer."})
        elif fermer:
            Indisponibilite.objects.get_or_create(prestataire=prestataire, date=jour, creneau=code,
                                                  defaults={"motif": motif[:120]})
            modifies.append({"cle": cle, "etat": "ferme"})
        else:
            prestataire.indisponibilites.filter(date=jour, creneau=code).delete()
            modifies.append({"cle": cle, "etat": "ouvert"})
    return modifies, refuses


def copier_semaine_sur_mois(prestataire, lundi):
    """Reproduit les créneaux ouverts / fermés de la semaine (jour par jour) sur les autres jours du mois
    du lundi, à partir d'aujourd'hui. Les créneaux réservés (source ou cible) ne changent pas.
    Renvoie (nombre de jours modifiés, nombre de créneaux réservés laissés tels quels)."""
    source = etats_creneaux(prestataire, lundi, lundi + timedelta(days=6))
    premier = lundi.replace(day=1)
    dernier = date(premier.year, premier.month, calendar.monthrange(premier.year, premier.month)[1])
    debut = max(premier, aujourdhui())
    if debut > dernier:
        return 0, 0
    cibles = etats_creneaux(prestataire, debut, dernier)
    semaine = {lundi + timedelta(days=i) for i in range(7)}
    jours_modifies, ignores = set(), 0
    a_creer, a_ouvrir = [], []
    for (jour, code), cible in cibles.items():
        if jour in semaine:
            continue
        modele = source[(lundi + timedelta(days=jour.weekday()), code)]["etat"]
        if modele == "reserve" or modele == cible["etat"]:
            continue
        if cible["etat"] == "reserve":
            ignores += 1
            continue
        if modele == "ferme":
            a_creer.append(Indisponibilite(prestataire=prestataire, date=jour, creneau=code))
        else:
            a_ouvrir.append((jour, code))
        jours_modifies.add(jour)
    Indisponibilite.objects.bulk_create(a_creer, ignore_conflicts=True)
    for jour, code in a_ouvrir:
        prestataire.indisponibilites.filter(date=jour, creneau=code).delete()
    return len(jours_modifies), ignores


def calendrier_organisateur(prestataire, mois_txt):
    """Mini-calendrier en lecture seule de la fiche : chaque jour libre / partiel / pris, et ses 3 créneaux."""
    premier = lire_mois(mois_txt)
    semaines = semaines_du_mois(premier)
    debut, fin = semaines[0][0], semaines[-1][-1]
    etats = etats_creneaux(prestataire, debut, fin)
    today = aujourdhui()
    grille, details = [], {}
    for semaine in semaines:
        ligne = []
        for j in semaine:
            creneaux = [{"code": code, "libelle": lib, "libre": etats[(j, code)]["etat"] == "ouvert"}
                        for code, lib in CRENEAUX]
            nb_libres = sum(c["libre"] for c in creneaux)
            statut = "libre" if nb_libres == 3 else ("partiel" if nb_libres else "pris")
            ligne.append({"date": j, "dans_mois": j.month == premier.month, "statut": statut, "passe": j < today,
                          "aujourdhui": j == today, "nb_libres": nb_libres})
            details[j.isoformat()] = {"titre": f"{JOURS_LONGS[j.weekday()]} {j.day} {MOIS[j.month - 1]}",
                                      "creneaux": {c["code"]: c["libre"] for c in creneaux}}
        grille.append(ligne)
    precedent, suivant = mois_voisins(premier)
    jour_choisi = today if today.month == premier.month and today.year == premier.year else premier
    choisi = details[jour_choisi.isoformat()]
    return {"dispo_jour_titre": choisi["titre"],
            "dispo_jour_creneaux": [{"code": code, "libelle": lib, "libre": choisi["creneaux"][code]}
                                    for code, lib in CRENEAUX],"dispo_mois": premier, "dispo_mois_nom": nom_mois(premier), "dispo_grille": grille,
            "dispo_details": details, "dispo_precedent": precedent, "dispo_suivant": suivant,
            "dispo_jour": jour_choisi.isoformat(), "dispo_jours_noms": JOURS_COURTS,
            "dispo_creneaux": CRENEAUX}
