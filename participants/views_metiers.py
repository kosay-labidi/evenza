"""Gestion des participants : participation, présences, badges, invitations, documents, favoris, réclamations,
historique. Les règles métier sont dans ``models.py`` ; ici : permissions (toujours côté serveur) et affichage.

Règle commune : une ressource qui n'appartient pas à l'utilisateur répond 404 (on ne révèle pas son existence).
"""
import os

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models import Count, Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import FormView, ListView, TemplateView

from core.mixins import BilletterieMixin, ModuleRequiredMixin, ProprietaireEvenementMixin
from core.permissions import est_administrateur, evenements_geres, peut_gerer_evenement
from evenements.models import Evenement

from .forms import (BadgeForm, DocumentForm, DocumentVerificationForm, InvitationForm, ParticipationAjoutForm,
                    ParticipationModificationForm, ReclamationForm, ReclamationTraitementForm)
from .models import CategorieParticipant, Document, Favori, Inscription, Invitation, Reclamation
from .views import InscriptionActionView, _entier, _filtres

FORM_TEMPLATE = "participants/form_generique.html"
MAX_DOCUMENTS = 10


def _evenement_gere_ou_404(user, pk):
    return get_object_or_404(evenements_geres(user), pk=pk)


def _destination_sure(request, defaut):
    """Adresse « next » du formulaire si elle reste sur ce site, sinon ``defaut``."""
    cible = request.POST.get("next") or request.GET.get("next") or ""
    ok = url_has_allowed_host_and_scheme(cible, allowed_hosts={request.get_host()}, require_https=request.is_secure())
    return cible if cible and ok else defaut


# ======================================================================================================
# Métier 01 : participation d'une personne à un événement (le compte utilisateur n'est jamais touché)
# ======================================================================================================
class ParticipationAjouterView(ProprietaireEvenementMixin, FormView):
    """L'organisateur (ou l'admin) ajoute un compte existant comme participant d'un événement."""
    form_class = ParticipationAjoutForm
    template_name = FORM_TEMPLATE

    def get_evenement(self):
        if not hasattr(self, "_evenement"):
            self._evenement = get_object_or_404(Evenement, pk=self.kwargs["evenement_pk"])
        return self._evenement

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "evenement": self.get_evenement()}

    def get_context_data(self, **kwargs):
        e = self.get_evenement()
        return super().get_context_data(eyebrow=e.titre, titre="Ajouter un participant", submit_label="Ajouter",
                                        annuler_url=reverse("participants:liste", args=[e.pk]), **kwargs)

    def form_valid(self, form):
        e, d = self.get_evenement(), form.cleaned_data
        if e.statut in (Evenement.Statut.ANNULE, Evenement.Statut.TERMINE):
            form.add_error(None, "On ne peut pas ajouter de participant à un événement annulé ou terminé.")
            return self.form_invalid(form)
        try:
            insc = Inscription.inscrire(e, d["destinataire"], d.get("type_billet"), d["quantite"], categorie=d["categorie"],
                                        par_organisateur=True)
        except ValidationError as err:
            form.add_error(None, err)
            return self.form_invalid(form)
        if insc.statut == Inscription.Statut.ATTENTE:
            messages.warning(self.request, f"{insc.participant} est sur la liste d'attente (événement complet).")
        else:
            messages.success(self.request, f"{insc.participant} a été ajouté à l'événement.")
        return redirect("participants:inscription_detail", pk=insc.pk)


class ParticipationModifierView(ModuleRequiredMixin, FormView):
    """Modifier les informations de participation (catégorie, billet, places) d'une réservation non annulée."""
    module = "participants"
    form_class = ParticipationModificationForm
    template_name = FORM_TEMPLATE

    def get_inscription(self):
        if not hasattr(self, "_inscription"):
            self._inscription = get_object_or_404(
                Inscription.objects.filter(evenement__in=evenements_geres(self.request.user))
                .exclude(statut=Inscription.Statut.ANNULEE).select_related("evenement", "participant", "type_billet"),
                pk=self.kwargs["pk"])
        return self._inscription

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "inscription": self.get_inscription()}

    def get_context_data(self, **kwargs):
        i = self.get_inscription()
        return super().get_context_data(eyebrow=i.evenement.titre, titre=f"Participation de {i.participant}",
                                        submit_label="Enregistrer",
                                        annuler_url=reverse("participants:inscription_detail", args=[i.pk]), **kwargs)

    def form_valid(self, form):
        insc, d = self.get_inscription(), form.cleaned_data
        type_billet = d.get("type_billet", insc.type_billet)
        try:
            if (getattr(type_billet, "pk", None), d["quantite"]) != (insc.type_billet_id, insc.quantite):
                insc.modifier(type_billet, d["quantite"], par_organisateur=True)
        except ValidationError as err:
            form.add_error(None, err)
            return self.form_invalid(form)
        insc.categorie = d["categorie"]
        insc.save(update_fields=["categorie"])
        messages.success(self.request, "Informations de participation enregistrées.")
        return redirect("participants:inscription_detail", pk=insc.pk)


