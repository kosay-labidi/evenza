"""Tâche 17, partie 2 : sessions actives.

- Une ligne ``SessionActive`` est créée à chaque connexion réussie (signal ``user_logged_in``) et supprimée à la
  déconnexion (``user_logged_out``). Méthode : posée sur la requête avant ``login()`` (utilisateurs.connexion).
- ``derniere_activite`` est mise à jour au plus une fois toutes les ``INTERVALLE_ACTIVITE`` secondes par
  ``ComptesMiddleware`` (l'heure de la dernière mise à jour est gardée dans la session : aucune requête SQL sinon).
- Fermer une session supprime aussi la session Django : l'appareil concerné revient à la page de connexion.
- Aucune adresse IP complète : seulement son début (``masquer_ip``). L'appareil est déduit du User-Agent, sans
  bibliothèque (``decrire_appareil``).
"""
import ipaddress
import time
from importlib import import_module

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.db import transaction
from django.dispatch import receiver
from django.shortcuts import get_object_or_404, redirect
from django.urls import Resolver404, resolve, reverse
from django.utils import timezone
from django.utils.timesince import timesince
from django.views.decorators.http import require_POST

from .connexion import ATTRIBUT_METHODE
from .journal import journaliser
from .models import JournalAction, SessionActive
from .securite import doit_renforcer_connexion

A = JournalAction.Action
Methode = SessionActive.Methode

INTERVALLE_ACTIVITE = 5 * 60              # secondes
SESSION_ACTIVITE = "_derniere_activite"
SESSION_RENFORCER = "renforcer_connexion"
URL_SESSIONS = "?onglet=securite#sessions"


# ---------------------------------------------------------------- description de l'appareil, IP masquée
def decrire_appareil(user_agent):
    """« Chrome sur Windows », « Safari sur iPhone »… d'après le User-Agent (description simple, jamais sûre)."""
    ua = user_agent or ""
    if "Edg/" in ua or "EdgA/" in ua or "EdgiOS/" in ua:
        navigateur = "Edge"
    elif "OPR/" in ua or "Opera" in ua:
        navigateur = "Opera"
    elif "Firefox/" in ua or "FxiOS/" in ua:
        navigateur = "Firefox"
    elif "SamsungBrowser/" in ua:
        navigateur = "Samsung Internet"
    elif "Chrome/" in ua or "CriOS/" in ua:
        navigateur = "Chrome"
    elif "Safari/" in ua:
        navigateur = "Safari"
    else:
        navigateur = ""
    if "iPhone" in ua:
        systeme = "iPhone"
    elif "iPad" in ua:
        systeme = "iPad"
    elif "Android" in ua:
        systeme = "Android"
    elif "Windows" in ua:
        systeme = "Windows"
    elif "CrOS" in ua:
        systeme = "ChromeOS"
    elif "Macintosh" in ua or "Mac OS X" in ua:
        systeme = "Mac"
    elif "Linux" in ua:
        systeme = "Linux"
    else:
        systeme = ""
    if navigateur and systeme:
        return f"{navigateur} sur {systeme}"
    return navigateur or systeme or "Appareil inconnu"


def type_appareil(description):
    """« telephone » ou « ordinateur », pour l'icône."""
    return "telephone" if any(m in description for m in ("iPhone", "iPad", "Android")) else "ordinateur"


def masquer_ip(adresse):
    """Seulement le début : « 196.203.x.x » (IPv4), « 2001:db8:… » (IPv6)."""
    try:
        ip = ipaddress.ip_address((adresse or "").strip())
    except ValueError:
        return ""
    if ip.version == 4:
        a, b, _, _ = str(ip).split(".")
        return f"{a}.{b}.x.x"
    groupes = ip.exploded.split(":")
    return f"{groupes[0].lstrip('0') or '0'}:{groupes[1].lstrip('0') or '0'}:…"


def _cle(request):
    if request.session.session_key is None:
        request.session.save()
    return request.session.session_key


def _store():
    return import_module(settings.SESSION_ENGINE).SessionStore


def supprimer_session_django(cle):
    _store()(session_key=cle).delete()


# ---------------------------------------------------------------- signaux
@receiver(user_logged_in, dispatch_uid="evenza_session_active_creee")
def session_ouverte(sender, request, user, **kwargs):
    if request is None or not hasattr(request, "session"):
        return
    methode = getattr(request, ATTRIBUT_METHODE, None) or Methode.INCONNUE
    SessionActive.objects.update_or_create(
        cle_session=_cle(request),
        defaults={"utilisateur": user, "methode": methode,
                  "appareil": decrire_appareil(request.META.get("HTTP_USER_AGENT"))[:80],
                  "ip_masquee": masquer_ip(request.META.get("REMOTE_ADDR")), "derniere_activite": timezone.now()})
    request.session[SESSION_ACTIVITE] = time.time()
    # Administrateur sans double authentification ni Face ID : page « Renforcez votre connexion » d'abord.
    # Seulement pour une vraie connexion (méthode connue) : force_login() des tests n'est pas concerné.
    if getattr(request, ATTRIBUT_METHODE, None) and doit_renforcer_connexion(user):
        request.session[SESSION_RENFORCER] = True


