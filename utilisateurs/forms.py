from django import forms
from django.contrib.auth import forms as auth_forms
from django.core.exceptions import NON_FIELD_ERRORS, ValidationError

from .identifiants import generer_identifiant
from .models import Utilisateur
from .securite import motif_refus_changement
from .validateurs import valider_identifiant, valider_mdp_infos_personnelles, valider_nom, valider_telephone

MSG_EMAIL_PRIS = "Un compte utilise déjà cette adresse e-mail."
MSG_EMAIL_OBLIGATOIRE = "L'adresse e-mail est obligatoire."
MSG_EMAIL_INVALIDE = "Saisissez une adresse e-mail valide, ex. vous@exemple.tn."
MSG_CGU = "Vous devez accepter les conditions d'utilisation pour créer un compte."


def email_deja_utilise(email, sauf_pk=None):
    """Vrai si un autre compte utilise cette adresse (comparaison insensible à la casse)."""
    return Utilisateur.objects.filter(email__iexact=email).exclude(pk=sauf_pk).exists()


# ======================================================================= briques communes
class PhotoWidget(forms.ClearableFileInput):
    """Aperçu rond de la photo + choix du fichier + case « Supprimer la photo actuelle »."""
    template_name = "utilisateurs/widgets/photo.html"

    def __init__(self, attrs=None):
        super().__init__({"accept": "image/jpeg,image/png,image/webp", **(attrs or {})})


WIDGETS_PHOTO = {"photo": PhotoWidget}
class CoordonneesMixin:
    """Prénom, nom, e-mail et téléphone : mêmes validations dans tous les formulaires de comptes."""
    noms_obligatoires = False
    email_obligatoire = True

    def preparer_coordonnees(self):
        for champ, libelle in (("first_name", "Prénom"), ("last_name", "Nom")):
            if champ in self.fields:
                f = self.fields[champ]
                f.label, f.required = libelle, self.noms_obligatoires
                f.error_messages["required"] = f"Le {libelle.lower()} est obligatoire."
        if "telephone" in self.fields:
            self.fields["telephone"].label = "Téléphone"
            self.fields["telephone"].help_text = ""
        if "email" in self.fields:
            f = self.fields["email"]
            f.required = self.email_obligatoire
            f.error_messages.update({"required": MSG_EMAIL_OBLIGATOIRE, "invalid": MSG_EMAIL_INVALIDE})
        autocompletion = {"first_name": "given-name", "last_name": "family-name", "email": "email",
                          "telephone": "tel", "username": "username"}
        for champ, valeur in autocompletion.items():
            if champ in self.fields:
                self.fields[champ].widget.attrs.setdefault("autocomplete", valeur)

    def clean_first_name(self):
        return valider_nom(self.cleaned_data.get("first_name", ""), "Le prénom")

    def clean_last_name(self):
        return valider_nom(self.cleaned_data.get("last_name", ""), "Le nom")

    def clean_telephone(self):
        return valider_telephone(self.cleaned_data.get("telephone", ""))

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip()
        if email and email_deja_utilise(email, sauf_pk=self.instance.pk):   # garder sa propre adresse reste permis
            raise ValidationError(MSG_EMAIL_PRIS)
        return email

    def _post_clean(self):
        """La contrainte d'unicité en base (Lower(email)) est aussi vérifiée par Django à la validation ;
        portant sur une expression, son erreur arrive en « non-champ ». On la rattache au champ e-mail."""
        super()._post_clean()
        generales = self._errors.get(NON_FIELD_ERRORS) if self._errors else None
        if not generales or "email" not in self.fields or MSG_EMAIL_PRIS not in generales:
            return
        restantes = [e for e in generales.as_data() if MSG_EMAIL_PRIS not in e.messages]
        if restantes:
            self._errors[NON_FIELD_ERRORS] = self.error_class(restantes, error_class="nonfield")
        else:
            del self._errors[NON_FIELD_ERRORS]
        if "email" not in self._errors:
            self.add_error("email", MSG_EMAIL_PRIS)