# ======================================================================================================
# Métier 06 : présences et absences
# ======================================================================================================
class PresencesView(ProprietaireEvenementMixin, TemplateView):
    """Présences d'un événement : réservations confirmées, avec leur état (présent / absent / attendu)."""
    template_name = "participants/presences.html"

    def get_evenement(self):
        if not hasattr(self, "_evenement"):
            self._evenement = get_object_or_404(Evenement, pk=self.kwargs["evenement_pk"])
        return self._evenement

    def get_context_data(self, **kwargs):
        e = self.get_evenement()
        base = e.inscriptions.filter(statut=Inscription.Statut.CONFIRMEE).select_related("participant", "type_billet")
        etat = self.request.GET.get("etat", "")
        commence = e.date_debut <= timezone.now()
        if commence:
            liste = {"present": base.filter(present=True), "absent": base.filter(absent=True),
                     "attendu": base.filter(present=False, absent=False)}.get(etat, base)
            compte = base.aggregate(total=Count("pk"), presents=Count("pk", filter=Q(present=True)),
                                    absents=Count("pk", filter=Q(absent=True)))
        else:       # événement à venir : aucune présence ni absence ne compte, quoi que contienne la base
            liste = base.none() if etat in ("present", "absent") else base
            compte = {"total": base.count(), "presents": 0, "absents": 0}
        compte["attendus"] = compte["total"] - compte["presents"] - compte["absents"]
        return super().get_context_data(evenement=e, inscriptions=liste.order_by("participant__last_name", "participant__username"),
                                        etat=etat, compte=compte, commence=commence, debut=e.date_debut, **kwargs)


class PresenceActionView(InscriptionActionView):
    """POST « present » / « absent » / « reset » sur une réservation confirmée (jamais de suppression)."""

    def apres(self, request, insc):
        return reverse("participants:presences", args=[insc.evenement_id])

    def agir(self, request, insc):
        action = request.POST.get("action")
        qs = Inscription.objects.filter(pk=insc.pk, statut=Inscription.Statut.CONFIRMEE)
        motif = insc.motif_refus_pointage()          # confirmée ET événement commencé (« réinitialiser » reste possible)
        if action in ("present", "absent") and motif:
            messages.error(request, motif)
        elif not qs.exists():
            messages.error(request, "Seule une réservation confirmée peut être pointée.")
        elif action == "present":
            if qs.filter(present=False).update(present=True, absent=False):
                messages.success(request, f"{insc.participant} est marqué présent.")
            else:
                messages.info(request, f"{insc.participant} est déjà marqué présent.")
        elif action == "absent":
            if qs.filter(present=False).update(absent=True):
                messages.success(request, f"{insc.participant} est marqué absent.")
            else:
                messages.error(request, f"{insc.participant} est déjà entré : réinitialisez d'abord son pointage.")
        elif action == "reset":
            qs.update(present=False, absent=False)
            messages.success(request, f"Pointage de {insc.participant} réinitialisé.")
        else:
            messages.error(request, "Action inconnue.")


