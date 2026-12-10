from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import render
from django.utils import timezone
from django.contrib import messages
from django.urls import reverse, reverse_lazy
from django.views.generic import CreateView, TemplateView
from django.db.models import Count, Min

from evenements.models import Categorie, DemandeEvenement, Evenement
from participants.models import Inscription
from prestataires.models import Prestataire, Reservation
from ressources.models import Affectation

from . import permissions
from .forms import ContactForm
from .models import MessageContact


class HomeView(TemplateView):
    """Page d'accueil publique : hero en colonnes de photos, carrousel « Nos univers », panneaux des prestataires, appel au contact."""
    template_name = "core/home.html"

    DOSSIER = "img/accueil/"
    # Hero : 4 colonnes de photos qui défilent en boucle (1 et 3 vers le haut, 2 et 4 vers le bas)
    HERO_COLONNES = [["candles.jpg", "wedding_reception.jpg", "wedding_cake.jpg", "wedding_bouquet.jpg"],
                     ["gala.jpg", "table_seeting.jpg", "wedding_hanging_dress.jpg", "sparkles.jpg"],
                     ["venue.jpg", "candles_settings.jpg", "champagne_glasses.jpg", "pexels-nudethephotographer-37987881.jpg"],
                     ["decor.jpg", "dinner_table.jpg", "wedding_detail.png", "traiteur1.jpg"]]
    # Carrousel 3D « Nos univers » : (libellé, image)
    UNIVERS = [("Mariages", "wedding_reception.jpg"), ("Réceptions", "venue.jpg"), ("Galas", "gala.jpg"),
               ("Conférences", "conference.jpg"), ("Concerts", "concert.jpg")]
    DESCRIPTIONS = {"Mariages": "Cérémonies et réceptions, du lieu au dernier slow.",
                    "Réceptions": "Dîners, fiançailles et fêtes de famille autour d'une belle table.",
                    "Galas": "Soirées d'exception, lustres et tenues de soirée.",
                    "Conférences": "Séminaires et congrès organisés dans les moindres détails.",
                    "Concerts": "Scènes, lumières et foules en fête."}

    # Image de chaque prestataire selon le type de son service principal ; si le type manque ou si l'image
    # est déjà prise par un autre prestataire, on prend la suivante libre dans la réserve.
    IMAGES_SERVICE = {"TRAITEUR": "traiteur1.jpg", "SON": "concert.jpg", "LUMIERE": "candles_settings.jpg",
                      "DECOR": "decor.jpg", "PHOTO": "photographer.jpg", "SECURITE": "conference.jpg"}
    IMAGES_RESERVE = ["wedding_cake.jpg", "wedding_bouquet.jpg", "wedding_hanging_dress.jpg",
                      "table_seeting.jpg", "wedding_detail.png"]

    @classmethod
    def _image_prestataire(cls, service, prises):
        image = cls.IMAGES_SERVICE.get(service.type) if service else None
        if image is None or image in prises:
            libres = [i for i in cls.IMAGES_RESERVE if i not in prises]
            image = libres[0] if libres else cls.IMAGES_RESERVE[len(prises) % len(cls.IMAGES_RESERVE)]
        prises.add(image)
        return image

    @staticmethod
    def _categorie(libelle, categories):
        """pk de la catégorie au nom équivalent (insensible à la casse, « Mariages » → « Mariage »), sinon None."""
        cle = libelle.casefold()
        return categories.get(cle) or categories.get(cle.rstrip("s"))

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        liste = reverse("evenements:liste")
        categories = {nom.casefold(): pk for pk, nom in Categorie.objects.values_list("pk", "nom")}
        ctx["hero_colonnes"] = [[self.DOSSIER + i for i in col] for col in self.HERO_COLONNES]
        ctx["univers"] = []
        # événements publiés à venir, par catégorie : nombre et date du prochain (info réelle de la fiche « univers actif »)
        a_venir = {c["categorie"]: c for c in Evenement.objects.publies().filter(date_debut__gte=timezone.now())
                   .values("categorie").annotate(nb=Count("pk"), prochain=Min("date_debut"))}
        for libelle, image in self.UNIVERS:
            pk = self._categorie(libelle, categories)
            stats = a_venir.get(pk) if pk else None
            # pas de catégorie du même nom en base : carte sans lien (sinon doublon de « Tous les événements »)
            ctx["univers"].append({"nom": libelle, "image": self.DOSSIER + image,
                                   "url": f"{liste}?categorie={pk}" if pk else None,
                                   "description": self.DESCRIPTIONS.get(libelle, ""),
                                   "nb": stats["nb"] if stats else 0,
                                   "prochain": stats["prochain"] if stats else None})
        # Panneaux « Nos prestataires » : prestataires approuvés de la base (6 au plus), avec les images de l'accueil
        ctx["prestataires"] = []
        prises = set()
        for p in Prestataire.objects.approuves().prefetch_related("services")[:6]:
            service = p.service_principal
            ctx["prestataires"].append({"nom": p.nom, "service": service.nom if service else "",
                                        "url": p.get_absolute_url(),
                                        "image": self.DOSSIER + self._image_prestataire(service, prises)})
        return ctx


