"""Invitation : l'agence crée un compte (tous les rôles), son titulaire choisit lui-même son mot de passe.

Le lien envoyé mène à la page de réinitialisation du mot de passe (``utilisateurs:password_reset_confirm``) avec un
jeton d'invitation (Tâche 25 : ``cycle_vie.jeton_invitation``, même construction que le jeton de Django, sel et
durée propres : ``EVENZA_INVITATION_VALIDITE_JOURS``). Le jeton dépend du mot de passe
du compte ; il devient donc invalide dès que le titulaire a choisi le sien, et il expire après
``PASSWORD_RESET_TIMEOUT``. Les liens ne partent que vers une origine de confiance
(``securite.origine_de_confiance``). L'e-mail part après la validation de la transaction (``emails.envoyer``).
"""
from django.conf import settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from .cycle_vie import jeton_invitation, marquer_invitation_envoyee
from .emails import Envoi, envoyer, prenom_ou_identifiant
from .securite import origine_de_confiance

SUJET_INVITATION = "Évenza : activez votre compte"
MSG_ORIGINE_INDISPONIBLE = ("L'invitation ne peut pas être envoyée : l'adresse publique du site n'est pas configurée "
                            "(variable EVENZA_URL_PUBLIQUE).")
MSG_ENVOI_ECHOUE = ("Le compte est créé, mais l'invitation n'a pas pu être envoyée : "
                    "utilisez « Renvoyer l'invitation ».")


def jours_validite():
    """Durée de validité du lien d'invitation, en jours (Tâche 25 : EVENZA_INVITATION_VALIDITE_JOURS ; les liens
    « mot de passe oublié » gardent PASSWORD_RESET_TIMEOUT)."""
    from .cycle_vie import invitation_jours
    return invitation_jours()


def lien_activation(request, compte):
    """Lien absolu vers le choix du mot de passe, ou None si aucune origine de confiance."""
    origine = origine_de_confiance(request)
    if origine is None:
        return None
    protocole, hote = origine
    chemin = reverse("utilisateurs:password_reset_confirm",
                     kwargs={"uidb64": urlsafe_base64_encode(force_bytes(compte.pk)),
                             "token": jeton_invitation.make_token(compte)})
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
    marquer_invitation_envoyee(compte)                    # Tâche 25 : point de départ d'un délai complet
    contexte = {"compte": compte, "fiche": fiche, "lien": lien, "prenom": prenom_ou_identifiant(compte),
                "role_libelle": compte.get_role_display(), "jours": jours_validite()}
    return envoyer("invitation", compte.email, contexte, SUJET_INVITATION)
