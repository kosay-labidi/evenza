"""E-mails métier liés aux comptes (contenus et déclencheurs). L'envoi passe toujours par ``emails.envoyer`` :
après la validation de la transaction, échecs journalisés, jamais d'exception pour l'action de l'utilisateur."""
from django.utils import timezone

from .emails import envoyer, prenom_ou_identifiant, url_absolue
from .models import Utilisateur
from .securite import DUREE_BLOCAGE

R = Utilisateur.Role

# ---------------------------------------------------------------- Partie 1 : bienvenue selon le rôle
BIENVENUE = {
    R.PARTICIPANT: {
        "sujet": "Bienvenue chez Évenza, {prenom}",
        "preheader": "Votre compte est prêt : découvrez les prochains événements.",
        "intro": "Votre compte participant est prêt. Voici comment profiter de vos premiers événements.",
        "etapes": [("Découvrez le programme", "Parcourez les prochains événements et leurs programmes."),
                   ("Réservez vos billets", "Choisissez vos places en quelques instants."),
                   ("Présentez votre QR code", "Votre billet s'affiche sur votre téléphone, à l'entrée.")],
        "bouton": ("Voir les événements", "evenements:liste"),
    },
    R.CLIENT: {
        "sujet": "Bienvenue chez Évenza : confiez-nous votre événement",
        "preheader": "Décrivez votre projet, l'agence s'occupe du reste.",
        "intro": "Votre espace client est prêt. L'agence vous accompagne de la première idée au jour J.",
        "etapes": [("Décrivez votre projet", "Date, lieu, nombre d'invités, budget : quelques lignes suffisent."),
                   ("Recevez votre devis", "L'agence étudie votre demande et vous propose un devis."),
                   ("Suivez chaque étape", "Retrouvez l'avancement de votre événement dans votre espace.")],
        "bouton": ("Faire ma première demande", "evenements:demande_creer"),
    },
    R.PRESTATAIRE: {
        "sujet": "Bienvenue chez Évenza : votre fiche est en cours de validation",
        "preheader": "Votre fiche est en attente de validation par l'agence.",
        "intro": "Votre espace prestataire est prêt. L'agence vérifie votre fiche avant de la publier au catalogue.",
        "badge": "En attente de validation",
        "promesse": "Nous vous écrirons dès que votre fiche sera approuvée.",
        "etapes": [("Complétez votre fiche", "Photos, services, coordonnées : une fiche complète inspire confiance."),
                   ("Recevez des demandes", "Les organisateurs de l'agence vous réservent pour leurs événements."),
                   ("Confirmez en un clic", "Acceptez ou déclinez chaque réservation depuis votre espace.")],
        "bouton": ("Compléter ma fiche", "prestataires:ma_fiche"),
    },
}


def envoyer_bienvenue(request, compte):
    """À la fin de l'inscription publique : e-mail adapté au rôle (Participant, Client ou Prestataire)."""
    donnees = BIENVENUE.get(compte.role)
    if donnees is None:
        return None
    prenom = prenom_ou_identifiant(compte)
    texte_bouton, vue = donnees["bouton"]
    contexte = {**donnees, "compte": compte, "prenom": prenom, "bouton_texte": texte_bouton,
                "bouton_url": url_absolue(request, vue)}
    return envoyer("bienvenue", compte.email, contexte, donnees["sujet"].format(prenom=prenom))


# ---------------------------------------------------------------- Partie 1 : décision sur la fiche prestataire
SUJET_FICHE_APPROUVEE = "Évenza : votre fiche est approuvée"
SUJET_FICHE_REFUSEE = "Évenza : votre fiche n'a pas été retenue"


def envoyer_decision_fiche(request, fiche):
    """Après « Approuver » ou « Refuser » : tient la promesse de l'e-mail de bienvenue. Une fiche sans compte
    (proposée par un organisateur) n'envoie rien."""
    compte = fiche.compte if fiche.compte_id else None
    if compte is None or not compte.email:
        return None
    contexte = {"compte": compte, "fiche": fiche, "prenom": prenom_ou_identifiant(compte)}
    if fiche.est_approuve:
        contexte.update(bouton_texte="Voir ma fiche", bouton_url=url_absolue(request, "prestataires:ma_fiche"))
        return envoyer("fiche_approuvee", compte.email, contexte, SUJET_FICHE_APPROUVEE)
    if fiche.est_refuse:
        contexte.update(bouton_texte="Corriger ma fiche",
                        bouton_url=url_absolue(request, "prestataires:ma_fiche_modifier"))
        return envoyer("fiche_refusee", compte.email, contexte, SUJET_FICHE_REFUSEE)
    return None


# ---------------------------------------------------------------- Partie 3 : alertes de sécurité
SUJET_MOT_DE_PASSE_MODIFIE = "Évenza : votre mot de passe a été modifié"
SUJET_CONNEXION_BLOQUEE = "Évenza : connexion temporairement bloquée"


def _heure_de_tunis(moment=None):
    from zoneinfo import ZoneInfo
    return timezone.localtime(moment or timezone.now(), ZoneInfo("Africa/Tunis"))


