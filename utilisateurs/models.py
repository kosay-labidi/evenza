import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models, transaction
from django.db.models.functions import Lower
from django.db.models.signals import post_delete, pre_save
from django.dispatch import receiver
from django.utils import timezone

from .validateurs import valider_photo


def chemin_photo(instance, nom_fichier):
    """media/utilisateurs/<uuid>.<ext> : nom imprévisible, sans le nom d'origine du fichier."""
    extension = nom_fichier.rsplit(".", 1)[-1].lower() if "." in nom_fichier else "jpg"
    return f"utilisateurs/{uuid.uuid4().hex}.{extension}"


class Utilisateur(AbstractUser):
    """Acteur du système. Le rôle remplace la généralisation du diagramme de classes."""

    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Administrateur"
        ORGANISATEUR = "ORGANISATEUR", "Organisateur"
        PARTICIPANT = "PARTICIPANT", "Participant"
        PRESTATAIRE = "PRESTATAIRE", "Prestataire"
        CLIENT = "CLIENT", "Client"

    role = models.CharField(max_length=15, choices=Role.choices, default=Role.PARTICIPANT)
    telephone = models.CharField("téléphone", max_length=20, blank=True)
    photo = models.ImageField("photo de profil", upload_to=chemin_photo, blank=True, validators=[valider_photo])
    # Tâche 17 : double authentification par code à 6 chiffres envoyé par e-mail (voir utilisateurs.double_auth)
    double_auth_active = models.BooleanField("double authentification", default=False)
    # Tâche 25 : cycle de vie (utilisateurs.cycle_vie). Préavis d'inactivité : remis à vide à chaque connexion.
    preavis_inactivite_le = models.DateTimeField("préavis d'inactivité envoyé le", null=True, blank=True)
    invitation_envoyee_le = models.DateTimeField("dernière invitation envoyée le", null=True, blank=True)

    class Meta:
        verbose_name = "utilisateur"
        ordering = ["username"]
        constraints = [
            # Unicité de l'e-mail SANS tenir compte de la casse, garantie par la base (y compris entre deux
            # requêtes simultanées). Les e-mails vides restent permis (anciens comptes sans adresse).
            models.UniqueConstraint(
                Lower("email"), condition=~models.Q(email=""), name="utilisateur_email_unique_insensible_casse",
                violation_error_message="Un compte utilise déjà cette adresse e-mail.",
            ),
        ]

    def __str__(self):
        return self.get_full_name() or self.username

    @property
    def initiales(self):
        """Affichées à la place de la photo quand il n'y en a pas."""
        if self.first_name:
            return (self.first_name[:1] + self.last_name[:1]).upper()
        return self.username[:1].upper()

    # ---- Rôles : source unique de vérité (réutilisée par core.permissions, les mixins et les templates) ----
    # Hiérarchie : Administrateur ⊇ Organisateur. Les trois autres rôles sont distincts et non cumulables.
    @property
    def est_anonymise(self):
        """Affichage : « Utilisateur supprimé » (règle dans securite.est_anonymise)."""
        from .securite import est_anonymise
        return est_anonymise(self)

    @property
    def est_admin(self):
        return self.is_superuser or self.role == self.Role.ADMIN

    @property
    def est_organisateur(self):
        return self.est_admin or self.role == self.Role.ORGANISATEUR

    @property
    def est_client(self):
        return self.role == self.Role.CLIENT

    @property
    def est_participant(self):
        return self.role == self.Role.PARTICIPANT

    @property
    def est_prestataire(self):
        return self.role == self.Role.PRESTATAIRE


# ---- Fichiers de photo : on supprime l'ancien fichier quand la photo est remplacée, retirée ou le compte supprimé.
def _supprimer_fichier_apres_commit(fichier):
    if fichier and fichier.name:
        stockage, nom = fichier.storage, fichier.name
        transaction.on_commit(lambda: stockage.delete(nom))


@receiver(pre_save, sender=Utilisateur)
def photo_remplacee(sender, instance, **kwargs):
    if not instance.pk:
        return
    ancienne = sender.objects.filter(pk=instance.pk).values_list("photo", flat=True).first()
    if ancienne and ancienne != instance.photo.name:
        _supprimer_fichier_apres_commit(sender._meta.get_field("photo").attr_class(instance, sender._meta.get_field("photo"), ancienne))


