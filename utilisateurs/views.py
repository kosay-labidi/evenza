import logging
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db import IntegrityError, OperationalError, connection, transaction
from django.db.models import Count, Q
from django.core.cache import cache
from django.http import HttpResponseRedirect, JsonResponse
from django.views.decorators.http import require_POST
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.timesince import timesince
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.views.generic import CreateView, DeleteView, DetailView, FormView, ListView, UpdateView, View

from core.mixins import DroitRequisMixin, PermissionRequiseMixin, SuppressionDiffereeMixin
from core.permissions import (REFUS_AUTH_FORTE, a_droit, peut_envoyer_lien_reinitialisation, peut_gerer_compte,
                              refus_voir_en_tant_que,
                              peut_renvoyer_invitation_compte, peut_revoquer_cles)
from participants.models import Inscription

from . import filtres, roles
from .forms import ConfirmationSuppressionCompteForm, PhotoProfilForm
from .validateurs import PHOTO_TAILLE_MAX_MO, longueur_min_mot_de_passe, regles_mot_de_passe
from .forms import (MSG_EMAIL_PRIS, ChangementMotDePasseForm, InscriptionCompteForm, NouveauMotDePasseForm,
                    ProfilForm, UtilisateurAdminForm, UtilisateurCreationAdminForm, email_deja_utilise)
from .emails import envoyer
from . import anonymisation, carte_membre, centre_securite, double_auth, droits, journal, sessions_actives
from . import actions_groupees, consentements, cycle_vie, droits_vues, fiche
from .cycle_vie import jeton_lien_mot_de_passe
from .connexion import ATTRIBUT_METHODE
from .identifiants import enregistrer_nouveau_compte
from .journal import champs_modifies, journaliser
from .models import Consentement, JournalAction, SessionActive
from .invitations import MSG_ENVOI_ECHOUE, envoyer_invitation
from .models import Utilisateur
from .notifications import (envoyer_alerte_blocage, envoyer_alerte_mot_de_passe, envoyer_bienvenue)
from .securite import (compte_de_l_identifiant, identifiant_bloque, premiere_alerte_de_blocage)
from .securite import (DUREE_BLOCAGE, VARIABLE_URL_PUBLIQUE, admins_actifs, compter_tentative, connexion_bloquee,
                       detacher_fiche_si_plus_prestataire, donnees_d_autrui, enregistrer_echec, limite_atteinte,
                       motif_refus_changement,
                       motif_refus_desactivation, motif_refus_reactivation, motif_refus_suppression,
                       origine_de_confiance, reinitialiser_echecs)

logger = logging.getLogger(__name__)

# Backend enregistré dans la session à l'inscription : il doit figurer dans AUTHENTICATION_BACKENDS,
# sinon Django ignore la session dès la requête suivante (l'utilisateur serait déconnecté).
BACKEND_CONNEXION = "utilisateurs.backends.EmailOuUsernameBackend"

# Cartes affichées à l'étape 1 de l'inscription : doivent correspondre à forms.ROLES_INSCRIPTION_PUBLIQUE
# (le formulaire refuse de toute façon côté serveur tout autre rôle envoyé en POST).
ROLES_INSCRIPTION = [
    ("PARTICIPANT", "Participant", "Je réserve des billets et je participe à des événements.", "M3 9a2 2 0 0 0 0 4v4h18v-4a2 2 0 0 1 0-4V5H3zM14 5v12"),
    ("CLIENT", "Client", "Je confie l'organisation de mon événement à une agence.", "M12 21s-7-4.5-9.5-9A5.5 5.5 0 0 1 12 6a5.5 5.5 0 0 1 9.5 6c-2.5 4.5-9.5 9-9.5 9z"),
    ("PRESTATAIRE", "Prestataire", "Je propose mes services (traiteur, son, lumière, photo…) aux événements de l'agence.",
     "M12 3l2.4 4.9 5.4.8-3.9 3.8.9 5.4L12 15.4 7.2 17.9l.9-5.4-3.9-3.8 5.4-.8z"),
]
MSG_INSCRIPTION_PRESTATAIRE = ("Votre compte est créé. Votre fiche est en attente de validation par l'agence : "
                               "vous apparaîtrez dans le catalogue dès qu'elle sera approuvée.")


MSG_OPERATION_CONCURRENTE = ("Une autre modification de compte est en cours. Rien n'a été changé : "
                             "réessayez dans un instant.")


def verrouiller_admins():
    """À appeler EN PREMIER dans transaction.atomic(), avant tout contrôle « dernier administrateur ».

    PostgreSQL / MySQL : SELECT … FOR UPDATE sur les admins actifs ; une opération concurrente attend.
    SQLite : FOR UPDATE n'existe pas (Django l'ignore). On exécute donc d'abord une écriture neutre
    (aucune valeur ne change) : SQLite prend alors son verrou d'écriture global AVANT toute lecture de la
    transaction. Une opération concurrente attend la validation de la première (délai : « timeout » de
    SQLite, 5 s par défaut), puis relit l'état validé. Sans cela, les deux transactions lisent puis
    tentent d'écrire, et SQLite les fait échouer (« database is locked ») : vérifié par un test concurrent.
    """
    if connection.vendor == "sqlite":
        admins_actifs().update(is_active=True)        # écriture neutre : verrou d'écriture pris ici
    else:
        list(admins_actifs().select_for_update().values_list("pk", flat=True))


def erreur_unicite(form):
    """IntegrityError à l'enregistrement : une requête concurrente a pris le même e-mail ou identifiant
    entre la validation du formulaire et l'écriture (contraintes d'unicité en base). On l'indique sur le
    champ concerné au lieu d'une erreur 500. À appeler APRÈS la sortie du bloc atomic (transaction annulée)."""
    pk = form.instance.pk if not form.instance._state.adding else None
    email = (form.cleaned_data.get("email") or "").strip()
    username = form.cleaned_data.get("username")
    if email and email_deja_utilise(email, sauf_pk=pk):
        form.add_error("email", MSG_EMAIL_PRIS)
    elif "username" in form.fields and username and \
            Utilisateur.objects.filter(username__iexact=username).exclude(pk=pk).exists():
        form.add_error("username", "Ce nom d'utilisateur vient d'être pris. Choisissez-en un autre.")
    else:
        form.add_error(None, "L'enregistrement a échoué car les données ont changé entre-temps. Réessayez.")


class EnregistrementSurMixin:
    """form_valid() des vues de création / modification de compte : enregistrement atomique, et
    IntegrityError (course sur l'e-mail ou l'identifiant) transformée en erreur de formulaire."""

    def form_valid(self, form):
        try:
            with transaction.atomic():
                return super().form_valid(form)
        except IntegrityError:
            erreur_unicite(form)
            return self.form_invalid(form)