class IdentifiantMixin:
    """« @ » interdit dans un NOUVEL identifiant. Un identifiant existant inchangé est conservé tel quel
    (aucun renommage automatique ; la connexion de ces comptes reste assurée par le backend)."""

    def clean_username(self):
        parent = getattr(super(), "clean_username", None)
        username = parent() if parent else self.cleaned_data["username"]
        if not self.instance.pk or "username" in self.changed_data:
            valider_identifiant(username)
        return username


class IdentifiantGenereMixin:
    """Tâche 20 : pas de champ « Identifiant » à la création ; il est généré (utilisateurs.identifiants). Un
    ``username`` envoyé de force en POST est ignoré (champ absent du formulaire). L'aperçu calculé ici sert aussi
    aux contrôles du mot de passe ; l'identifiant définitif est attribué à l'enregistrement
    (enregistrer_nouveau_compte), qui ajoute un numéro si besoin."""

    def clean(self):
        cleaned = super().clean()
        self.instance.username = generer_identifiant(cleaned.get("first_name", ""), cleaned.get("last_name", ""),
                                                     cleaned.get("email", ""))
        return cleaned


class MotDePasseCreationMixin:
    """Création de compte : règles Django de settings.py, PUIS « ne contient pas vos informations »."""

    def _post_clean(self):
        super()._post_clean()
        mdp = self.cleaned_data.get("password1")
        if not mdp or self.cleaned_data.get("set_usable_password") is False:
            return
        if not (self.has_error("password1") or self.has_error("password2")):
            try:
                valider_mdp_infos_personnelles(mdp, self.instance)
            except ValidationError as e:
                self.add_error("password2", e)


class MotDePasseNouveauMixin:
    """Changement / réinitialisation (champs new_password1 et new_password2 de Django)."""
    champ_mdp, champ_confirmation = "new_password1", "new_password2"

    def clean(self):
        cleaned = super().clean()
        mdp = cleaned.get(self.champ_mdp)
        if mdp and not self.has_error(self.champ_confirmation):
            try:
                valider_mdp_infos_personnelles(mdp, self.user)
            except ValidationError as e:
                self.add_error(self.champ_confirmation, e)
        return cleaned


# ======================================================================= inscription publique
# L'inscription publique crée des comptes Participant, Client ou Prestataire. Un prestataire remplit aussi
# sa fiche (prestataires.forms.FichePrestataireForm), créée dans la même transaction et soumise à la
# validation de l'agence. Les comptes Organisateur et Administrateur sont créés par un administrateur
# (UtilisateurCreationAdminForm, réservé à AdminRequiredMixin).
ROLES_INSCRIPTION_PUBLIQUE = (Utilisateur.Role.PARTICIPANT, Utilisateur.Role.CLIENT, Utilisateur.Role.PRESTATAIRE)
MSG_ROLE_RESERVE = ("Ce rôle n'est pas disponible à l'inscription. Les comptes organisateur et administrateur "
                    "sont créés par l'agence Évenza.")


class InscriptionCompteForm(CoordonneesMixin, IdentifiantGenereMixin, MotDePasseCreationMixin,
                            auth_forms.UserCreationForm):
    """Création de compte publique : Participant, Client ou Prestataire (contrôlé côté serveur)."""
    noms_obligatoires = True
    role = forms.ChoiceField(choices=[(r.value, r.label) for r in ROLES_INSCRIPTION_PUBLIQUE],
                             error_messages={"invalid_choice": MSG_ROLE_RESERVE})
    # Acceptation vérifiée côté serveur. Le texte des conditions n'est pas fourni par ce module :
    # une page dédiée reste à créer (voir le rapport).
    cgu = forms.BooleanField(required=True, label="J'accepte les conditions d'utilisation d'Évenza",
                             error_messages={"required": MSG_CGU})

    class Meta(auth_forms.UserCreationForm.Meta):
        model = Utilisateur
        fields = ("first_name", "last_name", "email", "telephone", "role", "photo")   # identifiant : généré
        widgets = WIDGETS_PHOTO

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.preparer_coordonnees()
        ph = {"email": "vous@exemple.tn", "telephone": "ex. 22 123 456",
              "first_name": "Sara", "last_name": "Ben Ali"}
        for k, v in ph.items():
            self.fields[k].widget.attrs["placeholder"] = v
        for k in ("first_name", "last_name", "email", "password1", "password2", "cgu"):
            self.fields[k].widget.attrs["required"] = True
        for k in ("password1", "password2"):
            self.fields[k].widget.attrs["autocomplete"] = "new-password"