def envoyer_alerte_mot_de_passe(request, compte):
    """Après un changement de mot de passe (profil ou « Mot de passe oublié »)."""
    contexte = {"compte": compte, "prenom": prenom_ou_identifiant(compte), "moment": _heure_de_tunis(),
                "bouton_texte": "Réinitialiser mon mot de passe",
                "bouton_url": url_absolue(request, "utilisateurs:password_reset")}
    return envoyer("alerte_mot_de_passe", compte.email, contexte, SUJET_MOT_DE_PASSE_MODIFIE)


def envoyer_alerte_blocage(request, compte):
    """Connexion bloquée après trop d'échecs. Aucune adresse IP dans l'e-mail."""
    contexte = {"compte": compte, "prenom": prenom_ou_identifiant(compte), "minutes": DUREE_BLOCAGE // 60,
                "bouton_texte": "Mot de passe oublié", "bouton_url": url_absolue(request, "utilisateurs:password_reset")}
    return envoyer("alerte_blocage", compte.email, contexte, SUJET_CONNEXION_BLOQUEE)


# ---------------------------------------------------------------- Tâche 16 : clés d'accès (Face ID, WebAuthn)
SUJET_NOUVEL_APPAREIL = "Évenza : un nouvel appareil peut se connecter à votre compte"


def envoyer_alerte_nouvel_appareil(request, compte, appareil):
    """Après l'ajout d'une clé d'accès : nom de l'appareil seulement (jamais l'identifiant de la clé), avec un lien
    vers « Mon profil » pour la retirer."""
    url = url_absolue(request, "utilisateurs:profil")
    contexte = {"compte": compte, "prenom": prenom_ou_identifiant(compte), "moment": _heure_de_tunis(),
                "appareil": appareil, "bouton_texte": "Gérer mes appareils",
                "bouton_url": f"{url}?onglet=securite" if url else None}
    return envoyer("nouvel_appareil", compte.email, contexte, SUJET_NOUVEL_APPAREIL)


# ---------------------------------------------------------------- Tâche 17 : fonctionnalités de compte
SUJET_CODE_CONNEXION = "Évenza : votre code de connexion"
SUJET_CODE_ACTIVATION = "Évenza : votre code d'activation de la double authentification"
SUJET_LIEN_CONNEXION = "Évenza : votre lien de connexion"


def envoyer_code(compte, code, minutes, activation=False):
    """Code à 6 chiffres (double authentification). Le code n'apparaît que dans l'e-mail, jamais dans le journal."""
    contexte = {"compte": compte, "prenom": prenom_ou_identifiant(compte), "code": code, "minutes": minutes,
                "activation": activation}
    return envoyer("code_verification", compte.email, contexte,
                   SUJET_CODE_ACTIVATION if activation else SUJET_CODE_CONNEXION)


def envoyer_lien_connexion(compte, url, minutes):
    contexte = {"compte": compte, "prenom": prenom_ou_identifiant(compte), "minutes": minutes,
                "bouton_texte": "Me connecter", "bouton_url": url}
    return envoyer("lien_connexion", compte.email, contexte, SUJET_LIEN_CONNEXION)


def envoyer_lien_connexion_refuse(compte):
    """Compte qui ne peut pas utiliser le lien magique : aucun lien, seulement l'explication."""
    contexte = {"compte": compte, "prenom": prenom_ou_identifiant(compte)}
    return envoyer("lien_connexion_refuse", compte.email, contexte, SUJET_LIEN_CONNEXION)


# ---------------------------------------------------------------- Tâche 22 : droits fins
SUJET_ACCES_MODIFIES = "Évenza : vos accès ont changé"


def envoyer_acces_modifies(request, compte, droits, accorde, date_fin=None):
    """E-mail informatif au titulaire quand un droit lui est accordé ou retiré (jamais pour une simple expiration).
    Libellés des droits, date de fin, lien vers la plateforme ; ni motif ni nom de l'auteur."""
    contexte = {"compte": compte, "prenom": prenom_ou_identifiant(compte), "accorde": accorde,
                "droits": [d.libelle for d in droits],
                "date_fin": timezone.localtime(date_fin) if date_fin else None,
                "bouton_texte": "Ouvrir Évenza", "bouton_url": url_absolue(request, "core:dashboard")}
    return envoyer("acces_modifies", compte.email, contexte, SUJET_ACCES_MODIFIES)


# ======================================================================= Tâche 25 : cycle de vie
SUJET_PREAVIS_INACTIVITE = "Évenza : votre compte va être désactivé"
SUJET_DESACTIVATION_INACTIVITE = "Évenza : votre compte a été désactivé"


def envoyer_preavis_inactivite(compte, echeance):
    """Préavis avant désactivation pour inactivité : se connecter suffit à l'annuler (aucune requête : commande)."""
    from .cycle_vie import inactivite_jours
    contexte = {"compte": compte, "prenom": prenom_ou_identifiant(compte), "echeance": timezone.localtime(echeance),
                "jours": inactivite_jours(), "bouton_texte": "Se connecter",
                "bouton_url": url_absolue(None, "utilisateurs:login")}
    return envoyer("preavis_inactivite", compte.email, contexte, SUJET_PREAVIS_INACTIVITE)


def envoyer_desactivation_inactivite(compte):
    """Information : compte désactivé pour inactivité ; l'agence peut le réactiver."""
    from .cycle_vie import inactivite_jours
    contexte = {"compte": compte, "prenom": prenom_ou_identifiant(compte), "jours": inactivite_jours()}
    return envoyer("desactivation_inactivite", compte.email, contexte, SUJET_DESACTIVATION_INACTIVITE)
