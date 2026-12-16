"""Création d'un événement de test avec les modèles du module Événements."""
from django.contrib.auth import get_user_model

from evenements.models import Categorie as CategorieEvenement
from evenements.models import Evenement, Lieu


def creer_evenement(titre, debut, fin):
    User = get_user_model()
    organisateur = User.objects.first()
    if organisateur is None:
        donnees = {"email": "orga@example.com", "password": "motdepasse123"}
        if "username" in {f.name for f in User._meta.get_fields()}:
            donnees["username"] = "orga"
        organisateur = User.objects.create_user(**donnees)
    categorie, _ = CategorieEvenement.objects.get_or_create(nom="Gala")
    lieu, _ = Lieu.objects.get_or_create(
        nom="Salle de test", defaults={"adresse": "1 rue du test", "ville": "Tunis", "capacite": 1000}
    )
    return Evenement.objects.create(
        titre=titre, categorie=categorie, lieu=lieu, organisateur=organisateur,
        date_debut=debut, date_fin=fin, capacite=500,
    )