# ======================================================================= profil
class ProfilForm(CoordonneesMixin, forms.ModelForm):
    """« Mon profil » : uniquement les coordonnées (ni rôle, ni identifiant, ni privilèges)."""
    noms_obligatoires = True

    class Meta:
        model = Utilisateur
        fields = ("photo", "first_name", "last_name", "email", "telephone")
        labels = {"first_name": "Prénom", "last_name": "Nom", "email": "Adresse e-mail", "photo": "Photo de profil"}
        widgets = WIDGETS_PHOTO

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.preparer_coordonnees()
        self.fields["email"].label = "Adresse e-mail"


class PhotoProfilForm(forms.ModelForm):
    """Bouton appareil photo de « Mon profil » : la photo SEULE (mêmes validations que ProfilForm : valider_photo)."""

    class Meta:
        model = Utilisateur
        fields = ("photo",)
        labels = {"photo": "Photo de profil"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["photo"].required = True
        self.fields["photo"].error_messages["required"] = "Choisissez une image."


class ChangementMotDePasseForm(MotDePasseNouveauMixin, auth_forms.PasswordChangeForm):
    """Ancien mot de passe + nouveau + confirmation (validateurs Django + informations personnelles)."""


class NouveauMotDePasseForm(MotDePasseNouveauMixin, auth_forms.SetPasswordForm):
    """Réinitialisation par lien e-mail. Tâche 26 : à l'activation d'une invitation, case « conditions » (non
    pré-cochée, ``required`` dans la page) ; voir NouveauMotDePasseView.form_valid."""
    consentement = forms.BooleanField(required=False, label="J'accepte les conditions d'utilisation et la politique "
                                                            "de confidentialité d'Évenza")

    def __init__(self, user, *args, activation=False, **kwargs):
        super().__init__(user, *args, **kwargs)
        self.activation = activation
        if not activation:
            del self.fields["consentement"]


# ======================================================================= gestion par l'administrateur
MSG_CREATION_PRESTATAIRE = "Pour créer un prestataire, ouvrez sa fiche et utilisez « Inviter le prestataire »."


def exclure_role_prestataire(champ):
    """Retire le rôle Prestataire d'un champ de création de compte (un POST forcé est refusé par la validation)."""
    champ.choices = [(v, l) for v, l in champ.choices if v != Utilisateur.Role.PRESTATAIRE]
    champ.help_text = MSG_CREATION_PRESTATAIRE
    champ.error_messages["invalid_choice"] = MSG_CREATION_PRESTATAIRE


# Tâche 21 : cartes radio de la page « Nouvel utilisateur » (présentation seulement : les rôles proposés restent ceux
# du champ, Prestataire exclu). Icône de templates/partials/icon.html et phrase courte.
CARTES_ROLES = {
    Utilisateur.Role.ADMIN: ("bouclier", "Supervise toute la plateforme"),
    Utilisateur.Role.ORGANISATEUR: ("evenements", "Gère ses événements"),
    Utilisateur.Role.PARTICIPANT: ("billet", "Réserve des billets"),
    Utilisateur.Role.CLIENT: ("document", "Confie son événement"),
}


class UtilisateurCreationAdminForm(CoordonneesMixin, IdentifiantGenereMixin, forms.ModelForm):
    """Ajout d'un compte par l'admin : identité (prénom et nom obligatoires : ils donnent l'identifiant), e-mail
    (obligatoire), téléphone et rôle. Ni photo (Tâche 21 : le membre l'ajoute lui-même dans « Mon profil » ; une photo
    envoyée de force est ignorée) ni mot de passe :
    le compte est créé avec un mot de passe inutilisable et son titulaire reçoit une invitation pour le choisir
    (utilisateurs.invitations). Un champ de mot de passe envoyé de force en POST est ignoré.
    Tous les rôles sauf Prestataire (un compte prestataire naît de sa fiche : inscription publique ou
    « Inviter le prestataire »). Le rôle ADMIN reste un rôle MÉTIER : il n'accorde ni is_staff ni is_superuser."""

    class Meta:
        model = Utilisateur
        fields = ("first_name", "last_name", "email", "telephone", "role")   # identifiant : généré ; pas de photo
        labels = {"email": "Adresse e-mail", "role": "Rôle"}
        widgets = {"role": forms.RadioSelect}

    noms_obligatoires = True

    def __init__(self, *args, acteur=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.preparer_coordonnees()
        exclure_role_prestataire(self.fields["role"])
        self.fields["role"].choices = [(v, l) for v, l in self.fields["role"].choices if v]   # pas de « --------- »
        if acteur is not None:
            # Tâche 22 : un rôle qui a reçu « utilisateurs.inviter » par délégation ne crée que des comptes Participant
            # ou Client (core.permissions.roles_creables) ; un rôle envoyé de force est refusé par la validation.
            from core.permissions import roles_creables
            permis = roles_creables(acteur)
            self.fields["role"].choices = [(v, l) for v, l in self.fields["role"].choices if v in permis]
            if Utilisateur.Role.PARTICIPANT not in permis and self.fields["role"].choices:
                self.fields["role"].initial = self.fields["role"].choices[0][0]

    def cartes_roles(self):
        """(valeur, libellé, icône, phrase) pour chaque rôle proposé par le champ (aucune règle recopiée)."""
        return [(v, l, *CARTES_ROLES.get(v, ("profil", ""))) for v, l in self.fields["role"].choices]

    def _post_clean(self):
        super()._post_clean()
        # après un envoi refusé, le focus va sur le premier champ en erreur (sans JavaScript : attribut autofocus)
        premier = next((nom for nom in self.fields if nom in self.errors), None)
        if premier:
            self.fields[premier].widget.attrs["autofocus"] = True


class UtilisateurAdminForm(CoordonneesMixin, forms.ModelForm):
    """Modification d'un compte par l'admin (le mot de passe se change via « Mot de passe oublié »).

    Le statut actif / désactivé n'est pas modifiable ici : il passe par les actions dédiées
    « Désactiver » / « Réactiver » (page de confirmation + garde-fous), que ce formulaire ne doit pas contourner.
    """

    class Meta:
        model = Utilisateur
        # identifiant : affiché en lecture seule par le gabarit, jamais modifiable (un « username » envoyé de force
        # est ignoré, le champ n'étant pas dans le formulaire)
        # Tâche 21 : plus d'envoi de photo par l'admin (un fichier envoyé de force est ignoré) ; seulement la case
        # « Retirer la photo actuelle », pour enlever une image inappropriée
        fields = ("first_name", "last_name", "email", "telephone", "role")
        labels = {"first_name": "Prénom", "last_name": "Nom", "email": "Adresse e-mail", "role": "Rôle"}

    retirer_photo = forms.BooleanField(label="Retirer la photo actuelle", required=False,
                                       help_text="Pour enlever une image inappropriée. Le membre peut en ajouter "
                                                 "une nouvelle depuis « Mon profil ».")

    def __init__(self, *args, acteur=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.acteur = acteur
        # un ancien compte sans e-mail peut rester ainsi ; une adresse existante ne peut pas être effacée
        self.email_obligatoire = bool(self.instance.email)
        self.preparer_coordonnees()
        if not self.instance.photo:
            del self.fields["retirer_photo"]                     # rien à retirer
        self.photo_retiree = False

    def save(self, commit=True):
        if self.cleaned_data.get("retirer_photo") and self.instance.photo:
            self.instance.photo = ""          # ancien fichier effacé après validation (signal pre_save du modèle)
            self.photo_retiree = True
        return super().save(commit=commit)

    def clean_role(self):
        role = self.cleaned_data["role"]
        motif = motif_refus_changement(self.acteur, self.instance, role=role)   # instance : valeurs d'avant
        if motif:
            raise ValidationError(motif)
        return role


# ======================================================================= « Supprimer mon compte »
class ConfirmationSuppressionCompteForm(forms.Form):
    """Le titulaire confirme la suppression de son compte en saisissant son mot de passe."""
    mot_de_passe = forms.CharField(label="Votre mot de passe", strip=False,
                                   widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
                                   error_messages={"required": "Saisissez votre mot de passe pour confirmer."})

    def __init__(self, *args, compte=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.compte = compte

    def clean_mot_de_passe(self):
        mdp = self.cleaned_data["mot_de_passe"]
        if not self.compte.check_password(mdp):
            raise ValidationError("Mot de passe incorrect.")
        return mdp


# ======================================================================= Tâche 22 : accorder un droit individuel
class AccordDroitForm(forms.Form):
    """« Accorder un droit » (fiche d'un compte). Les garde-fous (plafond, soi-même, droit sensible, 90 jours) sont
    revérifiés par utilisateurs.droits.motif_refus_accord au moment d'enregistrer."""
    code = forms.ChoiceField(label="Droit", widget=forms.RadioSelect)
    motif = forms.CharField(label="Motif", max_length=200,
                            help_text="Obligatoire. Visible dans l'historique du compte (200 caractères au plus).",
                            widget=forms.TextInput(attrs={"maxlength": 200,
                                                          "placeholder": "ex. Accueil des invités du gala"}))
    duree = forms.ChoiceField(label="Durée", required=False, widget=forms.RadioSelect)
    date_fin = forms.DateField(label="Jusqu'au (inclus)", required=False,
                               widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                               help_text="Facultative, sauf pour un droit sensible (90 jours au plus).")

    def __init__(self, *args, droits_proposes=(), **kwargs):
        from django.utils import timezone

        from .droits import DUREE_MAX_SENSIBLE, RACCOURCIS_DUREE, date_fin_max
        super().__init__(*args, **kwargs)
        self.droits_proposes = {d.code: d for d in droits_proposes}
        self.fields["code"].choices = [(d.code, d.libelle) for d in droits_proposes]
        self.fields["duree"].choices = ([("", "Date choisie")] +
                                        [(str(j), f"{j} jours") for j in RACCOURCIS_DUREE])
        self.fields["date_fin"].widget.attrs.update(min=timezone.localdate().isoformat(),
                                                    max=date_fin_max().isoformat())
        self.duree_max = DUREE_MAX_SENSIBLE

    def options_droits(self):
        """[(bouton radio, Droit)] : le gabarit affiche l'avertissement « sensible » sans rien décider."""
        return [(w, self.droits_proposes[w.data["value"]]) for w in self["code"]]

    def clean(self):
        from datetime import timedelta

        from django.utils import timezone

        from .droits import date_fin_max, fin_de_journee
        cleaned = super().clean()
        duree, jour = cleaned.get("duree"), cleaned.get("date_fin")
        if duree:
            jour = timezone.localdate() + timedelta(days=int(duree))
        d = self.droits_proposes.get(cleaned.get("code"))
        if jour is not None:
            if jour < timezone.localdate():
                self.add_error("date_fin", "La date de fin doit être aujourd'hui ou plus tard.")
            elif jour > date_fin_max():
                self.add_error("date_fin", f"La date de fin ne peut pas dépasser {self.duree_max} jours.")
        elif d is not None and d.sensible:
            self.add_error("date_fin", f"« {d.libelle} » est un droit sensible : choisissez une date de fin "
                                       f"({self.duree_max} jours au plus).")
        cleaned["fin"] = fin_de_journee(jour) if jour is not None else None
        return cleaned


# ======================================================================= Tâche 23 : import CSV
class ImportComptesForm(forms.Form):
    """Envoi du fichier d'import (contrôles de contenu : utilisateurs.actions_groupees.lire_fichier)."""
    fichier = forms.FileField(label="Fichier CSV", help_text="UTF-8, séparateur « ; » ou « , », 200 lignes et 1 Mo au plus.",
                              widget=forms.ClearableFileInput(attrs={"accept": ".csv,text/csv", "aria-labelledby": "l-fichier", "aria-describedby": "a-fichier"}))

    def clean_fichier(self):
        f = self.cleaned_data["fichier"]
        if not f.name.lower().endswith(".csv"):
            raise ValidationError("Choisissez un fichier .csv.")
        return f