class DashboardView(LoginRequiredMixin, TemplateView):
    """Tableau de bord adapté au rôle de l'utilisateur connecté."""
    template_name = "core/dashboard.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        u = self.request.user
        # Blocs affichés : décidés ici avec core.permissions (le template ne teste aucun rôle).
        ctx.update(vue_agence=permissions.peut_organiser(u), vue_prestataire=permissions.est_prestataire(u),
                   vue_client=permissions.est_client(u), vue_billets=permissions.peut_reserver_billet(u))
        # Tâche 16 : métiers de l'agence (indicateurs propres à chaque rôle) et incitation à activer Face ID
        ctx.update(vue_accueil=permissions.est_agent_accueil(u), vue_logistique=permissions.est_logistique(u),
                   vue_commercial=permissions.est_commercial(u), vue_comptable=permissions.est_comptable(u),
                   incitation_cle=permissions.incitation_cle_acces(u))
        ctx["vue_metier"] = any(ctx[k] for k in ("vue_accueil", "vue_logistique", "vue_commercial", "vue_comptable"))
        if ctx["vue_agence"]:
            evts = Evenement.objects.filter(organisateur=u) if not u.est_admin else Evenement.objects.all()
            ctx.update(
                nb_evenements=evts.count(),
                nb_publies=evts.filter(statut=Evenement.Statut.PUBLIE).count(),
                nb_inscrits=Inscription.objects.filter(evenement__in=evts, statut=Inscription.Statut.CONFIRMEE).count(),
                nb_reservations=Reservation.objects.filter(evenement__in=evts).count(),
                nb_affectations=Affectation.objects.filter(evenement__in=evts).count(),
                nb_demandes_a_traiter=permissions.demandes_visibles(u).filter(
                    statut__in=(DemandeEvenement.Statut.SOUMISE, DemandeEvenement.Statut.EN_ETUDE)).count(),
                mes_evenements=evts.select_related("lieu")[:8],
            )
            dates = evts.exclude(statut=Evenement.Statut.ANNULE)
        elif ctx["vue_prestataire"]:
            dates = self._prestataire(u, ctx)
        elif ctx["vue_client"]:
            dates = self._client(u, ctx)
        elif ctx["vue_metier"]:
            dates = self._metier(u, ctx)
        else:
            dates = Evenement.objects.filter(inscriptions__participant=u).exclude(
                inscriptions__statut=Inscription.Statut.ANNULEE)
        if ctx["vue_billets"]:   # ni le client ni le prestataire n'ont de billets
            mes = Inscription.objects.filter(participant=u)
            ctx["mes_inscriptions"] = mes.select_related("evenement", "evenement__lieu")[:8]
            ctx["nb_billets"] = mes.filter(statut=Inscription.Statut.CONFIRMEE).count()
            ctx["nb_attente"] = mes.filter(statut=Inscription.Statut.ATTENTE).count()
            ctx["nb_a_venir"] = mes.exclude(statut=Inscription.Statut.ANNULEE).filter(
                evenement__date_debut__gte=timezone.now()).count()
        ctx["calendrier"] = calendrier_du_mois(dates.distinct())
        return ctx

    @staticmethod
    def _prestataire(u, ctx):
        """Réservations de la fiche rattachée : à traiter, confirmées, à venir ; calendrier des confirmées."""
        S = Reservation.Statut
        resas = permissions.reservations_prestataire(u).select_related("evenement", "evenement__lieu", "service")
        a_venir = resas.filter(evenement__date_debut__gte=timezone.now()).exclude(statut=S.ANNULEE)
        fiche = permissions.fiche_prestataire(u)
        ctx.update(fiche=fiche, sans_fiche=fiche is None and permissions.est_prestataire(u),
                   nb_presta_demandees=resas.filter(statut=S.DEMANDEE).count(),
                   nb_presta_confirmees=resas.filter(statut=S.CONFIRMEE).count(),
                   nb_presta_a_venir=a_venir.count(),
                   prochaines_prestations=a_venir.order_by("evenement__date_debut")[:5])
        return Evenement.objects.filter(reservations__in=resas.filter(statut=S.CONFIRMEE))

    @staticmethod
    def _metier(u, ctx):
        """Tâche 16 : un indicateur clé par métier, et le calendrier des événements qui le concernent."""
        if ctx["vue_accueil"]:
            evenements = permissions.evenements_accueil(u)
            aujourd_hui = [e for e in evenements if timezone.localtime(e.date_debut).date() <= timezone.localdate()
                           <= timezone.localtime(e.date_fin).date()]
            ctx.update(evenements_accueil=evenements,
                       nb_entrees_jour=Inscription.objects.filter(evenement__in=aujourd_hui, present=True).count(),
                       nb_attendus_jour=Inscription.objects.filter(evenement__in=aujourd_hui,
                                                                   statut=Inscription.Statut.CONFIRMEE).count())
            return Evenement.objects.filter(agents_accueil=u).exclude(statut=Evenement.Statut.ANNULE)
        if ctx["vue_logistique"]:
            from ressources.services import conflits_a_venir
            conflits = conflits_a_venir()
            ctx.update(conflits=conflits[:5], nb_conflits=len(conflits),
                       nb_affectations_a_venir=Affectation.objects.filter(fin__gte=timezone.now()).count(),
                       nb_evenements_a_venir=Evenement.objects.filter(date_debut__gte=timezone.now())
                       .exclude(statut=Evenement.Statut.ANNULE).count())
            return Evenement.objects.exclude(statut=Evenement.Statut.ANNULE).filter(affectations__isnull=False)
        if ctx["vue_commercial"]:
            S = DemandeEvenement.Statut
            demandes = permissions.demandes_agence_visibles(u)
            ctx.update(nb_demandes_a_traiter=demandes.filter(statut__in=(S.SOUMISE, S.EN_ETUDE)).count(),
                       nb_devis_en_attente=demandes.filter(statut=S.DEVIS_PROPOSE).count(),
                       nb_mes_demandes=demandes.filter(responsable=u).count(),
                       demandes_recentes=demandes.order_by("-date_maj")[:6])
            return Evenement.objects.filter(demande__responsable=u)
        from .comptabilite import debut_du_mois, fin_du_mois, releve
        totaux = releve(debut_du_mois(), fin_du_mois())["totaux"]
        ctx.update(chiffre_mois=totaux["recettes"], totaux_mois=totaux, mois=debut_du_mois())
        return Evenement.objects.none()

    @staticmethod
    def _client(u, ctx):
        """Demandes en cours (par statut), devis en attente de réponse, événements commandés."""
        S = DemandeEvenement.Statut
        demandes = permissions.demandes_visibles(u)
        en_cours = demandes.filter(statut__in=DemandeEvenement.EN_COURS)
        commandes = u.evenements_commandes.select_related("lieu").order_by("date_debut")
        ctx.update(nb_demandes_en_cours=en_cours.count(),
                   demandes_par_statut=[{"libelle": S(code).label, "nb": n} for code, n in
                                        en_cours.values_list("statut").annotate(n=Count("pk")).order_by("statut")],
                   devis_en_attente=demandes.filter(statut=S.DEVIS_PROPOSE),
                   nb_evenements_commandes=commandes.count(), evenements_commandes=commandes[:8])
        return commandes.exclude(statut=Evenement.Statut.ANNULE)


