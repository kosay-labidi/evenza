"""Tâche 17, partie 4 : « Télécharger mes données » (onglet « Mes données » de Mon profil).

- Vérification d'identité : le mot de passe ; ou, pour un compte sans mot de passe utilisable, Face ID (clé d'accès
  vérifiée par l'appareil, puis autorisation de téléchargement gardée 2 minutes en session, à usage unique).
- Un fichier JSON lisible (indentation, clés en français) : profil, billets, réservations, demandes, fiche
  prestataire, appareils Face ID (nom et dates), sessions actives, journal du compte.
- JAMAIS : mot de passe, clé publique, identifiant de clé, jeton, code de billet ni code de vérification.
- Un export toutes les ``INTERVALLE_MINUTES`` minutes (d'après le journal EXPORT_DONNEES).
"""
import json
import time
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from . import journal
from .models import JournalAction

A = JournalAction.Action
INTERVALLE_MINUTES = 10
SESSION_AUTORISATION = "export_donnees_autorise_jusqu"
SESSION_DEFI = "webauthn_defi_export"
DUREE_AUTORISATION = 120                  # secondes, après la vérification Face ID
URL_DONNEES = "?onglet=donnees"


def _date(valeur):
    if valeur is None:
        return None
    if hasattr(valeur, "tzinfo"):
        return timezone.localtime(valeur).isoformat(timespec="seconds")
    return valeur.isoformat()


def _montant(valeur):
    return None if valeur is None else f"{valeur:.2f}"


def donnees(compte):
    """Toutes les données du compte, prêtes pour json.dumps. Lecture seule."""
    from evenements.models import DemandeEvenement
    from participants.models import Inscription
    from prestataires.models import Prestataire, Reservation

    fiche = Prestataire.objects.filter(compte=compte).first()
    resultat = {
        "export": {"site": "Évenza", "genere_le": _date(timezone.now()),
                   "contenu": "Données personnelles du compte (RGPD, droit d'accès et de portabilité)."},
        "profil": {
            "identifiant": compte.username, "prenom": compte.first_name, "nom": compte.last_name,
            "email": compte.email, "telephone": compte.telephone, "role": compte.get_role_display(),
            "date_inscription": _date(compte.date_joined), "derniere_connexion": _date(compte.last_login),
            "double_authentification": compte.double_auth_active,
            "mot_de_passe_defini": compte.has_usable_password(),
        },
        "billets": [{
            "evenement": i.evenement.titre, "date_evenement": _date(i.evenement.date_debut),
            "type_billet": str(i.type_billet) if i.type_billet_id else None, "quantite": i.quantite,
            "montant": _montant(i.montant), "statut": i.get_statut_display(),
            "date_inscription": _date(i.date_inscription), "present": i.present,
        } for i in Inscription.objects.filter(participant=compte).select_related("evenement", "type_billet")],
        "demandes": [{
            "titre": d.titre, "type_evenement": str(d.type_evenement) if d.type_evenement_id else None,
            "description": d.description, "date_souhaitee": _date(d.date_souhaitee), "ville": d.ville,
            "nombre_invites": d.nb_invites, "budget_indicatif": _montant(d.budget_indicatif),
            "statut": d.get_statut_display(), "montant_devis": _montant(d.montant_devis),
            "message_devis": d.message_devis, "motif_refus": d.motif_refus,
            "date_creation": _date(d.date_creation), "date_mise_a_jour": _date(d.date_maj),
        } for d in DemandeEvenement.objects.filter(client=compte).select_related("type_evenement")],
        "fiche_prestataire": None if fiche is None else {
            "nom": fiche.nom, "telephone": fiche.telephone, "email": fiche.email,
            "validation": fiche.get_statut_validation_display(), "date_validation": _date(fiche.date_validation),
            "motif_refus": fiche.motif_refus,
        },
        "reservations_de_ma_fiche": [] if fiche is None else [{
            "evenement": r.evenement.titre, "service": str(r.service) if r.service_id else None,
            "montant": _montant(r.montant), "statut": r.get_statut_display(), "date_demande": _date(r.date_demande),
        } for r in Reservation.objects.filter(prestataire=fiche).select_related("evenement", "service")],
        "reservations_pour_mes_evenements": [{
            "evenement": r.evenement.titre, "prestataire": r.prestataire.nom,
            "service": str(r.service) if r.service_id else None, "montant": _montant(r.montant),
            "statut": r.get_statut_display(), "date_demande": _date(r.date_demande),
        } for r in Reservation.objects.filter(evenement__organisateur=compte)
            .select_related("evenement", "prestataire", "service")],
        "appareils_face_id": [{
            "nom": c.nom_appareil, "ajoute_le": _date(c.date_creation),
            "derniere_utilisation": _date(c.derniere_utilisation),
        } for c in compte.cles_acces.all()],
        "sessions_actives": [{
            "appareil": s.appareil, "methode": s.get_methode_display(), "adresse_ip_debut": s.ip_masquee,
            "connexion": _date(s.date_connexion), "derniere_activite": _date(s.derniere_activite),
        } for s in compte.sessions_actives.all()],
        "journal": [{
            "date": _date(e.date), "action": e.get_action_display(), "description": journal.phrase(e),
            "auteur": journal.auteur(e),
        } for e in JournalAction.objects.filter(cible=compte)],
    }
    resultat["compte_google"] = {"associe": _google_associe(compte)}
    # Tâche 26 : consentements (document, version, date, méthode, adresse IP tronquée)
    resultat["consentements"] = [{
        "document": c.document.get_type_display(), "version": c.document.version, "accepte_le": _date(c.accepte_le),
        "methode": c.get_methode_display(), "adresse_ip": c.adresse_ip or None,
    } for c in compte.consentements.select_related("document").order_by("accepte_le", "pk")]
    return resultat


