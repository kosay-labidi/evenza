"""Tâche 26 : pages publiques des documents légaux, acceptation à la connexion, page « Documents légaux »."""
import re

from django import forms
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.generic import TemplateView

from core.mixins import DroitRequisMixin

from . import consentements as cs
from .models import Consentement, DocumentLegal

T = DocumentLegal.Type


# ====================================================================== pages publiques
class DocumentPublicView(TemplateView):
    """Version en vigueur (ou ``?version=`` pour une version précédente), date, liste des versions."""
    template_name = "utilisateurs/document_legal.html"
    type_document = None

    def get_context_data(self, **kwargs):
        versions = list(DocumentLegal.objects.filter(type=self.type_document).order_by("-publie_le", "-pk"))
        demandee = self.request.GET.get("version", "")
        doc = next((d for d in versions if d.version == demandee), None) if demandee else None
        doc = doc or next((d for d in versions if d.en_vigueur), None)
        if doc is None:
            raise Http404("Aucun document publié.")
        return super().get_context_data(document=doc, contenu=cs.rendu(doc.contenu), versions=versions,
                                        autre_type=T.CONFIDENTIALITE if self.type_document == T.CGU else T.CGU,
                                        **kwargs)


# ====================================================================== acceptation à la connexion
class ConditionsMajView(LoginRequiredMixin, TemplateView):
    """« Mise à jour de nos conditions » : documents à accepter, résumé des changements, case obligatoire."""
    template_name = "utilisateurs/conditions_maj.html"

    def suivant(self):
        nxt = self.request.POST.get("next") or self.request.GET.get("next") or ""
        if nxt and url_has_allowed_host_and_scheme(nxt, {self.request.get_host()},
                                                   require_https=self.request.is_secure()):
            return nxt
        return "core:dashboard"

    def get(self, request, *args, **kwargs):
        if not cs.manquants(request.user):
            request.session.pop(cs.SESSION_CONSENTEMENT, None)
            return redirect(self.suivant())
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        a_accepter = cs.manquants(self.request.user)
        deja = Consentement.objects.filter(utilisateur=self.request.user).exists()
        return super().get_context_data(documents=a_accepter, mise_a_jour=deja, next=self.suivant()
                                        if self.suivant() != "core:dashboard" else "", **kwargs)

    def post(self, request, *args, **kwargs):
        if not request.POST.get("accepte"):
            ctx = self.get_context_data(erreur="Cochez la case pour accepter les conditions, ou déconnectez-vous.")
            return self.render_to_response(ctx, status=400)
        methode = request.session.get(cs.SESSION_CONSENTEMENT) or Consentement.Methode.MISE_A_JOUR
        if methode not in Consentement.Methode.values:
            methode = Consentement.Methode.MISE_A_JOUR
        try:
            with transaction.atomic():
                cs.enregistrer(request.user, request, methode)
        except IntegrityError:
            pass                                          # déjà enregistré (double envoi) : rien à refaire
        request.session.pop(cs.SESSION_CONSENTEMENT, None)
        messages.success(request, "Merci : vos conditions sont à jour.")
        return redirect(self.suivant())


# ====================================================================== gestion (« Documents légaux »)
class PublicationForm(forms.Form):
    type = forms.ChoiceField(label="Document", choices=T.choices)
    version = forms.CharField(label="Numéro de version", max_length=20, help_text="Ex. « 1.1 » ou « 2.0 ».")
    titre = forms.CharField(label="Titre", max_length=160)
    contenu = forms.CharField(label="Texte", widget=forms.Textarea(attrs={"rows": 16}),
                              help_text="Markdown simple : # titre, ## sous-titre, - liste, **gras**. Le HTML est ignoré.")
    resume_changements = forms.CharField(label="Résumé des changements", widget=forms.Textarea(attrs={"rows": 3}),
                                         help_text="Montré aux utilisateurs qui doivent accepter la nouvelle version.")

    def clean_version(self):
        v = self.cleaned_data["version"].strip()
        if not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z.\-]{0,19}", v):
            raise forms.ValidationError("Lettres, chiffres, points et tirets seulement (ex. 1.1).")
        return v

    def clean(self):
        c = super().clean()
        if c.get("type") and c.get("version") and DocumentLegal.objects.filter(
                type=c["type"], version=c["version"]).exists():
            self.add_error("version", "Cette version existe déjà pour ce document.")
        return c


class DocumentsLegauxView(DroitRequisMixin, TemplateView):
    """Versions de chaque document, publication d'une nouvelle version : formulaire → aperçu (nombre de comptes qui
    devront accepter) → confirmation. Tout est revalidé à la confirmation."""
    droit = "utilisateurs.documents_legaux"
    template_name = "utilisateurs/documents_legaux.html"

    def get_context_data(self, **kwargs):
        docs = list(DocumentLegal.objects.select_related("publie_par").order_by("type", "-publie_le", "-pk"))
        groupes = [{"type": libelle, "versions": [d for d in docs if d.type == code]} for code, libelle in T.choices]
        kwargs.setdefault("form", PublicationForm(initial={"type": self.request.GET.get("type", T.CGU)}))
        return super().get_context_data(groupes=groupes, **kwargs)

    def post(self, request, *args, **kwargs):
        form = PublicationForm(request.POST)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form), status=400)
        c = form.cleaned_data
        if request.POST.get("etape") != "confirmer":
            return self.render_to_response(self.get_context_data(
                form=form, apercu=cs.rendu(c["contenu"]), nb_comptes=cs.comptes_a_reaccepter(),
                type_libelle=T(c["type"]).label))
        try:
            doc = cs.publier(request.user, c["type"], c["version"], c["titre"], c["contenu"],
                             c["resume_changements"])
        except IntegrityError:
            form.add_error("version", "Cette version vient d'être publiée par quelqu'un d'autre.")
            return self.render_to_response(self.get_context_data(form=form), status=400)
        messages.success(request, f"{doc} publiée : chaque compte devra l'accepter à sa prochaine connexion.")
        return redirect("utilisateurs:documents_legaux")
