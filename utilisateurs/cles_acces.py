"""Clés d'accès WebAuthn : connexion par Face ID, Touch ID, empreinte Android ou Windows Hello (Tâche 16).

Principe : la biométrie reste sur l'appareil. Le navigateur fournit une signature produite par une clé privée
qui ne quitte jamais l'appareil ; le serveur ne garde que la clé PUBLIQUE (``CleAcces``) et vérifie la signature
avec la bibliothèque py_webauthn. Aucune donnée biométrique n'arrive au serveur.

Quatre vues JSON (POST, protégées par le jeton CSRF comme tout POST Django) :
  - ``options_enregistrement`` / ``verifier_enregistrement`` : ajout d'une clé, compte connecté uniquement ;
  - ``options_connexion`` / ``verifier_connexion`` : connexion SANS identifiant (clé découvrable,
    ``user_verification="required"``).
Le défi (challenge) est gardé en session, à usage unique (retiré dès sa lecture) et valable 5 minutes.
Le compteur de signatures est vérifié puis mis à jour : un compteur qui recule signale une clé clonée.

La connexion par clé suit les règles de la connexion classique : compte actif et non anonymisé, blocage après
trop d'échecs (``securite``), page d'arrivée selon le rôle (``LOGIN_REDIRECT_URL`` : vue d'ensemble par rôle).
Journal : CLE_AJOUTEE, CLE_RETIREE, CLES_REVOQUEES, CONNEXION_CLE. ``details`` ne contient que le nom de
l'appareil (ou un nombre), JAMAIS l'identifiant de la clé.
"""
import hashlib
import hmac
import json
import logging
import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .journal import journaliser
from .models import CleAcces, JournalAction
from .securite import connexion_bloquee, enregistrer_echec, est_anonymise, reinitialiser_echecs

logger = logging.getLogger(__name__)
A = JournalAction.Action

SESSION_ENREGISTREMENT = "webauthn_defi_enregistrement"
SESSION_CONNEXION = "webauthn_defi_connexion"
BACKEND_CONNEXION = "utilisateurs.backends.EmailOuUsernameBackend"
NOM_APPAREIL_MAX = 60

# Messages d'erreur (français, sans détail technique)
MSG_DEFI_EXPIRE = "Le délai est dépassé ou la demande a déjà servi. Recommencez."
MSG_CLE_INCONNUE = ("Cet appareil n'est pas reconnu. Connectez-vous avec votre mot de passe, puis activez Face ID "
                    "depuis « Mon profil ».")
MSG_VERIFICATION = "La vérification a échoué. Réessayez, ou connectez-vous avec votre mot de passe."
MSG_COMPTE_INACTIF = "Ce compte est désactivé. Contactez l'agence Évenza."
MSG_CLE_CLONEE = ("Cette clé a été refusée par mesure de sécurité. Connectez-vous avec votre mot de passe et "
                  "retirez cet appareil depuis « Mon profil ».")
MSG_BLOQUE = "Trop de tentatives de connexion. Réessayez dans quelques minutes ou utilisez votre mot de passe."
MSG_DEJA_ENREGISTREE = "Cet appareil est déjà enregistré sur votre compte."
MSG_REQUETE = "Requête invalide."


# ---------------------------------------------------------------- réglages et encodage
def rp_id():
    return settings.WEBAUTHN_RP_ID


def origines_attendues():
    return [settings.WEBAUTHN_ORIGINE]


def b64url(donnees):
    from webauthn.helpers import bytes_to_base64url
    return bytes_to_base64url(bytes(donnees))


def depuis_b64url(texte):
    from webauthn.helpers import base64url_to_bytes
    return base64url_to_bytes(texte)


def identifiant_utilisateur(compte):
    """« user handle » WebAuthn : stable, opaque (HMAC du numéro de compte), sans donnée personnelle."""
    return hmac.new(settings.SECRET_KEY.encode(), f"evenza-cle-{compte.pk}".encode(), hashlib.sha256).digest()


# ---------------------------------------------------------------- défi à usage unique
def memoriser_defi(request, cle, defi):
    request.session[cle] = {"defi": b64url(defi), "expire": time.time() + settings.WEBAUTHN_DUREE_DEFI}


def consommer_defi(request, cle):
    """Retire le défi de la session (usage unique) et le renvoie, ou None s'il manque ou a expiré."""
    donnees = request.session.pop(cle, None)
    if not isinstance(donnees, dict) or donnees.get("expire", 0) < time.time():
        return None
    try:
        return depuis_b64url(donnees["defi"])
    except Exception:
        return None


def _corps_json(request):
    try:
        donnees = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return None
    return donnees if isinstance(donnees, dict) else None


def _erreur(message, status=400):
    return JsonResponse({"ok": False, "message": message}, status=status)


