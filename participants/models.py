import os
import uuid
from functools import partial

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.core.files.storage import FileSystemStorage
from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone

from evenements.models import Evenement


class TypeBillet(models.Model):
    """Catégorie de billet d'un événement (Standard, VIP, Étudiant…)."""
    evenement = models.ForeignKey(Evenement, on_delete=models.CASCADE, related_name="types_billet")
    nom = models.CharField(max_length=60)
    description = models.CharField(max_length=160, blank=True)
    prix = models.DecimalField(max_digits=8, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    quota = models.PositiveIntegerField(null=True, blank=True, help_text="Nombre maximum de places de ce type (vide = sans limite)")

    class Meta:
        verbose_name = "type de billet"
        ordering = ["prix"]

    def __str__(self):
        return f"{self.nom} – {self.prix} DT"

    @property
    def vendus(self):
        return self.inscriptions.filter(statut="CONFIRMEE").aggregate(n=models.Sum("quantite"))["n"] or 0

    @property
    def restants(self):
        return None if self.quota is None else max(0, self.quota - self.vendus)


class CategorieParticipant(models.TextChoices):
    """Catégorie d'un participant POUR UN ÉVÉNEMENT (la même personne peut être VIP ici et standard ailleurs).
    Distincte du rôle du compte (``Utilisateur.role``) et du type de billet (``TypeBillet``)."""
    STANDARD = "STANDARD", "Participant standard"
    VIP = "VIP", "VIP"
    INVITE = "INVITE", "Invité"
    INTERVENANT = "INTERVENANT", "Intervenant"


class StockageDocuments(FileSystemStorage):
    """Stockage PRIVÉ des pièces déposées : dossier hors de MEDIA_ROOT, aucune URL publique (``base_url`` nul).
    Les fichiers ne sont servis que par ``DocumentTelechargerView``, après contrôle des droits."""

    @property
    def base_location(self):
        return str(getattr(settings, "PARTICIPANTS_DOCUMENTS_ROOT", settings.BASE_DIR / "storage" / "documents_participants"))

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    @property
    def base_url(self):
        return None


BADGE_PHOTO_TAILLE_MAX = 3 * 1024 * 1024          # 3 Mo
BADGE_PHOTO_FORMATS = {"JPEG": b"\xff\xd8\xff", "PNG": b"\x89PNG\r\n\x1a\n", "WEBP": b"RIFF"}
BADGE_PHOTO_COTE = 480                             # px : la photo est recadrée en carré puis réduite
BADGE_PHOTO_DIMENSION_MAX = 6000


def traiter_photo_badge(fichier):
    """Vérifie RÉELLEMENT une photo de badge (contenu décodé avec Pillow, pas seulement l'extension) et retourne un
    ``ContentFile`` JPEG propre : carré recadré, orientation corrigée, métadonnées (EXIF, GPS) supprimées.
    Lève ValidationError (message clair) si le fichier est trop gros, n'est pas une image JPEG/PNG/WebP ou est corrompu."""
    from io import BytesIO

    from django.core.files.base import ContentFile
    from PIL import Image, ImageOps, UnidentifiedImageError

    if fichier.size > BADGE_PHOTO_TAILLE_MAX:
        raise ValidationError("Photo trop volumineuse : 3 Mo au maximum.")
    debut = fichier.read(12)
    fichier.seek(0)
    if not any(debut.startswith(sig) for sig in BADGE_PHOTO_FORMATS.values()):
        raise ValidationError("Format non accepté : choisissez une photo JPG, PNG ou WebP.")
    try:
        with Image.open(fichier) as img:
            if img.format not in BADGE_PHOTO_FORMATS:
                raise ValidationError("Format non accepté : choisissez une photo JPG, PNG ou WebP.")
            if max(img.size) > BADGE_PHOTO_DIMENSION_MAX:
                raise ValidationError("Image trop grande : 6000 pixels au maximum de chaque côté.")
            img.load()                                          # décode vraiment les pixels (détecte la corruption)
            img = ImageOps.exif_transpose(img)
            fond = Image.new("RGB", img.size, (255, 253, 249))   # PNG/WebP transparents : fond ivoire
            rgba = img.convert("RGBA")
            fond.paste(rgba, mask=rgba.getchannel("A"))
            carre = ImageOps.fit(fond, (BADGE_PHOTO_COTE, BADGE_PHOTO_COTE), Image.LANCZOS, centering=(.5, .4))
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise ValidationError("Ce fichier n'est pas une image valide.")
    sortie = BytesIO()
    carre.save(sortie, "JPEG", quality=88, optimize=True)       # nouvelle image : rien de l'original n'est conservé
    return ContentFile(sortie.getvalue(), name="photo.jpg")


def chemin_photo_badge(instance, nom):
    return f"badges/{instance.pk}/{uuid.uuid4().hex}.jpg"


class InscriptionQuerySet(models.QuerySet):
    def assistees(self):
        """Réservations dont l'assistance est établie : confirmée, présence réellement enregistrée, et événement
        commencé. Seule définition de « assisté » (historique, compteurs, tableaux de bord, avis)."""
        return self.filter(statut="CONFIRMEE", present=True, evenement__date_debut__lte=timezone.now())


MESSAGE_ACCORD_PLACES = ("Événement sur invitation : ajouter des places demande l'accord de l'organisateur. "
                         "Vous pouvez seulement réduire leur nombre.")
MESSAGE_ACCORD_BILLET = "Événement sur invitation : changer de type de billet demande l'accord de l'organisateur."


class Inscription(models.Model):
    """Classe d'association Participant–Événement. Le code sert de billet (QR)."""
    Categorie = CategorieParticipant

    class Statut(models.TextChoices):
        CONFIRMEE = "CONFIRMEE", "Confirmée"
        ATTENTE = "ATTENTE", "Liste d'attente"
        ANNULEE = "ANNULEE", "Annulée"

    evenement = models.ForeignKey(Evenement, on_delete=models.CASCADE, related_name="inscriptions")
    participant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="inscriptions")
    date_inscription = models.DateTimeField(auto_now_add=True)
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.CONFIRMEE)
    type_billet = models.ForeignKey(TypeBillet, on_delete=models.RESTRICT, null=True, blank=True, related_name="inscriptions")
    quantite = models.PositiveSmallIntegerField("nombre de places", default=1,
                                                validators=[MinValueValidator(1), MaxValueValidator(10)])
    montant = models.DecimalField(max_digits=10, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    code_promo = models.ForeignKey("evenements.CodePromo", null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="inscriptions", verbose_name="code promo utilisé")
    code_billet = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    present = models.BooleanField(default=False)
    absent = models.BooleanField("absent", default=False, help_text="Absence constatée par l'organisateur (exclusif de « présent »).")
    categorie = models.CharField("catégorie", max_length=12, choices=CategorieParticipant.choices,
                                 default=CategorieParticipant.STANDARD)
    badge_nom = models.CharField("nom sur le badge", max_length=60, blank=True)
    badge_organisation = models.CharField("organisation / fonction", max_length=60, blank=True)
    date_annulation = models.DateTimeField(null=True, blank=True)
    badge_photo = models.FileField("photo du badge", upload_to=chemin_photo_badge, storage=StockageDocuments(), blank=True,
                                   help_text="Facultative. Image privée : seuls le titulaire et l'organisateur la voient.")

    objects = InscriptionQuerySet.as_manager()

    class Meta:
        ordering = ["date_inscription"]
        constraints = [
            # Une seule réservation ACTIVE par (événement, participant) : les réservations annulées sont conservées
            # (historique) et le participant peut se réinscrire avec une nouvelle ligne.
            models.UniqueConstraint(fields=["evenement", "participant"], condition=~models.Q(statut="ANNULEE"),
                                    name="une_inscription_active_par_evenement"),
        ]

    def __str__(self):
        return f"{self.participant} – {self.evenement}"

    def get_absolute_url(self):
        return reverse("participants:billet", args=[self.code_billet])

    # ---- pièce d'identité obligatoire (seul document exigé ; les autres types restent facultatifs) ----
    @property
    def piece_identite(self):
        """Dernière pièce d'identité déposée et non refusée, ou None (documents préchargés réutilisés)."""
        valides = [d for d in self.documents.all() if d.type_document == Document.Type.IDENTITE
                   and d.statut != Document.Statut.REFUSE]
        return max(valides, key=lambda d: (d.date_depot, d.pk)) if valides else None

    @property
    def piece_identite_manquante(self):
        """Vrai si la réservation est active (confirmée ou en attente) et qu'aucune pièce d'identité acceptable
        n'a été déposée : le participant doit la fournir avant de pouvoir utiliser son badge."""
        return self.statut != self.Statut.ANNULEE and self.piece_identite is None

    @property
    def code_court(self):
        return str(self.code_billet).split("-")[0].upper()

    @property
    def position_attente(self):
        """Rang (1 = prochaine à être servie) dans la liste d'attente de l'événement, None si la réservation n'est pas
        en attente. Même ordre que la promotion de ``annuler()`` : date d'inscription, puis identifiant."""
        if self.statut != self.Statut.ATTENTE:
            return None
        avant = (models.Q(date_inscription__lt=self.date_inscription)
                 | models.Q(date_inscription=self.date_inscription, pk__lt=self.pk))
        return type(self).objects.filter(evenement_id=self.evenement_id, statut=self.Statut.ATTENTE).filter(avant).count() + 1

    # ---- présence (règles temporelles, heure de Django : timezone.now() est en UTC, comparé aux dates en base) ----
    @property
    def evenement_commence(self):
        return self.evenement.date_debut <= timezone.now()

    def motif_refus_pointage(self):
        """Pourquoi on ne peut pas marquer cette réservation présente ou absente, ou None. Appliqué côté serveur par le
        check-in (QR ou saisie) et par la page Présences."""
        if self.statut != self.Statut.CONFIRMEE:
            return "Seule une réservation confirmée peut être pointée."
        if not self.evenement_commence:
            debut = timezone.localtime(self.evenement.date_debut)
            return f"L'événement n'a pas encore commencé (début le {debut:%d/%m/%Y à %H:%M}) : pointage impossible."
        return None

    @property
    def etat_presence(self):
        """None (réservation non confirmée), « a_venir » (début pas encore arrivé, quoi que dise le drapeau),
        « assiste » (présence enregistrée), « absent » (absence enregistrée), « non_pointe » (événement terminé sans
        pointage) ou « en_cours » (commencé, pas encore pointé)."""
        if self.statut != self.Statut.CONFIRMEE:
            return None
        if not self.evenement_commence:
            return "a_venir"
        if self.present:
            return "assiste"
        if self.absent:
            return "absent"
        return "non_pointe" if self.evenement.date_fin < timezone.now() else "en_cours"

    @property
    def assiste(self):
        return self.etat_presence == "assiste"

    def clean(self):
        if (self.present or self.absent) and self.pk:
            motif = self.motif_refus_pointage()
            if motif:
                raise ValidationError(motif)

    @property
    def peut_donner_avis(self):
        """Réservation confirmée, pas encore notée, d'un participant dont la PRÉSENCE a été enregistrée à un événement
        maintenant terminé. Même règle que ``AvisCreateView`` ; utilisée par les gabarits (lien « Donner un avis »)."""
        return (self.assiste and not hasattr(self, "avis") and self.evenement.date_fin < timezone.now())

    @classmethod
    def conflit_horaire(cls, participant, evenement):
        """Réservation active (confirmée ou en attente) à un AUTRE événement qui chevauche celui-ci, ou None.
        Rapproche le compte lui-même, mais aussi tout compte partageant la même adresse e-mail ou le même
        téléphone (non vides). Deux événements qui se suivent sans se recouvrir ne sont pas en conflit."""
        from django.contrib.auth import get_user_model

        comptes = models.Q(pk=participant.pk)
        if participant.email:
            comptes |= models.Q(email__iexact=participant.email)
        if getattr(participant, "telephone", ""):
            comptes |= models.Q(telephone=participant.telephone)
        ids = get_user_model().objects.filter(comptes).values("pk")
        return (cls.objects.filter(participant__in=ids)
                .exclude(statut=cls.Statut.ANNULEE).exclude(evenement_id=evenement.pk)
                .exclude(evenement__statut="ANNULE")
                .filter(evenement__date_debut__lt=evenement.date_fin, evenement__date_fin__gt=evenement.date_debut)
                .select_related("evenement").first())

    @classmethod
    def verifier_horaire(cls, participant, evenement):
        """Lève ValidationError (message clair) si le participant est déjà pris au même moment."""
        autre = cls.conflit_horaire(participant, evenement)
        if autre is None:
            return
        debut, fin = timezone.localtime(autre.evenement.date_debut), timezone.localtime(autre.evenement.date_fin)
        quand = f"du {debut:%d/%m/%Y %H:%M} au {fin:%d/%m/%Y %H:%M}"
        if autre.participant_id == participant.pk:
            raise ValidationError(f"Vous êtes déjà inscrit à « {autre.evenement.titre} » ({quand}), "
                                  "qui a lieu en même temps que cet événement.")
        raise ValidationError("Cette adresse e-mail ou ce numéro de téléphone est déjà associé à une inscription à "
                              f"« {autre.evenement.titre} » ({quand}), au même moment que cet événement.")

    @classmethod
    def inscrire(cls, evenement, participant, type_billet=None, quantite=1, categorie=None, code_promo=None,
                 par_organisateur=False):
        """Règle métier : s'il n'y a plus assez de places, la réservation passe en liste d'attente.

        Tout se fait dans une transaction, avec un verrou sur la ligne de l'événement :
        deux réservations simultanées ne peuvent pas dépasser la capacité ni le quota d'un type de billet.
        Lève ValidationError si le participant a déjà une réservation active, s'il est pris au même moment par un
        autre événement, ou si le quota du type est épuisé. Une ancienne réservation annulée est conservée
        (historique) : la réinscription crée une nouvelle ligne.

        Ajouts « atelier » : les ventes doivent être ouvertes ; au-delà de ``groupe_max`` places la réservation
        est refusée ; sur un événement « sur invitation », la réservation devient une demande (statut « en attente »)
        que l'organisateur accepte ou refuse ; le prix est celui du moment (early-bird) et le code promo,
        vérifié sous verrou, est compté une fois.

        ``par_organisateur`` : ajout ou invitation décidés par l'organisateur. L'accord est donc déjà donné et
        l'ouverture des ventes (réglage destiné au public) ne s'applique pas. Capacité, quotas et places
        maximum restent vérifiés.
        """
        with transaction.atomic():
            evenement = Evenement.objects.select_for_update().get(pk=evenement.pk)
            existantes = cls.objects.filter(evenement=evenement, participant=participant)
            if existantes.exclude(statut=cls.Statut.ANNULEE).exists():
                raise ValidationError("Vous avez déjà une réservation pour cet événement.")
            cls.verifier_horaire(participant, evenement)
            if type_billet is not None:
                type_billet = TypeBillet.objects.get(pk=type_billet.pk, evenement=evenement)
                if type_billet.restants is not None and quantite > type_billet.restants:
                    raise ValidationError(f"Il ne reste que {type_billet.restants} billet(s) « {type_billet.nom} ».")
            if not (par_organisateur or evenement.ventes_ouvertes):
                raise ValidationError("Les ventes ouvrent le "
                                      f"{timezone.localtime(evenement.ventes_debut):%d/%m/%Y à %H:%M}.")
            if quantite > evenement.groupe_max:
                raise ValidationError(f"{evenement.groupe_max} place(s) au maximum par réservation.")
            montant = evenement.prix_unitaire(type_billet) * quantite
            if code_promo is not None:
                code_promo = evenement.codes_promo.select_for_update().get(pk=code_promo.pk)
                if code_promo.epuise:
                    raise ValidationError(f"Le code {code_promo.code} n'est plus valable.")
                montant = code_promo.appliquer(montant)
                code_promo.utilisations += 1
                code_promo.save(update_fields=["utilisations"])
            a_approuver = evenement.acces == Evenement.Acces.INVITATION and not par_organisateur
            if a_approuver or evenement.places_restantes < quantite:
                statut = cls.Statut.ATTENTE
            else:
                statut = cls.Statut.CONFIRMEE
            if categorie is None:      # un billet « VIP » donne par défaut la catégorie VIP ; modifiable ensuite
                vip = type_billet is not None and "vip" in type_billet.nom.lower()
                categorie = CategorieParticipant.VIP if vip else CategorieParticipant.STANDARD
            return cls.objects.create(evenement=evenement, participant=participant, type_billet=type_billet,
                                      quantite=quantite, montant=montant, statut=statut, categorie=categorie,
                                      code_promo=code_promo)

    def annuler(self):
        """Libère les places et confirme, dans l'ordre d'inscription, les réservations en attente
        qui tiennent dans les places libérées (capacité de l'événement ET quota de leur type de billet)."""
        with transaction.atomic():
            evenement = Evenement.objects.select_for_update().get(pk=self.evenement_id)
            actuelle = type(self).objects.get(pk=self.pk)
            if actuelle.statut == self.Statut.ANNULEE:
                self.statut = actuelle.statut
                return
            etait_confirmee = actuelle.statut == self.Statut.CONFIRMEE
            self.statut = self.Statut.ANNULEE
            self.date_annulation = timezone.now()
            self.save(update_fields=["statut", "date_annulation"])
            actuelle.liberer_code_promo()
            if not etait_confirmee:
                return
            self._promouvoir_liste_attente(evenement)

    def liberer_code_promo(self):
        """Rend l'utilisation du code promo comptée par ``inscrire()`` (jamais en dessous de 0).
        À appeler quand la réservation passe à ANNULEE, dans la même transaction : le code est verrouillé
        (select_for_update) pour que deux annulations simultanées ne faussent pas le compteur."""
        from evenements.models import CodePromo

        if not self.code_promo_id:
            return
        with transaction.atomic():
            code = CodePromo.objects.select_for_update().filter(pk=self.code_promo_id).first()
            if code is not None and code.utilisations > 0:
                code.utilisations -= 1
                code.save(update_fields=["utilisations"])

    # ---- modification de la réservation par le participant ----
    def motif_refus_modification(self):
        """Message expliquant pourquoi la réservation n'est plus modifiable, ou None si elle l'est."""
        if self.statut == self.Statut.ANNULEE:
            return "Une réservation annulée ne peut pas être modifiée."
        if self.evenement.date_debut <= timezone.now():
            return "L'événement a déjà commencé : la réservation ne peut plus être modifiée."
        return None

    @property
    def modifiable(self):
        return self.motif_refus_modification() is None

    @property
    def soumise_a_accord(self):
        """Sur invitation, le billet et les places d'une réservation confirmée sont ceux que l'organisateur a
        accordés : le participant ne peut que réduire le nombre de places."""
        return (self.statut == self.Statut.CONFIRMEE
                and self.evenement.acces == Evenement.Acces.INVITATION)

    def modifier(self, type_billet, quantite, par_organisateur=False):
        """Change le type de billet et/ou le nombre de places, puis recalcule le montant (prix × quantité).

        Même protection que ``inscrire()`` : transaction + verrou sur la ligne de l'événement, donc deux
        modifications ou réservations simultanées ne peuvent pas dépasser la capacité ni un quota.
        ``type_billet`` est obligatoire si l'événement propose des types (None sinon : prix de l'événement).
        Lève ValidationError si la réservation est annulée ou l'événement commencé, si le type est inconnu, ou s'il
        ne reste pas assez de places (capacité de l'événement ET quota du type). Pas de nouvelle liste d'attente :
        une réservation confirmée qui ne tient plus est refusée, jamais rétrogradée.
        Si des places se libèrent (quantité réduite, changement de type), la liste d'attente est servie dans
        l'ordre d'inscription, avec la même règle que ``annuler()`` (capacité ET quota de leur type).
        Sur invitation, augmenter les places ou changer le type de billet d'une réservation confirmée est réservé à
        l'organisateur (``par_organisateur``) ; les autres règles s'appliquent aussi à lui.
        """
        with transaction.atomic():
            evenement = Evenement.objects.select_for_update().get(pk=self.evenement_id)
            actuelle = type(self).objects.select_related("evenement", "type_billet").get(pk=self.pk)
            motif = actuelle.motif_refus_modification()
            if motif:
                raise ValidationError(motif)
            if type_billet is not None:
                try:
                    type_billet = TypeBillet.objects.get(pk=type_billet.pk, evenement=evenement)
                except TypeBillet.DoesNotExist:
                    raise ValidationError("Ce type de billet n'existe pas pour cet événement.")
            type_id = type_billet.pk if type_billet else None
            actuelle.evenement = evenement                            # réglages lus sous verrou
            accord_requis = not par_organisateur and actuelle.soumise_a_accord
            if accord_requis and type_id != actuelle.type_billet_id:
                raise ValidationError(MESSAGE_ACCORD_BILLET)
            # un billet accordé sans type (invitation acceptée) peut le rester tant que l'organisateur ne le change pas
            if type_billet is None and not accord_requis and evenement.types_billet.exists():
                raise ValidationError("Choisissez un type de billet.")
            if type_id == actuelle.type_billet_id and quantite == actuelle.quantite:
                return self                                           # rien à changer
            if accord_requis and quantite > actuelle.quantite:
                raise ValidationError(MESSAGE_ACCORD_PLACES)
            if quantite > evenement.groupe_max:                       # même règle que inscrire()
                raise ValidationError(f"{evenement.groupe_max} place(s) au maximum par réservation.")

            confirmee = actuelle.statut == self.Statut.CONFIRMEE
            if confirmee:                                             # une réservation en attente ne retient aucune place
                disponibles = evenement.places_restantes + actuelle.quantite
                if quantite > disponibles:
                    raise ValidationError(f"Plus assez de places : {disponibles} au maximum pour votre réservation.")
            if type_billet is not None and type_billet.quota is not None:
                deja = actuelle.quantite if confirmee and type_id == actuelle.type_billet_id else 0
                if quantite > type_billet.restants + deja:
                    raise ValidationError(f"Il ne reste que {type_billet.restants + deja} billet(s) « {type_billet.nom} ».")

            montant = evenement.prix_unitaire(type_billet) * quantite
            if actuelle.code_promo_id:                                # le code déjà utilisé reste appliqué
                montant = actuelle.code_promo.appliquer(montant)
            self.type_billet, self.quantite, self.montant = type_billet, quantite, montant
            self.save(update_fields=["type_billet", "quantite", "montant"])
            self._promouvoir_liste_attente(evenement)
            self.refresh_from_db(fields=["statut"])                   # elle-même a pu être promue
            return self

    @classmethod
    def _promouvoir_liste_attente(cls, evenement):
        """Confirme, dans l'ordre d'inscription, les réservations en attente qui tiennent dans les places libres
        (capacité de l'événement ET quota de leur type de billet). Seul point de promotion : appelée par
        ``annuler()`` et ``modifier()``, toujours dans leur transaction, sous le verrou de l'événement.

        Chaque participant promu reçoit un e-mail, envoyé seulement après la validation de la transaction
        (``transaction.on_commit``) : rien n'est envoyé si la transaction échoue. Retourne les réservations promues.
        """
        from .notifications import notifier_promotion          # import tardif : notifications importe ce module

        promues = []
        if evenement.acces == Evenement.Acces.INVITATION:        # sur invitation : c'est l'organisateur qui décide
            return promues
        for attente in (evenement.inscriptions.filter(statut=cls.Statut.ATTENTE)
                        .select_related("type_billet").order_by("date_inscription", "pk")):
            if attente.quantite > evenement.places_restantes:
                continue
            t = attente.type_billet
            if t is not None and t.restants is not None and attente.quantite > t.restants:
                continue
            attente.statut = cls.Statut.CONFIRMEE
            attente.save(update_fields=["statut"])
            transaction.on_commit(partial(notifier_promotion, attente.pk))
            promues.append(attente)
        return promues

    # ---- transfert du billet à un autre utilisateur ----
    def motif_refus_transfert(self):
        """Message expliquant pourquoi la réservation ne peut pas être transférée, ou None si elle peut l'être."""
        if self.statut == self.Statut.ANNULEE:
            return "Une réservation annulée ne peut pas être transférée."
        if self.statut != self.Statut.CONFIRMEE:
            return "Seule une réservation confirmée peut être transférée."
        if self.present:
            return "Ce billet a déjà été scanné à l'entrée : il ne peut plus être transféré."
        if self.evenement.date_debut <= timezone.now():
            return "L'événement a déjà commencé : le billet ne peut plus être transféré."
        return None

    @property
    def transferable(self):
        return self.motif_refus_transfert() is None

    def transferer(self, destinataire):
        """Donne la réservation à ``destinataire`` (un utilisateur existant et actif).

        Même protection que ``inscrire()`` : transaction + verrou sur la ligne de l'événement.
        Un nouveau ``code_billet`` est généré (l'ancien QR ne marche plus) et ``present`` est remis à False.
        Type de billet, quantité, montant et date d'inscription (donc la place dans l'ordre) sont conservés.
        Une éventuelle ligne ANNULEE du destinataire est conservée (historique). Lève ValidationError en cas de refus.
        """
        with transaction.atomic():
            Evenement.objects.select_for_update().get(pk=self.evenement_id)
            actuelle = type(self).objects.select_related("evenement").get(pk=self.pk)
            motif = actuelle.motif_refus_transfert()
            if motif:
                raise ValidationError(motif)
            if destinataire is None or not destinataire.is_active:
                raise ValidationError("Destinataire introuvable.")
            if destinataire.pk == actuelle.participant_id:
                raise ValidationError("Vous ne pouvez pas vous transférer votre propre billet.")
            siennes = type(self).objects.filter(evenement_id=self.evenement_id, participant=destinataire)
            if siennes.exclude(statut=self.Statut.ANNULEE).exists():
                raise ValidationError(f"{destinataire} a déjà une réservation pour cet événement.")
            self.verifier_horaire(destinataire, actuelle.evenement)
            self.participant, self.code_billet, self.present = destinataire, uuid.uuid4(), False
            self.save(update_fields=["participant", "code_billet", "present"])
            return self


class Avis(models.Model):
    inscription = models.OneToOneField(Inscription, on_delete=models.CASCADE, related_name="avis")
    note = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    commentaire = models.TextField(blank=True)
    date = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "avis"

    def __str__(self):
        return f"{self.note}/5 – {self.inscription}"


# ======================================================================================================
# Invitations, documents, favoris, réclamations
# ======================================================================================================
class Invitation(models.Model):
    """Invitation envoyée par l'organisateur à un utilisateur existant : accepter crée la réservation."""

    class Statut(models.TextChoices):
        EN_ATTENTE = "EN_ATTENTE", "En attente"
        ACCEPTEE = "ACCEPTEE", "Acceptée"
        REFUSEE = "REFUSEE", "Refusée"

    evenement = models.ForeignKey(Evenement, on_delete=models.CASCADE, related_name="invitations")
    invite = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="invitations_recues")
    envoyee_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                    related_name="invitations_envoyees")
    categorie = models.CharField("catégorie proposée", max_length=12, choices=CategorieParticipant.choices,
                                 default=CategorieParticipant.INVITE)
    message = models.CharField(max_length=300, blank=True)
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.EN_ATTENTE)
    date_envoi = models.DateTimeField(auto_now_add=True)
    date_reponse = models.DateTimeField(null=True, blank=True)
    inscription = models.ForeignKey(Inscription, null=True, blank=True, on_delete=models.SET_NULL, related_name="invitations")

    class Meta:
        ordering = ["-date_envoi", "-pk"]
        constraints = [models.UniqueConstraint(fields=["evenement", "invite"], condition=models.Q(statut="EN_ATTENTE"),
                                               name="une_invitation_en_attente_par_invite")]

    def __str__(self):
        return f"{self.invite} → {self.evenement}"

    def motif_refus_reponse(self):
        """Pourquoi on ne peut plus répondre à cette invitation, ou None."""
        if self.statut != self.Statut.EN_ATTENTE:
            return "Vous avez déjà répondu à cette invitation."
        if self.evenement.statut != Evenement.Statut.PUBLIE or self.evenement.date_fin <= timezone.now():
            return "Cet événement n'accepte plus d'inscriptions : l'invitation n'est plus valable."
        return None

    @classmethod
    def envoyer(cls, evenement, invite, par, categorie=CategorieParticipant.INVITE, message=""):
        """Crée l'invitation (ValidationError si le destinataire est incohérent) puis lui écrit, après validation."""
        from .notifications import notifier_invitation

        with transaction.atomic():
            evenement = Evenement.objects.select_for_update().get(pk=evenement.pk)
            if evenement.statut != Evenement.Statut.PUBLIE or evenement.date_fin <= timezone.now():
                raise ValidationError("On ne peut inviter que sur un événement publié et non terminé.")
            if invite is None or not invite.is_active:
                raise ValidationError("Destinataire introuvable.")
            if invite.pk == getattr(par, "pk", None):
                raise ValidationError("Vous ne pouvez pas vous inviter vous-même.")
            if Inscription.objects.filter(evenement=evenement, participant=invite).exclude(statut=Inscription.Statut.ANNULEE).exists():
                raise ValidationError(f"{invite} est déjà inscrit à cet événement.")
            if cls.objects.filter(evenement=evenement, invite=invite, statut=cls.Statut.EN_ATTENTE).exists():
                raise ValidationError(f"{invite} a déjà une invitation en attente pour cet événement.")
            invitation = cls.objects.create(evenement=evenement, invite=invite, envoyee_par=par, categorie=categorie,
                                            message=message.strip())
            transaction.on_commit(partial(notifier_invitation, invitation.pk))
            return invitation

    def accepter(self):
        """Accepte : crée la réservation (liste d'attente si l'événement est complet) avec la catégorie proposée."""
        from .notifications import notifier_reponse_invitation

        with transaction.atomic():
            actuelle = type(self).objects.select_related("evenement").select_for_update().get(pk=self.pk)
            motif = actuelle.motif_refus_reponse()
            if motif:
                raise ValidationError(motif)
            insc = Inscription.inscrire(actuelle.evenement, actuelle.invite, categorie=actuelle.categorie,
                                        par_organisateur=True)
            self.statut, self.date_reponse, self.inscription = self.Statut.ACCEPTEE, timezone.now(), insc
            self.save(update_fields=["statut", "date_reponse", "inscription"])
            transaction.on_commit(partial(notifier_reponse_invitation, self.pk))
            return insc

    def refuser(self):
        from .notifications import notifier_reponse_invitation

        with transaction.atomic():
            actuelle = type(self).objects.select_for_update().get(pk=self.pk)
            if actuelle.statut != self.Statut.EN_ATTENTE:
                raise ValidationError("Vous avez déjà répondu à cette invitation.")
            self.statut, self.date_reponse = self.Statut.REFUSEE, timezone.now()
            self.save(update_fields=["statut", "date_reponse"])
            transaction.on_commit(partial(notifier_reponse_invitation, self.pk))


