from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

# Banque de photos par catégorie (static/img/accueil/) : chaque événement sans affiche reçoit l'une d'elles
# (choisie avec pk % 3, donc toujours la même pour un événement donné) ; les autres servent à sa galerie.
BANQUE_PHOTOS = {
    "mariage": ["wedding_reception.jpg", "venue.jpg", "wedding_bouquet.jpg"],
    "reception": ["dinner_table.jpg", "table_seeting.jpg", "candles_settings.jpg"],
    "gala": ["gala.jpg", "candles.jpg", "sparkles.jpg"],
    "conference": ["conference.jpg", "decor.jpg", "table_seeting.jpg"],
    "concert": ["concert.jpg", "sparkles.jpg", "candles.jpg"],
    "festival": ["sparkles.jpg", "concert.jpg", "candles.jpg"],
}
BANQUE_DEFAUT = "gala"   # catégorie inconnue


def banque_photos(nom_categorie):
    """URLs statiques des photos de la banque d'une catégorie (« Mariages », « Conférence »… → slug sans « s » final)."""
    slug = slugify(nom_categorie or "")
    cle = slug if slug in BANQUE_PHOTOS else slug.rstrip("s")
    return [static(f"img/accueil/{f}") for f in BANQUE_PHOTOS.get(cle, BANQUE_PHOTOS[BANQUE_DEFAUT])]


class Categorie(models.Model):
    nom = models.CharField(max_length=60, unique=True)

    class Meta:
        verbose_name = "catégorie"
        ordering = ["nom"]

    def __str__(self):
        return self.nom

    @property
    def image_url(self):
        """Photo de la catégorie : la première de sa banque (static/img/accueil/), gala.jpg si la catégorie est inconnue."""
        return banque_photos(self.nom)[0]


class Lieu(models.Model):
    nom = models.CharField(max_length=120)
    adresse = models.CharField(max_length=200)
    ville = models.CharField(max_length=80)
    capacite = models.PositiveIntegerField("capacité")

    class Meta:
        verbose_name_plural = "lieux"
        ordering = ["ville", "nom"]

    def __str__(self):
        return f"{self.nom} ({self.ville})"


class EvenementQuerySet(models.QuerySet):
    def publies(self):
        return self.filter(statut=Evenement.Statut.PUBLIE)