# ======================================================================================================
# Métier 08 : badges
# ======================================================================================================
class BadgeView(BilletterieMixin, View):
    """Badge d'une réservation confirmée. Son titulaire le CONSULTE et peut le personnaliser (nom, fonction, photo
    facultative) mais ne peut ni l'imprimer ni le télécharger : l'impression est réservée à l'organisateur de
    l'événement (et à l'admin). Tant que la pièce d'identité obligatoire manque, le badge du titulaire est verrouillé."""
    template_name = "participants/badge.html"

    def get_inscription(self, request, pk):
        insc = get_object_or_404(Inscription.objects.select_related("participant", "evenement", "evenement__lieu")
                                 .prefetch_related("documents"), pk=pk)
        proprietaire = insc.participant_id == request.user.id
        gestionnaire = peut_gerer_evenement(request.user, insc.evenement)
        if not (proprietaire or gestionnaire):
            raise Http404
        return insc, proprietaire, gestionnaire

    def rendre(self, request, insc, proprietaire, gestionnaire, form=None, status=200):
        valide = insc.statut == Inscription.Statut.CONFIRMEE
        return render(request, self.template_name, {
            "i": insc, "evenement": insc.evenement, "proprietaire": proprietaire, "valide": valide,
            "peut_imprimer": gestionnaire,
            "verrouille": valide and not gestionnaire and insc.piece_identite_manquante,
            "form": form or BadgeForm(instance=insc)}, status=status)

    def get(self, request, pk):
        return self.rendre(request, *self.get_inscription(request, pk))

    def post(self, request, pk):
        insc, proprietaire, gestionnaire = self.get_inscription(request, pk)
        if not proprietaire or insc.statut != Inscription.Statut.CONFIRMEE:
            raise Http404
        if not gestionnaire and insc.piece_identite_manquante:
            messages.error(request, "Document obligatoire : déposez d'abord votre pièce d'identité.")
            return redirect("participants:documents", pk=insc.pk)
        form = BadgeForm(request.POST, request.FILES, instance=insc)
        if form.is_valid():
            photo = form.cleaned_data.get("photo")
            insc = form.save(commit=False)
            if photo is not None:                                   # remplacement : l'ancienne image est effacée
                if insc.badge_photo:
                    insc.badge_photo.delete(save=False)
                insc.badge_photo.save(photo.name, photo, save=False)
            elif form.cleaned_data.get("supprimer_photo") and insc.badge_photo:
                insc.badge_photo.delete(save=False)
            insc.save()
            messages.success(request, "Badge mis à jour.")
            return redirect("participants:badge", pk=insc.pk)
        return self.rendre(request, insc, proprietaire, gestionnaire, form, 400)


class BadgePhotoView(BilletterieMixin, View):
    """Seul point d'accès à la photo d'un badge : son titulaire, l'organisateur de l'événement ou l'admin (404 sinon)."""
    http_method_names = ["get"]

    def get(self, request, pk):
        insc = get_object_or_404(Inscription.objects.select_related("evenement"), pk=pk)
        if not (insc.participant_id == request.user.id or peut_gerer_evenement(request.user, insc.evenement)):
            raise Http404
        if not insc.badge_photo or insc.statut == Inscription.Statut.ANNULEE:
            raise Http404
        try:
            fichier = insc.badge_photo.open("rb")
        except (FileNotFoundError, ValueError):
            raise Http404
        reponse = FileResponse(fichier, content_type="image/jpeg")
        reponse["X-Content-Type-Options"] = "nosniff"
        reponse["Cache-Control"] = "private, no-store"
        return reponse


class BadgesEvenementView(ProprietaireEvenementMixin, TemplateView):
    """Gestion et impression des badges d'un événement (organisateur ou admin de CET événement seulement) :
    sélection (tous / quelques-uns) puis impression de la planche A4 — réservations confirmées."""
    template_name = "participants/badges_evenement.html"

    def get_evenement(self):
        if not hasattr(self, "_evenement"):
            self._evenement = get_object_or_404(Evenement.objects.select_related("lieu"), pk=self.kwargs["evenement_pk"])
        return self._evenement

    def get_context_data(self, **kwargs):
        e = self.get_evenement()
        qs = (e.inscriptions.filter(statut=Inscription.Statut.CONFIRMEE).select_related("participant")
              .prefetch_related("documents"))
        categorie = self.request.GET.get("categorie", "")
        if categorie in CategorieParticipant.values:
            qs = qs.filter(categorie=categorie)
        return super().get_context_data(evenement=e, badges=qs.order_by("participant__last_name", "participant__username"),
                                        categories=CategorieParticipant.choices, categorie=categorie, **kwargs)