@receiver(post_delete, sender=Utilisateur)
def photo_compte_supprime(sender, instance, **kwargs):
    _supprimer_fichier_apres_commit(instance.photo)


class JournalAction(models.Model):
    """Journal des actions sur les comptes (lecture seule : ni vue de modification ni vue de suppression).

    Les libellés de l'acteur et de la cible sont copiés au moment de l'action : l'historique reste lisible après
    la suppression ou l'anonymisation d'un compte (les clés étrangères passent alors à NULL).
    ``details`` ne contient JAMAIS de mot de passe, de jeton ni de donnée sensible (voir journal.journaliser).
    """

    class Action(models.TextChoices):
        CREATION = "CREATION", "Création"
        INVITATION = "INVITATION", "Invitation envoyée"
        INVITATION_RENVOYEE = "INVITATION_RENVOYEE", "Invitation renvoyée"
        MODIFICATION = "MODIFICATION", "Modification"
        CHANGEMENT_ROLE = "CHANGEMENT_ROLE", "Changement de rôle"
        DESACTIVATION = "DESACTIVATION", "Désactivation"
        REACTIVATION = "REACTIVATION", "Réactivation"
        SUPPRESSION = "SUPPRESSION", "Suppression"
        LIEN_REINITIALISATION = "LIEN_REINITIALISATION", "Lien de réinitialisation envoyé"
        MOT_DE_PASSE_MODIFIE = "MOT_DE_PASSE_MODIFIE", "Mot de passe modifié"
        CONNEXION_BLOQUEE = "CONNEXION_BLOQUEE", "Connexion bloquée"
        ANONYMISATION = "ANONYMISATION", "Anonymisation"
        # Clés d'accès WebAuthn (Tâche 16) : details ne contient que le nom de l'appareil.
        CLE_AJOUTEE = "CLE_AJOUTEE", "Clé d'accès ajoutée"
        CLE_RETIREE = "CLE_RETIREE", "Clé d'accès retirée"
        CLES_REVOQUEES = "CLES_REVOQUEES", "Clés d'accès révoquées"
        CONNEXION_CLE = "CONNEXION_CLE", "Connexion par clé d'accès"
        # Tâche 17 : fonctionnalités de compte. details ne contient jamais de code, de jeton ni de mot de passe.
        DOUBLE_AUTH_ACTIVEE = "DOUBLE_AUTH_ACTIVEE", "Double authentification activée"
        DOUBLE_AUTH_DESACTIVEE = "DOUBLE_AUTH_DESACTIVEE", "Double authentification désactivée"
        CODE_ECHOUE = "CODE_ECHOUE", "Code de vérification incorrect"
        SESSION_FERMEE = "SESSION_FERMEE", "Session fermée"
        SESSIONS_FERMEES = "SESSIONS_FERMEES", "Sessions fermées"
        CONNEXION_LIEN = "CONNEXION_LIEN", "Connexion par lien e-mail"
        EXPORT_DONNEES = "EXPORT_DONNEES", "Export des données"
        GOOGLE_ASSOCIE = "GOOGLE_ASSOCIE", "Compte Google associé"
        GOOGLE_DISSOCIE = "GOOGLE_DISSOCIE", "Compte Google dissocié"
        CONNEXION_GOOGLE = "CONNEXION_GOOGLE", "Connexion avec Google"
        CARTE_VERIFIEE = "CARTE_VERIFIEE", "Carte de membre vérifiée"        # Tâche 19
        # Tâche 22 : droits fins. details : codes, rôles, date de fin et motif seulement.
        DROITS_ROLE_MODIFIES = "DROITS_ROLE_MODIFIES", "Droits des rôles modifiés"
        DROIT_ACCORDE = "DROIT_ACCORDE", "Droit accordé"
        DROIT_RETIRE = "DROIT_RETIRE", "Droit retiré"
        DROITS_REINITIALISES = "DROITS_REINITIALISES", "Droits des rôles rétablis"
        # Tâche 23 : récapitulatifs (une entrée par compte est écrite en plus, avec les actions existantes)
        ACTION_GROUPEE = "ACTION_GROUPEE", "Action groupée"
        EXPORT_UTILISATEURS = "EXPORT_UTILISATEURS", "Export de la liste des comptes"
        IMPORT_COMPTES = "IMPORT_COMPTES", "Import de comptes"
        PREAVIS_INACTIVITE = "PREAVIS_INACTIVITE", "Préavis d'inactivité envoyé"           # Tâche 25
        DOCUMENT_PUBLIE = "DOCUMENT_PUBLIE", "Document légal publié"                       # Tâche 26
        CONSULTATION_DEBUT = "CONSULTATION_DEBUT", "« Voir en tant que » commencé"         # Tâche 27
        CONSULTATION_FIN = "CONSULTATION_FIN", "« Voir en tant que » terminé"              # Tâche 27

    date = models.DateTimeField(auto_now_add=True, db_index=True)
    acteur = models.ForeignKey(Utilisateur, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="actions_effectuees")
    acteur_libelle = models.CharField("acteur (au moment de l'action)", max_length=160, blank=True)
    cible = models.ForeignKey(Utilisateur, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name="journal")
    cible_libelle = models.CharField("compte concerné (au moment de l'action)", max_length=160, blank=True)
    action = models.CharField(max_length=25, choices=Action.choices)
    details = models.JSONField("détails", default=dict, blank=True)

    class Meta:
        verbose_name = "action du journal"
        verbose_name_plural = "journal des actions"
        ordering = ["-date", "-pk"]

    def __str__(self):
        return f"{self.get_action_display()} · {self.cible_libelle}"


