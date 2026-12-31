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
    """Renvoyer le lien d'activation d'un compte (gestion des utilisateurs) : droit « utilisateurs.inviter » sur ce
    compte (Tâche 22 ; par défaut : l'admin qui gère ce compte), tant que son titulaire ne l'a pas activé."""
    return a_droit(acteur, "utilisateurs.inviter", cible) and compte_non_active(cible)


def peut_envoyer_lien_reinitialisation(acteur, cible):
    """Envoyer un lien « choisir un nouveau mot de passe » (même mécanisme que « Mot de passe oublié ») :
    droit « utilisateurs.reinitialiser » sur ce compte (par défaut : l'admin qui gère ce compte), s'il est actif, déjà activé et doté d'une adresse e-mail. L'admin ne voit
    jamais le lien."""
    return (a_droit(acteur, "utilisateurs.reinitialiser", cible) and cible.is_active and bool(cible.email)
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
    """Révoquer tous les appareils d'un compte depuis la gestion des utilisateurs : droit « utilisateurs.revoquer_cles »
    sur ce compte (Tâche 22 ; par défaut : même règle que la gestion du compte, ``peut_gerer_compte``)."""
    return a_droit(acteur, "utilisateurs.revoquer_cles", cible)


def incitation_cle_acces(user):
    """Bandeau (non bloquant) invitant à activer Face ID : administrateur sans clé."""
    return est_administrateur(user) and not user.cles_acces.exists()


# ================================================================== carte de membre (Tâche 19)
def peut_verifier_carte(user):
    """Scanner le QR code d'une carte de membre : administrateur ou organisateur (accueil des événements)."""
    return peut_organiser(user)


# ================================================================== droits fins (Tâche 22, RBAC dynamique)
# Catalogue, matrice et accords individuels : utilisateurs.droits. La RÈGLE est ici, et nulle part ailleurs :
# menu, mixins, gabarits et fiche des rôles interrogent tous a_droit().
def roles_attribuables_par_delegation():
    """Comptes sur lesquels un rôle NON administrateur peut agir avec un droit délégué (ex. un organisateur avec
    « utilisateurs.inviter ») : les rôles externes qui ne gèrent rien (Participant, Client)."""
    from utilisateurs.models import Utilisateur
    return (Utilisateur.Role.PARTICIPANT, Utilisateur.Role.CLIENT)


def peut_agir_par_delegation(acteur, cible):
    """Cible d'un droit délégué à un non-administrateur. Jamais plus large que ``peut_gerer_compte`` : pas soi-même,
    pas de compte technique, pas de compte anonymisé, et seulement un Participant ou un Client."""
    from utilisateurs.securite import est_anonymise
    return (acteur.pk != cible.pk and niveau_technique(cible) == 0 and not est_anonymise(cible)
            and cible.role in roles_attribuables_par_delegation())


def a_droit(user, code, cible=None):
    """Vrai si ``user`` possède le droit ``code`` (rôle ou accord individuel actif), dans le plafond du droit.
    Si ``cible`` est donnée, ``peut_gerer_compte(user, cible)`` doit aussi être vrai.

    Ordre d'évaluation :
      1. non connecté, inactif ou anonymisé : faux ;
      2. superutilisateur : vrai (puis la règle ``cible``) ;
      3. rôle hors du plafond : faux, même avec un accord individuel ;
      4. droit du rôle : ligne ``DroitRole`` si elle existe, sinon ``par_defaut`` ; un rôle verrouillé l'a toujours ;
      5. sinon, accord individuel actif ;
      6. droits requis (``requiert``) : présents eux aussi ;
      7. ``cible`` : ``peut_gerer_compte`` pour un administrateur ; pour un rôle qui a reçu le droit par délégation,
         ``peut_agir_par_delegation`` (Participant ou Client, jamais un compte technique ni soi-même).
    Un code inconnu lève ``DroitInconnu``. Matrice et accords sont lus une fois par objet ``user`` (par requête).
    """
    from utilisateurs import droits
    from utilisateurs.securite import est_anonymise

    d = droits.droit(code)                                       # erreur bruyante si le code n'existe pas
    if not est_connecte(user) or not user.is_active or est_anonymise(user):
        return False
    if not user.is_superuser:
        if not droits.droit_brut(user, code):
            return False
        if any(not droits.droit_brut(user, dep) for dep in d.requiert):
            return False
    if cible is None:
        return True
    if est_administrateur(user):
        return peut_gerer_compte(user, cible)
    return peut_agir_par_delegation(user, cible)


def acces_gestion_utilisateurs(user):
    """Module « Utilisateurs » de la barre latérale (et page d'entrée) : droit « utilisateurs.voir »."""
    return a_droit(user, "utilisateurs.voir")


def acces_roles_droits(user):
    """Sous-lien et page « Rôles et droits »."""
    return a_droit(user, "utilisateurs.gerer_droits")


def acces_statistiques(user):
    """Sous-lien et page « Statistiques » des comptes (Tâche 24)."""
    return a_droit(user, "utilisateurs.statistiques")


def acces_documents_legaux(user):
    """Sous-lien et page « Documents légaux » (Tâche 26)."""
    return a_droit(user, "utilisateurs.documents_legaux")


# ---------------------------------------------------------------- Tâche 27 : « Voir en tant que »
REFUS_AUTH_FORTE = ("Pour voir Évenza en tant qu'un autre compte, connectez-vous avec la double authentification ou "
                    "Face ID.")


def refus_voir_en_tant_que(acteur, cible, session=None):
    """Raison du refus (None : consultation possible). Toutes les conditions de la Tâche 27 sont ici.
    ``session`` : session Django de l'acteur (authentification forte et consultation déjà en cours)."""
    from utilisateurs.securite import est_anonymise
    if session is not None and session.get("consultation"):
        return "Une consultation est déjà en cours : revenez d'abord à votre compte."
    if not a_droit(acteur, "utilisateurs.voir_en_tant_que", cible):
        return "Vous n'avez pas le droit de voir Évenza en tant que ce compte."
    if acteur.pk == cible.pk:
        return "Vous ne pouvez pas vous consulter vous-même."
    if not cible.is_active or est_anonymise(cible):
        return "Ce compte est désactivé ou anonymisé."
    if cible.est_admin or cible.is_staff or cible.is_superuser:
        return "Les comptes administrateurs et techniques ne peuvent pas être consultés."
    if session is None or not _authentification_forte(acteur, session):
        return REFUS_AUTH_FORTE
    return None


def _authentification_forte(acteur, session):
    """Vrai si la session courante de l'acteur a été ouverte avec la double authentification ou Face ID."""
    from utilisateurs.models import SessionActive
    M = SessionActive.Methode
    return SessionActive.objects.filter(utilisateur=acteur, cle_session=session.session_key,
                                        methode__in=(M.DOUBLE_AUTH, M.FACE_ID, M.GOOGLE_CODE)).exists()


def peut_voir_en_tant_que(acteur, cible, session=None):
    """Bouton, formulaire et démarrage de « Voir en tant que » (Tâche 27)."""
    return refus_voir_en_tant_que(acteur, cible, session) is None


def roles_creables(user):
    """Rôles qu'un compte peut créer depuis « Nouvel utilisateur » (Prestataire est exclu par le formulaire) :
    tous pour un administrateur, Participant et Client pour un rôle qui a reçu « utilisateurs.inviter »."""
    from utilisateurs.models import Utilisateur
    if not a_droit(user, "utilisateurs.inviter"):
        return ()
    if est_administrateur(user):
        return tuple(Utilisateur.Role.values)
    return roles_attribuables_par_delegation()