class ConnexionView(auth_views.LoginView):
    template_name = "utilisateurs/login.html"
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        # trop d'échecs récents : on refuse sans même vérifier le mot de passe (blocage temporaire)
        if connexion_bloquee(request, request.POST.get("username")):
            form = self.get_form_class()(request, initial={"username": request.POST.get("username", "")})
            return self.render_to_response(self.get_context_data(form=form, bloque=True), status=429)
        return super().post(request, *args, **kwargs)

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        # Tâche 19 A : textes d'exemple discrets (présentation seulement)
        form.fields["username"].widget.attrs.setdefault("placeholder", "nom ou adresse e-mail")
        form.fields["password"].widget.attrs.setdefault("placeholder", "votre mot de passe")
        return form

    def get_context_data(self, **kwargs):
        kwargs.setdefault("duree_blocage", DUREE_BLOCAGE // 60)
        return super().get_context_data(**kwargs)

    def form_invalid(self, form):
        identifiant = self.request.POST.get("username")
        enregistrer_echec(self.request, identifiant)
        if identifiant_bloque(self.request, identifiant):
            self.alerter_blocage(identifiant)
        return super().form_invalid(form)   # même réponse, que le compte existe ou non

    def alerter_blocage(self, identifiant):
        """Un e-mail au titulaire, une seule fois par période de blocage, seulement si le compte existe.
        Rien ne change dans la réponse : elle ne révèle pas l'existence du compte."""
        compte = compte_de_l_identifiant(identifiant)
        if compte is None or not compte.email or not premiere_alerte_de_blocage(compte):
            return
        journaliser(None, compte, JournalAction.Action.CONNEXION_BLOQUEE)    # acteur : le système, sans IP
        envoyer_alerte_blocage(self.request, compte)

    def form_valid(self, form):
        compte = form.get_user()
        if compte.double_auth_active:
            # Tâche 17 : mot de passe correct, mais PAS encore connecté ; un code part par e-mail. Les échecs
            # restent comptés jusqu'au bon code (utilisateurs.double_auth).
            double_auth.demarrer_attente(self.request, compte, getattr(compte, "backend", None),
                                         self.request.POST.get("remember"), self.get_redirect_url())
            return redirect("utilisateurs:verification_deux_etapes")
        reinitialiser_echecs(self.request, self.request.POST.get("username"))
        setattr(self.request, ATTRIBUT_METHODE, SessionActive.Methode.MOT_DE_PASSE)    # « Sessions actives »
        if not self.request.POST.get("remember"):
            self.request.session.set_expiry(0)          # session fermée avec le navigateur
        reponse = super().form_valid(form)   # login() a eu lieu : la session appartient maintenant à l'utilisateur
        # animation de bienvenue (Polaroid) sur la page d'arrivée, une seule fois — jamais avant la connexion ;
        # elle remplace l'ancien message « Bonjour … ! »
        self.request.session["bienvenue"] = True
        return reponse


MSG_IDENTIFIANT = ("Votre identifiant : {identifiant} (vous pouvez aussi vous connecter avec votre adresse "
                   "e-mail).")                                                  # Tâche 20


class InscriptionCompteView(CreateView):
    """Inscription en 3 étapes (profil, coordonnées, sécurité) dans un seul formulaire ; 4 pour un prestataire,
    qui remplit aussi sa fiche (étape « Mon entreprise »). Compte et fiche sont créés ensemble ou pas du tout."""
    form_class = InscriptionCompteForm
    template_name = "utilisateurs/register.html"
    success_url = reverse_lazy("core:dashboard")
    extra_context = {"roles": ROLES_INSCRIPTION}

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:   # pas de second compte créé depuis une session ouverte
            messages.info(request, "Vous êtes déjà connecté. Déconnectez-vous pour créer un autre compte.")
            return redirect("core:dashboard")
        return super().dispatch(request, *args, **kwargs)

    def get_fiche_form(self, email_par_defaut=""):
        from prestataires.forms import FichePrestataireForm   # import tardif : l'inscription dépend peu des prestataires
        if self.request.method == "POST":
            return FichePrestataireForm(self.request.POST, self.request.FILES, prefix="fiche",
                                        email_par_defaut=email_par_defaut)
        return FichePrestataireForm(prefix="fiche")

    def get_context_data(self, **kwargs):
        if kwargs.get("fiche_form") is None:            # autre rôle : étape « Mon entreprise » vierge
            kwargs["fiche_form"] = self.get_fiche_form()
        return super().get_context_data(role_prestataire=Utilisateur.Role.PRESTATAIRE, **kwargs)

    def post(self, request, *args, **kwargs):
        self.object = None
        form = self.get_form()
        compte_ok = form.is_valid()
        email = form.cleaned_data.get("email", "") if compte_ok else request.POST.get("email", "")
        fiche_form = self.get_fiche_form(email_par_defaut=email)
        prestataire = request.POST.get("role") == Utilisateur.Role.PRESTATAIRE
        fiche_ok = fiche_form.is_valid() if prestataire else True   # fiche ignorée pour les autres rôles
        if compte_ok and fiche_ok:
            return self.form_valid(form, fiche_form if prestataire else None)
        return self.render_to_response(self.get_context_data(form=form, fiche_form=fiche_form))

    def form_valid(self, form, fiche_form=None):
        from prestataires.models import Prestataire
        try:
            with transaction.atomic():                   # compte et fiche : tout ou rien
                self.object = form.save(commit=False)        # mot de passe défini, pas encore enregistré
                enregistrer_nouveau_compte(self.object)      # Tâche 20 : identifiant généré
                form.save_m2m()
                if fiche_form is not None:
                    fiche = fiche_form.save(commit=False)
                    fiche.compte = fiche.cree_par = self.object
                    fiche.statut_validation = Prestataire.Validation.EN_ATTENTE
                    fiche.save()
                    fiche_form.save_m2m()
                journaliser(self.object, self.object, JournalAction.Action.CREATION, origine="inscription")
                # Tâche 26 : case « conditions » obligatoire (form.cgu) : consentement dans la même transaction
                consentements.enregistrer(self.object, self.request, Consentement.Methode.INSCRIPTION)
                envoyer_bienvenue(self.request, self.object)   # part après la validation de la transaction
        except IntegrityError:                       # e-mail ou identifiant pris au même instant
            self.object = None                       # transaction annulée : ni compte ni fiche
            erreur_unicite(form)
            return self.render_to_response(self.get_context_data(form=form, fiche_form=fiche_form))
        login(self.request, self.object, backend=BACKEND_CONNEXION)
        messages.success(self.request, (MSG_INSCRIPTION_PRESTATAIRE if fiche_form is not None
                                        else "Bienvenue sur Évenza ! Votre compte est créé.")
                         + " " + MSG_IDENTIFIANT.format(identifiant=self.object.username))
        return redirect(self.get_success_url())


ONGLETS_PROFIL = {"informations": "Informations", "securite": "Sécurité", "donnees": "Mes données"}


def onglet_profil(valeur):
    """Onglet demandé par ?onglet= ; une valeur inconnue ouvre « Informations »."""
    return valeur if valeur in ONGLETS_PROFIL else "informations"


class ProfilView(LoginRequiredMixin, EnregistrementSurMixin, SuccessMessageMixin, UpdateView):
    """« Mon profil » : bandeau d'identité (photo modifiable), puis trois onglets : Informations (ProfilForm),
    Sécurité (formulaire de changement de mot de passe, envoyé à MotDePasseChangeView) et Mes données."""
    form_class = ProfilForm
    template_name = "utilisateurs/profil.html"
    success_url = reverse_lazy("utilisateurs:profil")
    success_message = "Profil mis à jour."

    def get_object(self, queryset=None):
        return self.request.user

    def get_context_data(self, **kwargs):
        compte = self.request.user
        kwargs.setdefault("onglet", "informations" if self.request.method == "POST"
                          else onglet_profil(self.request.GET.get("onglet")))
        kwargs.setdefault("form_mdp", ChangementMotDePasseForm(compte))
        # formulaire replié par défaut (Tâche 16 B) : pas d'autofocus sur « Mot de passe actuel »
        kwargs["form_mdp"].fields["old_password"].widget.attrs.pop("autofocus", None)
        dernier = (JournalAction.objects.filter(cible=compte, action=JournalAction.Action.MOT_DE_PASSE_MODIFIE)
                   .values_list("date", flat=True).first())
        kwargs.setdefault("cles", compte.cles_acces.all())          # Tâche 16 : appareils Face ID
        # Tâche 16 B : « Centre de sécurité » (présentation seulement, calculée hors du gabarit)
        kwargs.update(centre_securite.contexte(compte, kwargs["cles"], self.request))
        kwargs.setdefault("url_historique", reverse("utilisateurs:utilisateur_historique", args=[compte.pk])
                          if a_droit(compte, "utilisateurs.voir_journal") else None)
        kwargs.update(carte_membre.contexte(self.request, compte))       # Tâche 19 : « Ma carte »
        kwargs["consentements"] = consentements.historique(compte)           # Tâche 26
        return super().get_context_data(mdp_modifie_le=dernier, regles_mdp=regles_mot_de_passe(),
                                        mdp_modifie_depuis=timesince(dernier, depth=1) if dernier else "",
                                        onglets=ONGLETS_PROFIL.items(), photo_mo=PHOTO_TAILLE_MAX_MO,
                                        photo_formats="JPG, PNG ou WebP",
                                        mdp_longueur_min=longueur_min_mot_de_passe(), **kwargs)

    def form_valid(self, form):
        reponse = super().form_valid(form)            # dans la transaction d'EnregistrementSurMixin
        if form.changed_data:
            journaliser(self.request.user, self.object, JournalAction.Action.MODIFICATION,
                        champs=champs_modifies(form))
        return reponse


class ProfilPhotoView(LoginRequiredMixin, View):
    """Bouton appareil photo de « Mon profil » (POST seulement) : remplace ou retire la photo du compte CONNECTÉ,
    et rien d'autre. Validation : PhotoProfilForm (valider_photo). L'ancien fichier est effacé après validation."""
    http_method_names = ["post"]

    def post(self, request):
        compte = request.user
        if request.POST.get("action") == "retirer":
            if compte.photo:
                with transaction.atomic():
                    compte.photo = ""
                    compte.save(update_fields=["photo"])
                    journaliser(compte, compte, JournalAction.Action.MODIFICATION, champs=["photo"])
                messages.success(request, "Photo de profil retirée.")
            return redirect("utilisateurs:profil")
        form = PhotoProfilForm(request.POST, request.FILES, instance=compte)
        if form.is_valid():
            with transaction.atomic():
                form.save()
                journaliser(compte, compte, JournalAction.Action.MODIFICATION, champs=["photo"])
            messages.success(request, "Photo de profil mise à jour.")
        else:
            compte.refresh_from_db(fields=["photo"])      # l'instance a reçu le fichier refusé : on la rétablit
            messages.error(request, " ".join(form.errors["photo"]))
        return redirect("utilisateurs:profil")


class SupprimerMonCompteView(LoginRequiredMixin, FormView):
    """« Supprimer mon compte » : page de confirmation (ce qui est supprimé, conservé, annulé), mot de passe exigé,
    puis anonymisation dans une seule transaction (utilisateurs.anonymisation), déconnexion et retour à l'accueil."""
    form_class = ConfirmationSuppressionCompteForm
    template_name = "utilisateurs/supprimer_mon_compte.html"

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "compte": self.request.user}

    def get_context_data(self, **kwargs):
        compte = self.request.user
        return super().get_context_data(refus=anonymisation.motif_refus_anonymisation(compte),
                                        consequences=anonymisation.consequences(compte), **kwargs)

    def form_valid(self, form):
        try:
            with transaction.atomic():
                verrouiller_admins()                            # « dernier administrateur » contrôlé sous verrou
                compte = Utilisateur.objects.get(pk=self.request.user.pk)
                refus = anonymisation.anonymiser(compte)
        except OperationalError:
            refus = MSG_OPERATION_CONCURRENTE
        if refus:
            messages.error(self.request, refus)
            return redirect("utilisateurs:supprimer_mon_compte")
        logout(self.request)
        messages.success(self.request, "Votre compte a été supprimé. Un e-mail de confirmation vous a été envoyé. "
                                       "Merci d'avoir fait confiance à Évenza.")
        return redirect("core:home")


