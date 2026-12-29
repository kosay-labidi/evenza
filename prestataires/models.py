from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.exceptions import ValidationError
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone

from evenements.models import Evenement

# ---- Images fixes du module ----
# Les images définitives vont dans prestataires/static/prestataires/img/ (.webp ou .jpg).
# Tant qu'un fichier manque, on affiche l'image temporaire de static/img/ indiquée ici.
IMAGES_TEMPORAIRES = {
    "bandeau": "img/categories/gala.jpg",
    "services/traiteur": "img/categories/mariage.jpg",
    "services/son": "img/categories/concert.jpg",
    "services/lumiere": "img/categories/festival.jpg",
    "services/decor": "img/categories/gala.jpg",
    "services/photo": "img/categories/conference.jpg",
    "services/securite": "img/hero/terrasse.jpg",
}


def image_prestataires(nom):
    """URL de prestataires/img/<nom>.webp (ou .jpg) si le fichier existe, sinon de l'image temporaire."""
    for ext in ("webp", "jpg"):
        chemin = f"prestataires/img/{nom}.{ext}"
        if finders.find(chemin):
            return static(chemin)
    return static(IMAGES_TEMPORAIRES.get(nom, IMAGES_TEMPORAIRES["bandeau"]))


class Service(models.Model):
    class Type(models.TextChoices):
        TRAITEUR = "TRAITEUR", "Traiteur"
        SON = "SON", "Son"
        LUMIERE = "LUMIERE", "Lumière"
        DECOR = "DECOR", "Décoration"
        PHOTO = "PHOTO", "Photo / vidéo"
        SECURITE = "SECURITE", "Sécurité"

    nom = models.CharField(max_length=100)
    type = models.CharField(max_length=10, choices=Type.choices)

    class Meta:
        ordering = ["type", "nom"]

    def __str__(self):
        return f"{self.nom} ({self.get_type_display()})"

    @property
    def couverture_url(self):
        """Photo d'ambiance du type de service (ex. services/lumiere.webp)."""
        return image_prestataires(f"services/{self.type.lower()}")


def desactiver_comptes(fiches, acteur=None):
    """Désactive les comptes rattachés à ces fiches, avant leur suppression (sinon : comptes prestataires sans
    fiche). À appeler dans la même transaction que la suppression : si elle est refusée (réservations
    protégées), rien ne change (journal compris)."""
    from django.contrib.auth import get_user_model
    from utilisateurs.journal import journaliser   # import tardif

    ids = [f.compte_id for f in fiches if f.compte_id]
    if ids:
        comptes = list(get_user_model().objects.filter(pk__in=ids, is_active=True))
        get_user_model().objects.filter(pk__in=ids).update(is_active=False)
        for compte in comptes:
            journaliser(acteur, compte, "DESACTIVATION", motif="fiche prestataire supprimée")


class PrestataireQuerySet(models.QuerySet):
    def approuves(self):
        return self.filter(statut_validation=Prestataire.Validation.APPROUVE)

    def en_attente(self):
        return self.filter(statut_validation=Prestataire.Validation.EN_ATTENTE)

    def visibles_pour(self, user):
        """Catalogue : les prestataires approuvés, plus ceux que l'utilisateur a proposés (en attente ou refusés)."""
        if not (user and user.is_authenticated):
            return self.approuves()
        return self.filter(models.Q(statut_validation=Prestataire.Validation.APPROUVE) | models.Q(cree_par=user))


# ---- Vitrine 3D : objet signature de chaque prestataire (un objet 3D par type de service) ----
class ObjetSignature(models.TextChoices):
    # traiteur
    PIECE = "piece", "Pièce montée"
    COUSCOUS = "couscous", "Couscous"
    BUFFET = "buffet", "Buffet de fruits"
    CLOCHE = "cloche", "Cloche"
    MACARONS = "macarons", "Tour de macarons"
    PATISSERIE = "patisserie", "Plateau de pâtisseries"
    # son
    PLATINE = "platine", "Platine de DJ"
    DARBOUKA = "darbouka", "Darbouka"
    MICRO = "micro", "Micro"
    ENCEINTE = "enceinte", "Enceinte"
    BATTERIE = "batterie", "Batterie"
    # lumière
    BOUGIES = "bougies", "Bougies"
    LANTERNE = "lanterne", "Lanterne"
    LUSTRE = "lustre", "Lustre"
    PROJECTEUR = "projecteur", "Projecteur"
    # décor
    BOUQUET = "bouquet", "Bouquet"
    ARCHE = "arche", "Arche fleurie"
    MIROIR = "miroir", "Miroir doré"
    SUSPENSION = "suspension", "Suspension végétale"
    VASE = "vase", "Vases"
    # photo
    APPAREIL = "appareil", "Appareil photo"
    CAMERA = "camera", "Caméra"
    POLAROID = "polaroid", "Polaroid"
    OBJECTIF = "objectif", "Objectif"
    # sécurité
    BOUCLIER = "bouclier", "Bouclier"
    BARRIERE = "barriere", "Barrière"
    TALKIE = "talkie", "Talkie-walkie"
    CLE = "cle", "Clé de voiturier"


