import uuid

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone


class Categorie(models.TextChoices):
    MOBILIER = "mobilier", "Mobilier"
    SON_LUMIERE = "son_lumiere", "Son & lumière"
    DECORATION = "decoration", "Décoration"
    ESPACE = "espace", "Espace"
    VEHICULE = "vehicule", "Véhicule"
    TECHNIQUE = "technique", "Matériel technique"


class Etat(models.TextChoices):
    BON = "bon", "Bon état"
    A_REPARER = "a_reparer", "À réparer"
    HORS_SERVICE = "hors_service", "Hors service"


class Ressource(models.Model):
    """Un type de matériel de l'inventaire (ex. : 200 chaises)."""

    nom = models.CharField("nom", max_length=120)
    categorie = models.CharField("catégorie", max_length=20, choices=Categorie.choices)
    quantite_totale = models.PositiveIntegerField(
        "quantité totale", validators=[MinValueValidator(1)]
    )
    etat = models.CharField("état", max_length=20, choices=Etat.choices, default=Etat.BON)
    photo = models.ImageField("photo", upload_to="ressources/%Y/%m/", blank=True)
    description = models.TextField("description", blank=True)
    seuil_revision = models.PositiveIntegerField(
        "réviser toutes les N sorties", null=True, blank=True, help_text="Vide = pas de suivi."
    )
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = "ressource"
        verbose_name_plural = "ressources"

    def __str__(self):
        return self.nom

    def get_absolute_url(self):
        return reverse("ressources:detail", args=[self.pk])

    # ---- statut affiché dans la liste (Disponible / Affecté / Maintenance)
    @property
    def statut(self):
        if self.etat != Etat.BON:
            return "Maintenance"
        nb = getattr(self, "nb_affectations_actives", None)
        if nb is None:
            nb = (
                self.affectations.filter(evenement__date_fin__gte=timezone.now())
                .exclude(evenement__statut="ANNULE")
                .count()
            )
        return "Affecté" if nb else "Disponible"

    # ---- maintenance préventive basée sur l'usage
    @property
    def sorties_depuis_revision(self):
        """Nombre de lots revenus depuis la dernière révision."""
        retours = self.affectations.filter(retourne_le__isnull=False)
        derniere = self.revisions.order_by("-faite_le").first()
        if derniere:
            retours = retours.filter(retourne_le__gt=derniere.faite_le)
        return retours.count()

    @property
    def revision_requise(self):
        return bool(self.seuil_revision) and self.sorties_depuis_revision >= self.seuil_revision

    @property
    def revision_proche(self):
        """Il ne reste qu'une sortie avant la révision."""
        return bool(self.seuil_revision) and self.sorties_depuis_revision == self.seuil_revision - 1

    def save(self, *args, **kwargs):
        # seuil atteint : la ressource passe « à réparer », ce qui bloque son affectation
        if self.pk and not kwargs.get("update_fields") and self.etat == Etat.BON and self.revision_requise:
            self.etat = Etat.A_REPARER
        super().save(*args, **kwargs)

    # ---- stock physique (QR code des lots et inventaire)
    @property
    def quantite_en_sortie(self):
        """Unités scannées à la sortie et pas encore scannées au retour."""
        qs = self.affectations.filter(sorti_le__isnull=False, retourne_le__isnull=True)
        return qs.aggregate(total=Sum("quantite"))["total"] or 0

    @property
    def stock_theorique(self):
        """Ce qu'on doit trouver dans le dépôt : stock total moins ce qui est sorti."""
        return self.quantite_totale - self.quantite_en_sortie

    # ---- logique métier : disponibilité sur une période
    def quantite_affectee(self, debut, fin, exclude_pk=None):
        """Somme des quantités déjà affectées à des événements qui chevauchent [debut, fin]."""
        qs = self.affectations.filter(
            evenement__date_debut__lt=fin, evenement__date_fin__gt=debut
        ).exclude(evenement__statut="ANNULE")
        if exclude_pk:
            qs = qs.exclude(pk=exclude_pk)
        return qs.aggregate(total=Sum("quantite"))["total"] or 0

    def quantite_disponible(self, debut, fin, exclude_pk=None):
        return self.quantite_totale - self.quantite_affectee(debut, fin, exclude_pk)

    def pic_affectation(self):
        """Quantité maximale affectée en même temps (utile avant de baisser la quantité totale)."""
        affs = list(self.affectations.exclude(evenement__statut="ANNULE").select_related("evenement"))
        pic = 0
        for a in affs:
            instant = a.evenement.date_debut
            total = sum(
                b.quantite
                for b in affs
                if b.evenement.date_debut <= instant < b.evenement.date_fin
            )
            pic = max(pic, total)
        return pic