class MotDePasseChangeView(SuccessMessageMixin, auth_views.PasswordChangeView):
    """Changement par l'utilisateur connecté (vue native de Django, réservée aux comptes connectés).
    Django conserve la session courante (update_session_auth_hash) ; les autres sessions du compte,
    liées à l'ancien mot de passe, ne sont plus valides."""
    form_class = ChangementMotDePasseForm
    template_name = "utilisateurs/password_change_form.html"
    success_url = reverse_lazy("utilisateurs:profil")
    success_message = "Votre mot de passe a été modifié. Vos autres sessions ouvertes ont été déconnectées."

    def form_invalid(self, form):
        """Envoyé depuis l'onglet Sécurité de « Mon profil » : on y revient, formulaire déplié, erreurs affichées."""
        if self.request.POST.get("depuis") != "profil":
            return super().form_invalid(form)
        vue = ProfilView()
        vue.setup(self.request)
        vue.object = self.request.user
        contexte = vue.get_context_data(form=ProfilForm(instance=self.request.user), form_mdp=form,
                                        onglet="securite")
        return TemplateResponse(self.request, ProfilView.template_name, contexte)

    def form_valid(self, form):
        ancienne_cle = self.request.session.session_key
        reponse = super().form_valid(form)          # update_session_auth_hash() : nouvelle clé pour CETTE session
        journaliser(form.user, form.user, JournalAction.Action.MOT_DE_PASSE_MODIFIE, origine="profil")
        # Tâche 17 : la session courante garde sa ligne (nouvelle clé) ; toutes les autres sont fermées
        nouvelle_cle = self.request.session.session_key
        SessionActive.objects.filter(cle_session=ancienne_cle).update(cle_session=nouvelle_cle)
        nombre = sessions_actives.fermer_autres_sessions(form.user, nouvelle_cle)
        if nombre:
            journaliser(form.user, form.user, JournalAction.Action.SESSIONS_FERMEES, nombre=nombre,
                        origine="mot_de_passe")
        envoyer_alerte_mot_de_passe(self.request, form.user)   # alerte de sécurité, après validation
        return reponse


