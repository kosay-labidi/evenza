"""Invitation : l'agence crée un compte (tous les rôles), son titulaire choisit lui-même son mot de passe.

Le lien envoyé est celui de la réinitialisation du mot de passe (``default_token_generator`` et la page
``utilisateurs:password_reset_confirm``) : rien de nouveau à sécuriser. Le jeton dépend du mot de passe
du compte ; il devient donc invalide dès que le titulaire a choisi le sien, et il expire après
``PASSWORD_RESET_TIMEOUT``. Les liens ne partent que vers une origine de confiance
(``securite.origine_de_confiance``). L'e-mail part après la validation de la transaction (``emails.envoyer``).
"""
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.utils.text import slugify

from .emails import Envoi, envoyer, prenom_ou_identifiant
from .models import Utilisateur
from .securite import origine_de_confiance

SUJET_INVITATION = "Évenza : activez votre compte"
MSG_ORIGINE_INDISPONIBLE = ("L'invitation ne peut pas être envoyée : l'adresse publique du site n'est pas configurée "
                            "(variable EVENZA_URL_PUBLIQUE).")
MSG_ENVOI_ECHOUE = ("Le compte est créé, mais l'invitation n'a pas pu être envoyée : "
                    "utilisez « Renvoyer l'invitation ».")


def identifiant_unique(nom):
    """Identifiant tiré d'un nom (« Délices de Carthage » → « delices-de-carthage »), rendu unique."""
    base = slugify(nom)[:140] or "prestataire"
    identifiant, n = base, 2
    while Utilisateur.objects.filter(username__iexact=identifiant).exists():
        identifiant, n = f"{base}-{n}", n + 1
    return identifiant


def jours_validite():
    """Durée de validité du lien, en jours (au moins 1), d'après PASSWORD_RESET_TIMEOUT."""
    return max(1, settings.PASSWORD_RESET_TIMEOUT // 86400)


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


def invitation_impossible(request):
    """Message d'erreur si aucun lien ne peut être construit (à vérifier AVANT de créer le compte), sinon None."""
    return MSG_ORIGINE_INDISPONIBLE if origine_de_confiance(request) is None else None


def envoyer_invitation(request, compte, fiche=None):
    """Prépare l'e-mail d'activation (envoyé après la validation de la transaction). Renvoie un ``emails.Envoi``."""
    lien = lien_activation(request, compte)
    if lien is None:
        envoi = Envoi()
        envoi.reussi = False
        return envoi
    contexte = {"compte": compte, "fiche": fiche, "lien": lien, "prenom": prenom_ou_identifiant(compte),
                "role_libelle": compte.get_role_display(), "jours": jours_validite()}
    return envoyer("invitation", compte.email, contexte, SUJET_INVITATION)
