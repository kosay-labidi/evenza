"""Tâche 25 : cycle de vie des comptes (comptes inactifs, invitations expirées).

Paramètres (settings, lus depuis .env) : ``EVENZA_INACTIVITE_JOURS`` (365), ``EVENZA_INACTIVITE_PREAVIS_JOURS`` (14),
``EVENZA_INVITATION_VALIDITE_JOURS`` (14).

Comptes inactifs :
- référence = la plus récente de : dernière connexion (ou inscription), dernière réactivation ;
- jamais concernés : superutilisateurs, staff, administrateurs, comptes désactivés ou anonymisés, invitations en
  attente (``core.permissions.compte_non_active``) ;
- préavis (un seul par période d'inactivité, ``preavis_inactivite_le``) ``PREAVIS`` jours avant l'échéance ; se
  connecter remet le champ à vide (signal ``user_logged_in``) et annule tout ;
- désactivation seulement si le préavis date d'au moins ``PREAVIS`` jours et que l'échéance est passée.

Invitations : le lien d'activation porte un jeton dédié (``jeton_invitation``), valable
``EVENZA_INVITATION_VALIDITE_JOURS`` jours ; les liens « mot de passe oublié » gardent ``PASSWORD_RESET_TIMEOUT``.
"""
import logging
from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.signals import user_logged_in
from django.contrib.auth.tokens import PasswordResetTokenGenerator, default_token_generator
from django.db import transaction
from django.db.models import DateTimeField, F, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce, Greatest
from django.dispatch import receiver
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.http import base36_to_int

from .models import JournalAction, Utilisateur
from .securite import DOMAINE_ANONYME

logger = logging.getLogger(__name__)
A = JournalAction.Action
MOTIF_INACTIVITE = "inactivite"


def inactivite_jours():
    return max(1, int(getattr(settings, "EVENZA_INACTIVITE_JOURS", 365)))


def preavis_jours():
    return max(1, min(int(getattr(settings, "EVENZA_INACTIVITE_PREAVIS_JOURS", 14)), inactivite_jours() - 1))


def invitation_jours():
    return max(1, int(getattr(settings, "EVENZA_INVITATION_VALIDITE_JOURS", 14)))


# ====================================================================== jetons d'invitation
class JetonInvitation(PasswordResetTokenGenerator):
    """Même construction que le jeton de réinitialisation de Django (dépend du mot de passe et de la dernière
    connexion : il meurt dès l'activation), mais avec un sel distinct et sa propre durée de validité. Un jeton
    « mot de passe oublié » n'est donc jamais prolongé, et un jeton d'invitation ne vaut que pour une invitation."""
    key_salt = "evenza.utilisateurs.JetonInvitation"

    def check_token(self, user, token):
        if not (user and token):
            return False
        try:
            ts_b36, _ = token.split("-")
            ts = base36_to_int(ts_b36)
        except ValueError:
            return False
        if not any(constant_time_compare(self._make_token_with_timestamp(user, ts, secret), token)
                   for secret in [self.secret, *self.secret_fallbacks]):
            return False
        return (self._num_seconds(self._now()) - ts) <= invitation_jours() * 86400


jeton_invitation = JetonInvitation()


class JetonLienMotDePasse:
    """Générateur de la page « Nouveau mot de passe » : accepte le jeton habituel (mot de passe oublié, lien envoyé
    par l'agence) et, pour un compte pas encore activé seulement, le jeton d'invitation."""

    def make_token(self, user):
        return default_token_generator.make_token(user)

    def check_token(self, user, token):
        from core.permissions import compte_non_active
        if default_token_generator.check_token(user, token):
            return True
        return compte_non_active(user) and jeton_invitation.check_token(user, token)


jeton_lien_mot_de_passe = JetonLienMotDePasse()


def marquer_invitation_envoyee(compte):
    """Point de départ du délai de validité (création ou renvoi de l'invitation)."""
    compte.invitation_envoyee_le = timezone.now()
    Utilisateur.objects.filter(pk=compte.pk).update(invitation_envoyee_le=compte.invitation_envoyee_le)


def _q_invitation_en_attente():
    """``core.permissions.compte_non_active`` en SQL : actif, jamais connecté, sans mot de passe utilisable."""
    return Q(is_active=True, last_login__isnull=True, password__startswith="!")


def invitations_expirees(maintenant=None):
    limite = (maintenant or timezone.now()) - timedelta(days=invitation_jours())
    return (Utilisateur.objects.filter(_q_invitation_en_attente())
            .exclude(email__iendswith="@" + DOMAINE_ANONYME)
            .annotate(_envoi=Coalesce("invitation_envoyee_le", "date_joined")).filter(_envoi__lt=limite))


def invitation_expiree(compte, maintenant=None):
    from core.permissions import compte_non_active
    if not compte_non_active(compte):
        return False
    envoi = compte.invitation_envoyee_le or compte.date_joined
    return envoi < (maintenant or timezone.now()) - timedelta(days=invitation_jours())


def invitation_expire_le(compte):
    from core.permissions import compte_non_active
    if not compte_non_active(compte):
        return None
    return (compte.invitation_envoyee_le or compte.date_joined) + timedelta(days=invitation_jours())


# ====================================================================== comptes inactifs
def _reactivation():
    return Subquery(JournalAction.objects.filter(cible=OuterRef("pk"), action=A.REACTIVATION)
                    .order_by("-date").values("date")[:1], output_field=DateTimeField())


