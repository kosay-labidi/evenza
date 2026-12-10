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



# ================================================================== métiers de l'agence (Tâche 16 : AJOUTS)
# Quatre rôles internes, distincts et non cumulables, attribués uniquement par un administrateur.
# Aucune règle ci-dessus n'est modifiée : les cinq rôles d'origine gardent exactement leurs droits.
# L'administrateur garde l'accès aux pages de ces métiers pour la supervision (même principe que les espaces
# client, participant et prestataire) ; les liens du menu, eux, ne sont affichés qu'au rôle concerné.

def est_agent_accueil(user):
    """Rôle AGENT_ACCUEIL : contrôle d'entrée des événements auxquels il est affecté."""
    return est_connecte(user) and user.est_agent_accueil


def est_logistique(user):
    """Rôle LOGISTIQUE : module Ressources complet, événements et programmes en lecture."""
    return est_connecte(user) and user.est_logistique


def est_commercial(user):
    """Rôle COMMERCIAL (chargé de clientèle) : demandes des clients, catalogue des prestataires en lecture."""
    return est_connecte(user) and user.est_commercial


def est_comptable(user):
    """Rôle COMPTABLE : lecture seule des montants, exports CSV et PDF."""
    return est_connecte(user) and user.est_comptable


def roles_reserves_admin():
    """Rôles que seul un administrateur peut attribuer (jamais proposés à l'inscription publique)."""
    from utilisateurs.models import Utilisateur   # import tardif
    R = Utilisateur.Role
    return (R.AGENT_ACCUEIL, R.LOGISTIQUE, R.COMMERCIAL, R.COMPTABLE)


def peut_attribuer_role(acteur, role):
    """Attribuer ``role`` à un compte : les quatre métiers de l'agence sont réservés à l'administrateur."""
    return est_administrateur(acteur) if role in roles_reserves_admin() else True


# ------------------------------------------------------------------ agent d'accueil
ACCUEIL_JOURS_AVANT = 1       # la veille de l'événement…
ACCUEIL_JOURS_APRES = 1       # … jusqu'au lendemain de sa fin


def dans_fenetre_accueil(evenement, aujourd_hui=None):
    """Vrai du jour J-1 (début) au jour J+1 (fin), en dates locales."""
    from datetime import timedelta

    from django.utils import timezone

    aujourd_hui = aujourd_hui or timezone.localdate()
    debut = timezone.localtime(evenement.date_debut).date() - timedelta(days=ACCUEIL_JOURS_AVANT)
    fin = timezone.localtime(evenement.date_fin).date() + timedelta(days=ACCUEIL_JOURS_APRES)
    return debut <= aujourd_hui <= fin


def agent_affecte(user, evenement):
    return est_agent_accueil(user) and evenement.agents_accueil.filter(pk=user.pk).exists()


def peut_controler_entree(user, evenement):
    """Contrôle d'entrée (scan, check-in) et liste des participants d'un événement :
    l'organisateur propriétaire et l'admin (règle inchangée), ou un agent d'accueil AFFECTÉ à cet événement,
    seulement de la veille au lendemain."""
    return peut_gerer_evenement(user, evenement) or (agent_affecte(user, evenement)
                                                    and dans_fenetre_accueil(evenement))


def acces_espace_accueil(user):
    """Page « Contrôle d'entrée » de l'agent ; l'administrateur y accède pour la supervision."""
    return est_agent_accueil(user) or est_administrateur(user)


def evenements_accueil(user):
    """Événements dont l'utilisateur peut contrôler l'entrée aujourd'hui (fenêtre J-1 à J+1) :
    ceux auxquels l'agent est affecté ; tous ceux de la fenêtre pour l'administrateur."""
    from datetime import timedelta

    from django.utils import timezone

    from evenements.models import Evenement   # import tardif

    if not acces_espace_accueil(user):
        return Evenement.objects.none()
    aujourd_hui = timezone.localdate()
    # Pré-filtre large en SQL (fuseau compris), puis filtre exact en Python sur les dates locales.
    qs = (Evenement.objects.select_related("lieu").exclude(statut=Evenement.Statut.ANNULE)
          .filter(date_debut__date__lte=aujourd_hui + timedelta(days=ACCUEIL_JOURS_AVANT + 1),
                  date_fin__date__gte=aujourd_hui - timedelta(days=ACCUEIL_JOURS_APRES + 1)))
    if not est_administrateur(user):
        qs = qs.filter(agents_accueil=user)
    pks = [e.pk for e in qs if dans_fenetre_accueil(e, aujourd_hui)]
    return Evenement.objects.select_related("lieu").filter(pk__in=pks).order_by("date_debut")


# ------------------------------------------------------------------ responsable logistique
def acces_module_ressources(user):
    """Module Ressources : organisateur et admin (comme avant), plus le responsable logistique."""
    return peut_organiser(user) or est_logistique(user)


def peut_affecter_ressources(user, evenement):
    """Affecter, modifier ou retirer une ressource d'un événement : règle d'origine (organisateur propriétaire,
    admin), plus le responsable logistique pour tous les événements."""
    return peut_gerer_evenement(user, evenement) or est_logistique(user)