OBJETS_PAR_TYPE = {
    "TRAITEUR": ("piece", "couscous", "buffet", "cloche", "macarons", "patisserie"),
    "SON": ("platine", "darbouka", "micro", "enceinte", "batterie"),
    "LUMIERE": ("bougies", "lanterne", "lustre", "projecteur"),
    "DECOR": ("bouquet", "arche", "miroir", "suspension", "vase"),
    "PHOTO": ("appareil", "camera", "polaroid", "objectif"),
    "SECURITE": ("bouclier", "barriere", "talkie", "cle"),
}


class Prestataire(models.Model):
    class Validation(models.TextChoices):
        EN_ATTENTE = "EN_ATTENTE", "En attente de validation"
        APPROUVE = "APPROUVE", "Approuvé"
        REFUSE = "REFUSE", "Refusé"

    compte =models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="prestataire")
    nom = models.CharField(max_length=120)
    telephone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    services = models.ManyToManyField(Service, related_name="prestataires", through="PrestataireService")
    photo = models.ImageField("photo ou logo", upload_to="prestataires/", blank=True)

    # ---- Validation par l'administrateur ----
    # Défaut APPROUVE : les créations « de confiance » (admin, shell, données de démonstration) restent
    # réservables. La seule création non fiable, celle d'un organisateur, passe explicitement EN_ATTENTE (vue).
    statut_validation = models.CharField("statut de validation", max_length=10, choices=Validation.choices,
                                         default=Validation.APPROUVE, db_index=True)
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="créé par", on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name="prestataires_crees")
    valide_par = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="validé par", on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="prestataires_valides")
    date_validation = models.DateTimeField("date de validation", null=True, blank=True)
    motif_refus = models.TextField("motif de refus", blank=True)

    # ---- Vitrine 3D (consultation par l'organisateur) ----
    ville = models.CharField(max_length=80, blank=True)
    # Position (carte + matching) ; vide : coordonnées de la ville (prestataires/geo.py)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    specialite = models.TextField("spécialité", max_length=300, blank=True,
                                  help_text="Une phrase : ce qui rend ce prestataire unique.")
    objet_signature = models.CharField("objet signature (vitrine 3D)", max_length=12, blank=True,
                                       choices=ObjetSignature.choices,
                                       help_text="Vide : choisi automatiquement selon le service.")

    objects = PrestataireQuerySet.as_manager()

    class Meta:
        ordering = ["nom"]

    def __str__(self):
        return self.nom

    def clean(self):
        if self.statut_validation == self.Validation.REFUSE and not (self.motif_refus or "").strip():
            raise ValidationError({"motif_refus": "Indiquez le motif du refus."})

    # ---- Validation par l'administrateur ----
    @property
    def est_approuve(self):
        return self.statut_validation == self.Validation.APPROUVE

    @property
    def est_en_attente(self):
        return self.statut_validation == self.Validation.EN_ATTENTE

    @property
    def est_refuse(self):
        return self.statut_validation == self.Validation.REFUSE

    def _valider(self, par, statut, motif=""):
        self.statut_validation = statut
        self.valide_par = par
        self.date_validation = timezone.now()
        self.motif_refus = motif
        self.save(update_fields=["statut_validation", "valide_par", "date_validation", "motif_refus"])

    def approuver(self, par):
        self._valider(par, self.Validation.APPROUVE)

    def refuser(self, par, motif):
        motif = (motif or "").strip()
        if not motif:
            raise ValidationError("Le motif du refus est obligatoire.")
        self._valider(par, self.Validation.REFUSE, motif)

    @property
    def service_principal(self):
        """Premier service (utilise le prefetch_related("services") s'il existe)."""
        return next(iter(self.services.all()), None)

    @property
    def couverture_url(self):
        """Image de couverture : celle du premier service, sinon le bandeau du module."""
        svc = self.service_principal
        return svc.couverture_url if svc else image_prestataires("bandeau")

    def get_absolute_url(self):
        return reverse("prestataires:detail", args=[self.pk])

    def objet_vitrine(self, type_service=None):
        """Objet 3D de la vitrine pour un type de service (par défaut : celui du service principal).

        L'objet signature est gardé s'il appartient à ce type ; sinon, choix automatique stable (selon le pk)."""
        if type_service is None:
            svc = self.service_principal
            type_service = svc.type if svc else Service.Type.TRAITEUR
        choix = OBJETS_PAR_TYPE.get(type_service, OBJETS_PAR_TYPE["TRAITEUR"])
        if self.objet_signature in choix:
            return self.objet_signature
        return choix[(self.pk or 0) % len(choix)]

    @property
    def initiales(self):
        """Deux premières initiales du nom (ex. « Sound & Light Tunis » → « SL »), pour l'avatar."""
        mots = [m for m in self.nom.split() if m[:1].isalnum()]
        return "".join(m[0] for m in mots[:2]).upper() or "?"

    # ---- Évaluations (Avis des organisateurs) ----
    # Les listes annotent « avis_moyenne » et « avis_nb » (une seule requête) ; sinon, calcul à la demande.
    def _stats_avis(self):
        if "avis_nb" in self.__dict__:
            return self.__dict__.get("avis_moyenne"), self.__dict__["avis_nb"]
        if not hasattr(self, "_cache_avis"):
            notes = [a.note_moyenne for a in Avis.objects.filter(reservation__prestataire=self)]
            self._cache_avis = ((sum(notes) / len(notes)) if notes else None, len(notes))
        return self._cache_avis

    @property
    def note_moyenne(self):
        """Moyenne des avis (sur 5, arrondie à 0,1), ou None sans avis."""
        moyenne = self._stats_avis()[0]
        return round(moyenne, 1) if moyenne is not None else None

    @property
    def nb_avis(self):
        return self._stats_avis()[1]

    # ---- Disponibilités ----
    def creneaux_reserves(self, debut, fin, exclure_reservation=None):
        """{(date, créneau): titre de l'événement} des réservations CONFIRMÉES entre deux dates (incluses)."""
        resas = (self.reservations.filter(statut=Reservation.Statut.CONFIRMEE)
                 .filter(evenement__date_debut__date__lte=fin, evenement__date_fin__date__gte=debut)
                 .select_related("evenement"))
        if exclure_reservation is not None and exclure_reservation.pk:
            resas = resas.exclude(pk=exclure_reservation.pk)
        occupes = {}
        for r in resas:
            for cle in creneaux_de_reservation(r.evenement, r.creneau):
                if debut <= cle[0] <= fin:
                    occupes.setdefault(cle, r.evenement.titre)
        return occupes

    def creneaux_fermes(self, debut, fin):
        """{(date, créneau): motif} des indisponibilités déclarées entre deux dates (incluses)."""
        return {(i.date, i.creneau): i.motif
                for i in self.indisponibilites.filter(date__gte=debut, date__lte=fin)}


