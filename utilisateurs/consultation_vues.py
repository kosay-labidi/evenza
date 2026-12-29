"""Tâche 27 : pages « Voir en tant que » (motif puis confirmation) et « Revenir à mon compte »."""
from django import forms
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from core.permissions import refus_voir_en_tant_que

from . import consultation
from .models import Utilisateur
from .droits import libelle_role


class MotifForm(forms.Form):
    motif = forms.ChoiceField(label="Motif", choices=list(consultation.MOTIFS.items()), widget=forms.RadioSelect,
                              error_messages={"required": "Choisissez un motif."})
    precision = forms.CharField(label="Précisez le motif", required=False, max_length=200,
                                widget=forms.TextInput(attrs={"maxlength": 200}),
                                help_text="Obligatoire pour « Autre ». Ce texte est conservé dans l'historique.")

    def clean(self):
        donnees = super().clean()
        if donnees.get("motif") == "AUTRE" and not (donnees.get("precision") or "").strip():
            self.add_error("precision", "Précisez le motif.")
        return donnees


class ConsultationDebutView(LoginRequiredMixin, View):
    """GET : formulaire du motif ; POST etape=apercu : récapitulatif ; POST etape=confirmer : début (tout revalidé)."""
    template_name = "utilisateurs/consultation_debut.html"

    def _contexte(self, cible, **kw):
        return {"cible": cible, "role_cible": libelle_role(cible.role), "duree": 15, **kw}

    def _refus(self, request, cible):
        raison = refus_voir_en_tant_que(request.user, cible, request.session)
        if raison:
            return render(request, self.template_name, self._contexte(cible, refus=raison), status=403)
        return None

    def get(self, request, pk):
        cible = get_object_or_404(Utilisateur, pk=pk)
        return self._refus(request, cible) or render(request, self.template_name,
                                                     self._contexte(cible, form=MotifForm()))

    def post(self, request, pk):
        cible = get_object_or_404(Utilisateur, pk=pk)
        refus = self._refus(request, cible)
        if refus:
            return refus
        form = MotifForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, self._contexte(cible, form=form), status=400)
        if request.POST.get("etape") != "confirmer":
            return render(request, self.template_name, self._contexte(
                cible, form=form, apercu=True, motif=consultation.libelle_motif(form.cleaned_data)))
        consultation.demarrer(request, cible, form.cleaned_data["motif"], form.cleaned_data["precision"])
        return redirect("core:dashboard")


class ConsultationFinView(LoginRequiredMixin, View):
    """« Revenir à mon compte » (POST) : le middleware ne substitue pas l'identité sur cette adresse."""

    def post(self, request):
        pk = consultation.terminer(request, "retour")
        if pk is None:
            return redirect("core:dashboard")
        messages.success(request, "Vous êtes revenu à votre compte.")
        return redirect(reverse("utilisateurs:utilisateur_detail", args=[pk]))
