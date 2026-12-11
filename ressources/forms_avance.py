from django import forms
from django.utils import timezone

from evenements.models import Evenement

from .models import Categorie

FORMAT_DT = "%Y-%m-%dT%H:%M"


def _champ_datetime(label):
    return forms.DateTimeField(
        label=label,
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format=FORMAT_DT),
        input_formats=[FORMAT_DT],
    )


class PeriodeForm(forms.Form):
    debut = _champ_datetime("Début")
    fin = _champ_datetime("Fin")
    categorie = forms.ChoiceField(
        label="Catégorie",
        required=False,
        choices=[("", "Toutes les catégories")] + list(Categorie.choices),
    )

    def clean(self):
        cleaned = super().clean()
        debut, fin = cleaned.get("debut"), cleaned.get("fin")
        if debut and fin and fin <= debut:
            raise forms.ValidationError("La fin doit être après le début.")
        return cleaned


class BesoinForm(forms.Form):
    evenement = forms.ModelChoiceField(queryset=Evenement.objects.none(), label="Événement")
    categorie = forms.ChoiceField(choices=Categorie.choices, label="Catégorie de ressource")
    quantite = forms.IntegerField(min_value=1, label="Quantité nécessaire")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["evenement"].queryset = (
            Evenement.objects.filter(date_fin__gte=timezone.now())
            .exclude(statut__in=["ANNULE", "TERMINE"])
            .order_by("date_debut")
        )
