from decimal import Decimal

from django import forms
from django.utils import timezone

from .models import CodePromo, DemandeEvenement, Evenement, Lieu

DT = forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")


class EvenementForm(forms.ModelForm):
    class Meta:
        model = Evenement
        fields = ("titre", "description", "categorie", "lieu", "date_debut", "date_fin", "capacite", "prix", "affiche",
                  "acces", "age_min", "ventes_debut", "groupe_max", "prix_early", "early_jusqu_au", "couleur")
        widgets = {"date_debut": DT, "date_fin": DT, "ventes_debut": DT,
                   "description": forms.Textarea(attrs={"rows": 4})}

    # Champs facultatifs à la saisie : un formulaire qui ne les envoie pas garde les valeurs par défaut
    # (l'ancien formulaire et les tests existants restent valides).
    DEFAUTS = {"acces": Evenement.Acces.OUVERT, "groupe_max": 10, "couleur": "#B8996F"}

    def __init__(self, *args, **kwargs):
        data = kwargs.get("data") if "data" in kwargs else (args[0] if args else None)
        if data is not None:
            data = data.copy()
            # interrupteurs du formulaire « atelier » : ce qui est désactivé n'est pas enregistré
            if "ouverture" in data and data.get("ouverture") != "date":
                data["ventes_debut"] = ""
            if "prix_early" in data and not data.get("early_bird"):
                data["prix_early"], data["early_jusqu_au"] = "", ""
            if data.get("couleur") == "autre":
                data["couleur"] = data.get("couleur_perso", "")
            if "data" in kwargs:
                kwargs["data"] = data
            else:
                args = (data,) + tuple(args[1:])
        super().__init__(*args, **kwargs)
        for nom in self.DEFAUTS:
            self.fields[nom].required = False
        # La description est obligatoire à la saisie. Le champ modèle reste blank=True
        # pour ne pas invalider les événements déjà enregistrés sans texte.
        self.fields["description"].required = True
        self.fields["prix"].required = True
        self.fields["capacite"].required = True

    def clean_date_debut(self):
        d = self.cleaned_data.get("date_debut")
        # Seulement si la date est saisie ou modifiée : on peut encore éditer un événement en cours.
        if d and "date_debut" in self.changed_data and d < timezone.now():
            raise forms.ValidationError("La date de début ne peut pas être dans le passé.")
        return d


    def _defaut(self, nom):
        v = self.cleaned_data.get(nom)
        if v in (None, ""):
            return self.instance.__dict__.get(nom) if self.instance.pk else self.DEFAUTS[nom]
        return v

    def clean_acces(self):
        return self._defaut("acces")

    def clean_groupe_max(self):
        return self._defaut("groupe_max")

    def clean_couleur(self):
        return self._defaut("couleur").upper()

    def clean_ventes_debut(self):
        d = self.cleaned_data.get("ventes_debut")
        if d and "ventes_debut" in self.changed_data and d < timezone.now():
            raise forms.ValidationError("L'ouverture des ventes ne peut pas être dans le passé.")
        return d

    def clean(self):
        data = super().clean()
        if data.get("ventes_debut") and data.get("date_debut") and data["ventes_debut"] >= data["date_debut"]:
            self.add_error("ventes_debut", "Les ventes doivent ouvrir avant le début de l'événement.")
        if data.get("prix_early") is not None and not data.get("early_jusqu_au"):
            self.add_error("early_jusqu_au", "Indiquez jusqu'à quand le tarif early-bird s'applique.")
        if data.get("early_jusqu_au") and data.get("prix_early") is None:
            self.add_error("prix_early", "Indiquez le prix early-bird.")
        return data


class CodePromoForm(forms.ModelForm):
    """Code promo créé depuis la fiche « Mes événements » (le formulaire de l'événement a ses propres lignes)."""

    class Meta:
        model = CodePromo
        fields = ("code", "type", "valeur", "limite")

    def __init__(self, *args, evenement=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.evenement = evenement

    def clean_code(self):
        code = (self.cleaned_data.get("code") or "").strip().upper()
        if self.instance.evenement.codes_promo.filter(code=code).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Ce code existe déjà pour cet événement.")
        return code

    def clean_limite(self):
        v = self.cleaned_data.get("limite")
        if v is not None and v < 1:
            raise forms.ValidationError("Au moins 1 utilisation.")
        return v


class ModificationRapideForm(forms.ModelForm):
    """Modification rapide depuis la fiche du programme : dates, capacité, prix (Evenement.clean s'applique)."""

    class Meta:
        model = Evenement
        fields = ("date_debut", "date_fin", "capacite", "prix")

    def clean_date_debut(self):
        d = self.cleaned_data.get("date_debut")
        if d and "date_debut" in self.changed_data and d < timezone.now():
            raise forms.ValidationError("La date de début ne peut pas être dans le passé.")
        return d


class LieuForm(forms.ModelForm):
    class Meta:
        model = Lieu
        fields = ("nom", "adresse", "ville", "capacite")

    def clean(self):
        data = super().clean()
        nom, ville = (data.get("nom") or "").strip(), (data.get("ville") or "").strip()
        if nom and ville and Lieu.objects.filter(nom__iexact=nom, ville__iexact=ville).exclude(pk=self.instance.pk).exists():
            self.add_error("nom", "Ce lieu existe déjà dans cette ville.")
        cap = data.get("capacite")
        if self.instance.pk and cap is not None:
            maxi = self.instance.evenements.filter(date_fin__gte=timezone.now()).order_by("-capacite").values_list("capacite", flat=True).first()
            if maxi and cap < maxi:
                self.add_error("capacite", f"Un événement à venir prévoit déjà {maxi} places ici.")
        if cap is not None and cap < 1:
            self.add_error("capacite", "Au moins 1 place.")
        return data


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