# ======================================================================================================
# Métier 02 : invitations
# ======================================================================================================
class InvitationEnvoyerView(ProprietaireEvenementMixin, FormView):
    form_class = InvitationForm
    template_name = FORM_TEMPLATE

    def get_evenement(self):
        if not hasattr(self, "_evenement"):
            self._evenement = get_object_or_404(Evenement, pk=self.kwargs["evenement_pk"])
        return self._evenement

    def get_context_data(self, **kwargs):
        e = self.get_evenement()
        return super().get_context_data(eyebrow=e.titre, titre="Inviter une personne", submit_label="Envoyer l'invitation",
                                        annuler_url=reverse("participants:invitation_liste"), **kwargs)

    def form_valid(self, form):
        d = form.cleaned_data
        try:
            Invitation.envoyer(self.get_evenement(), d["destinataire"], self.request.user, d["categorie"], d["message"])
        except ValidationError as err:
            form.add_error(None, err)
            return self.form_invalid(form)
        messages.success(self.request, f"Invitation envoyée à {d['destinataire']}.")
        return redirect("participants:invitation_liste")


class InvitationListeView(ModuleRequiredMixin, ListView):
    """Suivi des invitations envoyées pour les événements gérés : en attente, acceptées, refusées."""
    module = "participants"
    template_name = "participants/invitation_list.html"
    paginate_by = 15

    def get_queryset(self):
        qs = (Invitation.objects.filter(evenement__in=evenements_geres(self.request.user))
              .select_related("invite", "evenement", "envoyee_par"))
        statut = self.request.GET.get("statut")
        if statut in Invitation.Statut.values:
            qs = qs.filter(statut=statut)
        evenement = _entier(self.request.GET.get("evenement"))
        return qs.filter(evenement_id=evenement) if evenement else qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        tout = Invitation.objects.filter(evenement__in=evenements_geres(self.request.user))
        ctx.update(statuts=Invitation.Statut.choices, statut=self.request.GET.get("statut", ""),
                   filtres=_filtres(self.request), evenement_filtre=_entier(self.request.GET.get("evenement")),
                   evenements_choix=evenements_geres(self.request.user).order_by("-date_debut"),
                   compte={s: tout.filter(statut=s).count() for s in Invitation.Statut.values})
        return ctx


class MesInvitationsView(BilletterieMixin, ListView):
    template_name = "participants/mes_invitations.html"

    def get_queryset(self):
        return (Invitation.objects.filter(invite=self.request.user)
                .select_related("evenement", "evenement__lieu", "envoyee_par", "inscription"))


class InvitationReponseView(BilletterieMixin, View):
    """POST ``action`` = accepter | refuser, par l'invité seulement."""
    http_method_names = ["post"]

    def post(self, request, pk):
        inv = get_object_or_404(Invitation.objects.select_related("evenement"), pk=pk, invite=request.user)
        try:
            if request.POST.get("action") == "accepter":
                insc = inv.accepter()
                if insc.statut == Inscription.Statut.ATTENTE:
                    messages.warning(request, "Invitation acceptée : l'événement est complet, vous êtes sur la liste d'attente.")
                else:
                    messages.success(request, "Invitation acceptée : votre billet est prêt.")
                return redirect(insc)
            if request.POST.get("action") == "refuser":
                inv.refuser()
                messages.info(request, "Invitation refusée.")
            else:
                messages.error(request, "Action inconnue.")
        except ValidationError as err:
            messages.error(request, " ".join(err.messages))
        return redirect("participants:mes_invitations")


# ======================================================================================================
# Métier 09 : documents (privés)
# ======================================================================================================
def _acces_inscription(request, pk):
    """(réservation, est_titulaire) si l'utilisateur est le titulaire, l'organisateur de l'événement ou l'admin, sinon 404."""
    insc = get_object_or_404(Inscription.objects.select_related("participant", "evenement"), pk=pk)
    titulaire = insc.participant_id == request.user.id
    if not (titulaire or peut_gerer_evenement(request.user, insc.evenement)):
        raise Http404
    return insc, titulaire


