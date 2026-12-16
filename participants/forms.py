from django import forms
from django.contrib.auth import get_user_model

from .models import (MESSAGE_ACCORD_BILLET, MESSAGE_ACCORD_PLACES, Avis, CategorieParticipant, Document,
                     Inscription, Reclamation, TypeBillet, traiter_photo_badge)


class TransfertForm(forms.Form):
    """Choix du destinataire d'un transfert de billet : nom d'utilisateur ou e-mail (correspondance exacte,
    sans tenir compte des majuscules). Le modèle utilisateur est seulement lu (get_user_model)."""
    destinataire = forms.CharField(label="Nom d'utilisateur ou e-mail du destinataire", max_length=254,
                                   help_text="La personne doit déjà avoir un compte Évenza.")

    def clean_destinataire(self):
        saisie = self.cleaned_data["destinataire"].strip()
        User = get_user_model()
        actifs = User.objects.filter(is_active=True)
        par_nom = actifs.filter(username__iexact=saisie).first()          # le nom d'utilisateur est prioritaire
        if par_nom:
            return par_nom
        trouves = list(actifs.filter(email__iexact=saisie)[:2])
        if not trouves:
            raise forms.ValidationError("Aucun compte actif ne correspond à ce nom d'utilisateur ou à cet e-mail.")
        if len(trouves) > 1:
            raise forms.ValidationError("Plusieurs comptes utilisent cet e-mail : saisissez le nom d'utilisateur.")
        return trouves[0]


class AvisForm(forms.ModelForm):
    """Note de 1 à 5 : cinq boutons radio (accessibles au clavier et au toucher) que le gabarit habille en étoiles."""
    note = forms.TypedChoiceField(label="Votre note", coerce=int, choices=[(i, f"{i}/5") for i in range(1, 6)],
                                  widget=forms.RadioSelect(attrs={"class": "av-in"}), error_messages={"required": "Choisissez une note de 1 à 5 étoiles."})

    class Meta:
        model = Avis
        fields = ("note", "commentaire")
        widgets = {"commentaire": forms.Textarea(attrs={"rows": 4, "maxlength": 1000, "placeholder": "Racontez votre expérience (facultatif)"})}


class CheckinForm(forms.Form):
    code = forms.CharField(label="Code du billet", help_text="Les 8 premiers caractères suffisent (ex. 3F2A9C1B).")

    def clean_code(self):
        """Normalise le code (sans tirets ni espaces, en minuscules) et exige au moins 8 caractères hexadécimaux."""
        import re
        code = re.sub(r"[\s-]", "", self.cleaned_data["code"]).lower()
        if not re.fullmatch(r"[0-9a-f]{8,32}", code):
            raise forms.ValidationError("Code invalide : saisissez au moins les 8 caractères du billet (0-9, A-F).")
        return code