class Evenement(models.Model):
    """Classe centrale du diagramme de classes."""

    class Statut(models.TextChoices):
        BROUILLON = "BROUILLON", "Brouillon"
        PUBLIE = "PUBLIE", "Publié"
        ANNULE = "ANNULE", "Annulé"
        TERMINE = "TERMINE", "Terminé"

    titre = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    categorie = models.ForeignKey(Categorie, on_delete=models.PROTECT, related_name="evenements", verbose_name="catégorie")
    lieu = models.ForeignKey(Lieu, on_delete=models.PROTECT, related_name="evenements")
    organisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="evenements_organises")
    client = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="evenements_commandes", limit_choices_to={"role": "CLIENT"},
                               help_text="Commanditaire de l'événement (rôle Client), s'il y en a un.")
    date_debut = models.DateTimeField("date de début")
    date_fin = models.DateTimeField("date de fin")
    capacite = models.PositiveIntegerField("capacité")
    prix = models.DecimalField(max_digits=8, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.BROUILLON)
    affiche = models.ImageField(upload_to="evenements/", blank=True)
    date_creation = models.DateTimeField(auto_now_add=True)

    # ---- accès, ventes, tarifs (formulaire « Nouvel événement », parties IV à VII) ----
    class Acces(models.TextChoices):
        OUVERT = "ouvert", "Ouverte à tous"
        INVITATION = "invitation", "Sur invitation"

    acces = models.CharField("réservation", max_length=12, choices=Acces.choices, default=Acces.OUVERT,
                             help_text="Sur invitation : chaque demande attend l'accord de l'organisateur.")
    age_min = models.PositiveSmallIntegerField("âge minimum", null=True, blank=True,
                                               choices=[(16, "16 ans"), (18, "18 ans"), (21, "21 ans")],
                                               help_text="Information affichée au public (aucune vérification d'âge).")
    ventes_debut = models.DateTimeField("ouverture des ventes", null=True, blank=True,
                                        help_text="Vide : on peut réserver dès la publication.")
    groupe_max = models.PositiveSmallIntegerField("places max. par réservation", default=10,
                                                  validators=[MinValueValidator(1), MaxValueValidator(10)])
    prix_early = models.DecimalField("prix early-bird", max_digits=8, decimal_places=2, null=True, blank=True,
                                     validators=[MinValueValidator(0)])
    early_jusqu_au = models.DateField("early-bird jusqu'au (inclus)", null=True, blank=True)
    couleur = models.CharField("couleur d'accent", max_length=7, default="#B8996F",
                               validators=[RegexValidator(r"^#[0-9A-Fa-f]{6}$", "Couleur au format #RRGGBB.")])

    objects = EvenementQuerySet.as_manager()

    class Meta:
        verbose_name = "événement"
        ordering = ["date_debut"]

    def __str__(self):
        return self.titre

    def get_absolute_url(self):
        return reverse("evenements:detail", args=[self.pk])

    @property
    def _banque(self):
        return banque_photos(self.categorie.nom if self.categorie_id else "")

    @property
    def image_url(self):
        """Affiche de l'événement si elle existe, sinon une photo de la banque de sa catégorie (pk % 3 : toujours la même)."""
        if self.affiche:
            return self.affiche.url
        banque = self._banque
        return banque[(self.pk or 0) % len(banque)]

    @property
    def galerie(self):
        """Photos de la page détail : image_url puis les autres photos de la banque, sans doublon."""
        photos = [self.image_url]
        for url in self._banque:
            if url not in photos:
                photos.append(url)
        return photos

    @property
    def prix_min(self):
        """Prix le plus bas parmi les types de billets (ou le prix de base)."""
        prix = [t.prix for t in self.types_billet.all()]
        return min(prix) if prix else self.prix

    @property
    def taux_remplissage(self):
        return round(self.nb_inscrits * 100 / self.capacite) if self.capacite else 0

    # ---- tarifs et ouverture des ventes ----
    @property
    def ventes_ouvertes(self):
        return self.ventes_debut is None or self.ventes_debut <= timezone.now()

    @property
    def early_actif(self):
        """Tarif early-bird en cours : prix réduit jusqu'à la date incluse (heure locale)."""
        return (self.prix_early is not None and self.early_jusqu_au is not None
                and timezone.localdate() <= self.early_jusqu_au)

    def prix_unitaire(self, type_billet=None):
        """Prix d'une place au moment présent : le type de billet s'il y en a un, sinon le prix de base,
        remplacé par le prix early-bird tant qu'il est en cours (le tarif réduit s'applique au prix de base)."""
        if type_billet is not None:
            return type_billet.prix
        return self.prix_early if self.early_actif else self.prix

    # ---- règles de gestion ----
    def clean(self):
        if self.ventes_debut and self.date_debut and self.ventes_debut >= self.date_debut:
            raise ValidationError({"ventes_debut": "Les ventes doivent ouvrir avant le début de l'événement."})
        if self.prix_early is not None:
            if self.prix_early >= (self.prix or 0):
                raise ValidationError({"prix_early": "Le prix early-bird doit être inférieur au prix de base."})
            if not self.early_jusqu_au:
                raise ValidationError({"early_jusqu_au": "Indiquez jusqu'à quand le tarif early-bird s'applique."})
            if self.date_debut and self.early_jusqu_au >= timezone.localtime(self.date_debut).date():
                raise ValidationError({"early_jusqu_au": "Le tarif early-bird doit finir avant le début de l'événement."})
        if self.date_debut and self.date_fin and self.date_fin <= self.date_debut:
            raise ValidationError({"date_fin": "La date de fin doit être après la date de début."})
        if self.lieu_id and self.capacite and self.capacite > self.lieu.capacite:
            raise ValidationError({"capacite": f"Le lieu accepte au maximum {self.lieu.capacite} personnes."})
        if self.pk and self.capacite is not None and self.capacite < self.nb_inscrits:
            raise ValidationError({"capacite": f"{self.nb_inscrits} places sont déjà réservées : "
                                               f"la capacité ne peut pas être inférieure."})

    # ---- attributs dérivés (/ dans le diagramme UML) ----
    @property
    def nb_inscrits(self):
        """Nombre de places réservées et confirmées (une réservation peut compter plusieurs places)."""
        return self.inscriptions.filter(statut="CONFIRMEE").aggregate(n=models.Sum("quantite"))["n"] or 0

    @property
    def places_restantes(self):
        return max(0, self.capacite - self.nb_inscrits)

    @property
    def est_complet(self):
        return self.places_restantes == 0

    # ---- opérations ----
    def publier(self):
        self.statut = self.Statut.PUBLIE
        self.save(update_fields=["statut"])

    def annuler(self):
        self.statut = self.Statut.ANNULE
        self.save(update_fields=["statut"])