class AnnuleePar(models.TextChoices):
    ORGANISATEUR = "ORGANISATEUR", "Organisateur"
    PRESTATAIRE = "PRESTATAIRE", "Prestataire"


CRENEAUX_RESERVATION = [("MATIN", "Matin"), ("APRES_MIDI", "Après-midi"), ("SOIR", "Soir")]


class Reservation(models.Model):
    """Association Événement–Prestataire, porteuse d'attributs (montant, statut)."""
    AnnuleePar = AnnuleePar

    class Statut(models.TextChoices):
        DEMANDEE = "DEMANDEE", "Demandée"
        CONFIRMEE = "CONFIRMEE", "Confirmée"
        ANNULEE = "ANNULEE", "Annulée"

    # Transitions de statut autorisées (règle métier US 4.4.2).
    # Une réservation annulée est définitive : il faut en créer une nouvelle.
    TRANSITIONS = {
        Statut.DEMANDEE: {Statut.CONFIRMEE, Statut.ANNULEE},
        Statut.CONFIRMEE: {Statut.ANNULEE},
        Statut.ANNULEE: set(),
    }

    evenement = models.ForeignKey(Evenement, on_delete=models.CASCADE, related_name="reservations")
    prestataire = models.ForeignKey(Prestataire, on_delete=models.PROTECT, related_name="reservations")
    service = models.ForeignKey(Service, on_delete=models.PROTECT)
    montant = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.DEMANDEE)
    date_demande = models.DateTimeField(auto_now_add=True)
    date_relance = models.DateTimeField("dernière relance", null=True, blank=True)
    # Qui a annulé (null : réservation annulée avant l'ajout du champ, ou pas annulée)
    annulee_par = models.CharField("annulée par", max_length=12, choices=AnnuleePar.choices, null=True, blank=True)
    # Créneau du jour J choisi à la réservation (vitrine) ; null : non précisé (réservations plus anciennes)
    creneau = models.CharField("créneau", max_length=10, choices=CRENEAUX_RESERVATION, null=True, blank=True)

    class Meta:
        verbose_name = "réservation"
        ordering = ["-date_demande"]

    def __str__(self):
        return f"{self.prestataire} → {self.evenement}"

    def clean(self):
        """Règles métier (US 4.3.3) : montant strictement positif, service proposé par le prestataire.

        Validation : le prestataire doit être approuvé par l'administrateur. Vérifié à la création ou au
        changement de prestataire, pour ne pas bloquer l'édition d'une réservation plus ancienne.
        """
        erreurs = {}
        if self.montant is not None and self.montant <= 0:
            erreurs["montant"] = "Le montant doit être strictement supérieur à 0."
        if self.prestataire_id and not self.prestataire.est_approuve and self._prestataire_change():
            erreurs["prestataire"] = (f"« {self.prestataire} » n'est pas approuvé par l'administrateur : "
                                      "il ne peut pas être réservé.")
        if self.prestataire_id and self.service_id:
            offre = PrestataireService.objects.filter(prestataire_id=self.prestataire_id,
                                                      service_id=self.service_id).first()
            if offre is None:
                erreurs["service"] = f"{self.prestataire} ne propose pas le service « {self.service} »."
            elif not offre.actif and self._state.adding:
                erreurs["service"] = f"{self.prestataire} a désactivé le service « {self.service} » pour le moment."
        if not erreurs and self._doit_verifier_disponibilite():
            conflit = self.conflit_disponibilite()
            if conflit:
                erreurs["prestataire"] = conflit
        if erreurs:
            raise ValidationError(erreurs)

    def _doit_verifier_disponibilite(self):
        """Nouvelle réservation, ou changement de prestataire / d'événement d'une réservation non annulée."""
        if self.statut == self.Statut.ANNULEE or not (self.prestataire_id and self.evenement_id):
            return False
        if self._state.adding:
            return True
        ancien = Reservation.objects.filter(pk=self.pk).values("prestataire_id", "evenement_id", "statut").first()
        return ancien is None or ancien["prestataire_id"] != self.prestataire_id \
            or ancien["evenement_id"] != self.evenement_id or ancien["statut"] != self.statut

    def conflit_disponibilite(self):
        """Message d'erreur si le prestataire est indisponible ou déjà réservé (CONFIRMÉE, autre événement)
        sur le créneau choisi (sinon sur l'un des créneaux de l'événement) ; sinon chaîne vide (US-P03)."""
        evt = self.evenement
        cles = creneaux_de_reservation(evt, self.creneau)
        if not cles:
            return ""
        debut, fin = min(c[0] for c in cles), max(c[0] for c in cles)
        fermes = self.prestataire.creneaux_fermes(debut, fin)
        for cle in sorted(cles):
            if cle in fermes:
                return (f"{self.prestataire} est indisponible le {cle[0]:%d/%m/%Y} "
                        f"({Indisponibilite.Creneau(cle[1]).label.lower()}).")
        autres = (self.prestataire.reservations.filter(statut=self.Statut.CONFIRMEE)
                  .exclude(evenement_id=self.evenement_id)
                  .filter(evenement__date_debut__date__lte=fin, evenement__date_fin__date__gte=debut)
                  .select_related("evenement"))
        if self.pk:
            autres = autres.exclude(pk=self.pk)
        for r in autres:
            communs = cles & creneaux_de_reservation(r.evenement, r.creneau)
            if communs:
                jour, code = min(communs)
                return (f"{self.prestataire} est déjà réservé le {jour:%d/%m/%Y} "
                        f"({Indisponibilite.Creneau(code).label.lower()}, événement « {r.evenement.titre} »).")
        return ""

    def _prestataire_change(self):
        if self._state.adding:
            return True
        ancien = Reservation.objects.filter(pk=self.pk).values_list("prestataire_id", flat=True).first()
        return ancien != self.prestataire_id

    # ---- Transitions de statut (US 4.4.2) ----
    def peut_passer_a(self, statut):
        return statut in self.TRANSITIONS.get(self.statut, set())

    @property
    def peut_confirmer(self):
        return self.peut_passer_a(self.Statut.CONFIRMEE)

    @property
    def peut_annuler(self):
        return self.peut_passer_a(self.Statut.ANNULEE)

    def changer_statut(self, statut, par=None):
        """Applique la transition si elle est autorisée, sinon lève ValidationError.
        ``par`` (AnnuleePar) : qui annule, enregistré quand le statut devient ANNULÉE."""
        if not self.peut_passer_a(statut):
            libelle = dict(self.Statut.choices).get(statut, statut)
            raise ValidationError(f"Impossible de passer une réservation « {self.get_statut_display()} » "
                                  f"au statut « {libelle} ».")
        if statut == self.Statut.CONFIRMEE:
            conflit = self.conflit_disponibilite()
            if conflit:
                raise ValidationError(f"Confirmation impossible : {conflit}")
        self.statut = statut
        champs = ["statut"]
        if statut == self.Statut.ANNULEE and par in AnnuleePar.values:
            self.annulee_par = par
            champs.append("annulee_par")
        self.save(update_fields=champs)

    # ---- Évaluation (Avis) ----
    @property
    def avis_existant(self):
        try:
            return self.avis
        except Avis.DoesNotExist:
            return None

    @property
    def evenement_termine(self):
        return self.evenement.date_fin <= timezone.now()

    @property
    def peut_etre_evaluee(self):
        """CONFIRMÉE, événement terminé, pas encore d'avis (le droit de l'utilisateur est vérifié à part)."""
        return self.statut == self.Statut.CONFIRMEE and self.evenement_termine and self.avis_existant is None


