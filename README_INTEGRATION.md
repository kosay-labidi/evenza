# Module Ressources — version pour le dépôt evenza (branche gestion-ressources)

Adapté au modèle Evenement d'Emna (champs titre, date_debut, date_fin, statut).
Les événements ANNULES ne bloquent plus de matériel. Aucune modification du dossier evenements/.

## Installation
1. Dans le dépôt, SUPPRIMER le dossier `ressources/` que vous aviez collé.
2. Dézipper ce fichier à la racine du dépôt (à côté de evenements/ et utilisateurs/) : cela recrée `ressources/`.
3. settings.py : ajouter "ressources" à INSTALLED_APPS (ne rien enlever).
   MEDIA_URL / MEDIA_ROOT existent probablement déjà (les événements ont une affiche) : ne pas les dupliquer.
4. urls.py du projet : ajouter  path("ressources/", include("ressources.urls")),
5. Terminal, dans le dossier de manage.py, une commande à la fois :
       python manage.py makemigrations ressources
       python manage.py migrate
       python manage.py test ressources
       python manage.py runserver