class DemandeEvenement(models.Model):
    """Demande d'organisation déposée par un client (commanditaire) auprès de l'agence.

    Cycle de vie : SOUMISE → EN_ETUDE → DEVIS_PROPOSE → ACCEPTEE → EN_ORGANISATION,
    avec les sorties ANNULEE (client), REFUSEE (agence) et DEVIS_REFUSE (client ; l'agence peut re-proposer).
    Les droits (qui peut agir) sont dans ``core.permissions`` ; ce modèle ne valide que les transitions.
    """

    class Statut(models.TextChoices):
        SOUMISE = "SOUMISE", "Soumise"
        EN_ETUDE = "EN_ETUDE", "En étude"
        DEVIS_PROPOSE = "DEVIS_PROPOSE", "Devis proposé"
        ACCEPTEE = "ACCEPTEE", "Devis accepté"
        DEVIS_REFUSE = "DEVIS_REFUSE", "Devis refusé"
        REFUSEE = "REFUSEE", "Refusée"
        ANNULEE = "ANNULEE", "Annulée"
        EN_ORGANISATION = "EN_ORGANISATION", "En organisation"

    TRANSITIONS = {
        Statut.SOUMISE: {Statut.EN_ETUDE, Statut.REFUSEE, Statut.ANNULEE},
        Statut.EN_ETUDE: {Statut.DEVIS_PROPOSE, Statut.REFUSEE, Statut.ANNULEE},
        Statut.DEVIS_PROPOSE: {Statut.ACCEPTEE, Statut.DEVIS_REFUSE},
        Statut.DEVIS_REFUSE: {Statut.DEVIS_PROPOSE},
        Statut.ACCEPTEE: {Statut.EN_ORGANISATION},
        Statut.REFUSEE: set(),
        Statut.ANNULEE: set(),
        Statut.EN_ORGANISATION: set(),
    }
    # étapes du parcours normal, affichées dans la frise
    PARCOURS = (Statut.SOUMISE, Statut.EN_ETUDE, Statut.DEVIS_PROPOSE, Statut.ACCEPTEE, Statut.EN_ORGANISATION)
    # demandes « en cours » côté client : en attente d'une décision ou d'une action (devis refusé : en attente
    # d'un nouveau devis de l'agence, il n'est pas compté)
    EN_COURS = (Statut.SOUMISE, Statut.EN_ETUDE, Statut.DEVIS_PROPOSE, Statut.ACCEPTEE)

    client = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="demandes_evenement",
                               limit_choices_to={"role": "CLIENT"})
    titre = models.CharField(max_length=150)
    type_evenement = models.ForeignKey(Categorie, on_delete=models.PROTECT, null=True, blank=True,
                                       related_name="demandes", verbose_name="type d'événement")
    description = models.TextField(help_text="Votre projet : ambiance, déroulé souhaité, contraintes…")
    date_souhaitee = models.DateField("date souhaitée")
    ville = models.CharField(max_length=80, blank=True)
    nb_invites = models.PositiveIntegerField("nombre d'invités", validators=[MinValueValidator(1)])
    budget_indicatif = models.DecimalField("budget indicatif (DT)", max_digits=10, decimal_places=2, null=True,
                                           blank=True, validators=[MinValueValidator(0)])
    statut = models.CharField(max_length=16, choices=Statut.choices, default=Statut.SOUMISE)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="demandes_suivies")
    montant_devis = models.DecimalField("montant du devis (DT)", max_digits=10, decimal_places=2, null=True,
                                        blank=True, validators=[MinValueValidator(0)])
    message_devis = models.TextField("message du devis", blank=True)
    motif_refus = models.TextField("motif du refus", blank=True)
    evenement = models.OneToOneField(Evenement, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="demande")
    date_creation = models.DateTimeField(auto_now_add=True)
    date_maj = models.DateTimeField("dernière mise à jour", auto_now=True)

    class Meta:
        verbose_name = "demande d'organisation"
        verbose_name_plural = "demandes d'organisation"
        ordering = ["-date_creation"]

    def __str__(self):
        return self.titre

    def get_absolute_url(self):
        return reverse("evenements:demande_detail", args=[self.pk])

    def clean(self):
        # à la création seulement : une demande ancienne reste modifiable dans l'admin
        if self._state.adding and self.date_souhaitee and self.date_souhaitee <= timezone.localdate():
            raise ValidationError({"date_souhaitee": "La date souhaitée doit être dans le futur."})

    # ---- transitions (lèvent ValidationError si l'action n'est pas permise dans l'état actuel) ----
    def peut_passer_a(self, statut):
        return statut in self.TRANSITIONS.get(self.statut, set())

    def _verifier(self, statut):
        if not self.peut_passer_a(statut):
            raise ValidationError(f"Action impossible : la demande est « {self.get_statut_display().lower()} ».")

    def _passer_a(self, statut, champs=()):
        self._verifier(statut)
        self.statut = statut
        self.save(update_fields=["statut", "date_maj", *champs])

    @staticmethod
    def _motif_obligatoire(motif):
        motif = (motif or "").strip()
        if not motif:
            raise ValidationError("Le motif est obligatoire.")
        return motif

    def prendre_en_charge(self, user):
        self._verifier(self.Statut.EN_ETUDE)
        self.responsable = user
        self._passer_a(self.Statut.EN_ETUDE, ["responsable"])

    def proposer_devis(self, montant, message=""):
        self._verifier(self.Statut.DEVIS_PROPOSE)
        if montant is None or montant <= 0:
            raise ValidationError("Le montant du devis doit être supérieur à 0.")
        self.montant_devis, self.message_devis, self.motif_refus = montant, message or "", ""
        self._passer_a(self.Statut.DEVIS_PROPOSE, ["montant_devis", "message_devis", "motif_refus"])

    def accepter_devis(self):
        self._passer_a(self.Statut.ACCEPTEE)

    def refuser_devis(self, motif):
        self._verifier(self.Statut.DEVIS_REFUSE)
        self.motif_refus = self._motif_obligatoire(motif)
        self._passer_a(self.Statut.DEVIS_REFUSE, ["motif_refus"])

    def refuser(self, motif):
        self._verifier(self.Statut.REFUSEE)
        self.motif_refus = self._motif_obligatoire(motif)
        self._passer_a(self.Statut.REFUSEE, ["motif_refus"])

    def annuler(self):
        self._passer_a(self.Statut.ANNULEE)

    def lier_evenement(self, evenement):
        self._verifier(self.Statut.EN_ORGANISATION)
        self.evenement = evenement
        self._passer_a(self.Statut.EN_ORGANISATION, ["evenement"])

    # ---- affichage ----
    @property
    def etapes(self):
        """Frise du parcours normal : [{libelle, etat}] avec etat = fait / courant / a_venir."""
        if self.statut in self.PARCOURS:
            rang = self.PARCOURS.index(self.statut)
        elif self.statut == self.Statut.DEVIS_REFUSE:
            rang = self.PARCOURS.index(self.Statut.DEVIS_PROPOSE)
        else:   # REFUSEE / ANNULEE : arrêtée avant le devis
            rang = 1 if self.responsable_id else 0
        return [{"libelle": self.Statut(s).label, "etat": "fait" if i < rang else "courant" if i == rang else "a_venir"}
                for i, s in enumerate(self.PARCOURS)]

    BADGES = {"SOUMISE": "attente", "EN_ETUDE": "", "DEVIS_PROPOSE": "demandee", "ACCEPTEE": "confirmee",
              "EN_ORGANISATION": "publie", "DEVIS_REFUSE": "annulee", "REFUSEE": "annulee", "ANNULEE": "annulee"}

    @property
    def classe_badge(self):
        """Classe CSS de badge existante (static/css/style.css) correspondant au statut."""
        return self.BADGES.get(self.statut, "")

    @property
    def est_close(self):
        """Plus aucune action possible (refusée, annulée ou en organisation)."""
        return not self.TRANSITIONS.get(self.statut)


