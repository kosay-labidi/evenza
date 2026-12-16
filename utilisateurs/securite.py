"""Règles de sécurité propres à la gestion des utilisateurs.

1. Limitation des tentatives (cache Django, aucune table ni dépendance en plus), réutilisée pour la
   connexion et pour les demandes de réinitialisation du mot de passe. Le blocage est temporaire :
   il expire seul après ``DUREE_BLOCAGE`` secondes (fenêtre fixe à partir de la première tentative).
   Limite connue : le cache par défaut (LocMemCache) est propre à chaque processus serveur.
2. Garde-fous des comptes administrateurs : ne pas se désactiver ni se rétrograder soi-même,
   ne jamais perdre le dernier administrateur actif. Utilisés par les formulaires de l'application
   ET par l'administration Django (utilisateurs/admin.py).
3. Origine de confiance des liens envoyés par e-mail (réinitialisation du mot de passe).
4. Aucun compte prestataire sans fiche : un compte ne devient (ou ne redevient) prestataire actif que s'il
   est rattaché à une fiche ; en quittant le rôle, il est détaché de sa fiche.
"""
import hashlib
import os
from urllib.parse import urlsplit

from django.conf import settings
from django.core.cache import cache
from django.db.models import Q

DUREE_BLOCAGE = 15 * 60      # durée de la fenêtre et du blocage, en secondes

# action -> (maximum par identifiant, maximum par adresse IP), sur DUREE_BLOCAGE
LIMITES = {
    "connexion": (5, 20),            # échecs de connexion
    "reinitialisation": (3, 10),     # demandes de lien « mot de passe oublié » (réussies ou non)
}
MAX_ECHECS_COMPTE, MAX_ECHECS_IP = LIMITES["connexion"]   # noms historiques, utilisés par les tests


# ---------------------------------------------------------------- limitation des tentatives
def _ip(request):
    return request.META.get("REMOTE_ADDR") or "inconnue"   # pas X-Forwarded-For : falsifiable par le client


def _cles(action, request, identifiant):
    ident = hashlib.sha256((identifiant or "").strip().lower().encode()).hexdigest()[:32]
    if action == "reinitialisation":
        # par e-mail quelle que soit l'IP (protège la boîte du destinataire), et par IP (protège le service)
        return f"evenza:{action}:email:{ident}", f"evenza:{action}:ip:{_ip(request)}"
    return f"evenza:{action}:{_ip(request)}:{ident}", f"evenza:{action}:ip:{_ip(request)}"


def limite_atteinte(action, request, identifiant):
    max_ident, max_ip = LIMITES[action]
    cle_ident, cle_ip = _cles(action, request, identifiant)
    return cache.get(cle_ident, 0) >= max_ident or cache.get(cle_ip, 0) >= max_ip


def compter_tentative(action, request, identifiant):
    for cle in _cles(action, request, identifiant):
        cache.add(cle, 0, DUREE_BLOCAGE)        # crée le compteur avec son délai d'expiration
        try:
            cache.incr(cle)
        except ValueError:                      # expiré entre add() et incr()
            cache.set(cle, 1, DUREE_BLOCAGE)


def identifiant_bloque(request, identifiant):
    """Limite atteinte pour CET identifiant (et non seulement pour l'adresse IP) : déclenche l'alerte e-mail."""
    max_ident, _ = LIMITES["connexion"]
    return cache.get(_cles("connexion", request, identifiant)[0], 0) >= max_ident


def compte_de_l_identifiant(identifiant):
    """Compte actif désigné par un identifiant de connexion (nom d'utilisateur ou e-mail), ou None.
    Même correspondance que utilisateurs.backends.EmailOuUsernameBackend."""
    from .models import Utilisateur
    identifiant = (identifiant or "").strip()
    if not identifiant:
        return None
    actifs = Utilisateur.objects.filter(is_active=True)
    if "@" in identifiant:
        compte = actifs.filter(email__iexact=identifiant).order_by("pk").first()
        if compte:
            return compte
    return actifs.filter(username__iexact=identifiant).first()


def premiere_alerte_de_blocage(compte):
    """Vrai une seule fois par période de blocage pour ce compte (une alerte, pas une par tentative)."""
    return cache.add(f"evenza:alerte_blocage:{compte.pk}", 1, DUREE_BLOCAGE)


def connexion_bloquee(request, identifiant):
    return limite_atteinte("connexion", request, identifiant)


def enregistrer_echec(request, identifiant):
    compter_tentative("connexion", request, identifiant)


def reinitialiser_echecs(request, identifiant):
    """Après une connexion réussie. Le compteur par IP est conservé (sinon un compte valide
    permettrait de remettre à zéro une attaque sur d'autres identifiants)."""
    cache.delete(_cles("connexion", request, identifiant)[0])


# ---------------------------------------------------------------- comptes administrateurs
def est_admin_actif(user):
    return user.is_active and user.est_admin   # définition du rôle : Utilisateur.est_admin