# ---- mot de passe oublié : les 4 vues de Django avec nos templates ----
class MotDePasseOublieView(auth_views.PasswordResetView):
    template_name = "utilisateurs/password_reset_form.html"
    email_template_name = "emails/reinitialisation.txt"           # version texte
    html_email_template_name = "emails/reinitialisation.html"     # version HTML (gabarit commun des e-mails)
    subject_template_name = "utilisateurs/password_reset_subject.txt"
    success_url = reverse_lazy("utilisateurs:password_reset_done")

    def form_valid(self, form):
        email = form.cleaned_data["email"]
        if limite_atteinte("reinitialisation", self.request, email):
            # même réponse que d'habitude : ne révèle ni l'existence du compte ni le blocage
            return HttpResponseRedirect(self.get_success_url())
        origine = origine_de_confiance(self.request)
        if origine is None:
            logger.error("Réinitialisation refusée : aucune origine de confiance pour l'hôte %r. Définissez %s "
                         "(ex. https://www.votre-domaine.tn).", self.request.get_host(), VARIABLE_URL_PUBLIQUE)
            form.add_error(None, "La réinitialisation du mot de passe est momentanément indisponible. "
                                 "Contactez l'agence Évenza.")
            return self.form_invalid(form)
        compter_tentative("reinitialisation", self.request, email)
        protocole, hote = origine
        form.save(domain_override=hote, use_https=protocole == "https", request=self.request,
                  token_generator=self.token_generator, from_email=self.from_email,
                  email_template_name=self.email_template_name, subject_template_name=self.subject_template_name,
                  html_email_template_name=self.html_email_template_name, extra_email_context=self.extra_email_context)
        return HttpResponseRedirect(self.get_success_url())


class MotDePasseEnvoyeView(auth_views.PasswordResetDoneView):
    template_name = "utilisateurs/password_reset_done.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(debug_console="console" in settings.EMAIL_BACKEND, **kwargs)


class NouveauMotDePasseView(auth_views.PasswordResetConfirmView):
    """Choix d'un nouveau mot de passe par lien e-mail : « Mot de passe oublié », lien envoyé par l'admin, ou
    première activation d'une invitation (le compte n'avait encore aucun mot de passe : pas d'alerte)."""
    form_class = NouveauMotDePasseForm
    template_name = "utilisateurs/password_reset_confirm.html"
    token_generator = jeton_lien_mot_de_passe          # Tâche 25 : jeton habituel, ou jeton d'invitation

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        if not self.validlink and self.user is not None:  # lien refusé : invitation expirée ? (message dédié)
            ctx["invitation_expiree"] = cycle_vie.invitation_expiree(self.user)
            ctx["jours_invitation"] = cycle_vie.invitation_jours()
        return ctx
    success_url = reverse_lazy("utilisateurs:password_reset_complete")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["activation"] = self.user is not None and not self.user.has_usable_password()   # Tâche 26
        return kwargs

    def form_valid(self, form):
        activation = not form.user.has_usable_password()     # lu AVANT l'enregistrement du nouveau mot de passe
        with transaction.atomic():
            reponse = super().form_valid(form)
            # Tâche 26 : activation d'une invitation : consentement enregistré avec l'activation. Case absente
            # (formulaire contourné) : acceptation exigée avant toute autre page (consentements.exiger).
            if activation and form.cleaned_data.get("consentement"):
                consentements.enregistrer(form.user, self.request, Consentement.Methode.INVITATION)
            elif activation and consentements.manquants(form.user):
                consentements.exiger(self.request, Consentement.Methode.INVITATION)
        journaliser(form.user, form.user, JournalAction.Action.MOT_DE_PASSE_MODIFIE,
                    origine="activation" if activation else "oubli")
        # Tâche 17 : nouveau mot de passe choisi hors connexion : toutes les sessions ouvertes sont fermées
        nombre = sessions_actives.fermer_autres_sessions(form.user)
        if nombre:
            journaliser(form.user, form.user, JournalAction.Action.SESSIONS_FERMEES, nombre=nombre,
                        origine="mot_de_passe")
        if not activation:
            envoyer_alerte_mot_de_passe(self.request, form.user)
        return reponse


class MotDePasseModifieView(auth_views.PasswordResetCompleteView):
    template_name = "utilisateurs/password_reset_complete.html"


# ---- CRUD des utilisateurs (droits fins, Tâche 22 ; par défaut : l'administrateur) ----
class GestionCompteMixin(DroitRequisMixin):
    """Droit ``droit`` sur CE compte (core.permissions.a_droit avec cible : hiérarchie peut_gerer_compte).
    Vérifié côté serveur en GET comme en POST : un ADMIN métier reçoit 403 sur un superutilisateur."""
    droit_sur_objet = True


def connexion_relative(derniere, maintenant):
    """Dernière connexion en clair : « À l'instant », « Il y a 3 h », « Il y a 12 j » ou « Jamais connecté »."""
    if derniere is None:
        return "Jamais connecté"
    ecart = maintenant - derniere
    if ecart < timedelta(minutes=5):
        return "À l'instant"
    if ecart < timedelta(days=1):
        return f"Il y a {max(1, int(ecart.total_seconds() // 3600))} h"
    return f"Il y a {ecart.days} j"


def _compte(n, singulier, pluriel, aucun):
    return aucun if not n else f"{n} {singulier if n == 1 else pluriel}"


def activite(compte):
    """(icône, texte) de la colonne « Activité », selon le rôle. Utilise uniquement les annotations de la liste
    et la fiche prestataire chargée par select_related : aucune requête par ligne."""
    R = Utilisateur.Role
    evenements = _compte(compte.nb_evenements, "événement", "événements", "Aucun événement")
    if compte.role == R.ADMIN:
        return "bouclier", "Superutilisateur" if compte.is_superuser else evenements
    if compte.role == R.ORGANISATEUR:
        return "evenements", evenements
    if compte.role == R.PARTICIPANT:
        return "billet", _compte(compte.nb_billets, "billet", "billets", "Aucun billet")
    if compte.role == R.CLIENT:
        return "document", _compte(compte.nb_demandes, "demande", "demandes", "Aucune demande")
    fiche = getattr(compte, "prestataire", None)
    if fiche is None:
        return "fiche", "Sans fiche"
    if fiche.est_en_attente:
        return "fiche", "Fiche en attente"
    if fiche.est_refuse:
        return "fiche", "Fiche refusée"
    reservations = _compte(compte.nb_reservations, "réservation", "réservations", "Aucune réservation")
    return "fiche", f"{fiche.nom} · {reservations}"


def annoter_activite(qs):
    """Comptages de la colonne « Activité » (distinct=True : plusieurs jointures se multiplient) et fiche
    prestataire jointe : la liste et le panneau n'ont besoin d'aucune requête par compte."""
    return qs.select_related("prestataire").annotate(
        nb_evenements=Count("evenements_organises", distinct=True),
        nb_billets=Count("inscriptions", filter=~Q(inscriptions__statut=Inscription.Statut.ANNULEE), distinct=True),
        nb_demandes=Count("demandes_evenement", distinct=True),
        nb_reservations=Count("prestataire__reservations", distinct=True),
    )