TAILLE_MAX_DOCUMENT = 5 * 1024 * 1024
EXTENSIONS_DOCUMENT = {".pdf": (b"%PDF",), ".png": (b"\x89PNG",), ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",)}


def valider_document(fichier):
    """Extension autorisée (PDF, PNG, JPG), taille ≤ 5 Mo et signature du fichier cohérente avec son extension."""
    ext = os.path.splitext(fichier.name)[1].lower()
    if ext not in EXTENSIONS_DOCUMENT:
        raise ValidationError("Format non accepté : déposez un PDF, un PNG ou un JPG.")
    if fichier.size > TAILLE_MAX_DOCUMENT:
        raise ValidationError("Fichier trop volumineux : 5 Mo au maximum.")
    debut = fichier.read(8)
    fichier.seek(0)
    if not any(debut.startswith(sig) for sig in EXTENSIONS_DOCUMENT[ext]):
        raise ValidationError("Le contenu du fichier ne correspond pas à son extension.")


def chemin_document(instance, nom):
    return f"{instance.inscription_id}/{uuid.uuid4().hex}{os.path.splitext(nom)[1].lower()}"


class Document(models.Model):
    """Pièce justificative déposée par le participant pour sa réservation (privée)."""

    class Type(models.TextChoices):
        IDENTITE = "IDENTITE", "Pièce d'identité"
        JUSTIFICATIF = "JUSTIFICATIF", "Justificatif (étudiant, professionnel…)"
        AUTRE = "AUTRE", "Autre document"

    class Statut(models.TextChoices):
        EN_ATTENTE = "EN_ATTENTE", "À vérifier"
        VALIDE = "VALIDE", "Validé"
        REFUSE = "REFUSE", "Refusé"

    inscription = models.ForeignKey(Inscription, on_delete=models.CASCADE, related_name="documents")
    type_document = models.CharField("type", max_length=12, choices=Type.choices, default=Type.IDENTITE)
    fichier = models.FileField(upload_to=chemin_document, storage=StockageDocuments(), validators=[valider_document])
    nom_original = models.CharField(max_length=150, blank=True)
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.EN_ATTENTE)
    remarque = models.CharField("remarque de l'organisateur", max_length=200, blank=True)
    date_depot = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date_depot", "-pk"]

    def __str__(self):
        return f"{self.get_type_document_display()} – {self.inscription}"

    @property
    def modifiable_par_participant(self):
        """Remplacer / supprimer : tant que l'organisateur ne l'a pas validé et que la réservation est active."""
        return self.statut != self.Statut.VALIDE and self.inscription.statut != Inscription.Statut.ANNULEE


