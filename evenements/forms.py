from decimal import Decimal

from django import forms
from django.utils import timezone

from .models import DemandeEvenement, Evenement, Lieu

DT = forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")


class EvenementForm(forms.ModelForm):
    class Meta:
        model = Evenement
        fields = ("titre", "description", "categorie", "lieu", "date_debut", "date_fin", "capacite", "prix", "affiche",
                  "agents_accueil")
        widgets = {"date_debut": DT, "date_fin": DT, "description": forms.Textarea(attrs={"rows": 4}),
                   "agents_accueil": forms.CheckboxSelectMultiple}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # La description est obligatoire à la saisie. Le champ modèle reste blank=True
        # pour ne pas invalider les événements déjà enregistrés sans texte.
        self.fields["description"].required = True
        self.fields["prix"].required = True
        self.fields["capacite"].required = True
        # Tâche 16 : agents d'accueil actifs uniquement (limit_choices_to du modèle filtre déjà le rôle)
        agents = self.fields["agents_accueil"]
        agents.queryset = agents.queryset.filter(is_active=True).order_by("last_name", "first_name", "username")

    def clean_date_debut(self):
        d = self.cleaned_data.get("date_debut")
        # Seulement si la date est saisie ou modifiée : on peut encore éditer un événement en cours.
        if d and "date_debut" in self.changed_data and d < timezone.now():
            raise forms.ValidationError("La date de début ne peut pas être dans le passé.")
        return d


class LieuForm(forms.ModelForm):
    class Meta:
        model = Lieu
        fields = "__all__"


class RechercheForm(forms.Form):
    q = forms.CharField(required=False, label="Recherche")
    categorie = forms.IntegerField(required=False, widget=forms.HiddenInput)


# ---- Demandes d'organisation (espace client / agence) ----
class DemandeEvenementForm(forms.ModelForm):
    """Côté client : le client, le statut et le devis sont fixés par la vue et l'agence, jamais saisis ici."""

    class Meta:
        model = DemandeEvenement
        fields = ("titre", "type_evenement", "description", "date_souhaitee", "ville", "nb_invites", "budget_indicatif")
        widgets = {"date_souhaitee": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                   "description": forms.Textarea(attrs={"rows": 5})}


class DevisForm(forms.Form):
    montant_devis = forms.DecimalField(label="Montant du devis (DT)", max_digits=10, decimal_places=2,
                                       min_value=Decimal("0.01"))
    message_devis = forms.CharField(label="Message au client", required=False,
                                    widget=forms.Textarea(attrs={"rows": 3}))


class MotifForm(forms.Form):
    motif = forms.CharField(label="Motif", widget=forms.Textarea(attrs={"rows": 3}))