def calendrier_du_mois(evenements):
    """Mois du prochain événement (sinon le mois courant), avec les jours où un événement a lieu."""
    import calendar
    from datetime import date

    aujourd_hui = timezone.localdate()
    prochain = evenements.filter(date_debut__gte=timezone.now()).order_by("date_debut").first()
    ref = timezone.localtime(prochain.date_debut).date() if prochain else aujourd_hui
    du_mois = [e for e in evenements.filter(date_debut__year=ref.year, date_debut__month=ref.month)
               .order_by("date_debut")]
    par_jour = {}
    for e in du_mois:
        par_jour.setdefault(timezone.localtime(e.date_debut).day, []).append(e)
    semaines = [[{"jour": j, "evts": par_jour.get(j, []), "aujourdhui": date(ref.year, ref.month, j) == aujourd_hui}
                 if j else None for j in semaine]
                for semaine in calendar.Calendar(firstweekday=0).monthdayscalendar(ref.year, ref.month)]
    return {"mois": date(ref.year, ref.month, 1), "semaines": semaines, "evenements": du_mois}


class AProposView(TemplateView):
    template_name = "core/a_propos.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["chiffres"] = {"evenements": Evenement.objects.publies().count(),
                           "billets": Inscription.objects.filter(statut=Inscription.Statut.CONFIRMEE).count(),
                           "prestataires": Reservation.objects.values("prestataire").distinct().count()}
        return ctx


