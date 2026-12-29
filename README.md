# Évenza

> Plateforme web de gestion d'agence événementielle, développée avec **Django** selon l'architecture **MVT**.

## 🎉 SPRINT 1 - MODULE GESTION DES ÉVÉNEMENTS - COMPLÉTÉ ✅

**Le module complet de gestion des événements est maintenant fonctionnel, testé et validé !**

📊 **Résultats:**
- ✅ 4 User Stories complètes (US 2.1-2.4)
- ✅ 22 Tests unitaires (100% OK)
- ✅ CRUD complet avec validations
- ✅ Recherche, filtres et pagination
- ✅ Dashboard organisateur

📚 **Documentation complète:**
- **[RESUME_FINAL.md](RESUME_FINAL.md)** - Vue d'ensemble et quick start
- **[EVENEMENTS_CRUD_VALIDATION.md](EVENEMENTS_CRUD_VALIDATION.md)** - Validation du Sprint Backlog
- **[SPRINT1_EVENEMENTS_COMPLET.md](SPRINT1_EVENEMENTS_COMPLET.md)** - Architecture détaillée
- **[INDEX_DOCUMENTATION.md](INDEX_DOCUMENTATION.md)** - Guide de navigation

🧪 **Tests et démo:**
```bash
python manage.py test evenements        # Tests unitaires
python test_evenements_crud.py         # Test complet automatisé
python demo_evenements.py              # Démo interactive
```

