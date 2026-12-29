"""Tâche 28 : fiche d'un utilisateur (v2). Présentation seulement : aucune règle d'accès ici.

En-tête et résumé calculés à chaque affichage ; chaque onglet (``?onglet=``) n'est calculé que s'il est affiché.
Les droits des boutons viennent de ``views.boutons_compte`` (``a_droit``), de ``peut_voir_en_tant_que`` et de
``peut_revoquer_cles`` : rien n'est décidé dans le gabarit.
"""
from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone
from django.utils.timesince import timesince

from . import consentements, cycle_vie, journal, roles
from .models import JournalAction, Utilisateur

R = Utilisateur.Role
ONGLETS = {"activite": "Activité", "acces": "Accès et droits", "securite": "Sécurité", "historique": "Historique"}
JOURS_CONNEXIONS_BLOQUEES = 30
LIMITE_LISTES = 10

# Statut affiché dans l'en-tête et le panneau : (code, libellé) ; code = classe CSS .fv-statut.is-<code>
STATUTS = {"actif": "Actif", "preavis": "En préavis d'inactivité", "invitation": "Invitation en attente",
           "expiree": "Invitation expirée", "desactive": "Désactivé"}


def statut(compte, maintenant=None):
    from core.permissions import compte_non_active
    if not compte.is_active:
        code = "desactive"
    elif cycle_vie.invitation_expiree(compte, maintenant):
        code = "expiree"
    elif compte_non_active(compte):
        code = "invitation"
    elif compte.preavis_inactivite_le:
        code = "preavis"
    else:
        code = "actif"
    return {"code": code, "libelle": STATUTS[code]}


def preparer_panneau(compte):
    """Panneau latéral de la liste : en-tête et résumé de la fiche (attributs posés sur ``compte``)."""
    compte.statut_fiche = statut(compte)
    compte.anciennete = timesince(compte.date_joined, depth=1)
    compte.cycle_vie = cycle_vie.etat_compte(compte)
    compte.nb_cles = compte.cles_acces.count()
    compte.documents_en_vigueur = consentements.DocumentLegal.objects.filter(en_vigueur=True).exists()
    compte.consentements_a_jour = not consentements.doit_accepter(compte)
    return compte


# ====================================================================== activité : sections selon le rôle
def compteurs(compte):
    """Une seule requête : de quoi décider quelles sections d'activité existent pour ce compte."""
    return Utilisateur.objects.filter(pk=compte.pk).aggregate(
        organises=Count("evenements_organises", distinct=True), inscriptions=Count("inscriptions", distinct=True),
        demandes=Count("demandes_evenement", distinct=True), commandes=Count("evenements_commandes", distinct=True),
        fiche=Count("prestataire", distinct=True))


def sections_activite(compte, n):
    """Sections propres au rôle, plus celles qui ont des données (un compte dont le rôle a changé garde son passé)."""
    s = []
    if compte.role == R.CLIENT or n["demandes"] or n["commandes"]:
        s += ["demandes", "commandes"]
    if compte.role == R.PARTICIPANT or n["inscriptions"]:
        s.append("inscriptions")
    if compte.role == R.ORGANISATEUR or n["organises"]:
        s.append("organises")
    if compte.role == R.PRESTATAIRE or n["fiche"]:
        s.append("prestataire")
    return s


def contexte_activite(compte, sections, n):
    ctx = {"sections": sections, "n": n}
    if "demandes" in sections:
        ctx["demandes"] = list(compte.demandes_evenement.order_by("-date_creation")[:LIMITE_LISTES])
        ctx["commandes"] = list(compte.evenements_commandes.select_related("lieu").order_by("-date_debut")[:LIMITE_LISTES])
    if "inscriptions" in sections:
        ctx["inscriptions"] = list(compte.inscriptions.select_related("evenement").order_by("-pk")[:LIMITE_LISTES])
        ctx["inscriptions_par_statut"] = dict(compte.inscriptions.order_by().values_list("statut")
                                              .annotate(n=Count("pk")))
    if "organises" in sections:
        ctx["organises"] = list(compte.evenements_organises.select_related("lieu").order_by("-date_debut")[:LIMITE_LISTES])
    if "prestataire" in sections:
        fiche = getattr(compte, "prestataire", None)
        ctx["fiche_prestataire"] = fiche
        ctx["reservations"] = (list(fiche.reservations.select_related("evenement", "service")
                                    .order_by("-date_demande")[:LIMITE_LISTES]) if fiche else [])
    return ctx