@receiver(user_logged_out, dispatch_uid="evenza_session_active_supprimee")
def session_fermee(sender, request, user, **kwargs):
    if request is not None and getattr(request, "session", None) is not None and request.session.session_key:
        SessionActive.objects.filter(cle_session=request.session.session_key).delete()


# ---------------------------------------------------------------- middleware
NOMS_PERMIS_RENFORCEMENT = {
    "logout", "renforcer_connexion", "double_auth_activer", "double_auth_confirmer", "profil", "password_change",
    "cle_options_enregistrement", "cle_verifier_enregistrement", "cle_renommer", "cle_retirer",
    "session_fermer", "sessions_fermer_autres",
}


def _chemin_permis_pendant_renforcement(request):
    chemin = request.path_info
    if any(chemin.startswith(p) for p in (settings.STATIC_URL or "/static/", settings.MEDIA_URL or "/media/")):
        return True
    try:
        correspondance = resolve(chemin)
    except Resolver404:
        return True                                           # 404 de toute façon
    return correspondance.namespace == "utilisateurs" and correspondance.url_name in NOMS_PERMIS_RENFORCEMENT


def noter_activite(request):
    maintenant = time.time()
    if maintenant - request.session.get(SESSION_ACTIVITE, 0) < INTERVALLE_ACTIVITE:
        return
    cle = _cle(request)
    mis_a_jour = SessionActive.objects.filter(cle_session=cle, utilisateur=request.user).update(
        derniere_activite=timezone.now())
    if not mis_a_jour:                     # session ouverte avant cette fonctionnalité : on l'ajoute à la liste
        SessionActive.objects.update_or_create(
            cle_session=cle, defaults={"utilisateur": request.user, "methode": Methode.INCONNUE,
                                       "appareil": decrire_appareil(request.META.get("HTTP_USER_AGENT"))[:80],
                                       "ip_masquee": masquer_ip(request.META.get("REMOTE_ADDR"))})
    request.session[SESSION_ACTIVITE] = maintenant


class ComptesMiddleware:
    """Après AuthenticationMiddleware et MessageMiddleware : renforcement de la connexion des administrateurs,
    puis dernière activité de la session (au plus une écriture toutes les 5 minutes)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            if request.session.get(SESSION_RENFORCER):
                if not doit_renforcer_connexion(user):
                    request.session.pop(SESSION_RENFORCER, None)
                elif not _chemin_permis_pendant_renforcement(request):
                    return redirect("utilisateurs:renforcer_connexion")
            noter_activite(request)
        return self.get_response(request)


# ---------------------------------------------------------------- liste et fermeture
def lignes(request):
    """Sessions du compte connecté pour l'onglet Sécurité, la session courante en premier."""
    courante = request.session.session_key
    resultat = []
    for s in request.user.sessions_actives.all():
        resultat.append({"session": s, "courante": s.cle_session == courante, "icone": type_appareil(s.appareil),
                         "depuis": timesince(s.derniere_activite, depth=1)})
    resultat.sort(key=lambda l: not l["courante"])
    return resultat


def fermer_autres_sessions(compte, garder_cle=None):
    """Ferme toutes les sessions du compte sauf ``garder_cle`` (aucune si None). Renvoie leur nombre."""
    autres = compte.sessions_actives.exclude(cle_session=garder_cle) if garder_cle else compte.sessions_actives.all()
    cles = list(autres.values_list("cle_session", flat=True))
    for cle in cles:
        supprimer_session_django(cle)
    autres.delete()
    return len(cles)


def _retour():
    return redirect(reverse("utilisateurs:profil") + URL_SESSIONS)


@login_required
@require_POST
def fermer(request, pk):
    session = get_object_or_404(SessionActive, pk=pk, utilisateur=request.user)   # 404 pour la session d'autrui
    if session.cle_session == request.session.session_key:
        messages.info(request, "Pour fermer cette session, utilisez « Déconnexion ».")
        return _retour()
    with transaction.atomic():
        supprimer_session_django(session.cle_session)
        session.delete()
        journaliser(request.user, request.user, A.SESSION_FERMEE, appareil=session.appareil)
    messages.success(request, f"La session « {session.appareil} » est fermée.")
    return _retour()


@login_required
@require_POST
def fermer_autres(request):
    with transaction.atomic():
        nombre = fermer_autres_sessions(request.user, _cle(request))
        if nombre:
            journaliser(request.user, request.user, A.SESSIONS_FERMEES, nombre=nombre)
    messages.success(request, "Toutes vos autres sessions sont fermées." if nombre
                     else "Aucune autre session n'était ouverte.")
    return _retour()
