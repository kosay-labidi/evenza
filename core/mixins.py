"""Composants réutilisables (approche bottom-up).

Contrôles d'accès : chaque mixin délègue à une fonction de ``core.permissions`` (aucune règle
n'est recodée ici). Anonyme → redirection vers la connexion ; connecté sans le droit → 403.
"""
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import ImproperlyConfigured

from . import permissions


class PermissionRequiseMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Base : ``permission`` est une fonction ``(user) -> bool`` de ``core.permissions``."""
    permission = None

    def test_func(self):
        regle = type(self).permission   # lue sur la classe : fonction simple, pas une méthode liée
        if regle is None:
            raise ImproperlyConfigured(f"{type(self).__name__} doit définir « permission » (fonction de "
                                       "core.permissions) ou redéfinir test_func().")
        return regle(self.request.user)


class RoleRequiredMixin(PermissionRequiseMixin):
    """Autorise l'accès seulement aux rôles listés dans `roles` (l'admin passe toujours)."""
    roles = ()

    def test_func(self):
        u = self.request.user
        return permissions.est_administrateur(u) or (permissions.est_connecte(u) and u.role in self.roles)


class AdminRequiredMixin(PermissionRequiseMixin):
    """Réservé à l'administrateur (superutilisateur ou rôle ADMIN)."""
    permission = permissions.est_administrateur


class OrganisateurRequiredMixin(PermissionRequiseMixin):
    """Organisateur ou administrateur."""
    permission = permissions.peut_organiser


class ProprietaireEvenementMixin(OrganisateurRequiredMixin):
    """L'organisateur ne peut modifier que ses propres événements (l'admin : tous)."""

    def get_evenement(self):
        return self.get_object()

    def test_func(self):
        # le rôle est vérifié avant de charger l'événement : un non-organisateur reçoit 403, jamais 404
        return super().test_func() and permissions.peut_gerer_evenement(self.request.user, self.get_evenement())


class ClientRequiredMixin(PermissionRequiseMixin):
    """Espace client (demandes, suivi de ses événements) ; l'admin y accède pour la supervision."""
    permission = permissions.acces_espace_client


class ParticipantRequiredMixin(PermissionRequiseMixin):
    """Espace participant ; l'admin y accède pour la supervision."""
    permission = permissions.acces_espace_participant


class PrestataireRequiredMixin(PermissionRequiseMixin):
    """Espace prestataire (ses réservations) ; l'admin y accède pour la supervision."""
    permission = permissions.acces_espace_prestataire


class BilletterieMixin(PermissionRequiseMixin):
    """Pages de billetterie (réserver, mes billets, billet, annuler, modifier, transférer, avis)."""
    permission = permissions.peut_reserver_billet


class AgenceDemandesMixin(PermissionRequiseMixin):
    """Traitement des demandes d'organisation : admin + organisateurs."""
    permission = permissions.peut_traiter_demandes


class DroitRequisMixin(PermissionRequiseMixin):
    """Tâche 22 : accès soumis à un droit fin du catalogue (``utilisateurs.droits``), vérifié par
    ``core.permissions.a_droit``. Anonyme → connexion ; connecté sans le droit → 403.

    ``droit_sur_objet = True`` : le droit porte sur l'objet de la vue (un compte), qui doit aussi être gérable par
    l'utilisateur (``peut_gerer_compte`` ou délégation) ; la vue fournit ``get_cible()`` (par défaut ``get_object()``).
    """
    droit = "utilisateurs.voir"
    droit_sur_objet = False

    def get_cible(self):
        return self.get_object()

    def test_func(self):
        return permissions.a_droit(self.request.user, self.droit,
                                   self.get_cible() if self.droit_sur_objet else None)


class ModuleRequiredMixin(PermissionRequiseMixin):
    """Accès à la page d'entrée d'un module : applique la règle déclarée dans ``<app>/navigation.py``.

    Exemple : ``class ParticipantsAccueilView(ModuleRequiredMixin, ListView): module = "participants"``.
    Le menu et ce contrôle serveur utilisent la même fonction ``acces`` : un lien masqué
    est aussi une page refusée (403).
    """
    module = None

    def test_func(self):
        from .navigation import get_module
        return get_module(self.module).acces(self.request.user)