def boutons_compte(acteur, compte):
    """Actions affichées pour ``compte`` (liste, panneau, fiche) : chacune vient de a_droit (Tâche 22), aucun test de
    rôle dans les gabarits. ``protege`` : l'acteur a le droit de modifier en général, mais pas CE compte."""
    b = {"modifier": a_droit(acteur, "utilisateurs.modifier", compte),
         "statut": a_droit(acteur, "utilisateurs.desactiver", compte) and compte.pk != acteur.pk,
         "supprimer": a_droit(acteur, "utilisateurs.supprimer", compte) and compte.pk != acteur.pk,
         "renvoyer": peut_renvoyer_invitation_compte(acteur, compte),
         "reinitialiser": peut_envoyer_lien_reinitialisation(acteur, compte),
         "voir_journal": a_droit(acteur, "utilisateurs.voir_journal")}
    b["protege"] = a_droit(acteur, "utilisateurs.modifier") and not b["modifier"]
    b["gestion"] = b["modifier"] or b["statut"] or b["supprimer"]
    return b


def preparer_compte(compte, acteur, maintenant):
    """Valeurs d'affichage d'un compte annoté (liste et panneau)."""
    compte.connexion = connexion_relative(compte.last_login, maintenant)
    compte.activite_icone, compte.activite = activite(compte)
    compte.boutons = boutons_compte(acteur, compte)
    compte.gerable = compte.boutons["gestion"]
    compte.invitation_a_renvoyer = compte.boutons["renvoyer"]
    compte.reinitialisable = compte.boutons["reinitialiser"]
    compte.invitation_expiree = cycle_vie.invitation_expiree(compte, maintenant)     # Tâche 25 (sans requête)
    return compte


# Chiffres clés : (clé, libellé, filtre appliqué par la carte).
CARTES_KPI = (("total", "Comptes", {}), ("actifs", "Actifs", {"statut": "actif"}),
              ("desactives", "Désactivés", {"statut": "inactif"}),
              ("jamais_connectes", "Jamais connectés", {"connexion": "jamais"}))


class UtilisateurListView(DroitRequisMixin, ListView):
    """Liste des comptes (chiffres clés, recherche « q », statut, onglet « role », pagination) et panneau de
    détail du compte ``selection`` (validé : un compte de la page, sinon le premier). Les actions du panneau
    sont limitées par peut_gerer_compte. Les filtres sont validés par filtres.FiltresForm."""
    model = Utilisateur
    template_name = "utilisateurs/utilisateur_list.html"
    paginate_by = filtres.PAR_PAGE

    def get_filtres(self):
        if not hasattr(self, "_filtres"):
            self._filtres = filtres.FiltresForm(self.request.GET).valeurs()
        return self._filtres

    def get_queryset(self):
        qs = filtres.filtrer(Utilisateur.objects.all(), self.get_filtres())
        return filtres.trier_par_nom(annoter_activite(qs))

    def paginate_queryset(self, queryset, page_size):
        """Numéro de page hors limites ou invalide : dernière / première page au lieu d'une erreur 404."""
        paginator = self.get_paginator(queryset, page_size, orphans=self.get_paginate_orphans(),
                                       allow_empty_first_page=self.get_allow_empty())
        page = paginator.get_page(self.request.GET.get(self.page_kwarg))
        return paginator, page, page.object_list, page.has_other_pages()

    def contexte_kpi(self, v, garder):
        valeurs = filtres.indicateurs()
        actif = "jamais_connectes" if v.get("connexion") else {"actif": "actifs", "inactif": "desactives"}.get(
            v.get("statut"), "total")
        return [{"cle": cle, "libelle": libelle, "valeur": valeurs[cle], "actif": cle == actif,
                 "url": "?" + urlencode({**garder, **params})}
                for cle, libelle, params in CARTES_KPI]

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user, maintenant = self.request.user, timezone.now()
        comptes = [preparer_compte(c, user, maintenant) for c in ctx["object_list"]]
        demande = self.request.GET.get("selection", "")
        selection = next((c for c in comptes if str(c.pk) == demande), comptes[0] if comptes else None)
        if selection is not None:
            fiche.preparer_panneau(selection)                                # Tâche 28 : en-tête et résumé
        if selection is not None and selection.boutons["voir_journal"]:
            selection.historique = journal.historique(selection, limite=3)   # panneau : 3 dernières actions
        v = self.get_filtres()
        q = (v.get("q") or "").strip()
        role, statut, connexion = v.get("role", ""), v.get("statut", ""), v.get("connexion", "")
        # Paramètres validés uniquement, dans un ordre stable.
        valides = {k: val for k, val in (("q", q), ("role", role), ("statut", statut), ("connexion", connexion))
                   if val}
        sans_role = {k: val for k, val in valides.items() if k != "role"}
        # Onglets de rôle avec effectifs (selon la recherche et le statut en cours).
        effectifs = dict(filtres.filtrer(Utilisateur.objects.all(), sans_role).order_by()
                         .values_list("role").annotate(n=Count("pk")))
        ctx.update(
            q=q, role_actif=role, statut=statut, connexion=connexion, statuts=filtres.STATUTS,
            kpis=self.contexte_kpi(v, {k: val for k, val in valides.items() if k in ("q", "role")}),
            onglets_roles=[(val, nom, effectifs.get(val, 0)) for val, nom in Utilisateur.Role.choices],
            total_tous_roles=sum(effectifs.values()),
            filtres=urlencode(valides),
            filtres_sans_role=urlencode(sans_role),
            url_sans_recherche="?" + urlencode({k: val for k, val in valides.items() if k != "q"}),
            compte=selection, peut_inviter=a_droit(user, "utilisateurs.inviter"),
            # Tâche 23 : actions groupées, export et import (droits fins, préparés ici : aucun test dans le gabarit)
            actions_groupees=actions_groupees.actions_disponibles(user),
            peut_exporter=a_droit(user, "utilisateurs.exporter"),
            peut_importer=a_droit(user, "utilisateurs.importer"),
            filtres_courants=urlencode(valides), max_groupe=actions_groupees.MAX_COMPTES,
            # liens de la liste : mêmes filtres et même page, plus « selection=<pk> » (sans JavaScript)
            prefixe_selection="?" + urlencode({**valides, **({"page": ctx["page_obj"].number}
                                                              if ctx["page_obj"].number > 1 else {})}),
        )
        return ctx


class UtilisateurPanneauView(DroitRequisMixin, DetailView):
    """Fragment HTML du panneau de détail (chargé par la liste sans recharger la page)."""
    template_name = "utilisateurs/_panneau.html"
    context_object_name = "compte"

    def get_queryset(self):
        return annoter_activite(Utilisateur.objects.all())

    def get_context_data(self, **kwargs):
        preparer_compte(self.object, self.request.user, timezone.now())
        fiche.preparer_panneau(self.object)                                  # Tâche 28 : en-tête et résumé
        if self.object.boutons["voir_journal"]:
            self.object.historique = journal.historique(self.object, limite=3)
        return super().get_context_data(**kwargs)