class CleAcces(models.Model):
    """Clé d'accès WebAuthn (Face ID, Touch ID, empreinte, Windows Hello).

    Aucune donnée biométrique : la vérification biométrique a lieu sur l'appareil, le serveur ne garde que
    la clé PUBLIQUE et l'identifiant de la clé. ``compteur`` (signCount) sert à détecter une clé clonée.
    """
    utilisateur = models.ForeignKey(Utilisateur, on_delete=models.CASCADE, related_name="cles_acces")
    credential_id = models.BinaryField("identifiant de la clé", unique=True)
    cle_publique = models.BinaryField("clé publique")
    compteur = models.PositiveBigIntegerField("compteur de signatures", default=0)
    nom_appareil = models.CharField("nom de l'appareil", max_length=60)
    transports = models.JSONField("transports", default=list, blank=True)
    date_creation = models.DateTimeField("ajoutée le", auto_now_add=True)
    derniere_utilisation = models.DateTimeField("dernière utilisation", null=True, blank=True)

    class Meta:
        verbose_name = "clé d'accès"
        verbose_name_plural = "clés d'accès"
        ordering = ["-date_creation", "-pk"]

    def __str__(self):
        return f"{self.nom_appareil} · {self.utilisateur}"


# ======================================================================= Tâche 17 : fonctionnalités de compte
class CodeVerification(models.Model):
    """Code à 6 chiffres envoyé par e-mail (double authentification). Seul son HACHÉ est stocké.
    Valable 10 minutes, à usage unique, 5 essais au maximum (règles : utilisateurs.double_auth)."""

    class Objet(models.TextChoices):
        CONNEXION = "CONNEXION", "Connexion"
        ACTIVATION = "ACTIVATION", "Activation de la double authentification"

    utilisateur = models.ForeignKey(Utilisateur, on_delete=models.CASCADE, related_name="codes_verification")
    objet = models.CharField(max_length=12, choices=Objet.choices)
    code_hache = models.CharField(max_length=64)
    date_creation = models.DateTimeField(auto_now_add=True)
    expire_le = models.DateTimeField()
    essais = models.PositiveSmallIntegerField(default=0)
    utilise = models.BooleanField(default=False)

    class Meta:
        verbose_name = "code de vérification"
        verbose_name_plural = "codes de vérification"
        ordering = ["-date_creation", "-pk"]

    def __str__(self):
        return f"{self.get_objet_display()} · {self.utilisateur}"