# =====================================================================================================
#  Espace du prestataire : services (actif / inactif), tarifs, disponibilités ; évaluation par l'organisateur
# =====================================================================================================
SERVICES_MAX = 3
JOURS_MAJORES = (4, 5)   # vendredi, samedi (date.weekday())


class PrestataireService(models.Model):
    """Relation Prestataire–Service, porteuse d'attributs (actif, description courte).

    Réutilise la table de l'ancienne relation automatique : les services déjà enregistrés sont conservés.
    """
    prestataire = models.ForeignKey(Prestataire, on_delete=models.CASCADE, related_name="offres")
    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="offres")
    actif = models.BooleanField(default=True)
    description = models.CharField("description courte", max_length=160, blank=True)

    class Meta:
        db_table = "prestataires_prestataire_services"
        unique_together = ("prestataire", "service")
        ordering = ["service__type", "service__nom"]
        verbose_name = "service du prestataire"
        verbose_name_plural = "services du prestataire"

    def __str__(self):
        return f"{self.prestataire} · {self.service.nom}"

    def clean(self):
        if not (self.prestataire_id and self.service_id):
            return
        autres = PrestataireService.objects.filter(prestataire_id=self.prestataire_id).exclude(pk=self.pk)
        if autres.filter(service_id=self.service_id).exists():
            raise ValidationError({"service": "Vous proposez déjà ce service."})
        if self._state.adding and autres.count() >= SERVICES_MAX:
            raise ValidationError(f"{SERVICES_MAX} services maximum : désactivez ou supprimez-en un d'abord.")

    def reservations_futures(self):
        """Réservations DEMANDÉE ou CONFIRMÉE de ce service pour un événement qui n'est pas encore terminé."""
        return Reservation.objects.filter(
            prestataire_id=self.prestataire_id, service_id=self.service_id,
            statut__in=(Reservation.Statut.DEMANDEE, Reservation.Statut.CONFIRMEE),
            evenement__date_fin__gte=timezone.now())

    @property
    def peut_etre_supprime(self):
        return not self.reservations_futures().exists()

    @property
    def tarif_existant(self):
        try:
            return self.tarif
        except Tarif.DoesNotExist:
            return None