class UtilisateurHistoriqueView(DroitRequisMixin, ListView):
    """« Voir tout » : historique complet d'un compte, paginé (lecture seule)."""
    template_name = "utilisateurs/utilisateur_historique.html"
    context_object_name = "entrees"
    droit = "utilisateurs.voir_journal"
    paginate_by = 20

    def get_queryset(self):
        from django.shortcuts import get_object_or_404
        self.compte = get_object_or_404(Utilisateur, pk=self.kwargs["pk"])
        return JournalAction.objects.filter(cible=self.compte)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(compte=self.compte, **kwargs)
        ctx["entrees"] = journal.preparer(list(ctx["entrees"]))
        return ctx


class UtilisateurDetailView(DroitRequisMixin, DetailView):
    model = Utilisateur
    template_name = "utilisateurs/utilisateur_detail.html"
    context_object_name = "compte"   # « user » reste l'utilisateur connecté

    def get_context_data(self, **kwargs):
        """Tâche 28 : en-tête, résumé, puis l'onglet demandé (``?onglet=``) seulement (utilisateurs.fiche)."""
        ctx = super().get_context_data(**kwargs)
        c = self.object
        boutons = ctx["boutons"] = boutons_compte(self.request.user, c)
        ctx["peut_gerer"] = boutons["modifier"]
        ctx["peut_renvoyer"] = boutons["renvoyer"]
        ctx["peut_reinitialiser"] = boutons["reinitialiser"]
        ctx["protege"] = boutons["protege"]
        # Tâche 27 : « Voir en tant que » (sans authentification forte, la page explique quoi faire)
        refus = refus_voir_en_tant_que(self.request.user, c, self.request.session)
        ctx["voir_en_tant_que"] = refus in (None, REFUS_AUTH_FORTE)
        ctx["nb_cles"] = c.cles_acces.count()                              # Tâche 16 : appareils Face ID
        ctx["peut_revoquer_cles"] = peut_revoquer_cles(self.request.user, c) and ctx["nb_cles"] > 0
        ctx["connexion"] = connexion_relative(c.last_login, timezone.now())
        ctx.update(fiche.contexte(self.request, c, boutons))
        ctx["plus_d_actions"] = any((boutons["statut"], boutons["supprimer"], boutons["renvoyer"],
                                     boutons["reinitialiser"], ctx["voir_en_tant_que"], ctx["peut_revoquer_cles"]))
        return ctx


class UtilisateurCreateView(DroitRequisMixin, CreateView):
    """Création d'un compte sans mot de passe : mot de passe inutilisable, puis invitation par e-mail (envoyée
    après la validation de la transaction). Si l'envoi échoue, le compte reste créé et l'admin est prévenu."""
    model = Utilisateur
    form_class = UtilisateurCreationAdminForm
    template_name = "utilisateurs/utilisateur_creer.html"     # Tâche 21 : page « Nouvel utilisateur »
    droit = "utilisateurs.inviter"

    def get_form_kwargs(self):
        # Tâche 22 : rôles proposés selon l'acteur (un organisateur délégué : Participant et Client seulement)
        return {**super().get_form_kwargs(), "acteur": self.request.user}

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(catalogue_roles=roles.catalogue(), **kwargs)
        form = ctx["form"]
        # aperçu rendu par le serveur (page utilisable sans JavaScript) : rôle choisi, sinon le rôle par défaut
        proposes = [v for v, _ in form.fields["role"].choices]
        choisi = form["role"].value()
        code = choisi if choisi in proposes else Utilisateur.Role.PARTICIPANT
        prenom, nom = (form["first_name"].value() or "").strip(), (form["last_name"].value() or "").strip()
        ctx.update(role_apercu=ctx["catalogue_roles"][code], role_choisi=code,
                   nom_apercu=" ".join(p for p in (prenom, nom) if p) or "Nouveau membre",
                   initiales_apercu=((prenom[:1] + nom[:1]) or "NM").upper(),
                   identifiant_apercu=form.instance.username if form.is_bound else "")
        return ctx

    def form_valid(self, form):
        try:
            with transaction.atomic():
                self.object, envoi = creer_compte_invite(self.request, form)
        except IntegrityError:                       # e-mail ou identifiant pris au même instant
            erreur_unicite(form)
            return self.form_invalid(form)
        if envoi.echoue:
            messages.error(self.request, MSG_ENVOI_ECHOUE)
        else:
            messages.success(self.request, f"Le compte « {self.object.username} » a été créé. Une invitation a été "
                                           f"envoyée à {self.object.email} pour choisir le mot de passe.")
        return redirect(self.get_success_url())

    def get_success_url(self):
        return reverse_lazy("utilisateurs:utilisateur_detail", args=[self.object.pk])


def creer_compte_invite(request, form):
    """Création d'un compte par l'agence (formulaire UtilisateurCreationAdminForm validé) : sans mot de passe, identifiant
    généré, journal CREATION + INVITATION, invitation envoyée après la validation. À appeler dans transaction.atomic().
    Même fonction pour « Nouvel utilisateur » et l'import CSV (Tâche 23). Retourne (compte, envoi)."""
    compte = form.save(commit=False)
    compte.set_unusable_password()
    enregistrer_nouveau_compte(compte)                # Tâche 20 : identifiant généré
    form.save_m2m()
    journaliser(request.user, compte, JournalAction.Action.CREATION, role=compte.role)
    envoi = envoyer_invitation(request, compte)
    journaliser(request.user, compte, JournalAction.Action.INVITATION)
    return compte, envoi


def renvoyer_invitation(request, compte):
    """« Renvoyer l'invitation » (règle vérifiée par l'appelant : peut_renvoyer_invitation_compte). Retourne l'envoi."""
    fiche = getattr(compte, "prestataire", None) if compte.role == Utilisateur.Role.PRESTATAIRE else None
    envoi = envoyer_invitation(request, compte, fiche)
    if not envoi.echoue:
        journaliser(request.user, compte, JournalAction.Action.INVITATION_RENVOYEE)
    return envoi


def envoyer_lien_reinitialisation(request, compte):
    """Lien « choisir un nouveau mot de passe » (règle vérifiée par l'appelant : peut_envoyer_lien_reinitialisation).
    Retourne l'envoi, ou None si aucune origine de confiance. Le lien n'est jamais journalisé."""
    origine = origine_de_confiance(request)
    if origine is None:
        return None
    protocole, hote = origine
    contexte = {"user": compte, "protocol": protocole, "domain": hote, "par_agence": True,
                "uid": urlsafe_base64_encode(force_bytes(compte.pk)),
                "token": default_token_generator.make_token(compte)}
    envoi = envoyer("reinitialisation", compte.email, contexte, SUJET_REINITIALISATION)
    journaliser(request.user, compte, JournalAction.Action.LIEN_REINITIALISATION)
    return envoi