class SessionActive(models.Model):
    """Une session de connexion ouverte (« Sessions actives » de l'onglet Sécurité).
    Aucune adresse IP complète : seulement son début (``ip_masquee``)."""

    class Methode(models.TextChoices):
        MOT_DE_PASSE = "MOT_DE_PASSE", "Mot de passe"
        DOUBLE_AUTH = "DOUBLE_AUTH", "Mot de passe et code"
        FACE_ID = "FACE_ID", "Face ID"
        LIEN = "LIEN", "Lien magique"
        GOOGLE = "GOOGLE", "Google"
        GOOGLE_CODE = "GOOGLE_CODE", "Google et code"
        INCONNUE = "INCONNUE", "Méthode inconnue"

    utilisateur = models.ForeignKey(Utilisateur, on_delete=models.CASCADE, related_name="sessions_actives")
    cle_session = models.CharField("clé de session", max_length=40, unique=True)
    appareil = models.CharField(max_length=80, blank=True)
    ip_masquee = models.CharField("adresse IP (début)", max_length=45, blank=True)
    methode = models.CharField(max_length=12, choices=Methode.choices, default=Methode.INCONNUE)
    date_connexion = models.DateTimeField(auto_now_add=True)
    derniere_activite = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "session active"
        verbose_name_plural = "sessions actives"
        ordering = ["-derniere_activite", "-pk"]

    def __str__(self):
        return f"{self.appareil or 'Appareil inconnu'} · {self.utilisateur}"


class LienConnexion(models.Model):
    """Lien magique de connexion : seul le HACHÉ du jeton est stocké. Valable 15 minutes, à usage unique
    (règles : utilisateurs.lien_magique)."""
    utilisateur = models.ForeignKey(Utilisateur, on_delete=models.CASCADE, related_name="liens_connexion")
    jeton_hache = models.CharField(max_length=64, unique=True)
    date_creation = models.DateTimeField(auto_now_add=True)
    expire_le = models.DateTimeField()
    utilise_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "lien de connexion"
        verbose_name_plural = "liens de connexion"
        ordering = ["-date_creation", "-pk"]

    def __str__(self):
        return f"Lien de connexion · {self.utilisateur}"