class Tarif(models.Model):
    """Tarif d'un service du prestataire. Un changement de prix est historisé (HistoriqueTarif) ;
    il ne modifie jamais le montant d'une réservation déjà enregistrée."""

    class Unite(models.TextChoices):
        FORFAIT = "FORFAIT", "Forfait"
        PAR_PERSONNE = "PAR_PERSONNE", "Par personne"
        PAR_HEURE = "PAR_HEURE", "Par heure"

    prestataire_service = models.OneToOneField(PrestataireService, on_delete=models.CASCADE, related_name="tarif",
                                               verbose_name="service")
    prix_base = models.DecimalField("prix de base", max_digits=10, decimal_places=2,
                                    validators=[MinValueValidator(Decimal("0.01"))])
    unite = models.CharField("unité", max_length=12, choices=Unite.choices, default=Unite.FORFAIT)
    majoration_weekend = models.PositiveSmallIntegerField(
        "majoration week-end (%)", default=0, validators=[MinValueValidator(0), MaxValueValidator(50)],
        help_text="Appliquée le vendredi et le samedi, de 0 à 50 %.")
    date_modification = models.DateTimeField("dernière modification", auto_now=True)

    class Meta:
        verbose_name = "tarif"

    def __str__(self):
        return f"{self.prestataire_service} : {self.prix_base} DT ({self.get_unite_display().lower()})"

    def clean(self):
        if self.prix_base is not None and self.prix_base <= 0:
            raise ValidationError({"prix_base": "Le prix doit être strictement supérieur à 0."})

    def save(self, *args, **kwargs):
        ancien = None
        if self.pk:
            ancien = Tarif.objects.filter(pk=self.pk).values_list("prix_base", flat=True).first()
        super().save(*args, **kwargs)
        if ancien is not None and Decimal(ancien) != Decimal(self.prix_base):
            HistoriqueTarif.objects.create(tarif=self, ancien_prix=ancien, nouveau_prix=self.prix_base)

    @staticmethod
    def est_majore(jour):
        return jour.weekday() in JOURS_MAJORES

    def prix_pour(self, jour, nb_personnes=1, nb_heures=1):
        """Prix pour une date : × nb_personnes (par personne) ou × nb_heures (par heure),
        majoré de ``majoration_weekend`` % le vendredi et le samedi. Arrondi au millime près (2 décimales)."""
        if isinstance(jour, datetime):
            jour = timezone.localtime(jour).date() if timezone.is_aware(jour) else jour.date()
        prix = Decimal(self.prix_base)
        if self.unite == self.Unite.PAR_PERSONNE:
            prix *= max(int(nb_personnes or 1), 1)
        elif self.unite == self.Unite.PAR_HEURE:
            prix *= max(Decimal(str(nb_heures or 1)), Decimal(1))
        if self.est_majore(jour) and self.majoration_weekend:
            prix *= Decimal(100 + self.majoration_weekend) / Decimal(100)
        return prix.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class HistoriqueTarif(models.Model):
    """Rempli automatiquement par Tarif.save() à chaque changement du prix de base."""
    tarif = models.ForeignKey(Tarif, on_delete=models.CASCADE, related_name="historique")
    ancien_prix = models.DecimalField(max_digits=10, decimal_places=2)
    nouveau_prix = models.DecimalField(max_digits=10, decimal_places=2)
    date = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-pk"]
        verbose_name = "historique de tarif"
        verbose_name_plural = "historique des tarifs"

    def __str__(self):
        return f"{self.tarif.prestataire_service} : {self.ancien_prix} → {self.nouveau_prix}"

    @property
    def hausse(self):
        return self.nouveau_prix > self.ancien_prix