class CodePromo(models.Model):
    """Code de réduction d'un événement, saisi par le participant au moment de réserver."""

    class Type(models.TextChoices):
        POURCENT = "%", "%"
        DINARS = "DT", "DT"

    evenement = models.ForeignKey(Evenement, on_delete=models.CASCADE, related_name="codes_promo")
    code = models.CharField(max_length=20, validators=[RegexValidator(r"^[A-Z0-9-]{3,20}$",
                                                                       "3 à 20 lettres majuscules, chiffres ou tirets.")])
    type = models.CharField(max_length=2, choices=Type.choices, default=Type.POURCENT)
    valeur = models.DecimalField(max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    limite = models.PositiveIntegerField("utilisations max.", null=True, blank=True)
    utilisations = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "code promo"
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["evenement", "code"], name="code_promo_unique_par_evenement")]

    def __str__(self):
        return self.code

    def clean(self):
        if self.type == self.Type.POURCENT and self.valeur is not None and self.valeur > 100:
            raise ValidationError({"valeur": "Une réduction en % ne peut pas dépasser 100."})

    @property
    def epuise(self):
        return self.limite is not None and self.utilisations >= self.limite

    def appliquer(self, montant):
        """Montant après réduction (jamais négatif)."""
        if self.type == self.Type.POURCENT:
            reduit = montant * (Decimal("100") - self.valeur) / Decimal("100")
        else:
            reduit = montant - self.valeur
        return max(Decimal("0"), reduit.quantize(Decimal("0.01")))