def admins_actifs():
    """Comptes administrateurs actifs (même définition que ``Utilisateur.est_admin``, en SQL)."""
    from .models import Utilisateur
    return Utilisateur.objects.filter(is_active=True).filter(Q(is_superuser=True) | Q(role=Utilisateur.Role.ADMIN))


def autre_admin_actif_existe(user):
    return admins_actifs().exclude(pk=user.pk).exists()


MSG_PRESTATAIRE_SANS_FICHE = ("Ce compte n'est rattaché à aucune fiche prestataire. "
                              "Utilisez « Inviter le prestataire » depuis la fiche.")


def a_une_fiche_prestataire(compte):
    from prestataires.models import Prestataire   # import tardif : évite une dépendance au chargement

    return bool(compte.pk) and Prestataire.objects.filter(compte_id=compte.pk).exists()


def detacher_fiche_si_plus_prestataire(compte):
    """Après un changement de rôle : un compte qui n'est plus prestataire est détaché de sa fiche
    (la fiche reste au catalogue et pourra être rattachée de nouveau par une invitation).
    À appeler dans la même transaction que l'enregistrement du rôle."""
    from prestataires.models import Prestataire   # import tardif

    if compte.pk and compte.role != compte.Role.PRESTATAIRE:
        Prestataire.objects.filter(compte_id=compte.pk).update(compte=None)


def motif_refus_changement(acteur, compte, *, is_active=None, role=None, is_superuser=None):
    """Pourquoi ce changement de statut ou de privilèges est refusé (None s'il est permis).

    ``compte`` porte les valeurs AVANT le changement (pour une création : l'instance non enregistrée) ;
    un paramètre laissé à None reste inchangé.
    Ne vérifie pas QUI peut gérer ce compte (voir ``core.permissions.peut_gerer_compte``).
    """
    actif = compte.is_active if is_active is None else is_active
    superu = compte.is_superuser if is_superuser is None else is_superuser
    nouveau_role = compte.role if role is None else role
    # Aucun compte prestataire sans fiche : création, passage au rôle ou réactivation refusés sans fiche.
    deja_prestataire_actif = bool(compte.pk) and compte.role == compte.Role.PRESTATAIRE and compte.is_active
    if (nouveau_role == compte.Role.PRESTATAIRE and actif and not deja_prestataire_actif
            and not a_une_fiche_prestataire(compte)):
        return MSG_PRESTATAIRE_SANS_FICHE
    if not compte.pk:
        return None
    restera_admin = actif and (superu or nouveau_role == compte.Role.ADMIN)
    soi_meme = acteur is not None and acteur.pk == compte.pk
    if soi_meme and compte.is_active and not actif:
        return "Vous ne pouvez pas désactiver votre propre compte."
    if soi_meme and compte.is_superuser and not superu:
        return "Vous ne pouvez pas retirer vos propres droits de superutilisateur."
    if soi_meme and est_admin_actif(compte) and not restera_admin:
        return "Vous ne pouvez pas retirer votre propre rôle d'administrateur."
    if est_admin_actif(compte) and not restera_admin and not autre_admin_actif_existe(compte):
        return "Impossible : c'est le dernier administrateur actif de la plateforme."
    return None


def motif_refus_desactivation(cible, acteur):
    """Message expliquant pourquoi ``acteur`` ne peut pas désactiver ``cible`` (None si autorisé)."""
    if cible.pk == acteur.pk:
        return "Vous ne pouvez pas désactiver votre propre compte."
    if not cible.is_active:
        return f"Le compte « {cible.username} » est déjà désactivé."
    return motif_refus_changement(acteur, cible, is_active=False)


def motif_refus_reactivation(cible):
    if cible.is_active:
        return f"Le compte « {cible.username} » est déjà actif."
    return motif_refus_changement(None, cible, is_active=True)   # ex. : prestataire dont la fiche a disparu


# ---------------------------------------------------------------- suppression physique
def donnees_d_autrui(compte):
    """Données appartenant à D'AUTRES utilisateurs qui disparaîtraient en cascade avec ce compte :
    inscriptions (billets) d'autres participants aux événements qu'il organise, et réservations
    de prestataires sur ces événements. Lecture seule, via les relations inverses (aucun import)."""
    evenements = compte.evenements_organises.all()
    Inscription = compte.inscriptions.model
    Reservation = evenements.model._meta.get_field("reservations").related_model
    inscriptions = Inscription.objects.filter(evenement__in=evenements).exclude(participant=compte)
    reservations = Reservation.objects.filter(evenement__in=evenements)
    return {"inscriptions": inscriptions.count(), "reservations": reservations.count()}


