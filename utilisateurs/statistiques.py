"""Tâche 24 : statistiques des comptes (fonctions pures, nombre de requêtes borné : agrégations et TruncDay/TruncWeek).

Sources :
- comptes : ``Utilisateur`` (``date_joined``, ``last_login``, ``is_active``, ``double_auth_active``) ;
- connexions : ``SessionActive`` (``date_connexion``, ``methode``). C'est la seule source qui enregistre TOUTES les
  méthodes : le journal ne trace pas les connexions par mot de passe. Limite : une session fermée (déconnexion,
  « fermer la session », expiration) disparaît ; les chiffres sont donc un minimum (voir RAPPORT_TACHE_24.md) ;
- connexions bloquées : journal (``CONNEXION_BLOQUEE``) ;
- invitations : journal (``INVITATION``) et ``core.permissions.compte_non_active`` (même définition, en SQL).

Les comptes anonymisés (adresse ``…@evenza.invalid``) sont exclus partout.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django import forms
from django.db.models import Count, Exists, OuterRef, Q
from django.db.models.functions import TruncDay, TruncWeek
from django.utils import timezone

from .models import CleAcces, JournalAction, SessionActive, Utilisateur
from .securite import DOMAINE_ANONYME

A = JournalAction.Action
M = SessionActive.Methode
R = Utilisateur.Role

PERIODES = (("7j", "7 derniers jours", 7), ("30j", "30 derniers jours", 30), ("90j", "90 derniers jours", 90),
            ("12m", "12 derniers mois", 365))
PERIODE_DEFAUT = "30j"
JOURS_INACTIVITE = 90

# Méthodes regroupées pour la lecture (codes de SessionActive.Methode)
METHODES = (("Mot de passe", (M.MOT_DE_PASSE, M.DOUBLE_AUTH)), ("Face ID", (M.FACE_ID,)),
            ("Lien e-mail", (M.LIEN,)), ("Google", (M.GOOGLE, M.GOOGLE_CODE)),
            ("Méthode non enregistrée", (M.INCONNUE,)))   # Tâche 29 : « Autre » laissait croire à une méthode inconnue
NON_ENREGISTREE = "Méthode non enregistrée"


class PeriodeForm(forms.Form):
    periode = forms.ChoiceField(required=False, choices=[(c, l) for c, l, _ in PERIODES])


@dataclass(frozen=True)
class Periode:
    cle: str
    libelle: str
    jours: int
    debut: datetime          # inclus
    fin: datetime            # exclu (demain à minuit : la journée en cours est comptée)
    debut_precedente: datetime

    @property
    def par_semaine(self):
        return self.jours > 31

    @property
    def libelle_precedente(self):
        return "aux 12 mois précédents" if self.cle == "12m" else f"aux {self.jours} jours précédents"

    @property
    def libelle_court(self):
        """Tâche 29 : variation abrégée sous le chiffre des tuiles (le texte complet reste dans title et sr-only)."""
        return "vs 12 mois précédents" if self.cle == "12m" else f"vs {self.jours} j précédents"


def periode(cle=None, aujourd_hui=None):
    """Période de ``jours`` jours se terminant aujourd'hui (inclus) ; clé inconnue : 30 jours."""
    cle = cle if cle in {c for c, _, _ in PERIODES} else PERIODE_DEFAUT
    libelle, jours = next((l, j) for c, l, j in PERIODES if c == cle)
    jour = aujourd_hui or timezone.localdate()
    fin = timezone.make_aware(datetime.combine(jour + timedelta(days=1), time.min))
    debut = fin - timedelta(days=jours)
    return Periode(cle, libelle, jours, debut, fin, debut - timedelta(days=jours))


def periode_depuis_get(get):
    form = PeriodeForm(get)
    return periode(form.cleaned_data.get("periode") if form.is_valid() else None)


def comptes():
    """Tous les comptes, sauf les anonymisés."""
    return Utilisateur.objects.exclude(email__iendswith="@" + DOMAINE_ANONYME)


