"""Tâche 17, partie 5 : « Continuer avec Google » (django-allauth).

Actif seulement si GOOGLE_CLIENT_ID et GOOGLE_CLIENT_SECRET sont définis dans .env (voir settings.py) : sinon aucun
bouton n'est affiché et les adresses /accounts/google/… répondent 404.

Toutes les décisions sont prises ici, dans ``AdaptateurGoogle.pre_social_login`` : allauth ne sert qu'au dialogue
OAuth avec Google (redirection, vérification du jeton). Ses propres pages (inscription, « connexions »,
réauthentification) ne sont jamais utilisées : l'association, la création du compte et la connexion passent par
les mêmes règles que les autres méthodes de connexion.

Règles :
- seule une adresse Google VÉRIFIÉE est acceptée ;
- un compte Évenza existant, jamais associé à Google, n'est JAMAIS connecté automatiquement (message
  ``MSG_COMPTE_EXISTANT``) : il faut se connecter avec son mot de passe puis associer Google dans Mon profil ;
- nouveau compte Google = Participant, sans mot de passe utilisable ;
- double authentification active : le code à 6 chiffres est exigé après Google, comme après le mot de passe ;
- compte actif, non anonymisé, non bloqué ; un administrateur ne peut ni se connecter avec Google, ni l'associer ;
- dissociation refusée sans mot de passe utilisable ni clé Face ID (utilisateurs.securite).
"""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import double_auth
from .connexion import adresse_suivante, ouvrir_session
from .identifiants import enregistrer_nouveau_compte
from .journal import journaliser
from .models import JournalAction, SessionActive, Utilisateur
from .securite import connexion_bloquee, est_anonymise, motif_refus_dissociation_google

A = JournalAction.Action
FOURNISSEUR = "google"
URL_SECURITE = "?onglet=securite"

MSG_COMPTE_EXISTANT = ("Un compte existe déjà avec cette adresse. Connectez-vous avec votre mot de passe, puis "
                       "associez Google depuis Mon profil › Sécurité.")
MSG_NON_VERIFIEE = "Google n'a pas confirmé cette adresse e-mail : utilisez un compte Google à l'adresse vérifiée."
MSG_REFUSE = "Ce compte ne peut pas se connecter avec Google. Utilisez votre mot de passe ou Face ID."
MSG_ADMIN = "Un compte administrateur ne peut pas utiliser Google : connectez-vous avec votre mot de passe ou Face ID."
MSG_BLOQUE = "Trop de tentatives de connexion. Réessayez plus tard ou utilisez « Mot de passe oublié »."
MSG_DEJA_AUTRE = "Ce compte Google est déjà associé à un autre compte Évenza."
MSG_ERREUR = "La connexion avec Google n'a pas abouti. Réessayez ou utilisez votre mot de passe."
MSG_ANNULEE = "Connexion avec Google annulée."


def est_active():
    """Google configuré dans .env (les deux variables) : le bouton et les adresses existent."""
    apps = (getattr(settings, "SOCIALACCOUNT_PROVIDERS", {}).get(FOURNISSEUR) or {}).get("APPS") or []
    return any(app.get("client_id") and app.get("secret") for app in apps)


def _compte_social(compte):
    if not compte or not compte.pk:
        return None
    from allauth.socialaccount.models import SocialAccount
    return SocialAccount.objects.filter(user=compte, provider=FOURNISSEUR).first()


def est_associe(compte):
    return _compte_social(compte) is not None


def si_active(vue):
    """Enveloppe les vues d'allauth : 404 tant que Google n'est pas configuré."""
    def enveloppe(request, *args, **kwargs):
        if not est_active():
            raise Http404("Connexion Google non configurée.")
        return vue(request, *args, **kwargs)
    enveloppe.__name__ = getattr(vue, "__name__", "vue_google")
    for attribut in ("csrf_exempt", "login_required"):
        if hasattr(vue, attribut):
            setattr(enveloppe, attribut, getattr(vue, attribut))
    return enveloppe


def proteger(motifs):
    for motif in motifs:
        if hasattr(motif, "url_patterns"):
            proteger(motif.url_patterns)
        else:
            motif.callback = si_active(motif.callback)
    return motifs


def adresse_verifiee(sociallogin):
    adresses = [a for a in sociallogin.email_addresses if a.email]
    if not adresses:
        return None
    principale = next((a for a in adresses if a.primary), adresses[0])
    return principale.email.strip() if principale.verified else None


def motif_refus_connexion(request, compte):
    """Mêmes règles que la connexion par mot de passe, plus : pas d'administrateur."""
    if not compte.is_active or est_anonymise(compte):
        return MSG_REFUSE
    if compte.est_admin:
        return MSG_ADMIN
    if connexion_bloquee(request, compte.username):
        return MSG_BLOQUE
    return None


def _arreter(request, message, cible="utilisateurs:login", niveau=messages.ERROR, suffixe=""):
    from allauth.core.exceptions import ImmediateHttpResponse
    messages.add_message(request, niveau, message)
    return ImmediateHttpResponse(redirect(reverse(cible) + suffixe))


# ---------------------------------------------------------------- adaptateur allauth
try:
    from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
except ImportError:                                  # allauth absent : rien à adapter
    DefaultSocialAccountAdapter = object