# ======================================================================= Tâche 22 : droits fins (RBAC dynamique)
# Le catalogue des droits est déclaré dans le code (utilisateurs.droits.CATALOGUE) ; ces tables ne gardent que les
# décisions de l'administrateur. Le nom « Permission » est évité (déjà pris par django.contrib.auth).
class DroitRole(models.Model):
    """Cellule de la matrice rôles × droits modifiée par un administrateur. Absence de ligne : valeur par défaut du
    catalogue (la table peut rester vide)."""
    role = models.CharField("rôle", max_length=15, choices=Utilisateur.Role.choices)
    code = models.CharField("droit", max_length=60)
    accorde = models.BooleanField("accordé")
    modifie_par = models.ForeignKey(Utilisateur, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+", verbose_name="modifié par")
    modifie_le = models.DateTimeField("modifié le", auto_now=True)

    class Meta:
        verbose_name = "droit d'un rôle"
        verbose_name_plural = "droits des rôles"
        ordering = ["role", "code"]
        constraints = [models.UniqueConstraint(fields=["role", "code"], name="droit_role_unique")]

    def __str__(self):
        return f"{self.get_role_display()} · {self.code} : {'oui' if self.accorde else 'non'}"


class DroitAccorde(models.Model):
    """Droit accordé à un compte précis, éventuellement temporaire. Actif si non retiré, commencé, et sans date de fin
    ou avec une date de fin dans le futur : l'expiration est calculée à la lecture (aucune tâche planifiée).
    Jamais supprimé : un retrait remplit ``revoque_le`` et ``revoque_par``."""
    utilisateur = models.ForeignKey(Utilisateur, on_delete=models.CASCADE, related_name="droits_accordes")
    code = models.CharField("droit", max_length=60)
    accorde_par = models.ForeignKey(Utilisateur, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+", verbose_name="accordé par")
    motif = models.CharField(max_length=200)
    date_debut = models.DateTimeField("début", default=timezone.now)
    date_fin = models.DateTimeField("fin", null=True, blank=True)
    revoque_le = models.DateTimeField("retiré le", null=True, blank=True)
    revoque_par = models.ForeignKey(Utilisateur, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+", verbose_name="retiré par")

    class Meta:
        verbose_name = "droit accordé"
        verbose_name_plural = "droits accordés"
        ordering = ["-date_debut", "-pk"]
        constraints = [models.UniqueConstraint(fields=["utilisateur", "code"], condition=models.Q(revoque_le__isnull=True),
                                               name="droit_accorde_un_seul_ouvert")]

    def __str__(self):
        return f"{self.code} · {self.utilisateur}"

    def est_actif(self, moment=None):
        moment = moment or timezone.now()
        return (self.revoque_le is None and self.date_debut <= moment
                and (self.date_fin is None or self.date_fin > moment))

    @property
    def libelle(self):
        """Libellé du droit dans le catalogue (le code s'il a disparu du catalogue)."""
        from .droits import CATALOGUE
        d = CATALOGUE.get(self.code)
        return d.libelle if d else self.code

    @property
    def etat(self):
        """« actif », « à venir », « expiré » ou « retiré » (affichage)."""
        moment = timezone.now()
        if self.revoque_le is not None:
            return "expiré" if (self.date_fin is not None and self.revoque_le >= self.date_fin
                                and self.revoque_par_id is None) else "retiré"
        if self.date_fin is not None and self.date_fin <= moment:
            return "expiré"
        return "à venir" if self.date_debut > moment else "actif"


# ======================================================================= Tâche 26 : documents légaux et consentements
class DocumentLegal(models.Model):
    """Conditions d'utilisation ou politique de confidentialité, versionnées. Une seule version EN VIGUEUR par type
    (contrainte conditionnelle). Une nouvelle version se publie depuis « Documents légaux » (journalisé)."""

    class Type(models.TextChoices):
        CGU = "CGU", "Conditions d'utilisation"
        CONFIDENTIALITE = "CONFIDENTIALITE", "Politique de confidentialité"

    type = models.CharField(max_length=16, choices=Type.choices)
    version = models.CharField(max_length=20)
    titre = models.CharField(max_length=160)
    contenu = models.TextField(help_text="Markdown simple : # titre, ## sous-titre, - liste, **gras**. HTML ignoré.")
    resume_changements = models.TextField("résumé des changements", blank=True)
    publie_le = models.DateTimeField("publié le", default=timezone.now)
    en_vigueur = models.BooleanField("en vigueur", default=False)
    publie_par = models.ForeignKey(Utilisateur, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="documents_publies")

    class Meta:
        verbose_name = "document légal"
        verbose_name_plural = "documents légaux"
        ordering = ["type", "-publie_le", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["type"], condition=models.Q(en_vigueur=True),
                                    name="document_legal_un_seul_en_vigueur"),
            models.UniqueConstraint(fields=["type", "version"], name="document_legal_version_unique"),
        ]

    def __str__(self):
        return f"{self.get_type_display()} {self.version}"


class Consentement(models.Model):
    """Acceptation d'une version d'un document : preuve, jamais modifiée ni supprimée (seule l'anonymisation du compte
    efface l'adresse IP, par une mise à jour en masse). Adresse IP tronquée (/24 ou /48) dès l'enregistrement."""

    class Methode(models.TextChoices):
        INSCRIPTION = "INSCRIPTION", "Inscription"
        INVITATION = "INVITATION", "Activation d'une invitation"
        GOOGLE = "GOOGLE", "Première connexion avec Google"
        MISE_A_JOUR = "MISE_A_JOUR", "Acceptation à la connexion"

    utilisateur = models.ForeignKey(Utilisateur, on_delete=models.CASCADE, related_name="consentements")
    document = models.ForeignKey(DocumentLegal, on_delete=models.PROTECT, related_name="consentements")
    accepte_le = models.DateTimeField("accepté le", default=timezone.now)
    adresse_ip = models.CharField("adresse IP (tronquée)", max_length=45, blank=True)
    methode = models.CharField("méthode", max_length=12, choices=Methode.choices)

    class Meta:
        verbose_name = "consentement"
        verbose_name_plural = "consentements"
        ordering = ["-accepte_le", "-pk"]
        constraints = [models.UniqueConstraint(fields=["utilisateur", "document"],
                                               name="consentement_unique_par_document")]

    def __str__(self):
        return f"{self.document} · {self.utilisateur}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("Un consentement ne se modifie pas : c'est une preuve.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Un consentement ne se supprime pas : c'est une preuve.")