class DocumentsView(BilletterieMixin, View):
    template_name = "participants/documents.html"

    def rendre(self, request, insc, titulaire, form=None, status=200):
        docs = list(insc.documents.all())
        return render(request, self.template_name, {
            "i": insc, "evenement": insc.evenement, "titulaire": titulaire, "documents": docs,
            "piece": insc.piece_identite, "piece_manquante": insc.piece_identite_manquante,
            "piece_refusee": any(d.type_document == Document.Type.IDENTITE and d.statut == Document.Statut.REFUSE for d in docs),
            "form": form or DocumentForm(), "peut_deposer": titulaire and insc.statut != Inscription.Statut.ANNULEE
            and len(docs) < MAX_DOCUMENTS, "statuts_document": Document.Statut.choices}, status=status)

    def get(self, request, pk):
        insc, titulaire = _acces_inscription(request, pk)
        return self.rendre(request, insc, titulaire)

    def post(self, request, pk):
        insc, titulaire = _acces_inscription(request, pk)
        if not titulaire or insc.statut == Inscription.Statut.ANNULEE:
            raise Http404
        if insc.documents.count() >= MAX_DOCUMENTS:
            messages.error(request, f"Maximum {MAX_DOCUMENTS} documents par réservation.")
            return redirect("participants:documents", pk=insc.pk)
        form = DocumentForm(request.POST, request.FILES)
        if form.is_valid():
            doc = form.save(commit=False)
            doc.inscription, doc.nom_original = insc, os.path.basename(request.FILES["fichier"].name)[:150]
            doc.save()
            messages.success(request, "Document déposé.")
            return redirect("participants:documents", pk=insc.pk)
        return self.rendre(request, insc, titulaire, form, 400)


class DocumentBaseView(BilletterieMixin, View):
    def get_document(self, request, pk):
        doc = get_object_or_404(Document.objects.select_related("inscription", "inscription__participant",
                                                                "inscription__evenement"), pk=pk)
        titulaire = doc.inscription.participant_id == request.user.id
        if not (titulaire or peut_gerer_evenement(request.user, doc.inscription.evenement)):
            raise Http404
        return doc, titulaire


class DocumentTelechargerView(DocumentBaseView):
    """Seul point d'accès au fichier : titulaire, organisateur de l'événement, admin."""

    def get(self, request, pk):
        doc, _ = self.get_document(request, pk)
        try:
            fichier = doc.fichier.open("rb")
        except (FileNotFoundError, ValueError):
            raise Http404
        reponse = FileResponse(fichier, as_attachment=True, filename=doc.nom_original or os.path.basename(doc.fichier.name))
        reponse["X-Content-Type-Options"] = "nosniff"
        reponse["Cache-Control"] = "private, no-store"
        return reponse


class DocumentRemplacerView(DocumentBaseView):
    template_name = FORM_TEMPLATE

    def verifier(self, request, pk):
        doc, titulaire = self.get_document(request, pk)
        if not titulaire:
            raise Http404
        return doc

    def rendre(self, request, doc, form, status=200):
        return render(request, self.template_name, {
            "form": form, "eyebrow": doc.inscription.evenement.titre, "titre": "Remplacer le document",
            "submit_label": "Remplacer", "annuler_url": reverse("participants:documents", args=[doc.inscription_id]),
            "multipart": True}, status=status)

    def get(self, request, pk):
        doc = self.verifier(request, pk)
        if not doc.modifiable_par_participant:
            messages.error(request, "Ce document a été validé ou la réservation est annulée : il ne peut plus être remplacé.")
            return redirect("participants:documents", pk=doc.inscription_id)
        return self.rendre(request, doc, DocumentForm(instance=doc))

    def post(self, request, pk):
        doc = self.verifier(request, pk)
        if not doc.modifiable_par_participant:
            messages.error(request, "Ce document a été validé ou la réservation est annulée : il ne peut plus être remplacé.")
            return redirect("participants:documents", pk=doc.inscription_id)
        ancien = doc.fichier.name
        form = DocumentForm(request.POST, request.FILES, instance=doc)
        if form.is_valid():
            if "fichier" in request.FILES:
                doc.nom_original = os.path.basename(request.FILES["fichier"].name)[:150]
            doc.statut, doc.remarque = Document.Statut.EN_ATTENTE, ""
            nouveau = form.save()
            if "fichier" in request.FILES and ancien and ancien != nouveau.fichier.name:
                nouveau.fichier.storage.delete(ancien)
            messages.success(request, "Document remplacé.")
            return redirect("participants:documents", pk=doc.inscription_id)
        return self.rendre(request, doc, form, 400)