class AffectationRessource(models.Model):
    """Attribution d'une quantité de ressource à un événement (classe du diagramme de classes)."""

    ressource = models.ForeignKey(
        Ressource, on_delete=models.PROTECT, related_name="affectations"
    )
    evenement = models.ForeignKey(
        "evenements.Evenement",
        on_delete=models.CASCADE,
        related_name="affectations_ressources",
    )
    quantite = models.PositiveIntegerField("quantité", validators=[MinValueValidator(1)])
    cree_le = models.DateTimeField(auto_now_add=True)

    # ---- QR code du lot : sortie et retour
    code_qr = models.UUIDField("code QR", default=uuid.uuid4, unique=True, editable=False)
    sorti_le = models.DateTimeField("sorti le", null=True, blank=True)
    retourne_le = models.DateTimeField("retourné le", null=True, blank=True)
    quantite_retournee = models.PositiveIntegerField("quantité retournée", null=True, blank=True)

    class Meta:
        ordering = ["evenement__date_debut"]
        constraints = [
            models.UniqueConstraint(
                fields=["ressource", "evenement"], name="affectation_unique_par_evenement"
            )
        ]

    def __str__(self):
        return f"{self.quantite} × {self.ressource} → {self.evenement}"

    @property
    def statut_lot(self):
        if self.retourne_le:
            return "Retourné"
        if self.sorti_le:
            return "Sorti"
        return "Au dépôt"

    @property
    def manquants(self):
        if self.quantite_retournee is None:
            return 0
        return self.quantite - self.quantite_retournee
Affectation = AffectationRessource


class MotifEcart(models.TextChoices):
    PERTE = "perte", "Perte"
    CASSE = "casse", "Casse"
    VOL = "vol", "Vol"
    ERREUR = "erreur", "Erreur de saisie"
    RETROUVE = "retrouve", "Matériel retrouvé / non enregistré"
    AUTRE = "autre", "Autre"


class Inventaire(models.Model):
    """Un comptage physique d'une ressource, conservé pour l'historique."""

    ressource = models.ForeignKey(Ressource, on_delete=models.CASCADE, related_name="inventaires")
    stock_theorique = models.IntegerField("stock théorique")
    stock_compte = models.PositiveIntegerField("stock compté")
    motif = models.CharField("motif", max_length=20, choices=MotifEcart.choices, blank=True)
    justification = models.TextField("justification", blank=True)
    compte_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    compte_le = models.DateTimeField("compté le", auto_now_add=True)

    class Meta:
        ordering = ["-compte_le", "-pk"]

    def __str__(self):
        return f"{self.ressource} : {self.ecart:+d} le {self.compte_le:%d/%m/%Y}"

    @property
    def ecart(self):
        return self.stock_compte - self.stock_theorique


class Revision(models.Model):
    """Une révision effectuée : elle remet le compteur d'usage à zéro."""

    ressource = models.ForeignKey(Ressource, on_delete=models.CASCADE, related_name="revisions")
    note = models.CharField("travaux effectués", max_length=200)
    faite_le = models.DateTimeField("faite le", auto_now_add=True)

    class Meta:
        ordering = ["-faite_le"]

    def __str__(self):
        return f"{self.ressource} : {self.note}"
