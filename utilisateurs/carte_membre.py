"""Tâche 19 : carte de membre 3D (« Mon profil » → « Ma carte »).

- La carte est rendue dans la page « Mon profil », dans un ``<dialog>`` fermé ; sans JavaScript, « Ma carte » mène à
  ``/comptes/profil/carte/`` (même carte, à plat).
- Le QR code du verso ne contient AUCUNE donnée personnelle : seulement l'adresse de vérification
  ``…/comptes/carte/verifier/<jeton>/``. Le jeton est l'identifiant du compte signé (``django.core.signing``) : il ne
  peut pas être fabriqué sans la SECRET_KEY.
- La vérification est réservée à l'administrateur et à l'organisateur (core.permissions.peut_verifier_carte) et
  journalisée (CARTE_VERIFIEE, compte visé).
"""
import math

import segno
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core import signing
from django.shortcuts import render
from django.urls import reverse
from django.utils.html import mark_safe
from django.views import View

from core.mixins import PermissionRequiseMixin
from core.permissions import peut_verifier_carte

from . import centre_securite
from .emails import url_absolue
from .journal import journaliser
from .models import JournalAction, Utilisateur
from .securite import est_anonymise

SEL = "evenza.carte_membre"
ANNEAU_RAYON = 15                     # petit anneau du score, SVG de 36 px


def jeton(compte):
    """Identifiant du compte signé (aucune autre donnée). Ex. « MTI:1s9Xb… »."""
    return signing.dumps(compte.pk, salt=SEL, compress=True)


def compte_du_jeton(valeur):
    """Le compte désigné par un jeton intact, ou None (jeton modifié, compte inexistant)."""
    try:
        pk = signing.loads(valeur, salt=SEL)
    except signing.BadSignature:
        return None
    if not isinstance(pk, int):
        return None
    return Utilisateur.objects.filter(pk=pk).first()


def carte_valide(compte):
    return compte is not None and compte.is_active and not est_anonymise(compte)


def url_verification(request, compte):
    """Adresse absolue encodée dans le QR code (chemin seul si aucune origine sûre n'est connue)."""
    valeur = jeton(compte)
    return (url_absolue(request, "utilisateurs:carte_verifier", valeur)
            or reverse("utilisateurs:carte_verifier", args=[valeur]))


def qr_svg(contenu):
    """QR code en SVG (segno, pur Python), à intégrer dans la page. Aucune couleur en dur : le trait prend
    ``currentColor`` (l'encre, via carte_membre.css) et le fond est celui du conteneur (blanc arrondi)."""
    qr = segno.make(contenu, error="m", micro=False)
    svg = qr.svg_inline(scale=4, border=2, dark="#000", light=None, omitsize=True,
                        svgclass="cm-qr-svg", lineclass="cm-qr-trait")
    svg = svg.replace('stroke="#000"', 'stroke="currentColor"').replace(
        "<svg ", '<svg role="img" aria-label="QR code de vérification de la carte" focusable="false" ', 1)
    return mark_safe(svg)          # produit par segno à partir d'une URL : aucune donnée de l'utilisateur à échapper


def contexte(request, compte):
    """Tout ce que la carte affiche (recto, verso)."""
    nb_cles = compte.cles_acces.count()
    securite = centre_securite.score(compte, nb_cles)
    circonference = 2 * math.pi * ANNEAU_RAYON
    url = url_verification(request, compte)
    return {
        "carte": {
            "compte": compte,
            "prenom": compte.first_name,
            "nom_famille": compte.last_name,
            "nom_complet": compte.get_full_name() or compte.username,
            "numero": f"EVZ-{compte.pk:04d}",
            "points": securite["points"], "total": securite["total"],
            "anneau": {"rayon": ANNEAU_RAYON, "circonference": f"{circonference:.2f}",
                       "decalage": f"{circonference * (1 - securite['points'] / securite['total']):.2f}"},
            "qr": qr_svg(url),
            "url_verification": url,
        }
    }


class CarteView(LoginRequiredMixin, View):
    """Sans JavaScript : la carte du compte connecté, à plat (recto puis verso)."""
    def get(self, request):
        return render(request, "utilisateurs/carte_membre.html", contexte(request, request.user))


class VerifierCarteView(PermissionRequiseMixin, View):
    """Adresse du QR code : « Compte actif » (nom, rôle, photo) ou « Carte non valide ». 403 hors admin / organisateur."""
    permission = peut_verifier_carte

    def get(self, request, jeton):
        compte = compte_du_jeton(jeton)
        valide = carte_valide(compte)
        if compte is not None:
            journaliser(request.user, compte, JournalAction.Action.CARTE_VERIFIEE,
                        resultat="valide" if valide else "non_valide")
        return render(request, "utilisateurs/carte_verifier.html",
                      {"compte": compte if valide else None, "valide": valide})
