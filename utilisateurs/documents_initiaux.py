"""Tâche 26 B : versions 1.0 des documents légaux, créées par « manage.py publier_documents_initiaux ».

Ces versions ne sont plus créées par la migration 0014 : une base neuve (dont la base des tests) n'a donc aucun
document en vigueur, et rien n'est à accepter tant que l'agence n'a rien publié. Au déploiement, la commande est
lancée une fois ; un check Django (``utilisateurs.W026``) le rappelle quand DEBUG est faux.
"""
from django.core.checks import Warning, register
from django.db import DatabaseError, transaction

AVERTISSEMENT = ("> **MODÈLE À FAIRE RELIRE** : ce texte de départ est générique. Il doit être relu et complété par "
                 "l'agence (et idéalement par un juriste) avant toute mise en production.")

CGU = AVERTISSEMENT + """

# Conditions d'utilisation d'Évenza

## 1. Objet
Évenza est la plateforme de l'agence événementielle Évenza. Elle permet de consulter des événements, de réserver des billets, de demander l'organisation d'un événement et, pour les professionnels, de gérer leurs prestations.

## 2. Compte
- Vous êtes responsable de la confidentialité de vos identifiants.
- Les informations de votre compte doivent être exactes et à jour.
- L'agence peut désactiver un compte en cas d'usage abusif, ou après une longue inactivité (avec un e-mail de préavis).

## 3. Utilisation
- Vous vous engagez à utiliser la plateforme de façon loyale, sans tenter d'accéder aux données d'autres utilisateurs.
- Les réservations et demandes sont soumises aux conditions propres à chaque événement.

## 4. Responsabilité
L'agence met tout en œuvre pour assurer la disponibilité de la plateforme, sans pouvoir la garantir en permanence.

## 5. Modification des conditions
Toute nouvelle version vous est présentée à votre connexion suivante ; vous devez l'accepter pour continuer à utiliser la plateforme.
"""

CONFIDENTIALITE = AVERTISSEMENT + """

# Politique de confidentialité d'Évenza

## 1. Données collectées
- Identité et coordonnées : prénom, nom, adresse e-mail, téléphone, photo de profil (facultative).
- Données d'usage : billets, demandes d'événements, réservations, historique de connexion (appareil, début de l'adresse IP).
- Sécurité : aucune donnée biométrique n'est reçue (Face ID reste sur votre appareil).

## 2. Finalités
Gestion de votre compte, de vos réservations et de vos demandes ; sécurité de la plateforme ; communication liée à votre compte.

## 3. Conservation
Les données sont conservées tant que le compte existe. À la suppression du compte, les données personnelles sont anonymisées ; la preuve de vos consentements est conservée, sans adresse IP.

## 4. Vos droits
Depuis « Mon profil › Mes données » : télécharger vos données (droit d'accès et de portabilité) et supprimer votre compte. Pour toute autre demande, contactez l'agence.
"""

DOCUMENTS = (("CGU", "Conditions d'utilisation", CGU),
             ("CONFIDENTIALITE", "Politique de confidentialité", CONFIDENTIALITE))


def publier_documents_initiaux():
    """Crée la version 1.0, en vigueur, de chaque type de document qui n'a ENCORE AUCUNE version. Idempotent :
    relancée, elle ne crée rien ; elle ne remplace jamais une version déjà publiée. Renvoie les documents créés."""
    from .journal import journaliser
    from .models import DocumentLegal, JournalAction
    crees = []
    with transaction.atomic():
        for type_, titre, contenu in DOCUMENTS:
            if DocumentLegal.objects.select_for_update().filter(type=type_).exists():
                continue
            crees.append(DocumentLegal.objects.create(
                type=type_, version="1.0", titre=titre, contenu=contenu,
                resume_changements="Première version (modèle à faire relire).", en_vigueur=True))
            journaliser(None, None, JournalAction.Action.DOCUMENT_PUBLIE, document=type_, version="1.0")
    return crees


@register()
def verifier_documents_en_vigueur(app_configs=None, **kwargs):
    """Avertissement en production (DEBUG faux) si aucun document légal n'est en vigueur."""
    from django.conf import settings
    if settings.DEBUG:
        return []
    from .models import DocumentLegal
    try:
        aucun = not DocumentLegal.objects.filter(en_vigueur=True).exists()
    except DatabaseError:                                   # base pas encore migrée : rien à dire ici
        return []
    if not aucun:
        return []
    return [Warning("Aucun document légal (conditions d'utilisation, confidentialité) n'est en vigueur : aucun "
                    "consentement n'est recueilli.",
                    hint="Lancez « python manage.py publier_documents_initiaux », puis faites relire les textes "
                         "et publiez la version définitive depuis Utilisateurs → Documents légaux.",
                    id="utilisateurs.W026")]
