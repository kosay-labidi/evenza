import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models, transaction
from django.db.models.functions import Lower
from django.db.models.signals import post_delete, pre_save
from django.dispatch import receiver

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
        # Métiers de l'agence (Tâche 16) : rôles internes attribués uniquement par un administrateur,
        # jamais proposés à l'inscription publique.
        AGENT_ACCUEIL = "AGENT_ACCUEIL", "Agent d'accueil"
        LOGISTIQUE = "LOGISTIQUE", "Responsable logistique"
        COMMERCIAL = "COMMERCIAL", "Chargé de clientèle"
        COMPTABLE = "COMPTABLE", "Comptable"

    role = models.CharField(max_length=15, choices=Role.choices, default=Role.PARTICIPANT)
    telephone = models.CharField("téléphone", max_length=20, blank=True)
    photo = models.ImageField("photo de profil", upload_to=chemin_photo, blank=True, validators=[valider_photo])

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

    # Métiers de l'agence (Tâche 16) : rôles distincts et non cumulables.
    @property
    def est_agent_accueil(self):
        return self.role == self.Role.AGENT_ACCUEIL

    @property
    def est_logistique(self):
        return self.role == self.Role.LOGISTIQUE

    @property
    def est_commercial(self):
        return self.role == self.Role.COMMERCIAL

    @property
    def est_comptable(self):
        return self.role == self.Role.COMPTABLE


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