def nom_appareil_propre(nom):
    nom = " ".join((nom or "").split())[:NOM_APPAREIL_MAX]
    return nom or "Mon appareil"


# ---------------------------------------------------------------- enregistrement (compte connecté)
@require_POST
@login_required
def options_enregistrement(request):
    from webauthn import generate_registration_options, options_to_json
    from webauthn.helpers.structs import (AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor,
                                          ResidentKeyRequirement, UserVerificationRequirement)

    u = request.user
    options = generate_registration_options(
        rp_id=rp_id(), rp_name=settings.WEBAUTHN_RP_NAME, user_id=identifiant_utilisateur(u),
        user_name=u.username, user_display_name=u.get_full_name() or u.username,
        timeout=settings.WEBAUTHN_DUREE_DEFI * 1000,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,                  # clé découvrable : connexion sans identifiant
            user_verification=UserVerificationRequirement.REQUIRED),       # Face ID, empreinte ou code de l'appareil
        exclude_credentials=[PublicKeyCredentialDescriptor(id=bytes(c)) for c in
                             u.cles_acces.values_list("credential_id", flat=True)])
    memoriser_defi(request, SESSION_ENREGISTREMENT, options.challenge)
    return JsonResponse({"ok": True, "options": json.loads(options_to_json(options))})


def verifier_reponse_enregistrement(credential, defi):
    """Vérification cryptographique (isolée pour pouvoir être remplacée dans les tests)."""
    from webauthn import verify_registration_response
    return verify_registration_response(credential=credential, expected_challenge=defi, expected_rp_id=rp_id(),
                                        expected_origin=origines_attendues(), require_user_verification=True)


@require_POST
@login_required
def verifier_enregistrement(request):
    defi = consommer_defi(request, SESSION_ENREGISTREMENT)          # retiré AVANT toute vérification
    donnees = _corps_json(request)
    if donnees is None or not isinstance(donnees.get("credential"), dict):
        return _erreur(MSG_REQUETE)
    if defi is None:
        return _erreur(MSG_DEFI_EXPIRE)
    credential = donnees["credential"]
    try:
        verification = verifier_reponse_enregistrement(credential, defi)
    except Exception:
        logger.info("Enregistrement d'une clé d'accès refusé par la vérification WebAuthn.")
        return _erreur(MSG_VERIFICATION)
    u, nom = request.user, nom_appareil_propre(donnees.get("nom_appareil"))
    transports = (credential.get("response") or {}).get("transports") or []
    try:
        with transaction.atomic():
            cle = CleAcces.objects.create(
                utilisateur=u, credential_id=bytes(verification.credential_id),
                cle_publique=bytes(verification.credential_public_key), compteur=verification.sign_count,
                nom_appareil=nom, transports=[t for t in transports if isinstance(t, str)][:8])
            journaliser(u, u, A.CLE_AJOUTEE, appareil=nom)
            from .notifications import envoyer_alerte_nouvel_appareil
            envoyer_alerte_nouvel_appareil(request, u, nom)            # part après la validation de la transaction
    except IntegrityError:
        return _erreur(MSG_DEJA_ENREGISTREE)
    return JsonResponse({"ok": True, "message": f"Face ID est activé sur « {nom} ».",
                         "cle": {"id": cle.pk, "nom": cle.nom_appareil}})


# ---------------------------------------------------------------- connexion sans identifiant
@require_POST
def options_connexion(request):
    from webauthn import generate_authentication_options, options_to_json
    from webauthn.helpers.structs import UserVerificationRequirement

    options = generate_authentication_options(rp_id=rp_id(), timeout=settings.WEBAUTHN_DUREE_DEFI * 1000,
                                              user_verification=UserVerificationRequirement.REQUIRED)
    memoriser_defi(request, SESSION_CONNEXION, options.challenge)
    return JsonResponse({"ok": True, "options": json.loads(options_to_json(options))})


def verifier_reponse_connexion(credential, defi, cle):
    """Vérification cryptographique de la signature (isolée pour les tests)."""
    from webauthn import verify_authentication_response
    return verify_authentication_response(credential=credential, expected_challenge=defi, expected_rp_id=rp_id(),
                                          expected_origin=origines_attendues(),
                                          credential_public_key=bytes(cle.cle_publique),
                                          credential_current_sign_count=cle.compteur,
                                          require_user_verification=True)


def compteur_valide(ancien, nouveau):
    """Règle WebAuthn : si l'un des compteurs est non nul, le nouveau doit être STRICTEMENT plus grand ; sinon la
    clé a peut-être été clonée. (0 et 0 : l'authentificateur ne tient pas de compteur, ce qui est permis.)"""
    if ancien == 0 and nouveau == 0:
        return True
    return nouveau > ancien


def _suivant(request, donnees):
    url = donnees.get("next") or ""
    if url and url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()},
                                               require_https=request.is_secure()):
        return url
    return reverse(settings.LOGIN_REDIRECT_URL)      # vue d'ensemble : son contenu dépend du rôle