def motif_refus_suppression(cible, acteur):
    if acteur is not None and cible.pk == acteur.pk:
        return "Vous ne pouvez pas supprimer votre propre compte."
    if est_admin_actif(cible) and not autre_admin_actif_existe(cible):
        return "Impossible : c'est le dernier administrateur actif de la plateforme."
    autrui = donnees_d_autrui(cible)
    if autrui["inscriptions"] or autrui["reservations"]:
        return (f"Suppression impossible : elle effacerait aussi {autrui['inscriptions']} inscription(s) d'autres "
                f"participants et {autrui['reservations']} réservation(s) de prestataires liées aux événements "
                f"de « {cible.username} ». Désactivez plutôt ce compte : rien ne sera perdu.")
    return None


# ---------------------------------------------------------------- comptes anonymisés (« Supprimer mon compte »)
DOMAINE_ANONYME = "evenza.invalid"      # domaine réservé (RFC 2606) : aucune adresse réelle ne peut le porter


def email_anonyme(pk):
    return f"supprime-{pk}@{DOMAINE_ANONYME}"


def est_anonymise(compte):
    """Compte supprimé par son titulaire : la ligne reste (statistiques), sans donnée personnelle. Aucune action
    n'est plus possible sur lui (voir core.permissions.peut_gerer_compte)."""
    return bool(compte.pk) and (compte.email or "").lower() == email_anonyme(compte.pk)


# ---------------------------------------------------------------- origine de confiance des liens
HOTES_LOCAUX = {"localhost", "127.0.0.1", "[::1]", "testserver"}   # testserver : client de test de Django
VARIABLE_URL_PUBLIQUE = "EVENZA_URL_PUBLIQUE"                     # ex. https://www.mon-domaine.tn


def origine_de_confiance(request):
    """(protocole, hôte) à utiliser dans les liens envoyés par e-mail, ou None si aucune origine sûre.

    1. ``settings.EVENZA_URL_PUBLIQUE`` ou la variable d'environnement du même nom (déploiement) ;
    2. sinon, uniquement en local : l'hôte de la requête s'il désigne cette machine.
    L'en-tête Host d'une requête n'est jamais repris tel quel pour un autre hôte.
    """
    url = (getattr(settings, VARIABLE_URL_PUBLIQUE, "") or os.environ.get(VARIABLE_URL_PUBLIQUE, "")).strip()
    if url:
        morceaux = urlsplit(url)
        if morceaux.scheme in ("http", "https") and morceaux.netloc and not morceaux.path.strip("/"):
            return morceaux.scheme, morceaux.netloc
        return None                                   # valeur mal formée : on refuse plutôt que deviner
    try:
        hote = request.get_host()                     # déjà validé par ALLOWED_HOSTS
    except Exception:                                 # DisallowedHost
        return None
    nom = hote.rsplit(":", 1)[0] if not hote.startswith("[") else hote.split("]")[0] + "]"
    if nom in HOTES_LOCAUX:
        return request.scheme, hote
    return None


# ---------------------------------------------------------------- Tâche 17 : renforcement de la connexion
def a_une_cle_acces(compte):
    return bool(compte.pk) and compte.cles_acces.exists()


def doit_renforcer_connexion(user):
    """Un administrateur doit protéger sa connexion par la double authentification OU une clé Face ID.
    Sans l'une des deux, après sa connexion, il est envoyé sur la page « Renforcez votre connexion »
    avant d'accéder à l'espace professionnel (utilisateurs.middleware)."""
    return (bool(getattr(user, "is_authenticated", False)) and user.est_admin
            and not user.double_auth_active and not a_une_cle_acces(user))


MSG_DOUBLE_AUTH_ADMIN = ("En tant qu'administrateur, vous devez garder la double authentification tant que vous "
                         "n'avez pas activé Face ID sur un appareil.")


def motif_refus_desactivation_double_auth(compte):
    """Pourquoi ce compte ne peut pas désactiver sa double authentification (None si c'est permis)."""
    if not compte.double_auth_active:
        return "La double authentification n'est pas active."
    if compte.est_admin and not a_une_cle_acces(compte):
        return MSG_DOUBLE_AUTH_ADMIN
    return None


def motif_refus_lien_magique(compte):
    """Pourquoi ce compte ne peut PAS se connecter par lien magique (None s'il le peut). Le motif n'est jamais
    montré sur le site (même réponse pour tous) : l'e-mail explique seulement d'utiliser le mot de passe ou Face ID."""
    if not compte.is_active or est_anonymise(compte):
        return "inactif"
    if compte.est_admin:
        return "administrateur"
    if compte.double_auth_active:
        return "double_auth"
    return None


def motif_refus_dissociation_google(compte):
    """On ne dissocie pas Google d'un compte qui deviendrait inaccessible : il faut garder un mot de passe
    utilisable ou une clé Face ID."""
    if not compte.has_usable_password() and not a_une_cle_acces(compte):
        return ("Choisissez d'abord un mot de passe (« Mot de passe oublié ») ou activez Face ID : sinon vous ne "
                "pourriez plus vous connecter.")
    return None