def appliquer_statut(acteur, compte, activer):
    """Désactive ou réactive ``compte`` (à appeler dans transaction.atomic() après verrouiller_admins()). Garde-fous de
    securite (soi-même, dernier administrateur actif…) ; journalisé. Retourne le motif de refus, ou None."""
    refus = motif_refus_reactivation(compte) if activer else motif_refus_desactivation(compte, acteur)
    if refus:
        return refus
    compte.is_active = activer
    compte.save(update_fields=["is_active"])
    journaliser(acteur, compte, JournalAction.Action.REACTIVATION if activer else JournalAction.Action.DESACTIVATION)
    return None


class ActionCompteMixin(PermissionRequiseMixin, View):
    """Action POST sur un compte (renvoi d'invitation, lien de réinitialisation) : 403 si la règle ``regle``
    (core.permissions, fondée sur a_droit) la refuse. Retour à la page d'origine."""
    http_method_names = ["post"]
    regle = None

    def get_compte(self):
        if not hasattr(self, "_compte"):
            from django.shortcuts import get_object_or_404
            self._compte = get_object_or_404(Utilisateur, pk=self.kwargs["pk"])
        return self._compte

    def test_func(self):
        return type(self).regle(self.request.user, self.get_compte())

    def retour(self):
        suivant = self.request.POST.get("next", "")
        from django.utils.http import url_has_allowed_host_and_scheme
        if suivant and url_has_allowed_host_and_scheme(suivant, {self.request.get_host()},
                                                         self.request.is_secure()):
            return redirect(suivant)
        return redirect("utilisateurs:utilisateur_detail", pk=self.get_compte().pk)


class RenvoyerInvitationCompteView(ActionCompteMixin):
    """« Renvoyer l'invitation » : compte pas encore activé (core.permissions.peut_renvoyer_invitation_compte)."""
    regle = staticmethod(peut_renvoyer_invitation_compte)

    def post(self, request, pk):
        compte = self.get_compte()
        envoi = renvoyer_invitation(request, compte)
        if envoi.echoue:
            messages.error(request, "L'invitation n'a pas pu être envoyée. Réessayez dans un instant.")
        else:
            messages.success(request, f"Invitation renvoyée à {compte.email}.")
        return self.retour()


SUJET_REINITIALISATION = "Réinitialisation de votre mot de passe Évenza"


class LienReinitialisationView(ActionCompteMixin):
    """« Envoyer un lien de réinitialisation » : même e-mail et même jeton que « Mot de passe oublié ».
    Le lien part au titulaire du compte ; l'admin ne le voit jamais."""
    regle = staticmethod(peut_envoyer_lien_reinitialisation)

    def post(self, request, pk):
        compte = self.get_compte()
        envoi = envoyer_lien_reinitialisation(request, compte)          # jamais le lien dans le journal
        if envoi is None or envoi.echoue:
            messages.error(request, "Le lien de réinitialisation n'a pas pu être envoyé. Réessayez dans un instant.")
        else:
            messages.success(request, f"Un lien pour choisir un nouveau mot de passe a été envoyé à {compte.email}.")
        return self.retour()


class UtilisateurUpdateView(GestionCompteMixin, SuccessMessageMixin, UpdateView):
    model = Utilisateur
    droit = "utilisateurs.modifier"
    form_class = UtilisateurAdminForm
    template_name = "utilisateurs/utilisateur_form.html"
    context_object_name = "compte"
    success_message = "Le compte « %(username)s » a été modifié."

    def get_success_message(self, cleaned_data):
        # l'identifiant n'est plus un champ du formulaire (lecture seule) : il vient du compte
        return self.success_message % {"username": self.object.username}

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "acteur": self.request.user}

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        if not a_droit(self.request.user, "utilisateurs.changer_role", self.object):   # Tâche 22
            form.fields["role"].disabled = True
        return form

    def get_context_data(self, **kwargs):
        return super().get_context_data(catalogue_roles=roles.catalogue(), **kwargs)

    def confirmation_requise(self, avant, nouveau):
        """Changement de rôle : il faut une confirmation explicite, pour CE nouveau rôle, à partir du rôle
        actuellement en base (si un autre admin l'a changé entre-temps, on redemande). Vérifié côté serveur."""
        if nouveau == avant.role:
            return False
        post = self.request.POST
        return not (post.get("confirmer_role") == nouveau and post.get("role_initial") == avant.role)

    def contexte_confirmation(self, form, avant, nouveau):
        donnees, avertissements = roles.consequences_changement(avant, nouveau)
        return self.get_context_data(form=form, confirmation={
            "ancien": roles.fiche_role(avant.role), "nouveau": roles.fiche_role(nouveau),
            "comparaison": roles.comparer_roles(avant.role, nouveau),
            "gestion_comptes_retiree": avant.est_admin and not avant.is_superuser and nouveau != Utilisateur.Role.ADMIN,
            "gestion_comptes_accordee": not avant.est_admin and nouveau == Utilisateur.Role.ADMIN,
            "donnees": donnees, "avertissements": avertissements, "role_initial": avant.role,
            "accords_retires": droits.accords_hors_plafond(avant, nouveau)})

    def form_valid(self, form):
        try:
            with transaction.atomic():
                verrouiller_admins()
                # nouveau contrôle sous verrou : un autre admin a pu changer d'état entre-temps
                avant = Utilisateur.objects.get(pk=self.object.pk)
                nouveau = form.cleaned_data["role"]
                motif = motif_refus_changement(self.request.user, avant, role=nouveau)
                if motif:
                    form.add_error("role", motif)
                    return self.form_invalid(form)
                if self.confirmation_requise(avant, nouveau):
                    # Rien n'est enregistré : on affiche l'étape de confirmation (même formulaire, mêmes valeurs).
                    return self.render_to_response(self.contexte_confirmation(form, avant, nouveau))
                reponse = super().form_valid(form)
                detacher_fiche_si_plus_prestataire(self.object)   # même transaction que le changement de rôle
                if nouveau != avant.role:
                    journaliser(self.request.user, self.object, JournalAction.Action.CHANGEMENT_ROLE,
                                ancien=avant.role, nouveau=nouveau)
                    # Tâche 22 : accords individuels hors du plafond du nouveau rôle retirés (journalisés)
                    droits.retirer_hors_plafond(self.request.user, self.object, nouveau, self.request)
                details = {"champs": champs_modifies(form)} if champs_modifies(form) else {}
                if form.photo_retiree:                            # Tâche 21 : photo retirée par l'admin
                    details["photo"] = "retirée"
                if details:
                    journaliser(self.request.user, self.object, JournalAction.Action.MODIFICATION, **details)
                return reponse
        except OperationalError:
            form.add_error(None, MSG_OPERATION_CONCURRENTE)
        except IntegrityError:
            erreur_unicite(form)
        return self.form_invalid(form)

    def get_success_url(self):
        return reverse_lazy("utilisateurs:utilisateur_detail", args=[self.object.pk])