def _google_associe(compte):
    try:
        from allauth.socialaccount.models import SocialAccount
    except ImportError:                    # allauth absent : aucune association possible
        return False
    return SocialAccount.objects.filter(user=compte, provider="google").exists()


def dernier_export(compte):
    return (JournalAction.objects.filter(cible=compte, action=A.EXPORT_DONNEES)
            .values_list("date", flat=True).first())


def minutes_avant_export(compte):
    """0 si un export est permis maintenant, sinon le nombre de minutes à attendre."""
    dernier = dernier_export(compte)
    if dernier is None:
        return 0
    reste = dernier + timedelta(minutes=INTERVALLE_MINUTES) - timezone.now()
    return max(0, int(reste.total_seconds() // 60) + (1 if reste.total_seconds() % 60 else 0))


def _fichier(compte, methode):
    with transaction.atomic():
        contenu = json.dumps(donnees(compte), indent=2, ensure_ascii=False)
        journal.journaliser(compte, compte, A.EXPORT_DONNEES, verification=methode)
    nom = f"evenza-mes-donnees-{timezone.localdate():%Y-%m-%d}.json"
    reponse = HttpResponse(contenu, content_type="application/json; charset=utf-8")
    reponse["Content-Disposition"] = f'attachment; filename="{nom}"'
    reponse["Cache-Control"] = "no-store"
    return reponse


def _retour():
    return redirect(reverse("utilisateurs:profil") + URL_DONNEES)


MSG_TROP_TOT = "Vous avez déjà téléchargé vos données. Réessayez dans {n} minute{s}."
MSG_MDP_FAUX = "Mot de passe incorrect : vos données n'ont pas été téléchargées."


@login_required
@require_http_methods(["GET", "POST"])
def telecharger(request):
    """POST : mot de passe. GET : seulement juste après une vérification Face ID réussie (autorisation unique)."""
    compte = request.user
    if request.method == "POST":
        if not compte.has_usable_password() or not compte.check_password(request.POST.get("mot_de_passe", "")):
            messages.error(request, MSG_MDP_FAUX)
            return _retour()
        methode = "mot_de_passe"
    else:
        jusqu = request.session.pop(SESSION_AUTORISATION, 0)
        if jusqu < time.time():
            return _retour()
        methode = "face_id"
    attente = minutes_avant_export(compte)
    if attente:
        messages.error(request, MSG_TROP_TOT.format(n=attente, s="s" if attente > 1 else ""))
        return _retour()
    return _fichier(compte, methode)


# ---------------------------------------------------------------- vérification Face ID (compte sans mot de passe)
@login_required
@require_POST
def options_face_id(request):
    from webauthn import generate_authentication_options, options_to_json
    from webauthn.helpers.structs import PublicKeyCredentialDescriptor, UserVerificationRequirement

    from .cles_acces import memoriser_defi, rp_id

    cles = list(request.user.cles_acces.all())
    if not cles:
        return JsonResponse({"ok": False, "message": "Aucun appareil Face ID n'est enregistré sur ce compte."},
                            status=400)
    options = generate_authentication_options(
        rp_id=rp_id(), timeout=settings.WEBAUTHN_DUREE_DEFI * 1000,
        allow_credentials=[PublicKeyCredentialDescriptor(id=bytes(c.credential_id)) for c in cles],
        user_verification=UserVerificationRequirement.REQUIRED)
    memoriser_defi(request, SESSION_DEFI, options.challenge)
    return JsonResponse({"ok": True, "options": json.loads(options_to_json(options))})


@login_required
@require_POST
def verifier_face_id(request):
    """Même vérification que la connexion par Face ID (signature, compteur), limitée aux clés du compte connecté."""
    from .cles_acces import (CleAcces, _corps_json, compteur_valide, consommer_defi, depuis_b64url,
                             verifier_reponse_connexion)

    defi = consommer_defi(request, SESSION_DEFI)
    corps = _corps_json(request) or {}
    credential = corps.get("credential")
    erreur = JsonResponse({"ok": False, "message": "La vérification Face ID n'a pas abouti. Réessayez."}, status=400)
    if defi is None or not isinstance(credential, dict):
        return erreur
    try:
        identifiant = depuis_b64url(credential.get("rawId") or credential.get("id") or "")
    except Exception:
        return erreur
    cle = CleAcces.objects.filter(utilisateur=request.user, credential_id=identifiant).first()
    if cle is None:
        return erreur
    try:
        verification = verifier_reponse_connexion(credential, defi, cle)
    except Exception:
        return erreur
    nouveau = int(verification.new_sign_count)
    if not compteur_valide(cle.compteur, nouveau):
        return erreur
    CleAcces.objects.filter(pk=cle.pk, compteur=cle.compteur).update(compteur=nouveau,
                                                                     derniere_utilisation=timezone.now())
    request.session[SESSION_AUTORISATION] = time.time() + DUREE_AUTORISATION
    return JsonResponse({"ok": True, "url": reverse("utilisateurs:donnees_telecharger")})