class ReservationForm(forms.Form):
    """Étape 1 de la réservation : type de billet et nombre de places."""
    type_billet = forms.ModelChoiceField(queryset=TypeBillet.objects.none(), widget=forms.RadioSelect, empty_label=None,
                                         label="Type de billet", required=False)
    quantite = forms.TypedChoiceField(choices=[(i, i) for i in range(1, 11)], coerce=int, initial=1, label="Nombre de places")
    code_promo = forms.CharField(label="Code promo", required=False, max_length=20)

    def __init__(self, *args, evenement=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.evenement = evenement
        maxi = evenement.groupe_max or 10                       # places max. par réservation (réglé par l'organisateur)
        self.fields["quantite"].choices = [(i, i) for i in range(1, maxi + 1)]
        types = evenement.types_billet.all()
        self.fields["type_billet"].queryset = types
        self.fields["type_billet"].required = types.exists()
        if types.exists() and not self.is_bound:
            self.initial["type_billet"] = types.first().pk

    def clean(self):
        data = super().clean()
        t, q = data.get("type_billet"), data.get("quantite") or 1
        if t and t.restants is not None and q > t.restants:
            raise forms.ValidationError(f"Il ne reste que {t.restants} billet(s) « {t.nom} ».")
        data["prix_unitaire"] = self.evenement.prix_unitaire(t)          # early-bird compris
        data["total"] = data["prix_unitaire"] * q
        data["promo"] = None
        code = (data.get("code_promo") or "").strip().upper()
        if code:
            promo = self.evenement.codes_promo.filter(code=code).first()
            if promo is None:
                self.add_error("code_promo", "Ce code n'existe pas pour cet événement.")
            elif promo.epuise:
                self.add_error("code_promo", "Ce code a déjà été utilisé le nombre de fois prévu.")
            else:
                data["promo"] = promo
                data["total_avant_promo"] = data["total"]
                data["total"] = promo.appliquer(data["total"])
        return data


class TypeBilletForm(forms.ModelForm):
    class Meta:
        model = TypeBillet
        fields = ("nom", "description", "prix", "quota")

    def clean_quota(self):
        """Un quota ne peut pas être inférieur au nombre de billets déjà vendus (réservations confirmées)."""
        quota = self.cleaned_data.get("quota")
        if quota is not None and self.instance.pk and quota < self.instance.vendus:
            raise forms.ValidationError(
                f"{self.instance.vendus} billet(s) sont déjà vendus : le quota ne peut pas être inférieur à ce nombre.")
        return quota


class ModificationReservationForm(forms.Form):
    """Modification d'une réservation existante par son participant : type de billet et nombre de places.
    (Formulaire distinct de ``ReservationForm`` : le parcours de réservation n'est pas touché.)"""
    type_billet = forms.ModelChoiceField(queryset=TypeBillet.objects.none(), empty_label=None, required=False,
                                         label="Type de billet")
    quantite = forms.TypedChoiceField(choices=[(i, i) for i in range(1, 11)], coerce=int, label="Nombre de places")

    def __init__(self, *args, inscription, **kwargs):
        super().__init__(*args, **kwargs)
        self.inscription = inscription
        maxi = inscription.evenement.groupe_max or 10           # places max. par réservation (comme ReservationForm)
        if inscription.soumise_a_accord:                        # sur invitation : réduction seulement
            maxi = min(maxi, inscription.quantite)
            self.fields["quantite"].error_messages["invalid_choice"] = MESSAGE_ACCORD_PLACES
        self.fields["quantite"].choices = [(i, i) for i in range(1, maxi + 1)]
        types = inscription.evenement.types_billet.all()
        if inscription.soumise_a_accord:                        # sur invitation : type accordé seulement
            types = types.filter(pk=inscription.type_billet_id)
            self.fields["type_billet"].error_messages["invalid_choice"] = MESSAGE_ACCORD_BILLET
        self.fields["type_billet"].queryset = types
        self.fields["type_billet"].required = types.exists()
        if not types.exists():
            del self.fields["type_billet"]                   # aucun type à choisir : le billet reste tel quel
        if not self.is_bound:
            self.initial.update(type_billet=inscription.type_billet_id, quantite=inscription.quantite)


class ParticipationAjoutForm(TransfertForm):
    """Ajout d'un participant à un événement par l'organisateur : compte existant (nom d'utilisateur ou e-mail),
    type de billet, nombre de places et catégorie. Le compte utilisateur lui-même n'est jamais créé ni modifié."""
    destinataire = forms.CharField(label="Nom d'utilisateur ou e-mail du participant", max_length=254,
                                   help_text="La personne doit déjà avoir un compte Évenza.")
    type_billet = forms.ModelChoiceField(queryset=TypeBillet.objects.none(), required=False, label="Type de billet")
    quantite = forms.TypedChoiceField(choices=[(i, i) for i in range(1, 11)], coerce=int, initial=1, label="Nombre de places")
    categorie = forms.ChoiceField(choices=CategorieParticipant.choices, initial=CategorieParticipant.STANDARD, label="Catégorie")

    def __init__(self, *args, evenement, **kwargs):
        super().__init__(*args, **kwargs)
        types = evenement.types_billet.all()
        self.fields["type_billet"].queryset = types
        self.fields["type_billet"].required = types.exists()
        if not types.exists():
            del self.fields["type_billet"]


class ParticipationModificationForm(forms.Form):
    """Informations de participation modifiables par l'organisateur : catégorie, type de billet, places."""
    categorie = forms.ChoiceField(choices=CategorieParticipant.choices, label="Catégorie")
    type_billet = forms.ModelChoiceField(queryset=TypeBillet.objects.none(), required=False, label="Type de billet")
    quantite = forms.TypedChoiceField(choices=[(i, i) for i in range(1, 11)], coerce=int, label="Nombre de places")

    def __init__(self, *args, inscription, **kwargs):
        super().__init__(*args, **kwargs)
        types = inscription.evenement.types_billet.all()
        self.fields["type_billet"].queryset = types
        self.fields["type_billet"].required = types.exists()
        if not types.exists():
            del self.fields["type_billet"]
        if not self.is_bound:
            self.initial.update(categorie=inscription.categorie, type_billet=inscription.type_billet_id,
                                quantite=inscription.quantite)


class InvitationForm(TransfertForm):
    destinataire = forms.CharField(label="Nom d'utilisateur ou e-mail de l'invité", max_length=254,
                                   help_text="La personne doit déjà avoir un compte Évenza.")
    categorie = forms.ChoiceField(choices=CategorieParticipant.choices, initial=CategorieParticipant.INVITE,
                                  label="Catégorie proposée")
    message = forms.CharField(label="Message (facultatif)", max_length=300, required=False,
                              widget=forms.Textarea(attrs={"rows": 3}))


class BadgeForm(forms.ModelForm):
    """Personnalisation du badge par son titulaire : nom, fonction et photo FACULTATIVE (jamais obligatoire).
    La photo est vérifiée et normalisée côté serveur (``traiter_photo_badge``)."""
    photo = forms.FileField(label="Ajouter une photo à mon badge", required=False,
                            widget=forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
                            help_text="Facultatif — JPG, PNG ou WebP, 3 Mo au maximum.")
    supprimer_photo = forms.BooleanField(label="Supprimer ma photo", required=False)

    class Meta:
        model = Inscription
        fields = ("badge_nom", "badge_organisation")
        help_texts = {"badge_nom": "Laissez vide pour utiliser votre nom.", "badge_organisation": "Facultatif."}

    def clean_photo(self):
        fichier = self.cleaned_data.get("photo")
        return traiter_photo_badge(fichier) if fichier else None


class DocumentForm(forms.ModelForm):
    class Meta:
        model = Document
        fields = ("type_document", "fichier")
        help_texts = {"fichier": "PDF, PNG ou JPG — 5 Mo au maximum."}
        error_messages = {"fichier": {"required": "Document obligatoire : joignez votre pièce d'identité (PDF, PNG ou JPG, 5 Mo maximum) "
                                                  "pour finaliser votre dossier."}}
        widgets = {"fichier": forms.ClearableFileInput(attrs={"accept": ".pdf,.png,.jpg,.jpeg"})}


class DocumentVerificationForm(forms.ModelForm):
    class Meta:
        model = Document
        fields = ("statut", "remarque")


class ReclamationForm(forms.ModelForm):
    class Meta:
        model = Reclamation
        fields = ("evenement", "objet", "message")
        widgets = {"message": forms.Textarea(attrs={"rows": 5})}

    def __init__(self, *args, utilisateur, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["evenement"].queryset = (self.fields["evenement"].queryset
                                             .filter(inscriptions__participant=utilisateur).distinct())
        self.fields["evenement"].label = "Événement concerné"
        self.fields["evenement"].empty_label = None


class ReclamationTraitementForm(forms.ModelForm):
    class Meta:
        model = Reclamation
        fields = ("statut", "reponse")
        widgets = {"reponse": forms.Textarea(attrs={"rows": 5})}
        labels = {"reponse": "Réponse au participant"}

    def clean(self):
        data = super().clean()
        if data.get("statut") in (Reclamation.Statut.RESOLUE, Reclamation.Statut.REJETEE) and not (data.get("reponse") or "").strip():
            self.add_error("reponse", "Écrivez une réponse avant de résoudre ou de rejeter la réclamation.")
        return data
