"""Règles d'accès partagées par les six gestions (une seule source de vérité).

Ces fonctions sont utilisées :
  - côté serveur, par les mixins de ``core.mixins`` (``ModuleRequiredMixin``, ``ClientRequiredMixin``…) ;
  - pour construire la barre latérale (``core.navigation``).

Le menu et le contrôle d'accès appliquent donc exactement la même règle.
La définition des rôles reste dans le modèle (``Utilisateur.est_admin``, ``est_client``…) ;
ce fichier y ajoute la condition « connecté » et les règles qui portent sur un objet.

Hiérarchie (inchangée) : Administrateur ⊇ Organisateur. Client, Participant et Prestataire
sont des rôles externes distincts. Pour les espaces dédiés à un rôle, l'administrateur
garde toujours l'accès (supervision), comme pour les autres gestions.
"""


# ------------------------------------------------------------------ rôles
def est_connecte(user):
    return bool(user and user.is_authenticated)


def est_administrateur(user):
    """Superutilisateur ou rôle ADMIN."""
    return est_connecte(user) and user.est_admin


def peut_organiser(user):
    """Organisateur ou administrateur (propriété ``est_organisateur`` du modèle Utilisateur)."""
    return est_connecte(user) and user.est_organisateur


def est_client(user):
    """Rôle CLIENT (commanditaire d'un événement auprès de l'agence)."""
    return est_connecte(user) and user.est_client


def est_participant(user):
    """Rôle PARTICIPANT (réserve des billets)."""
    return est_connecte(user) and user.est_participant


def est_prestataire(user):
    """Rôle PRESTATAIRE (fournisseur réservé par l'agence)."""
    return est_connecte(user) and user.est_prestataire


def acces_espace_client(user):
    """Pages réservées aux clients ; l'administrateur y a accès pour la supervision."""
    return est_client(user) or est_administrateur(user)


def acces_espace_participant(user):
    return est_participant(user) or est_administrateur(user)


def acces_espace_prestataire(user):
    return est_prestataire(user) or est_administrateur(user)


# ------------------------------------------------------------------ hiérarchie des comptes
# Rôle MÉTIER (champ ``role``) et privilèges TECHNIQUES (``is_staff`` : accès à l'admin Django,
# ``is_superuser`` : tous les droits) sont distincts et ne s'attribuent jamais l'un par l'autre.
#   niveau 2 : superutilisateur
#   niveau 1 : compte technique (is_staff) sans superutilisateur
#   niveau 0 : tout autre compte, y compris un ADMIN métier
# Un administrateur métier gère les comptes de niveau 0 ; seul un superutilisateur gère les comptes
# techniques et les superutilisateurs (sinon : changement d'e-mail → réinitialisation → prise de contrôle).
def niveau_technique(user):
    return 2 if user.is_superuser else 1 if user.is_staff else 0


def peut_gerer_compte(acteur, cible):
    """Modifier, désactiver, réactiver ou supprimer ``cible`` depuis la gestion des utilisateurs.
    Les garde-fous propres à chaque action (soi-même, dernier admin…) s'ajoutent à cette règle."""
    if not est_administrateur(acteur):
        return False
    from utilisateurs.securite import est_anonymise   # import tardif ; règle AJOUTÉE (Tâche 14)
    if est_anonymise(cible):                          # compte supprimé par son titulaire : plus aucune action
        return False
    return acteur.pk == cible.pk or niveau_technique(cible) == 0 or acteur.is_superuser


# ------------------------------------------------------------------ règles portant sur un objet
def peut_gerer_evenement(user, evenement):
    """Administrateur : tous les événements. Organisateur : seulement ceux qu'il organise."""
    return est_administrateur(user) or (peut_organiser(user) and evenement.organisateur_id == user.id)


def evenements_geres(user):
    """Événements que l'utilisateur a le droit de gérer : tous pour l'admin, les siens pour un organisateur."""
    from evenements.models import Evenement   # import tardif : évite toute dépendance circulaire au chargement

    if not peut_organiser(user):
        return Evenement.objects.none()
    qs = Evenement.objects.select_related("lieu", "categorie")
    return qs if user.est_admin else qs.filter(organisateur=user)


def peut_acceder_admin_django(user):
    """L'admin Django exige ``is_staff`` : un compte ADMIN sans ce drapeau y est refusé.
    Sert à afficher (ou non) le lien « Administration Django »."""
    return est_connecte(user) and user.is_active and user.is_staff


# ------------------------------------------------------------------ billetterie
def peut_reserver_billet(user):
    """Billetterie : participant, organisateur et admin. Client et prestataire n'achètent pas de billets."""
    return est_connecte(user) and not (user.est_client or user.est_prestataire)


# ------------------------------------------------------------------ client / demandes d'organisation
def peut_traiter_demandes(user):
    """L'agence : administrateur et organisateurs."""
    return peut_organiser(user)


def peut_creer_demande(user):
    """Déposer une demande d'organisation : le client seulement (l'admin supervise mais ne commande pas)."""
    return est_client(user)


def est_client_de_demande(user, demande):
    """Agir comme commanditaire (annuler, accepter ou refuser le devis) : le client auteur de la demande."""
    return est_client(user) and demande.client_id == user.id


