"""Invitation d'un prestataire : l'agence crée le compte d'une fiche existante, le prestataire choisit son mot de passe.

Le lien envoyé est celui de la réinitialisation du mot de passe (``default_token_generator`` et la page
``utilisateurs:password_reset_confirm``) : rien de nouveau à sécuriser. Le jeton dépend du mot de passe
du compte ; il devient donc invalide dès que le prestataire a choisi le sien.
Les liens ne partent que vers une origine de confiance (``securite.origine_de_confiance``).
"""
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.utils.text import slugify

from .models import Utilisateur
from .securite import origine_de_confiance

SUJET_INVITATION = "Évenza : activez votre espace prestataire"
MSG_ORIGINE_INDISPONIBLE = ("L'invitation ne peut pas être envoyée : l'adresse publique du site n'est pas configurée "
                            "(variable EVENZA_URL_PUBLIQUE).")


def identifiant_unique(nom):
    """Identifiant tiré du nom de la fiche (« Délices de Carthage » → « delices-de-carthage »), rendu unique."""
    base = slugify(nom)[:140] or "prestataire"
    identifiant, n = base, 2
    while Utilisateur.objects.filter(username__iexact=identifiant).exists():
        identifiant, n = f"{base}-{n}", n + 1
    return identifiant


def lien_activation(request, compte):
    """Lien absolu vers le choix du mot de passe, ou None si aucune origine de confiance."""
    origine = origine_de_confiance(request)
    if origine is None:
        return None
    protocole, hote = origine
    chemin = reverse("utilisateurs:password_reset_confirm",
                     kwargs={"uidb64": urlsafe_base64_encode(force_bytes(compte.pk)),
                             "token": default_token_generator.make_token(compte)})
    return f"{protocole}://{hote}{chemin}"


def envoyer_invitation(request, compte, fiche):
    """Envoie l'e-mail d'activation. Renvoie None si l'envoi est fait, sinon le message d'erreur à afficher."""
    lien = lien_activation(request, compte)
    if lien is None:
        return MSG_ORIGINE_INDISPONIBLE
    texte = render_to_string("utilisateurs/invitation_prestataire_email.txt",
                             {"compte": compte, "fiche": fiche, "lien": lien})
    send_mail(SUJET_INVITATION, texte, settings.DEFAULT_FROM_EMAIL, [compte.email])
    return None