---

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.2-092E20?logo=django&logoColor=white)
![SQLite](https://img.shields.io/badge/BDD-SQLite%20%7C%20PostgreSQL-003B57?logo=sqlite&logoColor=white)
![Tests](https://img.shields.io/badge/tests-65%20OK-2EA44F)
![Licence](https://img.shields.io/badge/projet-acad%C3%A9mique-512D3B)

Projet réalisé dans le cadre du module **Génie logiciel** (ESPRIT, 3IA).
Évenza couvre tout le cycle de vie d'un événement : création et publication, programme et intervenants, billetterie avec QR code, liste d'attente, réservation de prestataires, affectation de ressources et contrôle d'entrée.

---

## Démarrage rapide

```bash
git clone https://github.com/kosay-labidi/evenza.git && cd evenza
python -m venv venv && venv\Scripts\activate   # ou: source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate && python manage.py publier_documents_initiaux && python manage.py seed_demo
python manage.py runserver
```

Puis ouvrez http://127.0.0.1:8000/ et connectez-vous avec `organisateur` / `Demo12345!`.

> **Travail en équipe** : la répartition des six gestions, les fichiers de chacun, la procédure Git/GitHub
> et l'intégration finale sont décrites dans **[ORGANISATION_EQUIPE.md](ORGANISATION_EQUIPE.md)**.

---

## Sommaire

- [Fonctionnalités](#fonctionnalités)
- [Site public et espace professionnel](#site-public-et-espace-professionnel)
- [Stack technique](#stack-technique)
- [Installation](#installation)
- [Comptes de démonstration](#comptes-de-démonstration)
- [Configuration](#configuration)
- [Structure du projet](#structure-du-projet)
- [Règles de gestion](#règles-de-gestion)
- [Droits fins (Tâche 22)](#droits-fins-tâche-22)
- [Actions groupées, export et import CSV (Tâche 23)](#actions-groupées-export-et-import-csv-tâche-23)
- [Statistiques des comptes (Tâche 24)](#statistiques-des-comptes-tâche-24)
- [Cycle de vie des comptes (Tâche 25)](#cycle-de-vie-des-comptes-tâche-25)
- [Documents légaux et consentements (Tâche 26)](#documents-légaux-et-consentements-tâche-26)
- [Voir en tant que (Tâche 27)](#voir-en-tant-que-tâche-27)
- [Tests](#tests)
- [Plan des URL](#plan-des-url)
- [Interface et design](#interface-et-design)
- [Personnalisation](#personnalisation)

---

## Fonctionnalités

| Module | Ce qu'il permet |
|---|---|
| **Utilisateurs** | Inscription en 3 étapes (4 pour un prestataire, qui remplit aussi sa fiche), connexion par nom d'utilisateur **ou** e-mail, mot de passe oublié, profil, rôles (Administrateur, Organisateur, Participant, Prestataire, Client) |
| **Événements** | Catalogue filtrable (catégorie, ville, date), création / modification / suppression, publication, gestion des lieux et catégories |
| **Programmes** | Séances et intervenants rattachés à un événement |
| **Participants** | Réservation en 2 étapes (choix des billets puis récapitulatif), types de billets avec prix et quotas, billet QR imprimable, liste d'attente, check-in, avis |
| **Prestataires** | Catalogue de prestataires et de services, réservation pour un événement ; inscription des prestataires (fiche validée par l'admin) ou invitation par l'agence |
| **Ressources** | Matériel et salles, affectation sur un créneau avec **détection de conflit** |
| **Vue d'ensemble** | Indicateurs clés, accès direct aux modules autorisés, calendrier du mois avec les événements réels |
| **Pages publiques** | Accueil, À propos, Contact (messages lisibles dans l'admin), FAQ |

## Site public et espace professionnel

La plateforme est organisée en **deux espaces** :

| Espace | Gabarit | Contenu |
|---|---|---|
| **Site public** | `templates/base.html` + `partials/navbar.html` | Accueil (vidéos, animations), catalogue et détail des événements, réservation de billets, connexion / inscription, À propos, Contact, FAQ |
| **Espace professionnel** | `templates/app_base.html` + `partials/sidebar.html` | Vue d'ensemble puis un module par gestion : Événements, Participants, Programmes, Prestataires, Ressources, Utilisateurs ; espace personnel selon le rôle (Mes billets, Mes demandes, Mes réservations, Ma fiche, Mon profil, Retour au site, Déconnexion) |

La barre latérale est **générée** : chaque application déclare son module dans `<app>/navigation.py`
(intitulé, icône, page d'entrée, sous-liens, règle d'accès) et `core/navigation.py` les assemble.
La même règle d'accès est appliquée côté serveur (`core/permissions.py`, `ModuleRequiredMixin`), si bien
qu'un lien masqué correspond toujours à une page refusée (HTTP 403).

| Rôle | Modules visibles |
|---|---|
| Administrateur | Vue d'ensemble + les six modules + Administration Django |
| Organisateur | Vue d'ensemble, Événements, Participants, Programmes, Prestataires, Ressources |
| Participant | Vue d'ensemble, Mes billets, Mon profil |
| Client | Vue d'ensemble, Mes demandes (demandes d'organisation, devis, suivi de son événement), Mon profil |
| Prestataire | Vue d'ensemble, Mes réservations (confirmer / refuser), Ma fiche (modifiable), Mon profil |
**Connexion par Face ID** : Face ID, Touch ID, l'empreinte Android et Windows Hello passent par la norme WebAuthn
(bibliothèque `webauthn`). Aucune donnée biométrique n'arrive au serveur : il ne garde qu'une clé publique
(`utilisateurs.CleAcces`). Activation dans « Mon profil » → Sécurité → Connexion biométrique. WebAuthn exige
`http://localhost:8000` (pas `127.0.0.1`) ou HTTPS.

**Fonctionnalités de compte (Tâche 17)**, toutes dans « Mon profil » ou sur la page de connexion :
- **Double authentification** : après le mot de passe, un code à 6 chiffres envoyé par e-mail (10 minutes, usage
  unique, 5 essais, « Renvoyer le code » une fois par minute). Un administrateur sans double authentification ni
  Face ID doit activer l'une des deux avant d'entrer dans l'espace professionnel.
- **Sessions actives** : chaque navigateur connecté (appareil, méthode, début d'adresse IP) ; « Déconnecter » une
  session ou toutes les autres. Changer de mot de passe ferme les autres sessions.
- **Lien de connexion par e-mail** (« lien magique ») : valable 15 minutes, une fois ; refusé aux administrateurs et
  aux comptes avec la double authentification (ils reçoivent un e-mail d'explication, sans lien).
- **Télécharger mes données** (onglet « Mes données ») : un fichier JSON lisible, après le mot de passe (ou Face ID).
- **Continuer avec Google** : facultatif, voir « Connexion avec Google » ci-dessous.

## Stack technique

- **Back-end** : Python, Django 5.2 (vues génériques, système d'authentification, ORM)
- **Base de données** : SQLite en développement, PostgreSQL envisagé en production
- **Front-end** : templates Django, HTML/CSS et JavaScript sans framework
- **Animations** : IntersectionObserver, View Transitions ; Three.js et GSAP pour l'intro 3D (embarqués dans `static/vendor/`)
- **Images** : Pillow
- **Connexion biométrique** : `webauthn` (py_webauthn, clés d'accès WebAuthn)

Architecture **3-tiers** : navigateur web (client), Django (serveur d'application), SQLite/PostgreSQL (serveur de données).

## Installation

**Prérequis** : Python 3.10 ou plus récent (testé avec Python 3.14), `pip`, Git.

```bash
# 1. Cloner le dépôt
git clone https://github.com/kosay-labidi/evenza.git
cd evenza

# 2. Créer et activer un environnement virtuel
python -m venv venv
venv\Scripts\activate          # Windows
source venv/bin/activate       # macOS / Linux

# 3. Installer les dépendances
pip install -r requirements.txt

# 4. Créer le fichier de configuration locale (jamais commité) à partir du modèle
copy .env.example .env         # Windows
cp .env.example .env           # macOS / Linux

# 5. Créer la base de données (les migrations sont versionnées)
python manage.py migrate

# 5 bis. Publier la version 1.0 des documents légaux (CGU, confidentialité) : modèles à faire relire.
#        Relancée, la commande ne crée rien et ne remplace jamais une version déjà publiée.
python manage.py publier_documents_initiaux

# 6. Charger les données de démonstration
python manage.py seed_demo

# 7. Lancer le serveur
python manage.py runserver
```

L'application est alors accessible sur **http://127.0.0.1:8000/**.

Pour vider puis recréer les données de démonstration :

```bash
python manage.py seed_demo --reset
```

## Comptes de démonstration

Créés par `seed_demo` :

| Identifiant | Mot de passe | Rôle |
|---|---|---|
| `admin` | `Admin12345!` | Administrateur (accès à `/admin/`) |
| `organisateur` | `Demo12345!` | Organisateur |
| `participant` | `Demo12345!` | Participant |
| `prestataire` | `Demo12345!` | Prestataire (rattaché à la fiche « Délices de Carthage ») |
| `client` | `Demo12345!` | Client (une demande d'organisation de chaque statut) |

> ⚠️ Ces identifiants servent uniquement au développement local. Ne les utilisez pas en production.

## Configuration

Les paramètres sensibles se lisent dans le fichier `.env` à la racine du projet (ignoré par Git ; modèle :
`.env.example`) ou dans les variables d'environnement du serveur, qui restent prioritaires :

| Variable | Rôle | Valeur par défaut |
|---|---|---|
| `DJANGO_SECRET_KEY` | Clé secrète Django | clé de développement (**à changer en production**) |
| `DJANGO_DEBUG` | `1` = mode debug, `0` = production | `1` |
| `DJANGO_ALLOWED_HOSTS` | Hôtes autorisés si `DEBUG=0`, séparés par des virgules | vide |
| `EVENZA_URL_PUBLIQUE` | Adresse du site utilisée dans les liens des e-mails ; donne aussi l'identifiant de site et l'origine attendus par WebAuthn (Face ID) | l'hôte local de la requête (WebAuthn : `localhost`) |
| `EMAIL_HOST_USER` | Adresse Gmail d'envoi des e-mails | vide |
| `EMAIL_HOST_PASSWORD` | Mot de passe d'application Google (16 caractères), **jamais** le mot de passe du compte | vide |
| `DJANGO_EMAIL_BACKEND` | Force un backend d'envoi précis (prioritaire sur le reste) | non défini |
| `GOOGLE_CLIENT_ID` | Identifiant client OAuth de Google (« Continuer avec Google ») | vide : bouton masqué |
| `GOOGLE_CLIENT_SECRET` | Code secret client OAuth de Google | vide : bouton masqué |

**Envoi des e-mails** : si `EMAIL_HOST_USER` et `EMAIL_HOST_PASSWORD` sont tous deux renseignés, les e-mails partent
par Gmail (SMTP `smtp.gmail.com`, port 587, TLS). Sinon, ils s'affichent dans le terminal de `runserver`.
Le mot de passe d'application se crée dans le compte Google : Sécurité → Validation en deux étapes (à activer)
→ Mots de passe des applications.

**Connexion avec Google** (facultative) : sans `GOOGLE_CLIENT_ID` et `GOOGLE_CLIENT_SECRET` dans `.env`, aucun bouton
n'apparaît et rien ne change. Pour l'activer en local :
1. Ouvrez la console Google Cloud (`console.cloud.google.com`) et créez un projet (ou choisissez-en un).
2. « API et services » → « Écran de consentement OAuth » : type **Externe**, nom de l'application « Évenza », votre
   adresse d'assistance ; ajoutez les champs d'application `email`, `profile` et `openid`. Tant que l'application est
   « En test », ajoutez les adresses Gmail autorisées dans « Utilisateurs test ».
3. « API et services » → « Identifiants » → « Créer des identifiants » → « ID client OAuth » → type
   **Application Web**.
   - Origines JavaScript autorisées : `http://localhost:8000`
   - URI de redirection autorisés (exactement, avec la barre finale) :
     `http://localhost:8000/accounts/google/login/callback/`
4. Copiez l'**ID client** dans `GOOGLE_CLIENT_ID` et le **code secret** dans `GOOGLE_CLIENT_SECRET` (fichier `.env`,
   jamais commité), puis relancez `runserver` et ouvrez le site sur `http://localhost:8000` (pas `127.0.0.1`, que
   Google traiterait comme une autre adresse).

Règles : seule une adresse Google vérifiée est acceptée ; un compte Évenza existant n'est jamais connecté
automatiquement (connectez-vous avec votre mot de passe puis « Mon profil » → Sécurité → Compte Google → Associer) ;
un nouveau compte Google devient Participant, sans mot de passe ; un administrateur ne peut pas utiliser Google ;
avec la double authentification active, le code à 6 chiffres est demandé après Google (seul Face ID en est dispensé).

Autres réglages :
- Langue `fr-fr`, fuseau horaire `Africa/Tunis`.
- Les coordonnées affichées dans le pied de page et la page Contact se règlent dans `EVENZA_CONTACT` (`evenza/settings.py`).
- **Sans Gmail configuré** : les e-mails (mot de passe oublié, invitations, bienvenue…) apparaissent dans le terminal où tourne `runserver`. Copiez le lien dans le navigateur.

## Structure du projet

Une application Django par domaine de gestion :

```
evenza/
├── evenza/            # Configuration du projet (settings, urls, wsgi, asgi)
├── core/              # Accueil, vue d'ensemble, pages publiques, permissions, navigation, mixins, seed_demo
├── utilisateurs/      # Modèle Utilisateur personnalisé, authentification, profils
├── evenements/        # Événements, lieux, catégories
├── programmes/        # Séances, intervenants
├── participants/      # Types de billets, inscriptions (billets QR), avis
├── prestataires/      # Prestataires, services, réservations
├── ressources/        # Ressources, affectations, détection de conflits
├── templates/         # Gabarits communs : base (public), app_base (espace pro), list/detail/form/confirm_base, partials
├── static/            # CSS, JS, polices, images, vidéos, bibliothèques embarquées
├── media/             # Fichiers téléversés (ignoré par Git)
├── manage.py
└── requirements.txt
```

| App | Modèles principaux |
|---|---|
| `utilisateurs` | `Utilisateur` (hérite d'`AbstractUser`, ajoute un rôle) |
| `evenements` | `Evenement`, `Lieu`, `Categorie` |
| `programmes` | `Seance`, `Intervenant` |
| `participants` | `TypeBillet`, `Inscription`, `Avis` |
| `prestataires` | `Prestataire`, `Service`, `Reservation` |
| `ressources` | `Ressource`, `Affectation` |
| `core` | `MessageContact` |

Chaque application de gestion contient : `models.py`, `views.py`, `forms.py`, `urls.py` (namespace),
`admin.py`, `tests.py`, `navigation.py` (son entrée de menu), `migrations/` et `templates/<app>/`.

**Organisation MVT**
- **Modèle** (`models.py`) : classes du diagramme de classes, règles de validation (`clean()`), attributs dérivés (`@property`) et opérations métier (`publier()`, `inscrire()`…).
- **Vue** (`views.py`) : vues génériques (`ListView`, `DetailView`, `CreateView`, `UpdateView`, `DeleteView`) et contrôle d'accès par rôle (`core/mixins.py`, règles dans `core/permissions.py`).
- **Template** : `templates/base.html` (site public) et `templates/app_base.html` (espace professionnel), gabarits CRUD communs (`list_base`, `detail_base`, `form_base`, `confirm_base`), puis un dossier de templates par application.
- **URL** (`urls.py`) : chaque application a son espace de noms (`evenements:detail`…).

## Règles de gestion

- Un événement se termine après son début, et sa capacité ne dépasse pas celle du lieu.
- Seuls les événements **publiés** apparaissent dans le catalogue.
- Un organisateur ne modifie que **ses propres** événements ; l'administrateur peut tout modifier.
- Quand un événement est complet, l'inscription passe en **liste d'attente** ; une annulation promeut automatiquement la personne suivante.
- Un participant a une seule réservation par événement (contrainte d'unicité), de 1 à 10 places.
- Chaque type de billet (Standard, VIP, Étudiant…) a son prix et peut avoir un quota de places.
- Chaque billet a un code unique (QR) ; le **check-in** enregistre la présence.
- Un prestataire n'est réservé que pour un service qu'il propose, et seulement une fois sa fiche approuvée par l'administrateur.
- Un compte prestataire est toujours rattaché à une fiche : il est créé par l'inscription publique (fiche en attente de validation) ou par l'invitation de l'agence depuis une fiche existante.
- Une ressource ne peut pas être affectée au-delà de sa quantité sur un même créneau.
- Une séance se déroule pendant son événement.

## Droits fins (Tâche 22)

Les cinq rôles restent fixes. Par-dessus, chaque gestion peut déclarer des **droits fins** que l'administrateur
répartit entre les rôles (page *Utilisateurs → Rôles et droits*) ou accorde à un compte précis, éventuellement pour
une durée limitée (section *Droits* de la fiche du compte). Avec les valeurs par défaut, rien ne change.

**Une seule règle :** `core.permissions.a_droit(user, code, cible=None)`. Le menu, les mixins, les gabarits et la
fiche des rôles l'interrogent tous. Elle refuse un compte inactif ou anonymisé, accorde tout au superutilisateur,
applique le **plafond** du droit (un rôle hors plafond n'a jamais le droit, même accordé individuellement), puis la
matrice, puis les accords individuels actifs. Avec `cible`, la hiérarchie des comptes (`peut_gerer_compte`) reste
prioritaire.

**Ajouter les droits d'une autre gestion (ex. `ressources`) :**

1. Déclarer le droit dans `utilisateurs/droits.py` (`CATALOGUE`) : `code` « `<module>.<action>` » d'une action qui
   existe déjà, `libelle`, `description`, `module` (titre du groupe dans la matrice), `par_defaut` (doit reproduire
   **exactement** l'accès actuel), `plafond` (jamais un rôle externe pour un droit de gestion), `verrouille`,
   `sensible`, `requiert`. `python manage.py check` refuse un catalogue incohérent (`par_defaut` hors `plafond`,
   `verrouille` hors `par_defaut`…). Le droit apparaît aussitôt dans la matrice : aucune migration.
2. Protéger la vue avec `core.mixins.DroitRequisMixin` :
   ```python
   class RessourceSupprimerView(DroitRequisMixin, DeleteView):
       droit = "ressources.supprimer"
   ```
   ou, pour une règle qui porte sur un objet, appeler `a_droit(request.user, "ressources.supprimer")` dans la
   fonction de `core/permissions.py` qui existe déjà.
3. Dans les gabarits, afficher un bouton à partir d'un booléen préparé par la vue (`a_droit`), jamais à partir du
   rôle.
4. **Ne jamais tester un rôle directement** (`user.role == …`, `est_administrateur`) pour une action couverte par un
   droit : le menu et la fiche des rôles ne refléteraient plus la matrice.

Matrice et accords sont lus une fois par requête (cache sur l'objet `user`) : un administrateur (droits verrouillés) ou
un rôle hors plafond ne coûte aucune requête. Chaque changement est journalisé (`DROITS_ROLE_MODIFIES`,
`DROIT_ACCORDE`, `DROIT_RETIRE`, `DROITS_REINITIALISES`).

## Actions groupées, export et import CSV (Tâche 23)

Sur **Utilisateurs → Comptes**, avec les droits correspondants (Administrateur par défaut) :

- **Actions groupées** (`utilisateurs.actions_groupees`) :
  - cochez des comptes, 100 au plus, puis choisissez l'action : désactiver, réactiver, renvoyer l'invitation ou
    envoyer un lien de réinitialisation ;
  - une page de confirmation liste les comptes traités et les comptes ignorés, avec leur raison ;
  - chaque compte passe par la même règle que l'action individuelle ;
  - le journal reçoit une entrée par compte, plus un récapitulatif `ACTION_GROUPEE`.
- **Exporter** (`utilisateurs.exporter`) : la liste filtrée en CSV (UTF-8 avec BOM, `;`), protégée contre
  l'injection de formules, sans les comptes anonymisés.
- **Importer** (`utilisateurs.importer` et `utilisateurs.inviter`) :
  - un fichier `prenom;nom;email;telephone;role`, 200 lignes et 1 Mo au plus (le modèle est téléchargeable) ;
  - l'aperçu ne crée rien ;
  - à la confirmation, les lignes valides sont créées et invitées ;
  - le rôle Prestataire est toujours refusé.

## Statistiques des comptes (Tâche 24)

**Utilisateurs → Statistiques** (droit `utilisateurs.statistiques`) :
- période : 7 jours, 30 jours, 90 jours ou 12 mois ;
- tuiles avec la variation par rapport à la période précédente ;
- graphiques SVG rendus par le serveur, chacun avec son tableau de données (inscriptions, connexions, rôles,
  méthodes de connexion) ;
- sécurité (comptes protégés par la double authentification ou Face ID) et activité.

Les comptes anonymisés ne sont jamais comptés. La vue d'ensemble affiche une carte « Utilisateurs » aux comptes qui
ont ce droit.

## Cycle de vie des comptes (Tâche 25)

**Comptes inactifs.** Sans connexion depuis `EVENZA_INACTIVITE_JOURS` jours (365 par défaut), un compte est
désactivé. Avant cela :
- un e-mail de préavis part `EVENZA_INACTIVITE_PREAVIS_JOURS` jours avant (14 par défaut) ;
- **se connecter une seule fois suffit** à annuler la désactivation.

Ne sont jamais concernés :
- les administrateurs, les comptes staff et les superutilisateurs ;
- les comptes déjà désactivés ou anonymisés ;
- les invitations en attente.

**Invitations.** Le lien d'activation est valable `EVENZA_INVITATION_VALIDITE_JOURS` jours (14 par défaut).
- Après ce délai, la liste affiche « Invitation expirée » (filtre « Invitations expirées »).
- « Renvoyer l'invitation » redonne un délai complet.
- Les liens « mot de passe oublié » gardent leur propre durée.

Ces trois variables se règlent dans `.env` (voir `.env.example`).

Le travail est fait par une commande, idempotente et à lancer **une fois par jour** :

```bash
python manage.py cycle_vie_comptes --simulation --verbosite 2   # aperçu, n'écrit rien
python manage.py cycle_vie_comptes                              # envoie les préavis et désactive
```

**Windows (Planificateur de tâches)**, chaque jour à 3 h :

```bat
schtasks /Create /TN "Evenza cycle de vie" /SC DAILY /ST 03:00 ^
  /TR ""C:\chemin\evenza\.venv\Scripts\python.exe" "C:\chemin\evenza\manage.py" cycle_vie_comptes"
```

**Linux ou macOS (cron)** : ajoutez cette ligne avec `crontab -e`.

```cron
0 3 * * * cd /chemin/evenza && .venv/bin/python manage.py cycle_vie_comptes >> logs/cycle_vie.log 2>&1
```

Les liens des e-mails envoyés par la commande utilisent `EVENZA_URL_PUBLIQUE` : la commande n'a pas de requête
web d'où tirer l'adresse du site. La page « Statistiques » montre un encart « Cycle de vie » : comptes en préavis
et invitations expirées.

## Documents légaux et consentements (Tâche 26)

- **Pages publiques** : `/comptes/conditions-utilisation/` et `/comptes/confidentialite/`, avec la version en
  vigueur et les versions précédentes.
- **Installation et déploiement** : les migrations ne créent **aucun** document. Après `migrate`, lancez une fois :

  ```bash
  python manage.py publier_documents_initiaux
  ```

  Elle crée la version 1.0 (un **modèle à faire relire**) de chaque document qui n'a encore aucune version.
  - Relancée, elle ne crée rien de plus.
  - Elle ne remplace jamais une version déjà publiée.
  - En production (`DEBUG=False`), `python manage.py check` affiche l'avertissement `utilisateurs.W026` tant
    qu'aucun document n'est en vigueur.
  - Tant qu'aucun document n'est publié, aucun consentement n'est recueilli et les deux pages renvoient 404.
- **Règle d'acceptation** : à **chaque requête** d'un compte connecté, s'il manque un consentement pour la version
  en vigueur d'un document, toute page mène à « Mise à jour de nos conditions ». Cela vaut quels que soient
  l'appareil, la session ou la méthode de connexion.
  - Pages toujours permises : pages publiques, documents, déconnexion, fichiers statiques, Face ID, renforcement
    de la connexion.
- **Recueil du consentement :**
  - case obligatoire à l'inscription et à l'activation d'une invitation ;
  - acceptation demandée juste après la première connexion avec Google ;
  - chaque consentement est conservé (document, version, date, méthode, adresse IP tronquée en /24).
- **Nouvelle version** : **Utilisateurs → Documents légaux** (droit `utilisateurs.documents_legaux`,
  administrateur). Le formulaire passe par un aperçu qui indique le nombre de comptes concernés, puis par une
  publication. À leur requête suivante, y compris l'administrateur qui publie, les utilisateurs voient « Mise à
  jour de nos conditions » et doivent accepter pour continuer.
- **Transparence :**
  - historique sur la fiche et dans « Mon profil → Mes données » ;
  - consentements inclus dans l'export des données ;
  - à l'anonymisation, les consentements sont conservés sans l'adresse IP.

## Voir en tant que (Tâche 27)

Sur la fiche d'un compte (ni administrateur, ni compte technique, actif), un administrateur connecté avec la
**double authentification ou Face ID** peut cliquer sur **Voir en tant que**. Il choisit un motif, confirme, puis
parcourt Évenza tel que ce compte le voit.

- **Lecture seule :** aucun envoi de formulaire, aucun e-mail, aucun téléchargement de données personnelles.
- **15 minutes au plus**, avec un bandeau permanent et le bouton « Revenir à mon compte ».
- **Rien ne change pour le compte consulté :** ni sa dernière connexion, ni ses sessions.
- **Traçabilité :** le début (motif) et la fin (durée, pages vues) sont journalisés. La personne consultée voit la
  consultation dans son centre de sécurité.

## Tests

```bash
python manage.py test
```

65 tests, tous au vert. Ils couvrent les règles métier des applications `evenements`, `participants`, `prestataires`, `ressources`, `programmes` et `utilisateurs`, ainsi que l'architecture commune (`core/tests.py` : menu par rôle, accès direct aux six modules, contrôle des permissions côté serveur).

Vérifications à lancer avant chaque Pull Request :

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

## Plan des URL

| URL | Page |
|---|---|
| `/` | Accueil |
| `/evenements/` | Catalogue |
| `/evenements/<id>/` | Détail d'un événement (programme, prestataires, ressources) |
| `/evenements/nouveau/`, `/evenements/<id>/modifier/` | Création / modification |
| `/participants/evenement/<id>/reserver/` | Réservation (billets puis récapitulatif) |
| `/participants/billet/<code>/` | Billet QR |
| `/participants/evenement/<id>/checkin/` | Contrôle d'entrée |
| `/tableau-de-bord/` | Vue d'ensemble (espace professionnel) |
| `/evenements/mes-evenements/` | Module Événements |
| `/participants/` | Module Participants |
| `/programmes/` | Module Programmes |
| `/prestataires/` | Module Prestataires |
| `/ressources/` | Module Ressources |
| `/comptes/utilisateurs/` | Module Utilisateurs (administrateur) |
| `/comptes/connexion/` | Connexion |
| `/comptes/inscription/` | Inscription |
| `/comptes/profil/` | Profil |
| `/participants/mes-inscriptions/` | Mes réservations |
| `/comptes/mot-de-passe/oublie/` | Mot de passe oublié |
| `/a-propos/`, `/contact/`, `/faq/` | Pages d'information |
| `/admin/` | Administration Django |

## Interface et design

Direction artistique **« Luxury Editorial × Modern Interactive »** : bordeaux, champagne et crème, grands titres serif et petits sur-titres en capitales espacées.

- **Jetons de couleur** dans le bloc `:root` de `static/css/style.css` (`--color-primary`, `--color-accent`, `--color-background`…). Modifier une couleur à cet endroit la change dans tout le site.
- **Polices** hébergées localement (`static/fonts/`) : Cormorant Garamond (titres) et Inter (texte).
- **Feuilles de style** : `style.css` (design system et pages publiques), `home.css` (accueil), `dashboard.css` (espace professionnel : barre latérale, cartes de modules, états vides), `auth.css` (comptes).
- **Animations** (`static/js/main.js`, `motion.js`) : apparition au défilement (`reveal`, `stagger`), compteurs (`data-count`), titres mot par mot (`data-split`), parallaxe (`data-parallax`), transitions entre pages.
- **Intro vidéo facultative** (`static/js/intro-video.js`) : film de 7 s, 5 plans plein écran (mariage → concert → gala → conférence → festival) avec filtre doré, puis logo « EV » sur fond crème. Fichiers : `static/video/evenza-intro7.{webm,mp4}` (1920×1080) et `evenza-intro7-portrait.{webm,mp4}` (1080×1920, mobile), < 2 Mo chacun ; WebM lu en priorité, MP4 en repli. Jouée une fois par session (`data-max` dans `core/templates/core/_intro.html`). `/?intro=1` la rejoue, `/?intro=0` la saute, Échap la passe. Plans issus de Mixkit (licence gratuite Mixkit, sans attribution obligatoire) : 5382, 48509, 51541, 13193, 4188.
- **Film « Un soir en Méditerranée »** (`static/js/film.js`) : séquence de 30 s en Ken Burns, lancée avec `/?film=1`.
- **Audio optionnel** : déposez `ambiance.mp3` (intro) et/ou `film.mp3` (film) dans `static/audio/`. Sans ces fichiers, tout reste muet, sans erreur.
- **Accessibilité** : si l'utilisateur a activé « réduire les animations », tout s'affiche immédiatement ; sans JavaScript ou sans WebGL, le site fonctionne normalement.

## Personnalisation

- **Logo** : remplacez `static/img/logo.svg` (même nom de fichier) ; il apparaît dans le menu, le pied de page, la barre latérale et les pages de compte.
- **Favicon** : remplacez `static/img/favicon.svg`.
- **Logo PNG** : placez `static/img/logo.png` et remplacez `logo.svg` par `logo.png` dans `templates/partials/navbar.html`, `templates/partials/footer.html` et `templates/auth_base.html`.
- Après un changement, rechargez la page avec **Ctrl + F5**.

---

*Projet académique, ESPRIT, 3IA, Génie logiciel.*