def comptes_concernes():
    """Comptes soumis à la règle d'inactivité, annotés de ``reference`` (dernière activité connue)."""
    return (Utilisateur.objects.filter(is_active=True, is_superuser=False, is_staff=False)
            .exclude(role=Utilisateur.Role.ADMIN).exclude(email__iendswith="@" + DOMAINE_ANONYME)
            .exclude(_q_invitation_en_attente())
            .annotate(_activite=Coalesce("last_login", "date_joined"))
            .annotate(reference=Greatest(F("_activite"), Coalesce(_reactivation(), F("_activite")))))


def a_prevenir(maintenant):
    """Pas encore prévenus, échéance dans moins de PREAVIS jours."""
    seuil = maintenant - timedelta(days=inactivite_jours() - preavis_jours())
    return comptes_concernes().filter(preavis_inactivite_le__isnull=True, reference__lt=seuil)


def a_desactiver(maintenant):
    """Prévenus depuis au moins PREAVIS jours, échéance passée, aucune activité depuis le préavis."""
    return comptes_concernes().filter(
        preavis_inactivite_le__isnull=False, preavis_inactivite_le__lte=maintenant - timedelta(days=preavis_jours()),
        reference__lt=maintenant - timedelta(days=inactivite_jours())).filter(
        reference__lt=F("preavis_inactivite_le"))


def date_desactivation(compte):
    """Date prévue de désactivation d'un compte en préavis (None sinon)."""
    if not compte.preavis_inactivite_le or not compte.is_active:
        return None
    ref = comptes_concernes().filter(pk=compte.pk).values_list("reference", flat=True).first()
    if ref is None:
        return None
    return max(ref + timedelta(days=inactivite_jours()),
               compte.preavis_inactivite_le + timedelta(days=preavis_jours()))


def desactive_pour_inactivite_le(compte):
    """Date de la désactivation automatique, si c'est la dernière désactivation de ce compte encore désactivé."""
    if compte.is_active:
        return None
    derniere = JournalAction.objects.filter(cible=compte, action=A.DESACTIVATION).order_by("-date").first()
    if derniere and (derniere.details or {}).get("motif") == MOTIF_INACTIVITE:
        return derniere.date
    return None


def etat_compte(compte):
    """Mentions de la fiche (Tâche 25)."""
    return {"desactive_inactivite_le": desactive_pour_inactivite_le(compte),
            "desactivation_prevue_le": date_desactivation(compte),
            "invitation_expiree": invitation_expiree(compte), "invitation_expire_le": invitation_expire_le(compte)}


def resume(maintenant=None):
    """Encart « Cycle de vie » : comptes en préavis, invitations expirées (2 requêtes)."""
    return {"en_preavis": comptes_concernes().filter(preavis_inactivite_le__isnull=False).count(),
            "invitations_expirees": invitations_expirees(maintenant).count(),
            "inactivite_jours": inactivite_jours(), "invitation_jours": invitation_jours()}


@receiver(user_logged_in, dispatch_uid="evenza_cycle_vie_reconnexion")
def annuler_preavis(sender, request, user, **kwargs):
    """Se connecter suffit à annuler la désactivation prévue."""
    if getattr(user, "preavis_inactivite_le", None):
        user.preavis_inactivite_le = None
        Utilisateur.objects.filter(pk=user.pk).update(preavis_inactivite_le=None)


# ====================================================================== traitement (commande)
@dataclass
class Bilan:
    preavis: list = field(default_factory=list)
    desactives: list = field(default_factory=list)
    erreurs: list = field(default_factory=list)


def executer(maintenant=None, simulation=False):
    """Envoie les préavis puis désactive les comptes arrivés à échéance. Une transaction par compte : une erreur
    sur un compte n'arrête pas les autres. Idempotent (les filtres excluent ce qui est déjà fait)."""
    from .notifications import envoyer_desactivation_inactivite, envoyer_preavis_inactivite
    from .securite import motif_refus_changement
    maintenant = maintenant or timezone.now()
    bilan = Bilan()
    for compte in a_desactiver(maintenant).order_by("pk"):
        if simulation:
            bilan.desactives.append(compte)
            continue
        try:
            with transaction.atomic():
                compte = Utilisateur.objects.select_for_update().get(pk=compte.pk)
                if not compte.is_active or not a_desactiver(maintenant).filter(pk=compte.pk).exists():
                    continue                                        # changé entre-temps (connexion, autre passage)
                if motif_refus_changement(None, compte, is_active=False):
                    continue
                compte.is_active = False
                compte.preavis_inactivite_le = None
                compte.save(update_fields=["is_active", "preavis_inactivite_le"])
                from .journal import journaliser
                journaliser(None, compte, A.DESACTIVATION, motif=MOTIF_INACTIVITE)
                envoyer_desactivation_inactivite(compte)
            bilan.desactives.append(compte)
        except Exception as e:                                       # noqa: BLE001 : on continue avec les autres
            logger.exception("Cycle de vie : désactivation impossible pour le compte %s.", compte.pk)
            bilan.erreurs.append((compte, str(e)))
    for compte in a_prevenir(maintenant).order_by("pk"):
        echeance = max(compte.reference + timedelta(days=inactivite_jours()),
                       maintenant + timedelta(days=preavis_jours()))
        if simulation:
            bilan.preavis.append((compte, echeance))
            continue
        try:
            with transaction.atomic():
                n = Utilisateur.objects.filter(pk=compte.pk, preavis_inactivite_le__isnull=True).update(
                    preavis_inactivite_le=maintenant)
                if not n:
                    continue
                from .journal import journaliser
                journaliser(None, compte, A.PREAVIS_INACTIVITE, echeance=echeance.date().isoformat())
                envoyer_preavis_inactivite(compte, echeance)
            bilan.preavis.append((compte, echeance))
        except Exception as e:                                       # noqa: BLE001
            logger.exception("Cycle de vie : préavis impossible pour le compte %s.", compte.pk)
            bilan.erreurs.append((compte, str(e)))
    return bilan