class DocumentSupprimerView(DocumentBaseView):
    http_method_names = ["post"]

    def post(self, request, pk):
        doc, titulaire = self.get_document(request, pk)
        if not titulaire:
            raise Http404
        insc_pk = doc.inscription_id
        if not doc.modifiable_par_participant:
            messages.error(request, "Ce document a été validé ou la réservation est annulée : il ne peut plus être supprimé.")
        else:
            doc.delete()
            messages.info(request, "Document supprimé.")
        return redirect("participants:documents", pk=insc_pk)


class DocumentVerifierView(DocumentBaseView):
    """L'organisateur de l'événement (ou l'admin) valide ou refuse un document déposé."""
    http_method_names = ["post"]

    def post(self, request, pk):
        doc, titulaire = self.get_document(request, pk)
        if not peut_gerer_evenement(request.user, doc.inscription.evenement):
            raise Http404
        form = DocumentVerificationForm(request.POST, instance=doc)
        if form.is_valid():
            form.save()
            messages.success(request, "Document mis à jour.")
        else:
            messages.error(request, "Statut invalide.")
        return redirect("participants:documents", pk=doc.inscription_id)


# ======================================================================================================
# Métier 10 : favoris (interface indépendante dans participants/)
# ======================================================================================================
class DecouvrirView(BilletterieMixin, ListView):
    """Événements publiés et à venir, avec le cœur « favori » de chacun."""
    template_name = "participants/decouvrir.html"
    paginate_by = 12

    def get_queryset(self):
        qs = (Evenement.objects.publies().filter(date_fin__gt=timezone.now())
              .select_related("lieu", "categorie").order_by("date_debut"))
        q = self.request.GET.get("q", "").strip()
        if q:
            qs = qs.filter(Q(titre__icontains=q) | Q(lieu__ville__icontains=q) | Q(categorie__nom__icontains=q))
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(q=self.request.GET.get("q", ""), filtres=_filtres(self.request),
                   favoris_ids=set(Favori.objects.filter(utilisateur=self.request.user).values_list("evenement_id", flat=True)))
        return ctx


class FavorisListeView(BilletterieMixin, ListView):
    template_name = "participants/favoris.html"
    paginate_by = 12

    def get_queryset(self):
        return (Favori.objects.filter(utilisateur=self.request.user)
                .select_related("evenement", "evenement__lieu", "evenement__categorie"))


class FavoriBasculerView(BilletterieMixin, View):
    """POST : ajoute l'événement aux favoris de l'utilisateur connecté, ou l'en retire (jamais ceux d'un autre)."""
    http_method_names = ["post"]

    def post(self, request, evenement_pk):
        e = get_object_or_404(Evenement, pk=evenement_pk)
        existant = Favori.objects.filter(utilisateur=request.user, evenement=e)
        if existant.exists():
            existant.delete()
            favori = False
        else:
            if e.statut != Evenement.Statut.PUBLIE:
                raise Http404                      # on n'ajoute que des événements publiés
            try:
                Favori.objects.create(utilisateur=request.user, evenement=e)
            except IntegrityError:                 # double clic : déjà ajouté
                pass
            favori = True
        if "application/json" in request.headers.get("Accept", ""):
            return JsonResponse({"favori": favori, "titre": e.titre})
        messages.success(request, f"« {e.titre} » {'ajouté aux' if favori else 'retiré des'} favoris.")
        return redirect(_destination_sure(request, reverse("participants:favoris")))


# ======================================================================================================
# Métier 11 : réclamations
# ======================================================================================================
class ReclamationCreerView(BilletterieMixin, FormView):
    form_class = ReclamationForm
    template_name = FORM_TEMPLATE

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "utilisateur": self.request.user}

    def get_context_data(self, **kwargs):
        return super().get_context_data(eyebrow="Mon espace", titre="Déposer une réclamation", submit_label="Envoyer",
                                        annuler_url=reverse("participants:mes_reclamations"), **kwargs)

    def form_valid(self, form):
        rec = form.save(commit=False)
        rec.auteur = self.request.user
        rec.save()
        messages.success(self.request, "Votre réclamation a été envoyée à l'organisateur.")
        return redirect("participants:reclamation_detail", pk=rec.pk)


class MesReclamationsView(BilletterieMixin, ListView):
    template_name = "participants/mes_reclamations.html"

    def get_queryset(self):
        return Reclamation.objects.filter(auteur=self.request.user).select_related("evenement")


