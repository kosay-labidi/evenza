from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone

from evenements.models import Evenement

from .models import AffectationRessource, Etat, MotifEcart, Ressource


class RessourceForm(forms.ModelForm):
    class Meta:
        model = Ressource
        fields = ["nom", "categorie", "quantite_totale", "etat", "photo", "description", "seuil_revision"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        # on ne contrôle que les nouveaux fichiers envoyés (pas la photo déjà enregistrée)
        if isinstance(photo, UploadedFile) and photo.size > 2 * 1024 * 1024:
            raise forms.ValidationError("La photo ne doit pas dépasser 2 Mo.")
        return photo

    def clean_quantite_totale(self):
        quantite = self.cleaned_data["quantite_totale"]
        if self.instance.pk:
            pic = self.instance.pic_affectation()
            if quantite < pic:
                raise forms.ValidationError(
                    f"Impossible : {pic} unités sont déjà affectées en même temps. "
                    "La quantité totale ne peut pas être inférieure."
                )
        return quantite


class AffectationForm(forms.ModelForm):
    """Affecter une ressource à un événement, avec détection de conflit."""

    class Meta:
        model = AffectationRessource
        fields = ["evenement", "quantite"]

    def __init__(self, *args, ressource, **kwargs):
        super().__init__(*args, **kwargs)
        self.ressource = ressource
        self.instance.ressource = ressource
        self.solutions = []
        self.fields["evenement"].queryset = (
            Evenement.objects.filter(date_fin__gte=timezone.now())
            .exclude(statut__in=["ANNULE", "TERMINE"])
            .order_by("date_debut")
        )

    def clean(self):
        cleaned = super().clean()
        evenement = cleaned.get("evenement")
        quantite = cleaned.get("quantite")
        if not evenement or not quantite:
            return cleaned

        ressource = self.ressource
        if ressource.etat != Etat.BON:
            raise forms.ValidationError(
                "Cette ressource n'est pas en bon état : elle ne peut pas être affectée."
            )
        if AffectationRessource.objects.filter(
            ressource=ressource, evenement=evenement
        ).exists():
            raise forms.ValidationError(
                "Cette ressource est déjà affectée à cet événement. "
                "Annulez l'affectation existante pour la refaire."
            )

        dispo = ressource.quantite_disponible(evenement.date_debut, evenement.date_fin)
        if quantite > dispo:
            self.solutions = self._chercher_solutions(evenement, quantite, dispo)
            raise forms.ValidationError(
                f"Conflit détecté : {quantite} demandées pour « {evenement} », "
                f"{max(dispo, 0)} disponibles sur cette période."
            )
        return cleaned

    def _chercher_solutions(self, evenement, quantite, dispo):
        solutions = []
        if dispo > 0:
            solutions.append(f"Réduire la quantité à {dispo}.")
        autres = Ressource.objects.filter(
            categorie=self.ressource.categorie, etat=Etat.BON
        ).exclude(pk=self.ressource.pk)
        for autre in autres:
            d = autre.quantite_disponible(evenement.date_debut, evenement.date_fin)
            if d >= quantite:
                solutions.append(f"Utiliser une autre ressource : « {autre.nom} » ({d} disponibles).")
        solutions.append(
            f"Louer les {quantite - max(dispo, 0)} unités manquantes chez un fournisseur externe."
        )
        return solutions


class InventaireForm(forms.Form):
    """Comptage physique. La justification n'est exigée que s'il y a un écart."""

    stock_compte = forms.IntegerField(label="Quantité comptée au dépôt", min_value=0)
    motif = forms.ChoiceField(
        label="Motif de l'écart", required=False, choices=[("", "---------")] + MotifEcart.choices
    )
    justification = forms.CharField(
        label="Justification", required=False, widget=forms.Textarea(attrs={"rows": 3})
    )
    # stock théorique affiché à l'utilisateur au moment où il justifie
    theorique_vu = forms.IntegerField(required=False, widget=forms.HiddenInput)
