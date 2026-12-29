from decimal import Decimal

from django import forms
from django.core.files.uploadedfile import UploadedFile

from . import telephone
from .models import (CRENEAUX_RESERVATION, SERVICES_MAX, Avis, Formule, Prestataire, PrestataireService,
                     Reservation, Service, Tarif)

PHOTO_TAILLE_MAX = 3 * 1024 * 1024          # 3 Mo
PHOTO_EXTENSIONS = ("jpg", "jpeg", "png", "webp")


class ReservationForm(forms.ModelForm):
    """Réservation d'un prestataire (US 4.3, US-P03).

    Les règles métier (montant > 0, service proposé par le prestataire, prestataire libre sur le créneau choisi)
    sont dans ``Reservation.clean()`` : elles s'appliquent aussi dans l'admin Django. Formule et quantité ne
    sont pas enregistrées : elles calculent le montant (prix de la formule × quantité, 1 pour un forfait).
    """
    QTE_MAX = 10000
    formule = forms.ModelChoiceField(queryset=Formule.objects.none(), required=False, label="Formule",
                                     empty_label="Sans formule (montant libre)",
                                     help_text="Le montant est alors calculé : prix de la formule × quantité.")
    quantite = forms.IntegerField(label="Quantité", required=False, initial=1, min_value=1, max_value=QTE_MAX,
                                  help_text="Invités, agents… (ignorée pour un forfait).")

    class Meta:
        model = Reservation
        fields = ("prestataire", "service", "formule", "quantite", "creneau", "montant")
        widgets = {"montant": forms.NumberInput(attrs={"min": "0.01", "step": "0.01"})}
        labels = {"prestataire": "Prestataire", "service": "Service", "montant": "Montant (DT)"}
        help_texts = {"service": "Le prestataire choisi doit proposer ce service.",
                      "montant": "En dinars, strictement supérieur à 0."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Liste déroulante : seulement les prestataires approuvés. La règle elle-même est dans
        # Reservation.clean() (un identifiant forgé dans l'URL ou le POST est donc refusé aussi).
        self.fields["prestataire"].queryset = Prestataire.objects.approuves()
        self.fields["prestataire"].error_messages["invalid_choice"] = (
            "Ce prestataire n'est pas approuvé par l'administrateur : il ne peut pas être réservé.")
        # Formules : celles du prestataire choisi (POST ou ?prestataire=) ; la cohérence est revérifiée dans clean()
        pid = str(self.data.get("prestataire") or self.initial.get("prestataire") or "")
        formules = Formule.objects.select_related("service").order_by("service__nom", "ordre", "pk")
        self.fields["formule"].queryset = formules.filter(prestataire_id=pid) if pid.isdigit() else formules
        self.fields["formule"].label_from_instance = (
            lambda f: f"{f.service.nom} · {f.nom} — {f.prix:.0f} DT ({f.get_unite_display().lower()})")
        cr = self.fields["creneau"]
        cr.choices = [("", "Toute la durée de l'événement")] + list(CRENEAUX_RESERVATION)
        cr.label = "Créneau"
        cr.help_text = "Le prestataire doit être libre sur ce créneau, le jour de l'événement."
        self.fields["montant"].required = False          # calculé si une formule est choisie

    def clean(self):
        cd = super().clean()
        f, p, s = cd.get("formule"), cd.get("prestataire"), cd.get("service")
        if f is not None:
            if (p and f.prestataire_id != p.pk) or (s and f.service_id != s.pk):
                self.add_error("formule", "Cette formule n'appartient pas à ce prestataire pour ce service.")
            else:
                qte = 1 if f.unite == Formule.Unite.FORFAIT else (cd.get("quantite") or 1)
                cd["montant"] = (f.prix * qte).quantize(Decimal("0.01"))
        elif cd.get("montant") is None and "montant" not in self.errors:
            self.add_error("montant", "Indiquez un montant, ou choisissez une formule.")
        return cd


class PrestataireForm(forms.ModelForm):
    """Ajout / modification d'un prestataire (US 4.1, 4.6)."""

    class Meta:
        model = Prestataire
        fields = ("nom", "photo", "telephone", "email", "services")
        widgets = {"services": forms.CheckboxSelectMultiple,
                   "photo": forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"})}
        labels = {"nom": "Nom", "photo": "Photo ou logo", "telephone": "Téléphone", "email": "E-mail",
                  "services": "Services proposés"}
        error_messages = {"services": {"required": "Choisissez au moins un service."}}
        help_texts = {"nom": "Nom commercial affiché sur les cartes.",
                      "photo": "Facultatif. JPG, PNG ou WebP, 3 Mo maximum. Sans photo, les initiales s'affichent.",
                      "telephone": "8 chiffres, ex. 22 123 456",
                      "email": "Adresse unique : deux prestataires ne peuvent pas partager le même e-mail.",
                      "services": "Cochez au moins un service proposé."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True          # obligatoire côté formulaire (sans migration)
        if "services" in self.fields:                 # absent dans l'admin (inline des services)
            self.fields["services"].required = True
        # Téléphone : obligatoire, format tunisien (vérifié dans clean_telephone ; aussi dans l'admin Django).
        tel = self.fields["telephone"]
        tel.required = True
        tel.error_messages["required"] = telephone.MSG_LONGUEUR
        tel.widget.input_type = "tel"
        tel.widget.attrs.update({"inputmode": "numeric", "autocomplete": "tel", "placeholder": "22 123 456",
                                 "maxlength": telephone.LONGUEUR_MAX_SAISIE, "pattern": telephone.PATTERN_HTML,
                                 "title": "8 chiffres, ex. 22 123 456", "data-pr-tel": ""})

    def clean_telephone(self):
        """Format tunisien, enregistré « 22 123 456 », unique parmi les prestataires (US 4.1.3)."""
        numero = telephone.normaliser(self.cleaned_data.get("telephone", ""))
        autres = Prestataire.objects.exclude(telephone="")
        if self.instance.pk:
            autres = autres.exclude(pk=self.instance.pk)
        # Comparaison sur les 8 chiffres : les anciens numéros saisis sans format sont aussi détectés.
        cle = telephone.cle(numero)
        if any(telephone.cle(t) == cle for t in autres.values_list("telephone", flat=True)):
            raise forms.ValidationError(telephone.MSG_DOUBLON, code="doublon")
        return numero

    def clean_services(self):
        """3 services maximum ; un service qui a une réservation future ne peut pas être retiré."""
        services = self.cleaned_data.get("services")
        if services is None:
            return services
        if len(services) > SERVICES_MAX:
            raise forms.ValidationError(f"{SERVICES_MAX} services maximum.")
        if self.instance.pk:
            gardes = {s.pk for s in services}
            for offre in self.instance.offres.select_related("service"):
                if offre.service_id not in gardes and not offre.peut_etre_supprime:
                    raise forms.ValidationError(
                        f"« {offre.service.nom} » a une réservation à venir : il ne peut pas être retiré "
                        "(désactivez-le depuis « Mes services »).")
        return services

    def clean_photo(self):
        """Nouvelle photo : format courant et 3 Mo maximum (Pillow vérifie déjà que c'est une image)."""
        photo = self.cleaned_data.get("photo")
        if isinstance(photo, UploadedFile):
            if photo.name.rsplit(".", 1)[-1].lower() not in PHOTO_EXTENSIONS:
                raise forms.ValidationError("Format non accepté : choisissez une image JPG, PNG ou WebP.")
            if photo.size > PHOTO_TAILLE_MAX:
                raise forms.ValidationError("Image trop lourde : 3 Mo maximum.")
        return photo

    def clean_email(self):
        """E-mail unique sans tenir compte des majuscules (US 4.1.3). Un e-mail vide n'est jamais un doublon."""
        email = (self.cleaned_data.get("email") or "").strip().lower()
        if not email:
            return email
        doublons = Prestataire.objects.filter(email__iexact=email)
        if self.instance.pk:
            doublons = doublons.exclude(pk=self.instance.pk)
        if doublons.exists():
            raise forms.ValidationError("Un prestataire utilise déjà cette adresse e-mail.")
        return email


class FichePrestataireForm(PrestataireForm):
    """Fiche remplie par le prestataire lui-même : à l'inscription, dans « Ma fiche » et « Créer ma fiche ».

    Mêmes validations que le formulaire de l'agence (nom, au moins un service, téléphone obligatoire et
    unique, photo) ; seul l'e-mail est facultatif : vide, il reprend celui du compte (``email_par_defaut``).
    Le compte, le créateur et le statut de validation sont fixés par la vue, jamais saisis ici.
    """
    email_par_defaut = ""   # renseigné par la vue avant la validation

    def __init__(self, *args, email_par_defaut="", **kwargs):
        super().__init__(*args, **kwargs)
        self.email_par_defaut = email_par_defaut
        self.fields["email"].required = False
        self.fields["nom"].label = "Nom de l'entreprise"
        self.fields["telephone"].label = "Téléphone professionnel"
        self.fields["email"].label = "E-mail professionnel"
        self.fields["email"].help_text = "Facultatif : sans e-mail, celui de votre compte est utilisé."
        self.fields["nom"].help_text = "Nom commercial affiché aux organisateurs."

    def clean_email(self):
        if not (self.cleaned_data.get("email") or "").strip():
            self.cleaned_data["email"] = self.email_par_defaut or ""
        return super().clean_email()


class PrestataireAdminForm(PrestataireForm):
    """Même validation dans l'admin, mais avec le widget filter_horizontal de l'admin."""

    class Meta(PrestataireForm.Meta):
        fields = "__all__"
        widgets = {}


class RefusPrestataireForm(forms.Form):
    """Refus d'un prestataire en attente : le motif est obligatoire (il est montré à l'organisateur)."""
    motif = forms.CharField(label="Motif du refus", max_length=1000, strip=True,
                            widget=forms.Textarea(attrs={"rows": 3}),
                            error_messages={"required": "Indiquez le motif du refus."})

class InvitationPrestataireForm(forms.Form):
    """« Inviter le prestataire » : l'e-mail du futur compte (pré-rempli avec celui de la fiche) et, en option,
    le nom du contact. Une adresse déjà utilisée par un compte est refusée : on ne rattache jamais une fiche
    à un compte existant par ce chemin."""
    email = forms.EmailField(label="E-mail du compte", max_length=254,
                             help_text="Le lien d'activation sera envoyé à cette adresse.")
    first_name = forms.CharField(label="Prénom du contact", max_length=150, required=False)
    last_name = forms.CharField(label="Nom du contact", max_length=150, required=False)

    def clean_email(self):
        from utilisateurs.forms import MSG_EMAIL_PRIS, email_deja_utilise   # import tardif

        email = self.cleaned_data["email"].strip().lower()
        if email_deja_utilise(email):
            raise forms.ValidationError(MSG_EMAIL_PRIS + " Une fiche ne peut être rattachée qu'à un nouveau compte.")
        return email


# ---- Espace du prestataire ----
class OffreForm(forms.ModelForm):
    """« + Ajouter un service » : un service du catalogue (pas deux fois le même, 3 au maximum)."""

    class Meta:
        model = PrestataireService
        fields = ("service", "description")
        labels = {"service": "Service", "description": "Description courte"}
        widgets = {"description": forms.TextInput(attrs={"placeholder": "Ex. Buffet méditerranéen, 50 à 300 couverts",
                                                         "maxlength": 160})}
        help_texts = {"description": "Facultatif, 160 caractères maximum. Visible par les organisateurs."}

    def __init__(self, *args, prestataire=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.prestataire = prestataire
        if prestataire is not None and not self.instance.pk:
            deja = prestataire.offres.values_list("service_id", flat=True)
            self.fields["service"].queryset = Service.objects.exclude(pk__in=list(deja))
        if self.instance.pk:            # modification : seule la description change
            self.fields.pop("service")


class TarifForm(forms.ModelForm):
    """« Mes tarifs » : prix de base (> 0), unité, majoration week-end (0 à 50 %)."""

    class Meta:
        model = Tarif
        fields = ("prix_base", "unite", "majoration_weekend")
        labels = {"prix_base": "Prix de base (DT)", "unite": "Unité", "majoration_weekend": "Majoration week-end"}
        widgets = {
            "prix_base": forms.NumberInput(attrs={"min": "0.01", "step": "0.01", "inputmode": "decimal",
                                                  "data-pr-prix": ""}),
            "unite": forms.RadioSelect(attrs={"data-pr-unite": ""}),
            "majoration_weekend": forms.NumberInput(attrs={"type": "range", "min": "0", "max": "50", "step": "5",
                                                           "data-pr-majoration": ""}),
        }


class AvisForm(forms.ModelForm):
    """« La lettre » : trois critères notés de 1 à 5 et un commentaire."""
    NOTES = [(i, str(i)) for i in range(1, 6)]

    class Meta:
        model = Avis
        fields = ("note_qualite", "note_ponctualite", "note_elegance", "commentaire")
        widgets = {"commentaire": forms.Textarea(attrs={"rows": 4, "maxlength": 1500,
                                                        "placeholder": "Quelques mots sur la prestation…"})}

    def __init__(self, *args, reservation=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.reservation = reservation
        for nom in ("note_qualite", "note_ponctualite", "note_elegance"):
            champ = self.fields[nom]
            self.fields[nom] = forms.TypedChoiceField(label=champ.label.capitalize(), choices=self.NOTES, coerce=int,
                                                      widget=forms.RadioSelect,
                                                      error_messages={"required": "Choisissez une note de 1 à 5."})
        self.fields["commentaire"].label = "Commentaire"