def _sans_anonymes(qs, champ):
    return qs.exclude(**{f"{champ}__email__iendswith": "@" + DOMAINE_ANONYME})


def variation(actuel, precedent):
    """Écart avec la période précédente : sens (hausse / baisse / stable), texte lisible et pourcentage."""
    ecart = actuel - precedent
    if ecart == 0:
        return {"sens": "stable", "fleche": "→", "texte": "stable", "ecart": 0}
    pct = f" ({'+' if ecart > 0 else '−'}{round(abs(ecart) * 100 / precedent)} %)" if precedent else ""
    return {"sens": "hausse" if ecart > 0 else "baisse", "fleche": "↑" if ecart > 0 else "↓",
            "texte": f"{'+' if ecart > 0 else '−'}{abs(ecart)}{pct}", "ecart": ecart}


# ====================================================================== calculs
def chiffres_cles(p):
    """Chiffres clés (2 requêtes) : état actuel et compteurs de la période / de la période précédente."""
    en_attente = Q(is_active=True, last_login__isnull=True, password__startswith="!")   # compte_non_active, en SQL
    c = comptes().aggregate(
        total=Count("pk"), actifs=Count("pk", filter=Q(is_active=True)),
        desactives=Count("pk", filter=Q(is_active=False)),
        jamais_connectes=Count("pk", filter=Q(last_login__isnull=True)),
        invitations_attente=Count("pk", filter=en_attente),
        total_debut=Count("pk", filter=Q(date_joined__lt=p.debut)),
        crees=Count("pk", filter=Q(date_joined__gte=p.debut, date_joined__lt=p.fin)),
        crees_prec=Count("pk", filter=Q(date_joined__gte=p.debut_precedente, date_joined__lt=p.debut)),
        connectes=Count("pk", filter=Q(last_login__gte=p.debut, last_login__lt=p.fin)),
    )
    s = _sans_anonymes(SessionActive.objects.filter(date_connexion__gte=p.debut_precedente,
                                                    date_connexion__lt=p.fin), "utilisateur").aggregate(
        connexions=Count("pk", filter=Q(date_connexion__gte=p.debut)),
        connexions_prec=Count("pk", filter=Q(date_connexion__lt=p.debut)))
    c.update(s)
    return c


def repartition_roles():
    """Comptes actifs par rôle, dans l'ordre des rôles (1 requête)."""
    n = dict(comptes().filter(is_active=True).values_list("role").annotate(n=Count("pk")).order_by())
    return [{"cle": code, "libelle": libelle, "n": n.get(code, 0)} for code, libelle in R.choices]


def _serie(qs, champ, p):
    """Comptage par jour (≤ 31 jours) ou par semaine (lundi), zéros compris (1 requête)."""
    tronc = (TruncWeek if p.par_semaine else TruncDay)(champ, tzinfo=timezone.get_current_timezone())
    valeurs = {}
    for moment, n in qs.annotate(t=tronc).values_list("t").annotate(n=Count("pk")).order_by():
        jour = moment.date() if isinstance(moment, datetime) else moment
        valeurs[jour] = valeurs.get(jour, 0) + n
    premier = timezone.localtime(p.debut).date()
    dernier = timezone.localtime(p.fin).date() - timedelta(days=1)
    pas = 7 if p.par_semaine else 1
    jour = premier - timedelta(days=premier.weekday()) if p.par_semaine else premier
    serie = []
    while jour <= dernier:
        serie.append({"jour": jour, "n": valeurs.get(jour, 0)})
        jour += timedelta(days=pas)
    return serie


def inscriptions(p):
    return _serie(comptes().filter(date_joined__gte=p.debut, date_joined__lt=p.fin), "date_joined", p)


def _sessions(p):
    return _sans_anonymes(SessionActive.objects.filter(date_connexion__gte=p.debut, date_connexion__lt=p.fin),
                          "utilisateur")


def connexions(p):
    return _serie(_sessions(p), "date_connexion", p)