@require_POST
def verifier_connexion(request):
    defi = consommer_defi(request, SESSION_CONNEXION)              # usage unique, même en cas d'échec
    donnees = _corps_json(request)
    credential = donnees.get("credential") if donnees else None
    if not isinstance(credential, dict) or not isinstance(credential.get("rawId") or credential.get("id"), str):
        return _erreur(MSG_REQUETE)
    if connexion_bloquee(request, ""):                              # limite par adresse IP (clé encore inconnue)
        return _erreur(MSG_BLOQUE, status=429)
    if defi is None:
        return _erreur(MSG_DEFI_EXPIRE)
    try:
        identifiant_cle = depuis_b64url(credential.get("rawId") or credential.get("id"))
    except Exception:
        return _erreur(MSG_REQUETE)
    cle = CleAcces.objects.select_related("utilisateur").filter(credential_id=identifiant_cle).first()
    if cle is None:
        enregistrer_echec(request, "")
        return _erreur(MSG_CLE_INCONNUE)
    compte = cle.utilisateur
    if connexion_bloquee(request, compte.username):                 # même compteur que le mot de passe
        return _erreur(MSG_BLOQUE, status=429)
    if not compte.is_active or est_anonymise(compte):
        enregistrer_echec(request, compte.username)
        return _erreur(MSG_COMPTE_INACTIF, status=403)
    try:
        verification = verifier_reponse_connexion(credential, defi, cle)
    except Exception:
        enregistrer_echec(request, compte.username)
        logger.info("Connexion par clé d'accès refusée par la vérification WebAuthn.")
        return _erreur(MSG_VERIFICATION)
    nouveau = int(verification.new_sign_count)
    if not compteur_valide(cle.compteur, nouveau):
        enregistrer_echec(request, compte.username)
        logger.warning("Clé d'accès refusée : compteur de signatures en recul (clé clonée ?).")
        return _erreur(MSG_CLE_CLONEE, status=403)
    with transaction.atomic():
        # mise à jour conditionnelle : deux connexions simultanées avec la même signature ne passent pas toutes deux
        mis_a_jour = CleAcces.objects.filter(pk=cle.pk, compteur=cle.compteur).update(
            compteur=nouveau, derniere_utilisation=timezone.now())
        if not mis_a_jour and nouveau != 0:
            return _erreur(MSG_CLE_CLONEE, status=403)
        journaliser(compte, compte, A.CONNEXION_CLE, appareil=cle.nom_appareil)
    reinitialiser_echecs(request, compte.username)
    request.methode_connexion = "FACE_ID"           # Tâche 17 : « Sessions actives » (SessionActive.Methode)
    login(request, compte, backend=BACKEND_CONNEXION)
    request.session.set_expiry(0)                                   # comme sans « Se souvenir de moi »
    request.session["bienvenue"] = True
    return JsonResponse({"ok": True, "redirection": _suivant(request, donnees)})


# ---------------------------------------------------------------- gestion depuis « Mon profil »
URL_SECURITE = "?onglet=securite#appareils"


@require_POST
@login_required
def renommer(request, pk):
    cle = get_object_or_404(CleAcces, pk=pk, utilisateur=request.user)   # la clé d'un autre : 404
    cle.nom_appareil = nom_appareil_propre(request.POST.get("nom_appareil"))
    cle.save(update_fields=["nom_appareil"])
    messages.success(request, f"Appareil renommé : « {cle.nom_appareil} ».")
    return redirect(reverse("utilisateurs:profil") + URL_SECURITE)


@require_POST
@login_required
def retirer(request, pk):
    """Retrait d'un appareil : confirmation par le mot de passe du compte."""
    cle = get_object_or_404(CleAcces, pk=pk, utilisateur=request.user)   # la clé d'un autre : 404
    if not request.user.check_password(request.POST.get("mot_de_passe", "")):
        messages.error(request, "Mot de passe incorrect : l'appareil n'a pas été retiré.")
        return redirect(reverse("utilisateurs:profil") + URL_SECURITE)
    nom = cle.nom_appareil
    with transaction.atomic():
        cle.delete()
        journaliser(request.user, request.user, A.CLE_RETIREE, appareil=nom)
    messages.success(request, f"« {nom} » ne peut plus se connecter à votre compte.")
    return redirect(reverse("utilisateurs:profil") + URL_SECURITE)


def revoquer_toutes(acteur, compte):
    """Fiche utilisateur (administrateur) : retire tous les appareils du compte. Renvoie leur nombre."""
    with transaction.atomic():
        nb, _ = CleAcces.objects.filter(utilisateur=compte).delete()
        if nb:
            journaliser(acteur, compte, A.CLES_REVOQUEES, nombre=nb)
    return nb
