"""Tâche 17, partie 1 : double authentification par code à 6 chiffres envoyé par e-mail.

Règles :
- le code est stocké HACHÉ (HMAC avec SECRET_KEY), valable ``CODE_MINUTES`` minutes, à usage unique ;
- ``ESSAIS_MAX`` essais au maximum par tentative de connexion (le compteur suit le code renvoyé) ;
- « Renvoyer le code » : une fois toutes les ``DELAI_RENVOI`` secondes ;
- après un mot de passe correct, l'utilisateur n'est PAS connecté : son identifiant est gardé en session avec une
  date d'expiration (``SESSION_ATTENTE``), jusqu'au bon code ;
- chaque code faux compte dans le blocage des connexions (utilisateurs.securite) et est journalisé (CODE_ECHOUE),
  sans jamais le code ;
- après le mot de passe ET après « Continuer avec Google », le code est exigé (``demarrer_attente``) ;
- seule la connexion par Face ID ne demande pas de code (la clé d'accès vérifiée par l'appareil est déjà une preuve
  forte).
"""
import secrets
import time
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.db.models import F
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views import View
from django.views.decorators.http import require_POST

from .connexion import adresse_suivante, ouvrir_session
from .journal import journaliser
from .models import CodeVerification, JournalAction, SessionActive, Utilisateur
from .notifications import envoyer_code
from .securite import (DUREE_BLOCAGE, connexion_bloquee, doit_renforcer_connexion, enregistrer_echec,
                       est_anonymise, motif_refus_desactivation_double_auth, reinitialiser_echecs)

A = JournalAction.Action
Objet = CodeVerification.Objet

CODE_MINUTES = 10
ESSAIS_MAX = 5
DELAI_RENVOI = 60                         # secondes
ATTENTE_MINUTES = 15                      # durée de l'étape « code » après le mot de passe
SESSION_ATTENTE = "double_auth_attente"
SESSION_ACTIVATION = "double_auth_activation_envoi"

MSG_CODE_FAUX = "Code incorrect. Il vous reste {n} essai{s}."
MSG_CODE_EPUISE = "Trop d'essais. Par sécurité, reconnectez-vous pour recevoir un nouveau code."
MSG_CODE_EXPIRE = "Ce code a expiré. Reconnectez-vous pour en recevoir un nouveau."
MSG_ATTENTE_EXPIREE = "La vérification a expiré. Reconnectez-vous."
MSG_RENVOI_TROP_TOT = "Patientez encore {n} secondes avant de demander un nouveau code."
MSG_CODE_RENVOYE = "Un nouveau code vient d'être envoyé. L'ancien ne fonctionne plus."
MSG_BLOQUE = "Trop de tentatives de connexion. Réessayez dans {m} minutes ou utilisez « Mot de passe oublié »."


# ---------------------------------------------------------------- codes
def _hacher(compte, code):
    return salted_hmac("evenza.double_auth", f"{compte.pk}:{code}", algorithm="sha256").hexdigest()


def generer_code():
    return f"{secrets.randbelow(10 ** 6):06d}"


def creer_code(compte, objet, essais=0):
    """Nouveau code pour ``objet`` : les codes précédents encore valables ne fonctionnent plus. Renvoie le code en
    clair (pour l'e-mail SEULEMENT : il n'est jamais stocké ni journalisé)."""
    code = generer_code()
    with transaction.atomic():
        CodeVerification.objects.filter(utilisateur=compte, objet=objet, utilise=False).update(utilise=True)
        CodeVerification.objects.create(utilisateur=compte, objet=objet, code_hache=_hacher(compte, code),
                                        expire_le=timezone.now() + timedelta(minutes=CODE_MINUTES), essais=essais)
    return code


def code_en_cours(compte, objet):
    return CodeVerification.objects.filter(utilisateur=compte, objet=objet, utilise=False).first()


def verifier_code(compte, objet, saisie):
    """« ok », « faux » (avec le nombre d'essais restants), « epuise », « expire » ou « absent »."""
    code = code_en_cours(compte, objet)
    if code is None:
        return "absent", 0
    if code.expire_le <= timezone.now():
        CodeVerification.objects.filter(pk=code.pk).update(utilise=True)
        return "expire", 0
    saisie = "".join(c for c in (saisie or "") if c.isdigit())
    if len(saisie) == 6 and constant_time_compare(code.code_hache, _hacher(compte, saisie)):
        # usage unique, même si deux envois arrivent en même temps : seul le premier passe
        if CodeVerification.objects.filter(pk=code.pk, utilise=False).update(utilise=True):
            return "ok", 0
        return "absent", 0
    CodeVerification.objects.filter(pk=code.pk).update(essais=F("essais") + 1)
    essais = code.essais + 1
    if essais >= ESSAIS_MAX:
        CodeVerification.objects.filter(pk=code.pk).update(utilise=True)
        return "epuise", 0
    return "faux", ESSAIS_MAX - essais