# ---- Disponibilités ----
# Créneaux d'une journée (heure locale) : matin [0 h, 12 h), après-midi [12 h, 18 h), soir [18 h, 24 h).
BORNES_CRENEAUX = (("MATIN", 0, 12), ("APRES_MIDI", 12, 18), ("SOIR", 18, 24))


def creneaux_occupes(debut, fin):
    """Ensemble {(date, créneau)} couvert par un événement (dates en heure locale)."""
    if debut is None or fin is None:
        return set()
    if timezone.is_aware(debut):
        debut = timezone.localtime(debut).replace(tzinfo=None)
    if timezone.is_aware(fin):
        fin = timezone.localtime(fin).replace(tzinfo=None)
    if fin <= debut:
        fin = debut + timedelta(minutes=1)
    cles, jour = set(), debut.date()
    while jour <= fin.date():
        minuit = datetime.combine(jour, datetime.min.time())
        for code, h1, h2 in BORNES_CRENEAUX:
            if debut < minuit + timedelta(hours=h2) and fin > minuit + timedelta(hours=h1):
                cles.add((jour, code))
        jour += timedelta(days=1)
    return cles


def creneaux_de_reservation(evenement, creneau=None):
    """{(date, créneau)} pris par une réservation : le créneau choisi (MATIN / APRES_MIDI / SOIR) sur chaque jour
    de l'événement ; sans créneau choisi (anciennes réservations), tous les créneaux couverts par l'événement."""
    cles = creneaux_occupes(evenement.date_debut, evenement.date_fin)
    if not creneau:
        return cles
    jours = {c[0] for c in cles}
    if not jours and evenement.date_debut is not None:
        d = evenement.date_debut
        jours = {(timezone.localtime(d) if timezone.is_aware(d) else d).date()}
    return {(j, creneau) for j in jours}


