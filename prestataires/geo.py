"""Coordonnées des villes tunisiennes (sans géocodage externe) et positions de la carte du matching.

Un prestataire sans latitude / longitude est placé au centre de sa ville ; un événement, au lieu choisi sur la
carte (LieuEvenement), sinon à la ville (ou à une ville citée dans l'adresse) de son lieu, sinon à Tunis.
"""
import math
import unicodedata

# (latitude, longitude) du centre-ville
VILLES = {
    "tunis": (36.8065, 10.1815), "la marsa": (36.8782, 10.3247), "carthage": (36.8528, 10.3233),
    "sidi bou said": (36.8687, 10.3416), "la goulette": (36.8181, 10.3050), "ariana": (36.8665, 10.1647),
    "ben arous": (36.7531, 10.2189), "manouba": (36.8081, 10.0972), "gammarth": (36.9180, 10.2870),
    "bizerte": (37.2744, 9.8739), "tabarka": (36.9544, 8.7580), "beja": (36.7256, 9.1817),
    "jendouba": (36.5011, 8.7802), "le kef": (36.1742, 8.7049), "siliana": (36.0849, 9.3708),
    "zaghouan": (36.4029, 10.1429), "nabeul": (36.4561, 10.7376), "hammamet": (36.4000, 10.6167),
    "kelibia": (36.8476, 11.0939), "sousse": (35.8256, 10.6411), "port el kantaoui": (35.8920, 10.5950),
    "monastir": (35.7643, 10.8113), "mahdia": (35.5047, 11.0622), "kairouan": (35.6781, 10.0963),
    "sfax": (34.7406, 10.7603), "gabes": (33.8815, 10.0982), "djerba": (33.8076, 10.8451),
    "houmt souk": (33.8758, 10.8575), "zarzis": (33.5040, 11.1122), "medenine": (33.3549, 10.5055),
    "tataouine": (32.9297, 10.4518), "tozeur": (33.9197, 8.1335), "gafsa": (34.4250, 8.7842),
    "kasserine": (35.1676, 8.8365), "sidi bouzid": (35.0382, 9.4849), "kebili": (33.7044, 8.9690),
    "douz": (33.4570, 9.0200),
}
ALIAS = {"le kef": ("kef", "el kef"), "beja": ("bja",), "gabes": ("gabès",), "djerba": ("jerba",),
         "sidi bou said": ("sidi bou saïd", "sidi bousaid"), "tunis": ("tunis centre",)}
DEFAUT = VILLES["tunis"]


def normaliser(texte):
    """« Béja » → « beja », « Sidi Bou Saïd » → « sidi bou said »."""
    t = unicodedata.normalize("NFKD", str(texte or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(t.replace("-", " ").replace("'", " ").split())


_INDEX = {normaliser(k): v for k, v in VILLES.items()}
for _ville, _noms in ALIAS.items():
    for _n in _noms:
        _INDEX[normaliser(_n)] = VILLES[_ville]


def coord_ville(texte):
    """Coordonnées d'une ville (nom exact, ou ville citée dans le texte : « Avenue X, Sousse »), sinon None."""
    t = normaliser(texte)
    if not t:
        return None
    if t in _INDEX:
        return _INDEX[t]
    for nom in sorted(_INDEX, key=len, reverse=True):        # « la marsa » avant « marsa »
        if f" {nom} " in f" {t} ":
            return _INDEX[nom]
    return None


def position_prestataire(p):
    if p.latitude is not None and p.longitude is not None:
        return float(p.latitude), float(p.longitude)
    return coord_ville(p.ville)


def position_evenement(evenement):
    """{nom, lat, lng, rayon, enregistre} : le lieu de la carte s'il existe, sinon la ville du lieu."""
    from .models import LieuEvenement
    lieu = LieuEvenement.objects.filter(evenement=evenement).first()
    if lieu is not None:
        return {"nom": lieu.nom, "lat": float(lieu.latitude), "lng": float(lieu.longitude),
                "rayon": lieu.rayon_km, "enregistre": True}
    l = evenement.lieu if evenement.lieu_id else None
    coord = (coord_ville(l.ville) or coord_ville(l.adresse)) if l else None
    nom = (f"{l.nom}, {l.ville}" if l.ville else l.nom) if l else "Tunis"
    if coord is None:
        coord, nom = DEFAUT, nom if l else "Tunis"
    return {"nom": nom, "lat": coord[0], "lng": coord[1], "rayon": 80, "enregistre": False}


def haversine(a, b):
    """Distance en km entre deux points (lat, lng) en degrés (rayon terrestre 6371 km)."""
    lat1, lng1, lat2, lng2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))