# ====================================================================== sécurité
def contexte_securite(compte, voir_journal):
    ctx = {"cles": list(compte.cles_acces.order_by("-date_creation")),
           "sessions": list(compte.sessions_actives.order_by("-derniere_activite")),
           "consentements": list(consentements.historique(compte))}
    if voir_journal:                                     # données du journal : même droit que l'historique
        A = JournalAction.Action
        depuis = timezone.now() - timedelta(days=JOURS_CONNEXIONS_BLOQUEES)
        entrees = list(JournalAction.objects.filter(cible=compte).filter(
            Q(action=A.MOT_DE_PASSE_MODIFIE) | Q(action=A.CONNEXION_BLOQUEE, date__gte=depuis))
            .order_by("-date").only("date", "action", "details"))
        ctx["mdp_modifie_le"] = next((e.date for e in entrees if e.action == A.MOT_DE_PASSE_MODIFIE), None)
        ctx["connexions_bloquees"] = [e for e in entrees if e.action == A.CONNEXION_BLOQUEE][:5]
        ctx["jours_bloquees"] = JOURS_CONNEXIONS_BLOQUEES
    return ctx


# ====================================================================== assemblage
def onglets_visibles(sections, voir_journal):
    visibles = []
    if sections:
        visibles.append("activite")
    visibles += ["acces", "securite"]
    if voir_journal:
        visibles.append("historique")
    return visibles


def onglet_demande(valeur, visibles):
    """``?onglet=`` : une valeur inconnue ou masquée pour ce compte ouvre le premier onglet visible."""
    return valeur if valeur in visibles else visibles[0]


def contexte(request, compte, boutons):
    """Contexte complet de la fiche ; seul l'onglet affiché est calculé."""
    from core.permissions import acces_roles_droits
    maintenant = timezone.now()
    compte.anciennete = timesince(compte.date_joined, maintenant, depth=1)   # « il y a 9 mois » (une seule unité)
    n = compteurs(compte)
    sections = sections_activite(compte, n)
    visibles = onglets_visibles(sections, boutons["voir_journal"])
    onglet = onglet_demande(request.GET.get("onglet", ""), visibles)
    ctx = {"statut": statut(compte, maintenant), "cycle_vie": cycle_vie.etat_compte(compte),
           "onglets": [(code, ONGLETS[code]) for code in visibles], "onglet": onglet,
           "consentements_a_jour": not consentements.doit_accepter(compte),
           "documents_en_vigueur": consentements.DocumentLegal.objects.filter(en_vigueur=True).exists()}
    if onglet == "activite":
        ctx["activite"] = contexte_activite(compte, sections, n)
    elif onglet == "acces":
        from . import droits_vues
        ctx["fiche_role"] = roles.fiche_role(compte.role)
        ctx["lien_roles"] = acces_roles_droits(request.user)
        ctx["acces_admin_django"] = compte.is_staff and compte.is_active
        ctx["role_externe"] = compte.role in (R.PARTICIPANT, R.CLIENT, R.PRESTATAIRE)   # Tâche 29 : affichage seul
        ctx.update(droits_vues.contexte_fiche(request, compte))
    elif onglet == "securite":
        ctx.update(contexte_securite(compte, boutons["voir_journal"]))
    elif onglet == "historique":
        entrees = journal.historique(compte, limite=21)       # une requête ; la 21e dit s'il y a une suite
        ctx["historique"], ctx["historique_suite"] = entrees[:20], len(entrees) > 20
    return ctx