class Indisponibilite(models.Model):
    """Créneau fermé par le prestataire. Un créneau réservé (réservation CONFIRMÉE) ne peut pas être fermé."""

    class Creneau(models.TextChoices):
        MATIN = "MATIN", "Matin"
        APRES_MIDI = "APRES_MIDI", "Après-midi"
        SOIR = "SOIR", "Soir"

    prestataire = models.ForeignKey(Prestataire, on_delete=models.CASCADE, related_name="indisponibilites")
    date = models.DateField()
    creneau = models.CharField("créneau", max_length=10, choices=Creneau.choices)
    motif = models.CharField(max_length=120, blank=True)

    class Meta:
        verbose_name = "indisponibilité"
        ordering = ["date", "creneau"]
        constraints = [models.UniqueConstraint(fields=("prestataire", "date", "creneau"),
                                               name="indisponibilite_unique_par_creneau")]

    def __str__(self):
        return f"{self.prestataire} · {self.date:%d/%m/%Y} · {self.get_creneau_display()}"

    def clean(self):
        if self.prestataire_id and self.date and self.creneau:
            reserves = self.prestataire.creneaux_reserves(self.date, self.date)
            if (self.date, self.creneau) in reserves:
                raise ValidationError(
                    f"Créneau réservé (« {reserves[(self.date, self.creneau)]} ») : il ne peut pas être fermé.")


# ---- Évaluation d'un prestataire ----
NOTE_VALIDATEURS = [MinValueValidator(1), MaxValueValidator(5)]


class Avis(models.Model):
    """Avis de l'organisateur sur une réservation CONFIRMÉE, après la fin de l'événement. Définitif."""
    reservation = models.OneToOneField(Reservation, on_delete=models.CASCADE, related_name="avis")
    note_qualite = models.PositiveSmallIntegerField("qualité", validators=NOTE_VALIDATEURS)
    note_ponctualite = models.PositiveSmallIntegerField("ponctualité", validators=NOTE_VALIDATEURS)
    note_elegance = models.PositiveSmallIntegerField("élégance", validators=NOTE_VALIDATEURS)
    commentaire = models.TextField(blank=True, max_length=1500)
    date = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "avis"
        verbose_name_plural = "avis"
        ordering = ["-date"]

    def __str__(self):
        return f"Avis sur {self.reservation}"

    @property
    def note_moyenne(self):
        return round((self.note_qualite + self.note_ponctualite + self.note_elegance) / 3, 1)

    def clean(self):
        if self.pk:
            raise ValidationError("Un avis scellé ne peut plus être modifié.")
        r = self.reservation if self.reservation_id else None
        if r is None:
            return
        if r.statut != Reservation.Statut.CONFIRMEE:
            raise ValidationError("Seule une réservation confirmée peut être évaluée.")
        if not r.evenement_termine:
            raise ValidationError("L'évaluation sera possible après la fin de l'événement "
                                  f"({timezone.localtime(r.evenement.date_fin):%d/%m/%Y %H:%M}).")
        if Avis.objects.filter(reservation_id=self.reservation_id).exists():
            raise ValidationError("Cette réservation a déjà été évaluée.")

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Un avis scellé ne peut plus être modifié.")
        super().save(*args, **kwargs)