class UtilisateurStatutView(GestionCompteMixin, DetailView):
    """Désactivation / réactivation logique d'un compte (champ ``is_active``).

    GET : page de confirmation. POST (jeton CSRF obligatoire) : changement du statut.
    Le compte et ses données (événements, réservations, inscriptions) sont conservés ;
    un compte désactivé ne peut plus se connecter et ses sessions ouvertes ne donnent plus accès.
    """
    model = Utilisateur
    template_name = "utilisateurs/utilisateur_statut_confirm.html"
    droit = "utilisateurs.desactiver"
    context_object_name = "compte"
    activer = False   # False : désactiver, True : réactiver

    def motif_refus(self):
        if self.activer:
            return motif_refus_reactivation(self.object)
        return motif_refus_desactivation(self.object, self.request.user)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(activer=self.activer, refus=self.motif_refus(),
                   nb_evenements=self.object.evenements_organises.count(),
                   nb_inscriptions=self.object.inscriptions.count())
        return ctx

    def post(self, request, *args, **kwargs):
        try:
            with transaction.atomic():
                verrouiller_admins()
                self.object = self.get_object()      # relu sous verrou
                refus = appliquer_statut(request.user, self.object, self.activer)
        except OperationalError:                     # verrou toujours occupé après le délai d'attente
            messages.error(request, MSG_OPERATION_CONCURRENTE)
            return redirect("utilisateurs:utilisateur_detail", pk=self.kwargs["pk"])
        if refus:
            messages.error(request, refus)
        else:
            etat = "réactivé : il peut de nouveau se connecter" if self.activer else \
                "désactivé : il ne peut plus se connecter (ses données sont conservées)"
            messages.success(request, f"Le compte « {self.object.username} » a été {etat}.")
        return redirect("utilisateurs:utilisateur_detail", pk=self.object.pk)


class UtilisateurDeleteView(GestionCompteMixin, SuppressionDiffereeMixin, DeleteView):
    """Suppression physique, seulement si elle n'efface aucune donnée appartenant à d'autres utilisateurs."""
    model = Utilisateur
    template_name = "utilisateurs/utilisateur_confirm_delete.html"
    droit = "utilisateurs.supprimer"
    success_url = reverse_lazy("utilisateurs:utilisateur_liste")

    def get_url_si_protege(self):
        return reverse_lazy("utilisateurs:utilisateur_detail", args=[self.object.pk])

    def motif_confirmation(self):
        # Son propre compte, dernier administrateur, ou données d'autres utilisateurs (donnees_d_autrui) :
        # la page de confirmation explique le refus.
        return motif_refus_suppression(self.object, self.request.user)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["nb_evenements"] = self.object.evenements_organises.count()
        ctx["nb_inscriptions"] = self.object.inscriptions.count()
        ctx["autrui"] = donnees_d_autrui(self.object)
        ctx["refus"] = motif_refus_suppression(self.object, self.request.user)
        return ctx

    def form_valid(self, form):
        try:
            with transaction.atomic():
                verrouiller_admins()
                refus = motif_refus_suppression(self.object, self.request.user)
                if refus:
                    messages.error(self.request, refus)
                    return redirect("utilisateurs:utilisateur_detail", pk=self.object.pk)
                # avant la suppression : la cible passe ensuite à NULL, son libellé reste dans le journal
                journaliser(self.request.user, self.object, JournalAction.Action.SUPPRESSION,
                            role=self.object.role)
                return super().form_valid(form)
        except OperationalError:
            messages.error(self.request, MSG_OPERATION_CONCURRENTE)
            return redirect("utilisateurs:utilisateur_detail", pk=self.object.pk)


# ---------------------------------------------------------------- aperçu de la photo sur la page de connexion
# RISQUE ASSUMÉ (choix du projet) : cette vue, appelable SANS être connecté, renvoie la photo de profil associée
# à un identifiant (nom d'utilisateur ou e-mail). Toute personne qui connaît un identifiant peut donc voir la photo,
# et la réponse révèle si un compte existe. Atténuation : POST + CSRF, 20 demandes par minute et par adresse IP,
# vignette réduite (400 px) au lieu de la photo d'origine, pas de mise en cache par le navigateur.
APERCU_MAX_PAR_MINUTE = 20


def _initiales(u):
    if u.first_name:
        return (u.first_name[:1] + (u.last_name[:1] or u.first_name[1:2])).upper()
    return u.username[:2].upper()


def _vignette(photo, taille=400):
    """URL d'une copie réduite de la photo (taille max en px), créée une fois ; sinon l'URL d'origine."""
    from io import BytesIO
    from pathlib import PurePosixPath
    from django.core.files.base import ContentFile
    from django.core.files.storage import default_storage
    from PIL import Image, ImageOps
    try:
        nom = f"utilisateurs/apercus/{PurePosixPath(photo.name).stem}_{taille}.jpg"
        if not default_storage.exists(nom):
            with photo.open("rb") as f:
                im = ImageOps.exif_transpose(Image.open(f))
                im.thumbnail((taille, taille))
                tampon = BytesIO(); im.convert("RGB").save(tampon, "JPEG", quality=82, optimize=True)
            default_storage.save(nom, ContentFile(tampon.getvalue()))
        return default_storage.url(nom)
    except Exception:   # fichier manquant, format illisible… : on renvoie la photo telle quelle
        logger.warning("Vignette d'aperçu impossible pour %s", photo.name, exc_info=True)
        return photo.url


@require_POST
def apercu_photo(request):
    """Page de connexion : photo (ou initiales) du compte correspondant à l'identifiant saisi. Voir RISQUE ASSUMÉ ci-dessus."""
    vide = JsonResponse({"photo": None, "initiales": None})
    vide["Cache-Control"] = "no-store"
    ip = request.META.get("REMOTE_ADDR") or "inconnue"
    cle = f"evenza:apercu_photo:{ip}"
    if cache.get(cle, 0) >= APERCU_MAX_PAR_MINUTE:
        return vide
    if not cache.add(cle, 1, 60):          # fenêtre d'une minute ouverte à la première demande
        try:
            cache.incr(cle)
        except ValueError:                  # la clé vient d'expirer
            cache.set(cle, 1, 60)
    identifiant = (request.POST.get("identifiant") or "").strip()
    if not identifiant:
        return vide
    u = Utilisateur.objects.filter(is_active=True).filter(Q(username__iexact=identifiant) | Q(email__iexact=identifiant)).first()
    if u is None:
        return vide
    reponse = JsonResponse({"photo": _vignette(u.photo) if u.photo else None, "initiales": _initiales(u)})
    reponse["Cache-Control"] = "no-store"
    return reponse


# ======================================================================= clés d'accès : administration (Tâche 16)
class RevoquerClesView(ActionCompteMixin):
    """Fiche utilisateur : « Révoquer tous les appareils » (protégé par peut_gerer_compte)."""
    regle = staticmethod(peut_revoquer_cles)

    def post(self, request, pk):
        from .cles_acces import revoquer_toutes
        compte = self.get_compte()
        nb = revoquer_toutes(request.user, compte)
        if nb:
            messages.success(request, f"{nb} appareil(s) révoqué(s) : « {compte.username} » devra se connecter avec "
                                      "son mot de passe.")
        else:
            messages.info(request, f"« {compte.username} » n'avait aucun appareil enregistré.")
        return redirect(reverse("utilisateurs:utilisateur_detail", args=[compte.pk]) + "?onglet=securite")   # Tâche 28