def essais_restants(compte, objet):
    code = code_en_cours(compte, objet)
    return ESSAIS_MAX - code.essais if code else ESSAIS_MAX


def envoyer_nouveau_code(compte, objet, essais=0):
    code = creer_code(compte, objet, essais=essais)
    envoyer_code(compte, code, CODE_MINUTES, activation=objet == Objet.ACTIVATION)


# ---------------------------------------------------------------- étape « code » après le mot de passe
def demarrer_attente(request, compte, backend, souvenir, suivant, origine="mot_de_passe"):
    """Premier facteur correct (mot de passe, ou Google : ``origine="google"``) et double authentification active :
    on garde le compte en session (pas connecté) jusqu'au bon code."""
    request.session[SESSION_ATTENTE] = {
        "compte": compte.pk, "backend": backend or "", "souvenir": bool(souvenir), "suivant": suivant or "",
        "origine": origine, "expire": time.time() + ATTENTE_MINUTES * 60, "dernier_envoi": time.time()}
    envoyer_nouveau_code(compte, Objet.CONNEXION)


def compte_en_attente(request):
    """Le compte qui doit saisir son code, ou None (aucune attente, attente expirée, compte devenu inutilisable)."""
    attente = request.session.get(SESSION_ATTENTE)
    if not attente:
        return None, None
    if attente.get("expire", 0) < time.time():
        abandonner_attente(request)
        return None, None
    compte = Utilisateur.objects.filter(pk=attente.get("compte"), is_active=True).first()
    if compte is None or est_anonymise(compte) or not compte.double_auth_active:
        abandonner_attente(request)
        return None, None
    return compte, attente


def abandonner_attente(request):
    attente = request.session.pop(SESSION_ATTENTE, None)
    if attente:
        CodeVerification.objects.filter(utilisateur_id=attente.get("compte"), objet=Objet.CONNEXION,
                                        utilise=False).update(utilise=True)


def _attente_secondes(dernier_envoi):
    return max(0, int(DELAI_RENVOI - (time.time() - (dernier_envoi or 0))))