def connexions_par_methode(p):
    """Connexions de la période par méthode regroupée (1 requête)."""
    n = dict(_sessions(p).values_list("methode").annotate(n=Count("pk")).order_by())
    return [{"libelle": libelle, "n": sum(n.get(c, 0) for c in codes), "attenue": libelle == NON_ENREGISTREE}
            for libelle, codes in METHODES]


def securite(p):
    """Part des comptes actifs protégés (double authentification ou clé Face ID), globale et chez les
    administrateurs, et connexions bloquées (2 requêtes)."""
    protege = Q(double_auth_active=True) | Q(_cle=True)
    s = comptes().filter(is_active=True).annotate(
        _cle=Exists(CleAcces.objects.filter(utilisateur=OuterRef("pk")))).aggregate(
        actifs=Count("pk"), proteges=Count("pk", filter=protege),
        admins=Count("pk", filter=Q(role=R.ADMIN)), admins_proteges=Count("pk", filter=Q(role=R.ADMIN) & protege))
    b = _sans_anonymes(JournalAction.objects.filter(action=A.CONNEXION_BLOQUEE, date__gte=p.debut_precedente,
                                                     date__lt=p.fin), "cible").aggregate(
        bloquees=Count("pk", filter=Q(date__gte=p.debut)), bloquees_prec=Count("pk", filter=Q(date__lt=p.debut)))
    s.update(b, part=_pct(s["proteges"], s["actifs"]), part_admins=_pct(s["admins_proteges"], s["admins"]))
    return s


def activite(aujourd_hui=None):
    """Comptes actifs inactifs depuis plus de 90 jours (déjà connectés) et taux d'activation des invitations
    (comptes invités qui ont choisi un mot de passe ou se sont connectés). 1 requête."""
    limite = timezone.now() - timedelta(days=JOURS_INACTIVITE)
    invite = Exists(JournalAction.objects.filter(cible=OuterRef("pk"), action=A.INVITATION))
    a = comptes().annotate(_invite=invite).aggregate(
        inactifs=Count("pk", filter=Q(is_active=True, last_login__lt=limite)),
        invites=Count("pk", filter=Q(_invite=True)),
        invites_actives=Count("pk", filter=Q(_invite=True) & (Q(last_login__isnull=False)
                                                               | ~Q(password__startswith="!"))))
    a["taux_activation"] = _pct(a["invites_actives"], a["invites"])
    return a


def _pct(n, total):
    return round(n * 100 / total) if total else None


def carte_vue_ensemble():
    """Trois chiffres pour la carte « Utilisateurs » de la vue d'ensemble (1 requête)."""
    p = periode("30j")
    return comptes().aggregate(actifs=Count("pk", filter=Q(is_active=True)),
                               nouveaux=Count("pk", filter=Q(date_joined__gte=p.debut)),
                               invitations=Count("pk", filter=Q(is_active=True, last_login__isnull=True,
                                                                password__startswith="!")))


# ====================================================================== graphiques SVG (géométrie seulement)
LARGEUR, HAUTEUR, MARGE_G, MARGE_B, MARGE_H = 640, 220, 36, 28, 14


def _etiquette(jour, p):
    return jour.strftime("%d/%m") if not p.par_semaine or p.jours <= 90 else jour.strftime("%d/%m/%y")