def voit_toute_la_logistique(user):
    """Affectations et planning de TOUS les événements : admin et responsable logistique."""
    return est_administrateur(user) or est_logistique(user)


def evenements_logistique(user):
    """Événements visibles dans le planning logistique (lecture seule) : tous pour l'admin et la logistique,
    ceux qu'il gère pour un organisateur."""
    from evenements.models import Evenement   # import tardif

    if voit_toute_la_logistique(user):
        return Evenement.objects.select_related("lieu", "categorie")
    return evenements_geres(user)


# ------------------------------------------------------------------ chargé de clientèle
def acces_demandes_agence(user):
    """Liste et actions « agence » sur les demandes : admin et organisateurs (règle d'origine), plus le chargé
    de clientèle, avec les mêmes transitions (prise en charge, devis, refus)."""
    return peut_traiter_demandes(user) or est_commercial(user)


def _demande_confiee_au_commercial(demande):
    responsable = demande.responsable if demande.responsable_id else None
    return responsable is not None and responsable.role == responsable.Role.COMMERCIAL


def peut_agir_sur_demande(user, demande):
    """Agir comme agence sur la demande : règle d'origine (``peut_gerer_demande``), ou chargé de clientèle
    responsable de la demande (ou demande encore libre)."""
    if peut_gerer_demande(user, demande):
        return True
    return est_commercial(user) and demande.responsable_id in (None, user.id)


def peut_consulter_demande(user, demande):
    """Voir une demande : règle d'origine (``peut_voir_demande``), ou chargé de clientèle (demandes libres
    SOUMISE et celles dont il est responsable), ou organisateur pour une demande ACCEPTEE suivie par un chargé
    de clientèle (il doit pouvoir en créer l'événement)."""
    if peut_voir_demande(user, demande):
        return True
    from evenements.models import DemandeEvenement   # import tardif
    S = DemandeEvenement.Statut
    if est_commercial(user):
        if demande.responsable_id is None:
            return demande.statut == S.SOUMISE
        return demande.responsable_id == user.id
    return (peut_organiser(user) and demande.statut == S.ACCEPTEE
            and _demande_confiee_au_commercial(demande))


def peut_creer_evenement_depuis_demande(user, demande):
    """Créer l'événement d'une demande acceptée : règle d'origine, ou tout organisateur quand la demande est
    suivie par un chargé de clientèle (le chargé de clientèle ne crée pas d'événement lui-même)."""
    if not peut_organiser(user):
        return False
    return peut_gerer_demande(user, demande) or _demande_confiee_au_commercial(demande)


def demandes_agence_visibles(user):
    """Demandes de la liste « agence » : règle d'origine (``demandes_visibles``) ; pour le chargé de clientèle,
    les demandes libres et les siennes ; un organisateur voit en plus les demandes ACCEPTEE suivies par un
    chargé de clientèle, pour en créer l'événement."""
    from django.db.models import Q

    from evenements.models import DemandeEvenement   # import tardif

    S = DemandeEvenement.Statut
    if est_commercial(user):
        qs = DemandeEvenement.objects.select_related("client", "responsable", "type_evenement", "evenement")
        return qs.filter(Q(statut=S.SOUMISE, responsable__isnull=True) | Q(responsable=user))
    qs = demandes_visibles(user)
    if peut_organiser(user) and not est_administrateur(user):
        from utilisateurs.models import Utilisateur   # import tardif
        confiees = DemandeEvenement.objects.filter(statut=S.ACCEPTEE,
                                                   responsable__role=Utilisateur.Role.COMMERCIAL).values("pk")
        qs = (qs | DemandeEvenement.objects.filter(pk__in=confiees)).select_related(
            "client", "responsable", "type_evenement", "evenement")
    return qs


def acces_catalogue_prestataires(user):
    """Catalogue des prestataires en LECTURE seule : chargé de clientèle ; admin et organisateur (qui ont déjà
    le module complet)."""
    return est_commercial(user) or peut_organiser(user)


def peut_inviter_client(user):
    """Créer un compte CLIENT par invitation (sans mot de passe) : chargé de clientèle et administrateur."""
    return est_commercial(user) or est_administrateur(user)


# ------------------------------------------------------------------ comptable
def acces_comptabilite(user):
    """Comptabilité (lecture seule et exports) : comptable ; l'admin y accède pour la supervision."""
    return est_comptable(user) or est_administrateur(user)


# ------------------------------------------------------------------ clés d'accès (Face ID, WebAuthn)
def peut_revoquer_cles(acteur, cible):
    """Révoquer tous les appareils d'un compte depuis la gestion des utilisateurs : même règle que la gestion
    du compte (``peut_gerer_compte``)."""
    return peut_gerer_compte(acteur, cible)


def incitation_cle_acces(user):
    """Bandeau (non bloquant) invitant à activer Face ID : administrateurs et comptables sans clé."""
    return (est_administrateur(user) or est_comptable(user)) and not user.cles_acces.exists()
