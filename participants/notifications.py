"""E-mails du module Participants (configuration e-mail du projet utilisée telle quelle).

``notifier_promotion`` est appelée par ``Inscription._promouvoir_liste_attente()`` via ``transaction.on_commit`` :
elle ne s'exécute que si la transaction a été validée. Un échec d'envoi est journalisé et n'est jamais propagé
(l'annulation ou la modification qui a libéré la place est déjà enregistrée).
"""
import logging
import os

from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)


def lien_absolu(chemin):
    """URL complète à partir de l'adresse publique du site (``EVENZA_URL_PUBLIQUE`` de .env, comme les e-mails des
    comptes ; ``SITE_URL`` reste prioritaire s'il est défini), sinon le chemin seul."""
    base = (getattr(settings, "SITE_URL", "") or getattr(settings, "EVENZA_URL_PUBLIQUE", "")
            or os.environ.get("EVENZA_URL_PUBLIQUE", "")).strip().rstrip("/")
    return f"{base}{chemin}" if base else chemin


def notifier_promotion(inscription_pk):
    """Prévient le participant que sa réservation est passée de la liste d'attente à « Confirmée »."""
    from .models import Inscription

    try:
        insc = (Inscription.objects.select_related("participant", "evenement", "evenement__lieu", "type_billet")
                .get(pk=inscription_pk))
    except Inscription.DoesNotExist:
        return False
    if insc.statut != Inscription.Statut.CONFIRMEE or not insc.participant.email:
        return False
    ctx = {"inscription": insc, "evenement": insc.evenement, "participant": insc.participant,
           "lien_billet": lien_absolu(insc.get_absolute_url())}
    sujet = " ".join(render_to_string("participants/emails/promotion_sujet.txt", ctx).split())
    corps = render_to_string("participants/emails/promotion.txt", ctx)
    try:
        send_mail(sujet, corps, None, [insc.participant.email])      # None = DEFAULT_FROM_EMAIL
    except Exception:                                                # un e-mail en échec ne bloque rien
        logger.exception("E-mail de promotion non envoyé (inscription %s)", inscription_pk)
        return False
    return True


def notifier_invitation(invitation_pk):
    """Prévient l'invité (e-mail du compte) qu'il a reçu une invitation. Jamais d'exception propagée."""
    from .models import Invitation

    try:
        inv = Invitation.objects.select_related("invite", "evenement", "evenement__lieu", "envoyee_par").get(pk=invitation_pk)
    except Invitation.DoesNotExist:
        return False
    if inv.statut != Invitation.Statut.EN_ATTENTE or not inv.invite.email:
        return False
    from django.urls import reverse
    ctx = {"invitation": inv, "evenement": inv.evenement, "invite": inv.invite,
           "lien": lien_absolu(reverse("participants:mes_invitations"))}
    sujet = " ".join(render_to_string("participants/emails/invitation_sujet.txt", ctx).split())
    corps = render_to_string("participants/emails/invitation.txt", ctx)
    try:
        send_mail(sujet, corps, None, [inv.invite.email])
    except Exception:
        logger.exception("E-mail d'invitation non envoyé (invitation %s)", invitation_pk)
        return False
    return True


def notifier_reponse_invitation(invitation_pk):
    """Prévient l'expéditeur que l'invité a accepté ou refusé son invitation. Jamais d'exception propagée."""
    from django.urls import reverse

    from .models import Inscription, Invitation

    try:
        inv = (Invitation.objects.select_related("invite", "evenement", "envoyee_par", "inscription")
               .get(pk=invitation_pk))
    except Invitation.DoesNotExist:
        return False
    if inv.statut == Invitation.Statut.EN_ATTENTE or inv.envoyee_par is None or not inv.envoyee_par.email:
        return False
    acceptee = inv.statut == Invitation.Statut.ACCEPTEE
    ctx = {"invitation": inv, "evenement": inv.evenement, "expediteur": inv.envoyee_par,
           "nom_invite": inv.invite.get_full_name() or inv.invite.username, "acceptee": acceptee,
           "liste_attente": acceptee and inv.inscription is not None
           and inv.inscription.statut == Inscription.Statut.ATTENTE,
           "lien": lien_absolu(reverse("participants:invitation_liste"))}
    sujet = " ".join(render_to_string("participants/emails/reponse_invitation_sujet.txt", ctx).split())
    corps = render_to_string("participants/emails/reponse_invitation.txt", ctx)
    try:
        send_mail(sujet, corps, None, [inv.envoyee_par.email])
    except Exception:
        logger.exception("E-mail de réponse à l'invitation non envoyé (invitation %s)", invitation_pk)
        return False
    return True


def notifier_decision(inscription_pk, acceptee):
    """Réponse de l'organisateur à une demande sur un événement « sur invitation » : acceptée (avec le lien du
    billet) ou refusée. Même règle que la promotion : envoyé après validation, un échec ne bloque rien."""
    from .models import Inscription

    try:
        insc = (Inscription.objects.select_related("participant", "evenement", "evenement__lieu", "type_billet")
                .get(pk=inscription_pk))
    except Inscription.DoesNotExist:
        return False
    if not insc.participant.email:
        return False
    nom = "invitation_acceptee" if acceptee else "invitation_refusee"
    ctx = {"inscription": insc, "evenement": insc.evenement, "participant": insc.participant,
           "lien_billet": lien_absolu(insc.get_absolute_url())}
    sujet = " ".join(render_to_string(f"participants/emails/{nom}_sujet.txt", ctx).split())
    corps = render_to_string(f"participants/emails/{nom}.txt", ctx)
    try:
        send_mail(sujet, corps, None, [insc.participant.email])
    except Exception:
        logger.exception("E-mail de réponse à une demande non envoyé (inscription %s)", inscription_pk)
        return False
    return True