def _pas_rond(maximum, intervalles=4):
    """Tâche 29 : pas « rond » (1, 2, 5, 10, 20, 50…) donnant au plus ``intervalles`` graduations au-dessus de 0."""
    maximum, base = max(maximum, 1), 1
    while True:
        for m in (1, 2, 5):
            if -(-maximum // (m * base)) <= intervalles:
                return m * base
        base *= 10


def _haut_rond(maximum):
    """Valeur maximale de l'axe : arrondie au-dessus, sur un multiple du pas rond."""
    pas = _pas_rond(maximum)
    return pas * -(-max(maximum, 1) // pas)


def _graduations(maximum):
    pas, haut = _pas_rond(maximum), _haut_rond(maximum)
    return [{"valeur": v, "y": round(HAUTEUR - MARGE_B - (v / haut) * (HAUTEUR - MARGE_B - MARGE_H), 1)}
            for v in range(0, haut + 1, pas)]


def courbe(serie, p):
    """Coordonnées d'une courbe (inscriptions) : points, chemin de l'aire, graduations, étiquettes d'axe."""
    n = len(serie)
    haut = _haut_rond(max([s["n"] for s in serie] + [1]))      # axe arrondi : la courbe suit les graduations
    utile_l, utile_h = LARGEUR - MARGE_G - 12, HAUTEUR - MARGE_B - MARGE_H
    points = []
    for i, s in enumerate(serie):
        x = MARGE_G + (utile_l * i / (n - 1) if n > 1 else utile_l / 2)
        y = HAUTEUR - MARGE_B - (s["n"] / haut) * utile_h
        points.append({"x": round(x, 1), "y": round(y, 1), "n": s["n"], "jour": s["jour"],
                       "etiquette": _etiquette(s["jour"], p)})
    trace = " ".join(f"{pt['x']},{pt['y']}" for pt in points)
    base = HAUTEUR - MARGE_B
    aire = f"M{points[0]['x']},{base} L{trace.replace(' ', ' L')} L{points[-1]['x']},{base} Z" if points else ""
    return {"points": points, "trace": trace, "aire": aire, "graduations": _graduations(haut),
            "axe": _axe(points), "largeur": LARGEUR, "hauteur": HAUTEUR, "marge_g": MARGE_G, "base": base,
            "total": sum(s["n"] for s in serie), "vide": not any(s["n"] for s in serie)}


def barres(serie, p):
    """Coordonnées de barres verticales (connexions)."""
    n = max(len(serie), 1)
    haut = _haut_rond(max([s["n"] for s in serie] + [1]))
    utile_l, utile_h = LARGEUR - MARGE_G - 12, HAUTEUR - MARGE_B - MARGE_H
    pas = utile_l / n
    largeur = max(min(pas * 0.8, 36), 3)                        # Tâche 29 : barres plus larges (relatives au pas)
    items = []
    for i, s in enumerate(serie):
        h = (s["n"] / haut) * utile_h
        items.append({"x": round(MARGE_G + pas * i + (pas - largeur) / 2, 1), "y": round(HAUTEUR - MARGE_B - h, 1),
                      "l": round(largeur, 1), "h": round(h, 1), "n": s["n"], "jour": s["jour"],
                      "etiquette": _etiquette(s["jour"], p), "cx": round(MARGE_G + pas * i + pas / 2, 1)})
    return {"barres": items, "graduations": _graduations(haut), "axe": _axe_hebdo(items, p), "largeur": LARGEUR,
            "hauteur": HAUTEUR, "marge_g": MARGE_G, "base": HAUTEUR - MARGE_B,
            "total": sum(s["n"] for s in serie), "vide": not any(s["n"] for s in serie)}


def _axe_hebdo(barres, p):
    """Tâche 29 : une date par semaine sous les barres journalières (de la plus récente vers l'arrière) ; en
    vue par semaine, une étiquette sur quatre."""
    if not barres:
        return []
    pas = 7 if not p.par_semaine else 4
    indices = sorted(range(len(barres) - 1, -1, -pas))
    return [{"x": barres[i]["cx"], "texte": barres[i]["etiquette"]} for i in indices]


def _axe(points, cle="x"):
    """Trois étiquettes d'axe au plus (début, milieu, fin) : lisible même sur 31 jours."""
    if not points:
        return []
    choix = {0, len(points) // 2, len(points) - 1}
    return [{"x": points[i][cle], "texte": points[i]["etiquette"]} for i in sorted(choix)]


def barres_horizontales(lignes):
    """Barres horizontales (rôles, méthodes) : largeur en pourcentage du maximum, part du total."""
    haut = max([l["n"] for l in lignes] + [1])
    total = sum(l["n"] for l in lignes)
    return {"lignes": [dict(l, px=round(l["n"] * 355 / haut, 1), part=_pct(l["n"], total) or 0,
                            y=i * 34) for i, l in enumerate(lignes)],
            "hauteur": len(lignes) * 34, "total": total, "vide": total == 0}