def peut_voir_demande(user, demande):
    """Le client auteur, l'admin, ou un organisateur : celles dont il est responsable, et les demandes
    sans responsable seulement tant qu'elles sont SOUMISE (même règle que ``demandes_visibles``)."""
    if not est_connecte(user):
        return False
    if est_administrateur(user) or demande.client_id == user.id:
        return True
    if not peut_organiser(user):
        return False
    if demande.responsable_id is None:
        from evenements.models import DemandeEvenement   # import tardif
        return demande.statut == DemandeEvenement.Statut.SOUMISE
    return demande.responsable_id == user.id


def peut_gerer_demande(user, demande):
    """Agir comme agence sur la demande : admin, ou organisateur responsable (ou demande encore libre)."""
    if est_administrateur(user):
        return True
    return peut_organiser(user) and demande.responsable_id in (None, user.id)


def demandes_visibles(user):
    """QuerySet des demandes visibles selon le rôle (client : les siennes ; organisateur : libres + les siennes ;
    admin : toutes)."""
    from django.db.models import Q

    from evenements.models import DemandeEvenement   # import tardif : évite toute dépendance circulaire

    qs = DemandeEvenement.objects.select_related("client", "responsable", "type_evenement", "evenement")
    if est_administrateur(user):
        return qs
    if peut_organiser(user):
        libres = Q(statut=DemandeEvenement.Statut.SOUMISE, responsable__isnull=True)
        return qs.filter(libres | Q(responsable=user))
    if est_client(user):
        return qs.filter(client=user)
    return qs.none()


def peut_suivre_evenement(user, evenement):
    """Lecture seule du suivi : le client de l'événement, l'organisateur propriétaire, l'admin."""
    return peut_gerer_evenement(user, evenement) or (est_client(user) and evenement.client_id == user.id)


# ------------------------------------------------------------------ prestataire
def fiche_prestataire(user):
    """Fiche ``Prestataire`` rattachée au compte (champ ``Prestataire.compte``), ou None."""
    if not est_prestataire(user):
        return None
    from prestataires.models import Prestataire   # import tardif, lecture seule

    return Prestataire.objects.filter(compte=user).first()


def peut_inviter_prestataire(user, fiche):
    """Créer le compte d'une fiche existante et envoyer l'invitation : l'admin, pour une fiche sans compte
    et non refusée."""
    return est_administrateur(user) and fiche.compte_id is None and not fiche.est_refuse


def compte_non_active(compte):
    """Compte invité mais pas encore activé : actif, sans mot de passe utilisable et jamais connecté."""
    return bool(compte and compte.is_active and not compte.has_usable_password() and compte.last_login is None)


def invitation_en_attente(fiche):
    """Le compte rattaché à la fiche a été invité mais n'est pas encore activé (aucun mot de passe choisi)."""
    return compte_non_active(fiche.compte if fiche.compte_id else None)


def peut_renvoyer_invitation(user, fiche):
    """Renvoyer le lien d'activation : l'admin, tant que le prestataire n'a pas activé son compte."""
    return est_administrateur(user) and invitation_en_attente(fiche)


def peut_renvoyer_invitation_compte(acteur, cible):
    """Renvoyer le lien d'activation d'un compte (gestion des utilisateurs) : l'admin qui gère ce compte,
    tant que son titulaire ne l'a pas activé."""
    return peut_gerer_compte(acteur, cible) and compte_non_active(cible)


def peut_envoyer_lien_reinitialisation(acteur, cible):
    """Envoyer un lien « choisir un nouveau mot de passe » (même mécanisme que « Mot de passe oublié ») :
    l'admin qui gère ce compte, s'il est actif, déjà activé et doté d'une adresse e-mail. L'admin ne voit
    jamais le lien."""
    return (peut_gerer_compte(acteur, cible) and cible.is_active and bool(cible.email)
            and cible.has_usable_password())


def reservations_prestataire(user):
    """Réservations de la fiche rattachée au compte (aucune si pas de fiche) ; toutes pour l'admin."""
    from prestataires.models import Reservation   # import tardif

    if est_administrateur(user):
        return Reservation.objects.all()
    fiche = fiche_prestataire(user)
    return Reservation.objects.filter(prestataire=fiche) if fiche else Reservation.objects.none()


def peut_traiter_reservation(user, reservation, statut=None):
    """Faire évoluer une réservation de prestataire vers ``statut`` :
    l'admin et l'organisateur de l'événement (toute transition permise par le modèle) ;
    le prestataire concerné, seulement pour confirmer ou refuser une réservation encore DEMANDEE."""
    if peut_gerer_evenement(user, reservation.evenement):
        return True
    if not (est_prestataire(user) and reservation.prestataire.compte_id == user.id):
        return False
    from prestataires.models import Reservation   # import tardif

    S = Reservation.Statut
    return statut in (S.CONFIRMEE, S.ANNULEE) and reservation.statut == S.DEMANDEE


# ================================================================== clés d'accès (Face ID, WebAuthn, Tâche 16)
def peut_revoquer_cles(acteur, cible):
    """Révoquer tous les appareils d'un compte depuis la gestion des utilisateurs : même règle que la gestion
    du compte (``peut_gerer_compte``)."""
    return peut_gerer_compte(acteur, cible)


def incitation_cle_acces(user):
    """Bandeau (non bloquant) invitant à activer Face ID : administrateur sans clé."""
    return est_administrateur(user) and not user.cles_acces.exists()


# ================================================================== carte de membre (Tâche 19)
def peut_verifier_carte(user):
    """Scanner le QR code d'une carte de membre : administrateur ou organisateur (accueil des événements)."""
    return peut_organiser(user)