class AdaptateurGoogle(DefaultSocialAccountAdapter):

    def is_open_for_signup(self, request, sociallogin):
        return est_active()

    def pre_social_login(self, request, sociallogin):
        from allauth.core.exceptions import ImmediateHttpResponse
        from allauth.socialaccount.providers.base import AuthProcess

        if sociallogin.state.get("process") == AuthProcess.CONNECT:
            raise ImmediateHttpResponse(self._associer(request, sociallogin))
        raise ImmediateHttpResponse(self._connecter(request, sociallogin))

    # -- association depuis Mon profil (utilisateur déjà connecté)
    def _associer(self, request, sociallogin):
        retour = redirect(reverse("utilisateurs:profil") + URL_SECURITE)
        compte = request.user
        if not compte.is_authenticated:
            return redirect("utilisateurs:login")
        if compte.est_admin:
            messages.error(request, MSG_ADMIN)
            return retour
        if sociallogin.is_existing:
            if sociallogin.user.pk != compte.pk:
                messages.error(request, MSG_DEJA_AUTRE)
            else:
                messages.info(request, "Ce compte Google est déjà associé au vôtre.")
            return retour
        if est_associe(compte):
            messages.error(request, "Un compte Google est déjà associé : dissociez-le d'abord.")
            return retour
        if adresse_verifiee(sociallogin) is None:
            messages.error(request, MSG_NON_VERIFIEE)
            return retour
        try:
            with transaction.atomic():
                sociallogin.connect(request, compte)
                journaliser(compte, compte, A.GOOGLE_ASSOCIE)
        except IntegrityError:
            messages.error(request, MSG_DEJA_AUTRE)
            return retour
        messages.success(request, "Votre compte Google est associé : vous pourrez l'utiliser pour vous connecter.")
        return retour

    # -- connexion (ou création d'un compte Participant)
    def _connecter(self, request, sociallogin):
        email = adresse_verifiee(sociallogin)
        nouveau = not sociallogin.is_existing                      # Tâche 26 : lu avant la création du compte
        if sociallogin.is_existing:
            compte = sociallogin.user
        else:
            if email is None:
                messages.error(request, MSG_NON_VERIFIEE)
                return redirect("utilisateurs:login")
            if Utilisateur.objects.filter(email__iexact=email).exists():
                messages.error(request, MSG_COMPTE_EXISTANT)        # jamais de connexion automatique
                return redirect("utilisateurs:login")
            compte = None
        if compte is not None:
            motif = motif_refus_connexion(request, compte)
            if motif:
                messages.error(request, motif)
                return redirect("utilisateurs:login")
            sociallogin.account.save()                              # données de profil Google à jour
            if compte.double_auth_active:
                # Double authentification : Google remplace le mot de passe, pas le code. Le compte n'est pas
                # connecté ; un code part par e-mail (utilisateurs.double_auth), comme après le mot de passe.
                double_auth.demarrer_attente(request, compte, None, False, sociallogin.state.get("next"),
                                             origine="google")
                return redirect("utilisateurs:verification_deux_etapes")
            journaliser(compte, compte, A.CONNEXION_GOOGLE)
        else:
            compte = sociallogin.user
            compte.email = email
            compte.role = Utilisateur.Role.PARTICIPANT
            compte.is_staff = compte.is_superuser = False
            compte.set_unusable_password()
            with transaction.atomic():
                # Tâche 20 : identifiant généré (prénom.nom fournis par Google, sinon l'e-mail)
                enregistrer_nouveau_compte(compte, lambda: sociallogin.save(request))   # compte + association
                journaliser(compte, compte, A.CREATION, origine="google")
                journaliser(compte, compte, A.GOOGLE_ASSOCIE)
                journaliser(compte, compte, A.CONNEXION_GOOGLE)
        ouvrir_session(request, compte, SessionActive.Methode.GOOGLE)
        # Tâche 26 : compte (nouveau ou non) sans accord aux documents en vigueur : acceptation avant toute page
        from . import consentements
        from .models import Consentement
        if nouveau and consentements.manquants(compte):
            consentements.exiger(request, Consentement.Methode.GOOGLE)
        return redirect(adresse_suivante(request, sociallogin.state.get("next")))

    def on_authentication_error(self, request, provider, error=None, exception=None, extra_context=None):
        from allauth.socialaccount.providers.base import AuthError
        raise _arreter(request, MSG_ANNULEE if error == AuthError.CANCELLED else MSG_ERREUR,
                       niveau=messages.INFO if error == AuthError.CANCELLED else messages.ERROR)

    def validate_disconnect(self, account, accounts):
        from django.core.exceptions import ValidationError
        motif = motif_refus_dissociation_google(account.user)
        if motif:
            raise ValidationError(motif)


# ---------------------------------------------------------------- vues Évenza
def connexion_annulee(request):
    messages.info(request, MSG_ANNULEE)
    return redirect("utilisateurs:login")


def connexion_erreur(request):
    messages.error(request, MSG_ERREUR)
    return redirect("utilisateurs:login")


@login_required
@require_POST
def dissocier(request):
    compte = request.user
    retour = redirect(reverse("utilisateurs:profil") + URL_SECURITE)
    social = _compte_social(compte)
    if social is None:
        messages.info(request, "Aucun compte Google n'est associé.")
        return retour
    motif = motif_refus_dissociation_google(compte)
    if motif:
        messages.error(request, motif)
        return retour
    with transaction.atomic():
        social.delete()
        journaliser(compte, compte, A.GOOGLE_DISSOCIE)
    messages.success(request, "Votre compte Google est dissocié.")
    return retour


def contexte(request):
    """Context processor : le bouton « Continuer avec Google » n'existe que si Google est configuré."""
    return {"google_connexion_active": est_active()}
