"""Tâche 17, partie 3 : connexion par lien magique envoyé par e-mail.

- Réponse TOUJOURS identique, que l'adresse corresponde à un compte ou non (``MSG_ENVOYE``).
- Lien signé (``TimestampSigner``), à usage unique, valable ``MINUTES`` minutes ; seul le HACHÉ du jeton est stocké.
- Refusé (e-mail d'explication, sans lien) : compte inactif ou anonymisé, bloqué, administrateur, ou avec la double
  authentification active (règle : utilisateurs.securite.motif_refus_lien_magique).
- Au plus ``MAX_DEMANDES`` demandes par adresse et par heure (au-delà : même message, aucun e-mail).
- Ouvrir le lien affiche une page de confirmation ; seul le bouton « Me connecter » (POST) consomme le jeton :
  un logiciel de messagerie qui prévisualise le lien ne le consomme pas.
"""
import hashlib
import secrets
from datetime import timedelta

from django import forms
from django.core import signing
from django.core.cache import cache
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views import View

from .connexion import ouvrir_session
from .emails import url_absolue
from .journal import journaliser
from .models import JournalAction, LienConnexion, SessionActive, Utilisateur
from .notifications import envoyer_lien_connexion, envoyer_lien_connexion_refuse
from .securite import connexion_bloquee, motif_refus_lien_magique

MINUTES = 15
MAX_DEMANDES = 3
FENETRE_DEMANDES = 60 * 60                  # secondes
SEL = "evenza.lien_magique"
MSG_ENVOYE = "Si un compte existe avec cette adresse, vous allez recevoir un lien."
MSG_INVALIDE = "Ce lien n'est plus valable : il a expiré ou a déjà servi. Demandez-en un nouveau."
MSG_REFUSE = "Ce compte ne peut pas utiliser la connexion par lien. Connectez-vous avec votre mot de passe ou Face ID."


def _hacher(jeton):
    return hashlib.sha256(jeton.encode()).hexdigest()


def _cle_limite(email):
    return "evenza:lien_magique:" + hashlib.sha256(email.strip().lower().encode()).hexdigest()[:32]


def demande_permise(email):
    """Compte la demande ; False au-delà de MAX_DEMANDES par adresse sur la dernière heure (fenêtre fixe)."""
    cle = _cle_limite(email)
    cache.add(cle, 0, FENETRE_DEMANDES)
    try:
        total = cache.incr(cle)
    except ValueError:
        cache.set(cle, 1, FENETRE_DEMANDES)
        total = 1
    return total <= MAX_DEMANDES


def creer_lien(compte):
    """Crée le lien et renvoie la valeur signée à mettre dans l'URL (le jeton en clair n'est jamais stocké)."""
    jeton = secrets.token_urlsafe(32)
    lien = LienConnexion.objects.create(utilisateur=compte, jeton_hache=_hacher(jeton),
                                        expire_le=timezone.now() + timedelta(minutes=MINUTES))
    return signing.TimestampSigner(salt=SEL).sign(f"{lien.pk}.{jeton}")


def lien_valide(valeur):
    """Le LienConnexion désigné par la valeur signée, s'il est encore utilisable ; sinon None."""
    try:
        contenu = signing.TimestampSigner(salt=SEL).unsign(valeur, max_age=timedelta(minutes=MINUTES))
        pk, jeton = contenu.split(".", 1)
    except (signing.BadSignature, ValueError):
        return None
    lien = LienConnexion.objects.select_related("utilisateur").filter(pk=pk, utilise_le__isnull=True).first()
    if lien is None or lien.expire_le <= timezone.now() or not secrets.compare_digest(lien.jeton_hache, _hacher(jeton)):
        return None
    return lien


def motif_refus(request, compte):
    return motif_refus_lien_magique(compte) or ("bloque" if connexion_bloquee(request, compte.username) else None)


class DemandeLienForm(forms.Form):
    email = forms.EmailField(label="Adresse e-mail", max_length=254,
                             widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True}))


class DemanderLienView(View):
    template_name = "utilisateurs/lien_demander.html"

    def get(self, request):
        return render(request, self.template_name, {"form": DemandeLienForm()})

    def post(self, request):
        form = DemandeLienForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form}, status=400)
        email = form.cleaned_data["email"]
        if demande_permise(email):
            compte = Utilisateur.objects.filter(email__iexact=email).order_by("pk").first()
            if compte is not None:
                if motif_refus(request, compte):
                    envoyer_lien_connexion_refuse(compte)
                else:
                    url = url_absolue(request, "utilisateurs:lien_ouvrir", creer_lien(compte))
                    if url:
                        envoyer_lien_connexion(compte, url, MINUTES)
        # même page, même message, même statut : rien ne révèle si l'adresse est inscrite ni si la limite est atteinte
        return render(request, self.template_name, {"form": DemandeLienForm(), "envoye": True,
                                                    "message_envoye": MSG_ENVOYE})


class OuvrirLienView(View):
    """GET : page de confirmation (le jeton n'est pas consommé). POST « Me connecter » : connexion."""
    template_name = "utilisateurs/lien_ouvrir.html"

    def get(self, request, jeton):
        lien = lien_valide(jeton)
        if lien is None:
            return render(request, self.template_name, {"erreur": MSG_INVALIDE}, status=400)
        return render(request, self.template_name, {"lien": lien})

    def post(self, request, jeton):
        lien = lien_valide(jeton)
        if lien is None:
            return render(request, self.template_name, {"erreur": MSG_INVALIDE}, status=400)
        compte = lien.utilisateur
        if motif_refus(request, compte):                         # l'état du compte a pu changer depuis l'envoi
            LienConnexion.objects.filter(pk=lien.pk).update(utilise_le=timezone.now())
            return render(request, self.template_name, {"erreur": MSG_REFUSE}, status=403)
        with transaction.atomic():
            # usage unique, même si deux envois arrivent en même temps : seul le premier passe
            if not LienConnexion.objects.filter(pk=lien.pk, utilise_le__isnull=True).update(utilise_le=timezone.now()):
                return render(request, self.template_name, {"erreur": MSG_INVALIDE}, status=400)
            journaliser(compte, compte, JournalAction.Action.CONNEXION_LIEN)
        ouvrir_session(request, compte, SessionActive.Methode.LIEN)
        return redirect("core:dashboard")