# ---- Vitrine 3D : formules d'un service du prestataire ----
class Formule(models.Model):
    """Formule proposée par un prestataire pour l'un de ses services (en général 3 : de la plus simple à la plus
    complète). Le Tarif reste le prix de base du service ; sans formule, la vitrine en déduit une du Tarif."""

    class Unite(models.TextChoices):
        PAR_PERSONNE = "PAR_PERSONNE", "Par personne"
        FORFAIT = "FORFAIT", "Forfait"
        PAR_AGENT = "PAR_AGENT", "Par agent"

    prestataire = models.ForeignKey(Prestataire, on_delete=models.CASCADE, related_name="formules")
    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="formules")
    nom = models.CharField(max_length=60)
    description = models.CharField(max_length=200, blank=True)
    prix = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    unite = models.CharField("unité", max_length=12, choices=Unite.choices, default=Unite.FORFAIT)
    ordre = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["prestataire", "service", "ordre", "pk"]
        verbose_name = "formule"

    def __str__(self):
        return f"{self.prestataire} · {self.service.nom} · {self.nom}"

    def clean(self):
        erreurs = {}
        if self.prix is not None and self.prix <= 0:
            erreurs["prix"] = "Le prix doit être strictement supérieur à 0."
        if self.prestataire_id and self.service_id and not PrestataireService.objects.filter(
                prestataire_id=self.prestataire_id, service_id=self.service_id).exists():
            erreurs["service"] = f"{self.prestataire} ne propose pas ce service."
        if erreurs:
            raise ValidationError(erreurs)


# =====================================================================================================
#  « Mon événement » (suivi côté organisateur) : budget, notes privées, prestataires masqués
# =====================================================================================================
class BudgetEvenement(models.Model):
    """Budget maximum que l'organisateur s'accorde pour les prestataires d'un événement."""
    evenement = models.OneToOneField(Evenement, on_delete=models.CASCADE, related_name="budget_prestataires")
    organisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                     related_name="budgets_prestataires")
    montant_max = models.DecimalField("budget maximum", max_digits=12, decimal_places=2,
                                      validators=[MinValueValidator(0)])
    maj = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "budget prestataires d'un événement"

    def __str__(self):
        return f"Budget de {self.evenement} : {self.montant_max} DT"


class NotePrivee(models.Model):
    """Note privée d'un organisateur sur un prestataire (visible par lui seul)."""
    organisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                     related_name="notes_prestataires")
    prestataire = models.ForeignKey(Prestataire, on_delete=models.CASCADE, related_name="notes_privees")
    texte = models.TextField(blank=True, max_length=3000)
    maj = models.DateTimeField("mise à jour", auto_now=True)

    class Meta:
        verbose_name = "note privée"
        constraints = [models.UniqueConstraint(fields=("organisateur", "prestataire"),
                                               name="note_privee_unique_par_organisateur")]

    def __str__(self):
        return f"Note de {self.organisateur} sur {self.prestataire}"


class PrestataireMasque(models.Model):
    """Liste noire d'un organisateur : le prestataire n'apparaît plus dans sa liste ni dans sa vitrine."""
    organisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                     related_name="prestataires_masques")
    prestataire = models.ForeignKey(Prestataire, on_delete=models.CASCADE, related_name="masques")
    raison = models.CharField("raison privée", max_length=200, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "prestataire masqué"
        verbose_name_plural = "prestataires masqués"
        ordering = ["-cree_le"]
        constraints = [models.UniqueConstraint(fields=("organisateur", "prestataire"),
                                               name="prestataire_masque_unique_par_organisateur")]

    def __str__(self):
        return f"{self.prestataire} masqué par {self.organisateur}"


class LieuEvenement(models.Model):
    """Lieu choisi par l'organisateur sur la carte du matching (Evenement reste en lecture seule)."""
    evenement = models.OneToOneField(Evenement, on_delete=models.CASCADE, related_name="lieu_carte")
    nom = models.CharField(max_length=120, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    rayon_km = models.PositiveSmallIntegerField("rayon (km)", default=80,
                                                validators=[MinValueValidator(10), MaxValueValidator(250)])
    maj = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "lieu de l'événement (carte)"

    def __str__(self):
        return f"{self.evenement} · {self.nom or 'lieu'} ({self.rayon_km} km)"
