"""Tâche 26 : documents légaux (CGU, confidentialité) et consentements.

Recueil :
- inscription : case obligatoire du formulaire (``cgu``), consentement enregistré dans la transaction de création ;
- activation d'une invitation : case obligatoire dans la page (non pré-cochée), enregistrée dans la transaction ;
- nouveau compte Google, ou case absente à l'activation : acceptation exigée avant toute autre page ;
- nouvelle version publiée : à la connexion suivante, page « Mise à jour de nos conditions ».

Tâche 26 B : la règle ne dépend QUE de la base. À chaque requête authentifiée, ``ConsentementMiddleware`` vérifie
(une requête SQL) qu'il existe un ``Consentement`` pour la version en vigueur de chaque document. Sinon, toute page
non exemptée mène à « Mise à jour de nos conditions », quels que soient l'appareil, la session ou la façon dont
le compte s'est connecté. La session ne sert plus qu'à retenir la MÉTHODE à enregistrer (Google, invitation),
jamais à décider s'il faut accepter.
"""
import html
import ipaddress
import re

from django.db import transaction
from django.shortcuts import redirect
from django.urls import Resolver404, resolve
from django.utils.safestring import mark_safe

from .models import Consentement, DocumentLegal

M = Consentement.Methode
SESSION_CONSENTEMENT = "consentement_requis"           # valeur : méthode à enregistrer (Consentement.Methode)

# Pages permises tant que l'acceptation est attendue (en plus des fichiers statiques et médias)
NOMS_PERMIS = {
    "utilisateurs": {"logout", "conditions_maj", "conditions_utilisation", "confidentialite",
                     "cle_options_connexion", "cle_verifier_connexion", "cle_options_enregistrement",
                     "cle_verifier_enregistrement", "renforcer_connexion", "double_auth_activer",
                     "double_auth_confirmer", "verification_deux_etapes"},
    "core": {"home", "a_propos", "contact", "faq"},
}


# ====================================================================== règles
def documents_en_vigueur():
    return list(DocumentLegal.objects.filter(en_vigueur=True).order_by("type"))


def manquants(compte, documents=None):
    """Documents en vigueur que ce compte n'a pas acceptés."""
    documents = documents_en_vigueur() if documents is None else documents
    acceptes = set(Consentement.objects.filter(utilisateur=compte, document__in=documents)
                   .values_list("document_id", flat=True))
    return [d for d in documents if d.pk not in acceptes]


def doit_accepter(compte):
    """Vrai s'il manque un consentement pour la version en vigueur d'au moins un document (une requête SQL)."""
    return DocumentLegal.objects.filter(en_vigueur=True).exclude(consentements__utilisateur=compte).exists()


def ip_tronquee(adresse):
    """Minimisation : réseau /24 (IPv4) ou /48 (IPv6), ex. « 196.203.45.0/24 ». Vide si l'adresse est invalide."""
    try:
        ip = ipaddress.ip_address((adresse or "").strip())
    except ValueError:
        return ""
    return str(ipaddress.ip_network(f"{ip}/{24 if ip.version == 4 else 48}", strict=False))


def enregistrer(compte, request, methode, documents=None):
    """Consentement à chaque document en vigueur non encore accepté (dans la transaction de l'appelant)."""
    ip = ip_tronquee(request.META.get("REMOTE_ADDR")) if request is not None else ""
    crees = []
    for d in manquants(compte, documents):
        crees.append(Consentement.objects.create(utilisateur=compte, document=d, adresse_ip=ip, methode=methode))
    return crees


def exiger(request, methode):
    """Retient la méthode à enregistrer lors de l'acceptation (Google, case absente à l'activation). L'acceptation
    elle-même est exigée par le middleware dès qu'un consentement manque, avec ou sans cette indication."""
    request.session[SESSION_CONSENTEMENT] = methode


def historique(compte):
    return compte.consentements.select_related("document").order_by("-accepte_le", "-pk")


# ====================================================================== middleware
def _chemin_permis(request):
    from django.conf import settings
    chemin = request.path_info
    if any(chemin.startswith(p) for p in (settings.STATIC_URL or "/static/", settings.MEDIA_URL or "/media/")):
        return True
    try:
        r = resolve(chemin)
    except Resolver404:
        return True
    return r.url_name in NOMS_PERMIS.get(r.namespace, ())


class ConsentementMiddleware:
    """Après ComptesMiddleware : tant que l'acceptation est attendue, toute autre page mène à « Mise à jour de nos
    conditions ». Le renforcement de connexion des administrateurs (Tâche 17) passe d'abord."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if (user is not None and user.is_authenticated and not request.session.get("renforcer_connexion")
                and not _chemin_permis(request) and doit_accepter(user)):
            return redirect(f"{_url('utilisateurs:conditions_maj')}?next={request.get_full_path()}"
                            if request.method == "GET" else _url("utilisateurs:conditions_maj"))
        return self.get_response(request)


def _url(nom):
    from django.urls import reverse
    return reverse(nom)


# ====================================================================== rendu (Markdown simple, sans HTML)
def rendu(texte):
    """Markdown simple et sûr : tout HTML est échappé ; # / ## / ### titres, - listes, > encadré, **gras**."""
    blocs, liste = [], []

    def fermer_liste():
        if liste:
            blocs.append("<ul>" + "".join(f"<li>{x}</li>" for x in liste) + "</ul>")
            liste.clear()

    def en_ligne(t):
        return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html.escape(t))

    for ligne in (texte or "").splitlines():
        l = ligne.strip()
        if l.startswith("- "):
            liste.append(en_ligne(l[2:]))
            continue
        fermer_liste()
        if not l:
            continue
        m = re.match(r"^(#{1,3})\s+(.*)$", l)
        if m:
            niveau = len(m.group(1)) + 1                               # # → h2 (le h1 est celui de la page)
            blocs.append(f"<h{niveau}>{en_ligne(m.group(2))}</h{niveau}>")
        elif l.startswith(">"):
            blocs.append(f'<p class="lg-encadre">{en_ligne(l.lstrip("> "))}</p>')
        else:
            blocs.append(f"<p>{en_ligne(l)}</p>")
    fermer_liste()
    return mark_safe("\n".join(blocs))


# ====================================================================== publication
def comptes_a_reaccepter():
    """Comptes actifs non anonymisés : tous devront accepter la nouvelle version à leur prochaine connexion."""
    from .models import Utilisateur
    from .securite import DOMAINE_ANONYME
    return Utilisateur.objects.filter(is_active=True).exclude(email__iendswith="@" + DOMAINE_ANONYME).count()


def publier(acteur, type_, version, titre, contenu, resume):
    """Nouvelle version en vigueur (l'ancienne reste consultable). Journal DOCUMENT_PUBLIE."""
    from .journal import journaliser
    from .models import JournalAction
    with transaction.atomic():
        DocumentLegal.objects.select_for_update().filter(type=type_, en_vigueur=True).update(en_vigueur=False)
        doc = DocumentLegal.objects.create(type=type_, version=version, titre=titre, contenu=contenu,
                                           resume_changements=resume, en_vigueur=True, publie_par=acteur)
        journaliser(acteur, None, JournalAction.Action.DOCUMENT_PUBLIE, document=type_, version=version)
    return doc
