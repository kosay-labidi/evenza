"""Tâche 20 : identifiant de connexion généré automatiquement, utilisé PARTOUT où un compte est créé.

- ``generer_identifiant(prenom, nom, email)`` : « Émna Boussouibaa » → ``emna.boussouibaa`` (minuscules, sans accents,
  seulement a-z, 0-9 et le point ; 30 caractères au plus pour la base ; mots réservés et doublons, sans tenir compte de
  la casse, reçoivent un numéro : ``emna.boussouibaa2``, ``3``…).
- ``enregistrer_nouveau_compte(compte)`` : enregistre un NOUVEAU compte avec cet identifiant ; si une création
  simultanée a pris le même identifiant (erreur d'unicité de la base), on régénère avec le numéro suivant
  (5 essais au plus). Les comptes existants ne sont jamais renommés.

La même règle de nettoyage est reprise en JavaScript pour l'aperçu en direct (static/js/identifiant_apercu.js) ;
le serveur garde le dernier mot.
"""
import re
import unicodedata

from django.db import IntegrityError, transaction

LONGUEUR_MAX = 30
ESSAIS = 5
PAR_DEFAUT = "membre"
RESERVES = frozenset({"admin", "administrateur", "root", "evenza", "support", "contact"})
PREFIXES_RESERVES = ("supprime-", "supprime.")      # comptes anonymisés (« supprime-12 ») ; le tiret devient un point


def nettoyer(texte):
    """Minuscules, sans accents ; espaces et tirets → point ; seulement a-z, 0-9 et « . » ; points simples."""
    texte = unicodedata.normalize("NFKD", texte or "")
    texte = "".join(c for c in texte if not unicodedata.combining(c)).lower()
    texte = texte.replace("œ", "oe").replace("æ", "ae").replace("ß", "ss")
    texte = re.sub(r"[\s\-_]+", ".", texte)
    texte = re.sub(r"[^a-z0-9.]", "", texte)
    return re.sub(r"\.{2,}", ".", texte).strip(".")


def base_identifiant(prenom, nom, email):
    """Base avant le numéro : prénom.nom, sinon la partie de l'e-mail avant « @ », sinon « membre »."""
    base = ".".join(p for p in (nettoyer(prenom), nettoyer(nom)) if p)
    if not base:
        base = nettoyer((email or "").split("@")[0])
    base = base[:LONGUEUR_MAX].strip(".")
    return base or PAR_DEFAUT


def est_reserve(identifiant):
    return identifiant in RESERVES or identifiant.startswith(PREFIXES_RESERVES)


def _pris(candidat):
    from .models import Utilisateur
    return Utilisateur.objects.filter(username__iexact=candidat).exists()


def generer_identifiant(prenom, nom, email, *, exclus=()):
    """Identifiant libre (sans tenir compte de la casse). ``exclus`` : candidats déjà essayés en vain."""
    base = base_identifiant(prenom, nom, email)
    exclus = {e.lower() for e in exclus}
    n = 2 if est_reserve(base) else 1
    while True:
        candidat = base if n == 1 else f"{base}{n}"
        if candidat not in exclus and not _pris(candidat):
            return candidat
        n += 1


def enregistrer_nouveau_compte(compte, sauver=None):
    """Donne à ``compte`` (non enregistré) son identifiant généré et l'enregistre (``sauver`` : fonction
    d'enregistrement, par défaut ``compte.save``). Chaque essai a son point de sauvegarde : une erreur d'unicité de
    l'identifiant (création simultanée) annule l'essai seulement, et l'on recommence avec le numéro suivant.
    Toute autre erreur d'unicité (l'e-mail) est relancée telle quelle."""
    exclus = set()
    for _ in range(ESSAIS):
        compte.username = generer_identifiant(compte.first_name, compte.last_name, compte.email, exclus=exclus)
        try:
            with transaction.atomic():
                (sauver or compte.save)()
            return compte
        except IntegrityError:
            if not _pris(compte.username):            # pas l'identifiant : l'e-mail, par exemple
                raise
            exclus.add(compte.username)
            compte.pk, compte._state.adding = None, True   # essai annulé : le compte n'existe pas
    raise IntegrityError("Aucun identifiant libre après plusieurs essais.")