class VerificationDeuxEtapesView(View):
    """Page « Vérification en deux étapes » : saisie du code reçu par e-mail, ou « Renvoyer le code »."""
    template_name = "utilisateurs/verification_deux_etapes.html"

    def contexte(self, compte, attente, **extra):
        return {"email_masque": _email_masque(compte.email), "minutes": CODE_MINUTES,
                "attente_renvoi": _attente_secondes(attente.get("dernier_envoi")), "delai_renvoi": DELAI_RENVOI,
                **extra}

    def get(self, request):
        compte, attente = compte_en_attente(request)
        if compte is None:
            messages.info(request, MSG_ATTENTE_EXPIREE)
            return redirect("utilisateurs:login")
        return render(request, self.template_name, self.contexte(compte, attente))

    def post(self, request):
        compte, attente = compte_en_attente(request)
        if compte is None:
            messages.info(request, MSG_ATTENTE_EXPIREE)
            return redirect("utilisateurs:login")
        if connexion_bloquee(request, compte.username):
            abandonner_attente(request)
            messages.error(request, MSG_BLOQUE.format(m=DUREE_BLOCAGE // 60))
            return redirect("utilisateurs:login")
        if "renvoyer" in request.POST:
            return self.renvoyer(request, compte, attente)
        resultat, restants = verifier_code(compte, Objet.CONNEXION, request.POST.get("code"))
        if resultat == "ok":
            abandonner_attente(request)
            reinitialiser_echecs(request, compte.username)
            par_google = attente.get("origine") == "google"
            if par_google:                       # la connexion Google n'est journalisée qu'une fois le code validé
                journaliser(compte, compte, A.CONNEXION_GOOGLE)
            ouvrir_session(request, compte,
                           SessionActive.Methode.GOOGLE_CODE if par_google else SessionActive.Methode.DOUBLE_AUTH,
                           backend=attente["backend"] or None, souvenir=attente.get("souvenir"))
            return redirect(adresse_suivante(request, attente.get("suivant")))
        if resultat in ("faux", "epuise"):
            enregistrer_echec(request, compte.username)
            journaliser(None, compte, A.CODE_ECHOUE, objet="connexion")
        if resultat == "faux":
            erreur = MSG_CODE_FAUX.format(n=restants, s="s" if restants > 1 else "")
            return render(request, self.template_name, self.contexte(compte, attente, erreur=erreur), status=400)
        abandonner_attente(request)
        messages.error(request, MSG_CODE_EXPIRE if resultat == "expire" else MSG_CODE_EPUISE)
        return redirect("utilisateurs:login")

    def renvoyer(self, request, compte, attente):
        reste = _attente_secondes(attente.get("dernier_envoi"))
        if reste:
            messages.info(request, MSG_RENVOI_TROP_TOT.format(n=reste))
            return redirect("utilisateurs:verification_deux_etapes")
        precedent = code_en_cours(compte, Objet.CONNEXION)
        envoyer_nouveau_code(compte, Objet.CONNEXION, essais=precedent.essais if precedent else 0)
        attente["dernier_envoi"] = time.time()
        request.session[SESSION_ATTENTE] = attente
        messages.success(request, MSG_CODE_RENVOYE)
        return redirect("utilisateurs:verification_deux_etapes")


def _email_masque(email):
    from .centre_securite import email_masque
    return email_masque(email)


# ---------------------------------------------------------------- activation et désactivation (Mon profil)
URL_SECURITE = "?onglet=securite"


def _retour_securite():
    return redirect(reverse("utilisateurs:profil") + URL_SECURITE)


@login_required
@require_POST
def activer(request):
    """Bouton « Activer » : un code part par e-mail ; le saisir prouve que l'adresse fonctionne."""
    compte = request.user
    if compte.double_auth_active:
        messages.info(request, "La double authentification est déjà active.")
        return _retour_securite()
    if not compte.email:
        messages.error(request, "Ajoutez d'abord une adresse e-mail dans l'onglet Informations : le code y sera envoyé.")
        return _retour_securite()
    reste = _attente_secondes(request.session.get(SESSION_ACTIVATION))
    if reste and code_en_cours(compte, Objet.ACTIVATION):
        messages.info(request, MSG_RENVOI_TROP_TOT.format(n=reste))
        return redirect("utilisateurs:double_auth_confirmer")
    envoyer_nouveau_code(compte, Objet.ACTIVATION)
    request.session[SESSION_ACTIVATION] = time.time()
    return redirect("utilisateurs:double_auth_confirmer")


class ConfirmerActivationView(LoginRequiredMixin, View):
    template_name = "utilisateurs/double_auth_confirmer.html"

    def contexte(self, **extra):
        return {"email_masque": _email_masque(self.request.user.email), "minutes": CODE_MINUTES,
                "attente_renvoi": _attente_secondes(self.request.session.get(SESSION_ACTIVATION)),
                "delai_renvoi": DELAI_RENVOI, **extra}

    def get(self, request):
        if request.user.double_auth_active or code_en_cours(request.user, Objet.ACTIVATION) is None:
            return _retour_securite()
        return render(request, self.template_name, self.contexte())

    def post(self, request):
        compte = request.user
        if "renvoyer" in request.POST:
            return activer(request)
        resultat, restants = verifier_code(compte, Objet.ACTIVATION, request.POST.get("code"))
        if resultat == "ok":
            with transaction.atomic():
                Utilisateur.objects.filter(pk=compte.pk).update(double_auth_active=True)
                journaliser(compte, compte, A.DOUBLE_AUTH_ACTIVEE)
            request.session.pop(SESSION_ACTIVATION, None)
            messages.success(request, "La double authentification est active : un code vous sera demandé après "
                                      "votre mot de passe.")
            return _retour_securite()
        if resultat in ("faux", "epuise"):
            journaliser(compte, compte, A.CODE_ECHOUE, objet="activation")
        if resultat == "faux":
            erreur = MSG_CODE_FAUX.format(n=restants, s="s" if restants > 1 else "")
            return render(request, self.template_name, self.contexte(erreur=erreur), status=400)
        messages.error(request, "Ce code n'est plus valable. Recommencez l'activation pour en recevoir un nouveau."
                       if resultat != "epuise" else "Trop d'essais. Recommencez l'activation pour recevoir un "
                                                    "nouveau code.")
        return _retour_securite()


class DesactiverView(LoginRequiredMixin, View):
    """Désactivation : mot de passe exigé. Un administrateur sans clé Face ID ne peut pas désactiver."""
    template_name = "utilisateurs/double_auth_desactiver.html"

    def get(self, request):
        motif = motif_refus_desactivation_double_auth(request.user)
        if motif:
            messages.error(request, motif)
            return _retour_securite()
        return render(request, self.template_name)

    def post(self, request):
        compte = request.user
        motif = motif_refus_desactivation_double_auth(compte)
        if motif:
            messages.error(request, motif)
            return _retour_securite()
        if not compte.has_usable_password() or not compte.check_password(request.POST.get("mot_de_passe", "")):
            return render(request, self.template_name, {"erreur": "Mot de passe incorrect."}, status=400)
        with transaction.atomic():
            Utilisateur.objects.filter(pk=compte.pk).update(double_auth_active=False)
            journaliser(compte, compte, A.DOUBLE_AUTH_DESACTIVEE)
        messages.success(request, "La double authentification est désactivée.")
        return _retour_securite()


class RenforcerConnexionView(LoginRequiredMixin, View):
    """Administrateur sans double authentification ni clé Face ID : il doit activer l'une des deux."""
    template_name = "utilisateurs/renforcer_connexion.html"

    def get(self, request):
        if not doit_renforcer_connexion(request.user):
            return redirect("core:dashboard")
        return render(request, self.template_name)