class SuppressionMixin:
    """Pour les DeleteView : message de succès, et message clair au lieu d'une erreur 500
    si l'objet est encore utilisé ailleurs (ForeignKey en PROTECT/RESTRICT → ProtectedError/RestrictedError)."""
    success_message = "« {objet} » a été supprimé."
    protege_message = "Impossible de supprimer « {objet} » : il est encore utilisé par {liens}."

    def form_valid(self, form):
        from django.contrib import messages
        from django.db.models import ProtectedError, RestrictedError
        from django.shortcuts import redirect

        nom = str(self.object)
        try:
            reponse = super().form_valid(form)
        except (ProtectedError, RestrictedError) as e:
            bloquants = getattr(e, "protected_objects", None) or getattr(e, "restricted_objects", ())
            liens = sorted({f"{o._meta.verbose_name} « {o} »" for o in list(bloquants)[:3]})
            messages.error(self.request, self.protege_message.format(objet=nom, liens=", ".join(liens)))
            return redirect(self.get_url_si_protege())
        messages.success(self.request, self.success_message.format(objet=nom))
        return reponse

    def get_url_si_protege(self):
        """Page où revenir si la suppression est refusée (par défaut : la page de l'objet, sinon la liste)."""
        return self.object.get_absolute_url() if hasattr(self.object, "get_absolute_url") else self.get_success_url()


class SuppressionDiffereeMixin(SuppressionMixin):
    """Suppression avec « Annuler » (static/js/suppression.js) : la suppression est différée CÔTÉ NAVIGATEUR.

    - POST ``verifier=1`` : tous les contrôles (permission, déjà faite par dispatch ; ``motif_confirmation`` ;
      objets protégés détectés par le Collector de Django) et RIEN n'est supprimé. Réponse JSON :
      ``{"ok": true, "libelle", "redirection"}`` ou ``{"ok": false, "confirmation": <url de la page de confirmation>}``.
    - POST normal demandé en JSON (``Accept: application/json`` ou ``X-Requested-With``) : la suppression
      habituelle de la vue (mêmes contrôles, refaits), réponse ``{"ok": true}`` ou ``{"ok": false, "message"}``.
    - Toute autre requête (sans JavaScript, sendBeacon) : comportement inchangé (redirection et message).
    """

    def veut_json(self):
        h = self.request.headers
        return "application/json" in h.get("Accept", "") or h.get("X-Requested-With") == "XMLHttpRequest"

    def motif_confirmation(self):
        """À redéfinir : un motif (texte) quand la suppression doit passer par la page de confirmation
        (refus prévisible, données liées à montrer avant de supprimer). None : suppression directe possible."""
        return None

    def objets_proteges(self):
        """Objets qui bloqueraient la suppression (PROTECT / RESTRICT), détectés sans rien supprimer."""
        from django.db import router
        from django.db.models import ProtectedError, RestrictedError
        from django.db.models.deletion import Collector

        collector = Collector(using=router.db_for_write(type(self.object)))
        try:
            collector.collect([self.object])
        except (ProtectedError, RestrictedError) as e:
            return list(getattr(e, "protected_objects", None) or getattr(e, "restricted_objects", ()))
        return []

    def libelle_suppression(self):
        return str(self.object)

    def post(self, request, *args, **kwargs):
        if request.POST.get("verifier") == "1":
            self.object = self.get_object()
            return self.reponse_verification()
        if self.veut_json():
            return self.suppression_json(request, *args, **kwargs)
        return super().post(request, *args, **kwargs)

    def reponse_verification(self):
        from django.http import JsonResponse
        if self.motif_confirmation() or self.objets_proteges():
            return JsonResponse({"ok": False, "confirmation": self.request.get_full_path()})
        return JsonResponse({"ok": True, "libelle": self.libelle_suppression(),
                             "redirection": str(self.get_success_url())})

    def suppression_json(self, request, *args, **kwargs):
        from django.contrib import messages
        from django.http import JsonResponse

        objet = self.get_object()
        modele, pk = type(objet), objet.pk
        super().post(request, *args, **kwargs)                 # suppression habituelle : contrôles refaits
        # Messages produits par la vue : rendus dans la réponse JSON, pas affichés à la page suivante.
        produits = [(m.level, str(m)) for m in messages.get_messages(request)]
        if not modele._default_manager.filter(pk=pk).exists():
            return JsonResponse({"ok": True})
        erreur = next((texte for niveau, texte in produits if niveau >= messages.ERROR),
                      "La suppression a été refusée.")
        return JsonResponse({"ok": False, "message": erreur})
