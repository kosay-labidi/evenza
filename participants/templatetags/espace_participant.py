from django import template

from participants.models import Invitation

register = template.Library()


@register.simple_tag
def invitations_en_attente(user):
    """Nombre d'invitations en attente de réponse pour l'utilisateur (affiché dans le menu « Mon espace »)."""
    if not getattr(user, "is_authenticated", False):
        return 0
    return Invitation.objects.filter(invite=user, statut=Invitation.Statut.EN_ATTENTE).count()
