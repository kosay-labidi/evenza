"""« Supprimer mon compte » : anonymisation, sans supprimer la ligne en base.

Les données personnelles disparaissent (nom, coordonnées, photo, accès au compte). Les réservations passées et
les demandes restent, de façon anonyme, pour les statistiques de l'agence. Les billets à venir sont annulés
(places libérées, liste d'attente promue).
À appeler dans une transaction, APRÈS ``views.verrouiller_admins()`` (contrôle « dernier administrateur »).
"""
from django.utils import timezone

from .emails import envoyer, prenom_ou_identifiant
from .journal import journaliser
from .models import JournalAction
from .securite import autre_admin_actif_existe, email_anonyme, est_admin_actif, est_anonymise

LIBELLE_ANONYME = "Utilisateur supprimé"
SUJET_COMPTE_SUPPRIME = "Votre compte Évenza a été supprimé"
STATUTS_DEMANDE_EN_COURS = ("SOUMISE", "EN_ETUDE", "DEVIS_PROPOSE", "ACCEPTEE", "EN_ORGANISATION")


def evenements_a_venir(compte):
    from evenements.models import Evenement   # import tardif
    return compte.evenements_organises.filter(date_debut__gt=timezone.now()).exclude(statut=Evenement.Statut.ANNULE)


def billets_a_venir(compte):
    return compte.inscriptions.filter(evenement__date_debut__gt=timezone.now()).exclude(statut="ANNULEE")


def motif_refus_anonymisation(compte):
    """Pourquoi ce compte ne peut pas être supprimé par son titulaire (None s'il le peut)."""
    if est_anonymise(compte):
        return "Ce compte est déjà supprimé."
    if est_admin_actif(compte) and not autre_admin_actif_existe(compte):
        return ("Impossible : vous êtes le dernier administrateur actif de la plateforme. Nommez d'abord un autre "
                "administrateur.")
    nb = evenements_a_venir(compte).count()
    if nb:
        return (f"Vous organisez {nb} événement{'s' if nb > 1 else ''} à venir. Demandez à l'agence de les "
                "réattribuer avant de supprimer votre compte.")
    if compte.demandes_evenement.filter(statut__in=STATUTS_DEMANDE_EN_COURS).exists():
        return "Vous avez une demande d'organisation en cours. Annulez votre demande ou contactez l'agence."
    return None


def consequences(compte):
    """Ce que la page de confirmation annonce (comptages, lecture seule)."""
    return {"billets_a_venir": billets_a_venir(compte).count(),
            "reservations_passees": compte.inscriptions.filter(evenement__date_debut__lte=timezone.now()).count(),
            "demandes": compte.demandes_evenement.count(),
            "fiche": getattr(compte, "prestataire", None) if compte.role == "PRESTATAIRE" else None}


def anonymiser(compte):
    """Anonymise le compte (dans la transaction de l'appelant). Renvoie le message de refus, ou None si c'est fait."""
    motif = motif_refus_anonymisation(compte)
    if motif:
        return motif
    from prestataires.models import Prestataire   # import tardif

    # 1. e-mail de confirmation préparé MAINTENANT, envoyé à l'ancienne adresse après la validation
    if compte.email:
        envoyer("compte_supprime", compte.email, {"prenom": prenom_ou_identifiant(compte)}, SUJET_COMPTE_SUPPRIME)
    # 2. billets à venir annulés (places libérées, liste d'attente promue)
    for inscription in billets_a_venir(compte).select_related("evenement"):
        inscription.annuler()
    # 3. prestataire : la fiche reste au catalogue, détachée du compte
    Prestataire.objects.filter(compte_id=compte.pk).update(compte=None)
    # 4. plus aucune donnée personnelle ni aucun accès
    compte.username = f"supprime-{compte.pk}"
    compte.first_name, compte.last_name = "Utilisateur", "supprimé"
    compte.email = email_anonyme(compte.pk)
    compte.telephone = ""
    compte.photo = ""                          # ancien fichier effacé du disque après validation (signal pre_save)
    compte.set_unusable_password()
    compte.is_active = compte.is_staff = compte.is_superuser = False
    compte.save()
    compte.groups.clear()
    compte.user_permissions.clear()
    # Le journal ne garde pas non plus l'ancien nom : les libellés de ce compte deviennent anonymes.
    JournalAction.objects.filter(cible=compte).update(cible_libelle=LIBELLE_ANONYME)
    JournalAction.objects.filter(acteur=compte).update(acteur_libelle=LIBELLE_ANONYME)
    # Tâche 26 : les consentements restent (preuve légale), sans adresse IP
    compte.consentements.update(adresse_ip="")
    # 5. trace de l'anonymisation
    journaliser(compte, compte, JournalAction.Action.ANONYMISATION)
    return None
