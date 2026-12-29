"""Envoi des e-mails d'Évenza : une seule fonction, ``envoyer``.

- Deux versions de chaque e-mail : ``templates/emails/<modele>.txt`` (texte) et ``templates/emails/<modele>.html``
  (HTML, gabarit commun ``emails/base.html``).
- L'envoi part APRÈS la validation de la transaction (``transaction.on_commit``) : jamais d'e-mail pour une action
  annulée. Le contenu, lui, est préparé tout de suite (ex. : ancienne adresse d'un compte anonymisé).
- Un échec d'envoi ne fait jamais échouer l'action : il est journalisé (``logging``) et signalé par ``Envoi.reussi``.
- Les liens absolus ne visent qu'une origine de confiance (``securite.origine_de_confiance`` /
  ``EVENZA_URL_PUBLIQUE``) : voir ``url_absolue``.
"""
import logging
from contextvars import ContextVar

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse

from .securite import origine_de_confiance

logger = logging.getLogger(__name__)


# Tâche 27 : vrai pendant une requête « Voir en tant que » (posé par utilisateurs.consultation) : aucun e-mail ne part.
LECTURE_SEULE = ContextVar("evenza_lecture_seule", default=False)


class Envoi:
    """Résultat d'un envoi : ``reussi`` vaut None tant que la transaction n'est pas validée, puis True ou False."""
    reussi = None

    @property
    def echoue(self):
        return self.reussi is False


def url_absolue(request, nom, *args, **kwargs):
    """URL absolue d'une vue nommée sur l'origine de confiance, ou None si aucune origine n'est sûre. Sans requête
    (commande planifiée, Tâche 25) : seulement EVENZA_URL_PUBLIQUE."""
    origine = origine_de_confiance(request)
    if origine is None:
        return None
    protocole, hote = origine
    return f"{protocole}://{hote}{reverse(nom, args=args, kwargs=kwargs or None)}"


def envoyer(modele, destinataire, contexte, sujet):
    """Prépare l'e-mail ``modele`` pour ``destinataire`` et l'envoie après la validation de la transaction.

    Renvoie un ``Envoi`` (``reussi`` est renseigné au moment de l'envoi). Aucune exception n'est relancée.
    """
    envoi = Envoi()
    if LECTURE_SEULE.get():
        logger.warning("E-mail « %s » non envoyé : consultation « Voir en tant que » en cours.", modele)
        envoi.reussi = False
        return envoi
    if not destinataire:
        logger.warning("E-mail « %s » non envoyé : aucun destinataire.", modele)
        envoi.reussi = False
        return envoi
    contexte = {"sujet": sujet, **contexte}
    try:
        texte = render_to_string(f"emails/{modele}.txt", contexte)
        html = render_to_string(f"emails/{modele}.html", contexte)
    except Exception:
        logger.exception("E-mail « %s » non préparé (gabarit).", modele)
        envoi.reussi = False
        return envoi
    message = EmailMultiAlternatives(sujet, texte, settings.DEFAULT_FROM_EMAIL, [destinataire])
    message.attach_alternative(html, "text/html")

    def partir():
        try:
            message.send()
            envoi.reussi = True
        except Exception:                                  # SMTP en panne, délai dépassé, identifiants refusés…
            envoi.reussi = False
            logger.exception("Échec de l'envoi de l'e-mail « %s ».", modele)   # jamais l'adresse ni le contenu

    transaction.on_commit(partir)
    return envoi


def prenom_ou_identifiant(compte):
    return (compte.first_name or "").strip() or compte.username