@receiver(post_delete, sender=Document)
def _supprimer_fichier_document(sender, instance, **kwargs):
    if instance.fichier:
        instance.fichier.delete(save=False)


@receiver(post_delete, sender=Inscription)
def _supprimer_photo_badge(sender, instance, **kwargs):
    if instance.badge_photo:
        instance.badge_photo.delete(save=False)


class Favori(models.Model):
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="favoris")
    evenement = models.ForeignKey(Evenement, on_delete=models.CASCADE, related_name="favoris")
    date = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-pk"]
        verbose_name_plural = "favoris"
        constraints = [models.UniqueConstraint(fields=["utilisateur", "evenement"], name="un_favori_par_evenement")]

    def __str__(self):
        return f"{self.utilisateur} ♥ {self.evenement}"


class Reclamation(models.Model):
    """Réclamation d'un participant au sujet d'un événement ; traitée par l'organisateur (ou l'admin)."""

    class Statut(models.TextChoices):
        OUVERTE = "OUVERTE", "Ouverte"
        EN_COURS = "EN_COURS", "En cours de traitement"
        RESOLUE = "RESOLUE", "Résolue"
        REJETEE = "REJETEE", "Rejetée"

    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reclamations")
    evenement = models.ForeignKey(Evenement, on_delete=models.CASCADE, related_name="reclamations")
    objet = models.CharField(max_length=120)
    message = models.TextField()
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.OUVERTE)
    reponse = models.TextField(blank=True)
    traitee_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="reclamations_traitees")
    date_creation = models.DateTimeField(auto_now_add=True)
    date_reponse = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-date_creation", "-pk"]

    def __str__(self):
        return f"{self.objet} ({self.get_statut_display()})"