class ReclamationsGestionView(ModuleRequiredMixin, ListView):
    """Réclamations des événements gérés (organisateur : les siens, admin : tous)."""
    module = "participants"
    template_name = "participants/reclamations_gestion.html"
    paginate_by = 15

    def get_queryset(self):
        qs = (Reclamation.objects.filter(evenement__in=evenements_geres(self.request.user))
              .select_related("auteur", "evenement"))
        statut = self.request.GET.get("statut")
        if statut in Reclamation.Statut.values:
            qs = qs.filter(statut=statut)
        return qs

    def get_context_data(self, **kwargs):
        return super().get_context_data(statuts=Reclamation.Statut.choices, statut=self.request.GET.get("statut", ""),
                                        filtres=_filtres(self.request), **kwargs)


class ReclamationDetailView(BilletterieMixin, View):
    """L'auteur la consulte ; l'organisateur de l'événement (ou l'admin) la traite. Pour tous les autres : 404."""
    template_name = "participants/reclamation_detail.html"

    def get_reclamation(self, request, pk):
        rec = get_object_or_404(Reclamation.objects.select_related("auteur", "evenement", "traitee_par"), pk=pk)
        auteur = rec.auteur_id == request.user.id
        gestionnaire = peut_gerer_evenement(request.user, rec.evenement)
        if not (auteur or gestionnaire):
            raise Http404
        return rec, auteur, gestionnaire

    def rendre(self, request, rec, auteur, gestionnaire, form=None, status=200):
        return render(request, self.template_name, {
            "r": rec, "auteur": auteur, "gestionnaire": gestionnaire,
            "form": form or (ReclamationTraitementForm(instance=rec) if gestionnaire else None)}, status=status)

    def get(self, request, pk):
        return self.rendre(request, *self.get_reclamation(request, pk))

    def post(self, request, pk):
        rec, auteur, gestionnaire = self.get_reclamation(request, pk)
        if not gestionnaire:
            raise Http404
        form = ReclamationTraitementForm(request.POST, instance=rec)
        if form.is_valid():
            rec = form.save(commit=False)
            rec.traitee_par, rec.date_reponse = request.user, timezone.now()
            rec.save()
            messages.success(request, "Réclamation mise à jour.")
            return redirect("participants:reclamation_detail", pk=rec.pk)
        return self.rendre(request, rec, auteur, gestionnaire, form, 400)


# ======================================================================================================
# Métier 12 : historique
# ======================================================================================================
class HistoriqueView(BilletterieMixin, TemplateView):
    """Historique complet de l'utilisateur : réservations (y compris annulées) et événements auxquels il a assisté.
    Un administrateur peut consulter celui d'un autre compte avec ``?participant=<id>``."""
    template_name = "participants/historique.html"

    def get_context_data(self, **kwargs):
        u, cible = self.request.user, self.request.user
        voulu = _entier(self.request.GET.get("participant"))
        if voulu and voulu != u.pk:
            if not est_administrateur(u):
                raise Http404
            from django.contrib.auth import get_user_model
            cible = get_object_or_404(get_user_model(), pk=voulu)
        S = Inscription.Statut
        qs = (Inscription.objects.filter(participant=cible)
              .select_related("evenement", "evenement__lieu", "type_billet", "avis")
              .order_by("-evenement__date_debut", "-date_inscription"))
        filtre = self.request.GET.get("filtre", "")
        liste = {"assistes": qs.assistees(), "confirmees": qs.filter(statut=S.CONFIRMEE),
                 "attente": qs.filter(statut=S.ATTENTE), "annulees": qs.filter(statut=S.ANNULEE)}.get(filtre, qs)
        maintenant = timezone.now()
        compte = qs.aggregate(total=Count("pk"), assistes=Count("pk", filter=Q(present=True, statut=S.CONFIRMEE, evenement__date_debut__lte=maintenant)),
                              confirmees=Count("pk", filter=Q(statut=S.CONFIRMEE)),
                              attente=Count("pk", filter=Q(statut=S.ATTENTE)), annulees=Count("pk", filter=Q(statut=S.ANNULEE)))
        return super().get_context_data(cible=cible, inscriptions=liste, filtre=filtre, compte=compte,
                                        maintenant=timezone.now(), **kwargs)