class ContactView(CreateView):
    model = MessageContact
    form_class = ContactForm
    template_name = "core/contact.html"
    success_url = reverse_lazy("core:contact")

    def get_initial(self):
        u = self.request.user
        return {"nom": u.get_full_name(), "email": u.email} if u.is_authenticated else {}

    def form_valid(self, form):
        messages.success(self.request, "Merci ! Votre message a bien été envoyé. Nous répondons sous 48 h.")
        return super().form_valid(form)


FAQ = [
    ("Participants", [
        ("Comment réserver un billet ?", "Ouvrez l'événement, cliquez sur « Réserver mes billets », choisissez le type de billet et le nombre de places, vérifiez le récapitulatif puis confirmez. Votre billet QR s'affiche aussitôt."),
        ("Puis-je réserver pour plusieurs personnes ?", "Oui, jusqu'à 10 places en une seule réservation. Un seul QR code est valable pour toutes les places."),
        ("Que se passe-t-il si l'événement est complet ?", "Votre réservation passe en liste d'attente. Dès qu'une place se libère, elle est confirmée automatiquement, dans l'ordre d'inscription."),
        ("Comment annuler ?", "Dans « Mes billets », cliquez sur « Annuler ». Vos places sont libérées pour la liste d'attente."),
        ("Je n'ai pas reçu mon billet.", "Il est toujours disponible dans « Mes billets ». Vous pouvez le télécharger en image ou l'imprimer."),
    ]),
    ("Organisateurs", [
        ("Comment créer un événement ?", "Créez un compte « Organisateur », puis « + Créer ». L'événement reste en brouillon jusqu'à ce que vous le publiiez."),
        ("Puis-je proposer plusieurs prix ?", "Oui : ajoutez des types de billets (Standard, VIP, Étudiant…) avec un prix et, si besoin, un nombre limité de places."),
        ("Comment fonctionne le check-in ?", "Le jour J, ouvrez « Check-in à l'entrée » et saisissez ou scannez le code du billet : la présence est enregistrée."),
        ("Comment éviter les doubles réservations de matériel ?", "Évenza refuse automatiquement une affectation si la ressource n'a plus assez d'unités libres sur le même créneau."),
    ]),
    ("Compte", [
        ("J'ai oublié mon mot de passe.", "Sur la page de connexion, cliquez sur « Mot de passe oublié ? » et indiquez votre e-mail : vous recevrez un lien pour en choisir un nouveau."),
        ("Puis-je me connecter avec mon e-mail ?", "Oui, le nom d'utilisateur ou l'adresse e-mail fonctionnent tous les deux."),
    ]),
]


class FaqView(TemplateView):
    template_name = "core/faq.html"
    extra_context = {"faq": FAQ}


def erreur_403(request, exception=None):
    return render(request, "errors/403.html", status=403)


def erreur_404(request, exception=None):
    return render(request, "errors/404.html", status=404)


class ApercuView(TemplateView):
    """APERÇU TEMPORAIRE : verre 3D + toast au scroll (à retirer après intégration dans l'accueil)."""
    template_name = "core/apercu.html"
