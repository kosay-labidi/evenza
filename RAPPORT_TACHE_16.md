# Rapport · Tâche 16 : 4 nouveaux métiers et connexion Face ID

Branche `User_Emna`. Aucun commit et aucun `git push`. Ni `db.sqlite3.bak`, ni les sauvegardes existantes, ni `.env` n'ont été touchés.
Sauvegarde faite avant de commencer : `backups/db_avant_tache16.sqlite3`.

---

## Partie 0 : état des lieux (où chaque rôle se branche)

| Rôle | Point de branchement |
|---|---|
| Agent d'accueil | `participants.CheckinView` (contrôle d'entrée, auparavant `ProprietaireEvenementMixin`), nouvelle liste d'accueil sans montants, nouveau lien `ESPACE` dans `participants/navigation.py`. Affectation par un M2M `Evenement.agents_accueil`. |
| Responsable logistique | Module Ressources : `ressources/navigation.py` (`acces`) et les vues `ressources/views.py` (auparavant `OrganisateurRequiredMixin`, et `ProprietaireEvenementMixin` pour les affectations). Le planning en lecture seule est un sous-lien du module. |
| Chargé de clientèle | Demandes côté agence dans `evenements/views.py` (`AgenceDemandesMixin`, `peut_voir_demande`, `peut_gerer_demande`, `demandes_visibles`). Catalogue en lecture dans `prestataires`. Invitation d'un client dans `utilisateurs` (même flux que `UtilisateurCreateView`). |
| Comptable | Aucune application existante ne couvre les montants à la fois des billets, des réservations et des devis : nouveau module `core/comptabilite.py`, lien déclaré dans `core.navigation.ESPACE_METIERS`. |
| Tous | Vue d'ensemble (`core.views.DashboardView`), `utilisateurs/roles.py` (textes), pastilles de rôle (`utilisateurs.css`, `style.css`). |

---

## Fichiers modifiés et créés

### Partie 1 : les 4 métiers
- **Modèles :**
  - `utilisateurs/models.py` : 4 rôles et propriétés `est_agent_accueil`, `est_logistique`, `est_commercial`, `est_comptable`.
  - `evenements/models.py` : M2M `agents_accueil`.
- **Règles (ajouts uniquement) :**
  - `core/permissions.py` : un bloc « Tâche 16 » ajouté en fin de fichier. Aucune fonction existante n'a été modifiée.
  - `core/mixins.py` : ajout de `DemandesAgenceAccesMixin`.
- **Navigation :**
  - `core/navigation.py` : ajout de `ESPACE_METIERS`, et `module_actif` tient compte de l'accès (voir les décisions).
  - `participants/`, `ressources/`, `evenements/`, `prestataires/` et `utilisateurs/navigation.py`.
- **Vues :**
  - `participants/views.py` : `ControleEntreeMixin`, `AccueilAgentView`, `AccueilListeView`.
  - `ressources/views.py` : module piloté par `navigation.py`, `AffectationAccesMixin`, `PlanningView`.
  - `ressources/services.py` : `conflits_a_venir()`.
  - `evenements/views.py` : demandes ouvertes au chargé de clientèle.
  - `evenements/forms.py` : champ `agents_accueil`.
  - `prestataires/views.py` : `CatalogueLectureView`.
  - `utilisateurs/forms.py` et `views.py` : `InvitationClientForm` et `InviterClientView`.
  - `core/comptabilite.py` (nouveau) : page, export CSV et export PDF.
  - `core/views.py` : indicateurs par métier.
  - `core/context_processors.py` : libellés de bienvenue.
- **URL :** `participants`, `ressources`, `prestataires`, `utilisateurs` et `core/urls.py`.
- **Gabarits :**
  - nouveaux : `participants/accueil_agent.html`, `participants/accueil_liste.html`, `ressources/planning.html`, `prestataires/catalogue_lecture.html`, `utilisateurs/inviter_client.html`, `core/comptabilite.html`, `core/_dashboard_metier.html` ;
  - modifiés : `core/dashboard.html`, `participants/checkin.html` (lien de liste calculé par la vue), `templates/partials/icon.html` (icônes `scan`, `demandes`, `comptabilite` et `empreinte`).
- **Textes :** `utilisateurs/roles.py` (`TEXTES` des 4 rôles). La variable `PREPAREES` citée dans la consigne n'existe pas dans ce fichier : rien à mettre à jour de ce côté.
- **Style :**
  - `static/css/metiers.css` (nouveau) ;
  - pastilles des rôles dans `utilisateurs/static/utilisateurs/css/utilisateurs.css` et `static/css/style.css`, et numéro de version du CSS passé à `v=11` dans les gabarits qui le chargent.
- **Démo et documentation :** `core/management/commands/seed_demo.py` et `README.md`.

### Partie 2 : Face ID (WebAuthn)
- `requirements.txt` : ajout de `webauthn>=2.0` (version 3.0.1 installée dans `.venv`).
- `evenza/settings.py` : `WEBAUTHN_RP_ID`, `WEBAUTHN_ORIGINE` (déduits de `EVENZA_URL_PUBLIQUE`), `WEBAUTHN_RP_NAME = "Évenza"` et `WEBAUTHN_DUREE_DEFI`. `.env.example` est documenté, sans valeur secrète.
- `utilisateurs/models.py` :
  - modèle `CleAcces` ;
  - actions `CLE_AJOUTEE`, `CLE_RETIREE`, `CLES_REVOQUEES` et `CONNEXION_CLE` ;
  - phrases et icônes correspondantes dans `utilisateurs/journal.py`.
- `utilisateurs/cles_acces.py` (nouveau) :
  - 4 vues JSON : options et vérification, pour l'enregistrement puis pour la connexion ;
  - les vues « Renommer » et « Retirer » ;
  - la fonction `revoquer_toutes()`.
- `utilisateurs/views.py` : `RevoquerClesView`, et contexte ajouté au profil et à la fiche utilisateur.
- `utilisateurs/notifications.py` et `templates/emails/nouvel_appareil.{html,txt}` : e-mail envoyé quand un appareil est ajouté.
- Gabarits :
  - `login.html` : bouton « Se connecter avec Face ID ou empreinte » ;
  - `profil.html` : section « Connexion biométrique » ;
  - `utilisateur_detail.html` : nombre d'appareils et bouton « Révoquer tous les appareils ».
- `static/js/cles_acces.js` (nouveau) : JavaScript natif, encodage base64url écrit à la main.

### Partie 3 : migrations
- `evenements/migrations/0005_evenement_agents_accueil.py` et `utilisateurs/migrations/0005_metiers_cles_acces.py` : une seule migration par application modifiée.
- `migrate` a été appliqué à la base locale. `makemigrations --check` ne trouve aucune modification non migrée, et `check` ne signale aucun problème.
- `seed_demo` a été relancé sur la base locale : les comptes ci-dessous sont créés.

### Tests ajoutés
- `core/tests_metiers.py` : 23 tests pour les 4 métiers.
- `utilisateurs/tests_cles_acces.py` : 26 tests pour Face ID.
- Deux tests existants adaptés, sans changer ce qu'ils contrôlent :
  - `utilisateurs/tests_emails.py` : la liste fermée des gabarits d'e-mail inclut maintenant `nouvel_appareil` ;
  - `utilisateurs/tests_profil.py` : le libellé du rôle est comparé échappé, parce que « Agent d'accueil » contient une apostrophe.

---

## Décisions prises seul

1. **L'administrateur garde l'accès aux pages des nouveaux métiers** (supervision), sans que les liens apparaissent dans son menu. C'est le même principe que pour les espaces client et prestataire existants : le lien est déclaré avec `acces=est_<rôle>`, et la vue utilise une règle qui ajoute l'administrateur (`acces_espace_accueil`, `acces_comptabilite`, etc.).
2. **Les règles existantes ne sont pas modifiées : elles sont enveloppées.** Par exemple, `peut_controler_entree` vaut `peut_gerer_evenement` OU un agent affecté dans la fenêtre. Seules les vues concernées appellent les nouvelles fonctions. Un test vérifie que les menus des rôles d'origine ne gagnent aucun lien.
3. **Fenêtre de l'agent d'accueil :** de la date locale de début moins 1 jour à la date locale de fin plus 1 jour. Les événements annulés sont exclus.
4. **Liste de l'agent :** nom, billet, places, code court et présence. Ni montant, ni e-mail, ni téléphone. Pour l'agent, le check-in renvoie vers cette liste, et non vers la liste complète de l'organisateur.
5. **Logistique :**
   - Il affecte des ressources à **tous** les événements.
   - « Événements et programmes en lecture » prend la forme d'une page **Planning**, sous-lien du module Ressources (les organisateurs la voient aussi, limitée à leurs événements). Le module Événements reste fermé au rôle logistique, car ses pages permettent de modifier.
   - Un « conflit à venir » est une ressource affectée au-delà de sa quantité sur un même créneau (possible si la quantité baisse après coup), ou une ressource en maintenance ou hors service mais encore affectée.
6. **Chargé de clientèle :**
   - Il a les mêmes transitions que l'agence (prise en charge, devis, refus) sur les demandes libres et sur celles qu'il suit.
   - Il **ne crée pas d'événement**. Pour une demande acceptée qu'il suit, n'importe quel organisateur la voit et peut créer l'événement, et il en devient l'organisateur (règle ajoutée `peut_creer_evenement_depuis_demande`). Sans cela, le flux serait bloqué.
   - Le catalogue en lecture seule montre uniquement les prestataires **approuvés**, avec leur contact professionnel et sans aucun montant.
7. **Comptabilité :**
   - Les montants retenus sont les billets **confirmés** (date d'inscription), les réservations **confirmées** (date de demande) et les devis au statut « Devis accepté » ou « En organisation ».
   - Le modèle n'a pas de date d'acceptation : la date de dernière mise à jour de la demande sert de date du devis.
   - Le « chiffre du mois » vaut billets + devis acceptés. Les réservations de prestataires sont des charges, affichées à part.
   - Les vues n'acceptent que GET : un POST sur la comptabilité renvoie **405**. Tous les POST de modification ailleurs renvoient **403** (testé sur 14 adresses).
8. **Billetterie :** `peut_reserver_billet` n'a pas été modifiée (règle existante). Les 4 métiers peuvent donc, comme un organisateur, réserver un billet pour eux-mêmes (« Mes billets »). Ce n'est pas une modification des données de l'agence.
9. **`core.navigation.module_actif`** n'active plus une page personnelle invisible pour l'utilisateur. Le check-in, par exemple, est à la fois « Contrôle d'entrée » pour l'agent et une page du module Participants pour l'organisateur. C'est un ajustement d'affichage (élément surligné), pas une règle d'accès.
10. **Pastilles (sans vert) :**
    - Agent d'accueil : terracotta (`--err-bg` et `--err`) ;
    - Logistique : bronze clair (`color-mix` du bronze et de la crème), texte encre ;
    - Chargé de clientèle : crème avec un contour or ;
    - Comptable : contour encre.
    - Le libellé texte est toujours affiché. Sur les nouvelles pages, les statuts utilisent des badges neutres (`termine`) ou d'attente, jamais le badge vert.
11. **Face ID :**
    - L'identifiant utilisateur WebAuthn est un HMAC du numéro de compte : opaque, sans donnée personnelle.
    - La clé est découvrable (`residentKey=required`) et la vérification de l'utilisateur est obligatoire.
    - **Compteur :** les valeurs 0 → 0 sont admises (authentificateurs sans compteur, permis par la norme). Sinon, le nouveau compteur doit être strictement plus grand. La mise à jour est conditionnelle, pour qu'une même signature ne serve pas deux fois en parallèle.
    - Le blocage utilise les **mêmes compteurs** que la connexion par mot de passe (`securite.py`), par adresse IP et par nom d'utilisateur.
    - Une session ouverte avec Face ID expire à la fermeture du navigateur (comme une connexion classique sans « Se souvenir de moi »). L'arrivée se fait sur `LOGIN_REDIRECT_URL`, c'est-à-dire la vue d'ensemble, propre à chaque rôle.
    - Renommer ou retirer la clé d'un autre compte renvoie **404** (la clé est cherchée parmi celles du compte connecté).
    - Si `EVENZA_URL_PUBLIQUE` désigne une adresse IP (par exemple la valeur par défaut `127.0.0.1`), l'identifiant de site devient `localhost`, car WebAuthn refuse les adresses IP.
12. **Journal :** il garde seulement le nom de l'appareil (`appareil`) ou un nombre (`nombre`), jamais l'identifiant ni la clé publique. Un test le vérifie.

---

## Résultat des tests

- **Référence** (copie propre de `HEAD` 227ea84, avant la tâche) : 687 tests, **7 échecs**. La consigne en annonçait 8 ; je n'en ai mesuré que 7 :
  - `evenements.tests` : `EvenementTests.test_menu_accueil_sans_programmes_conserve_les_autres_modules`, `RechercheTests.test_accueil_maison_editoriale` et `ScenePageTests.test_menu_accueil_sans_programmes_conserve_les_autres_modules` ;
  - `utilisateurs.tests` : `CrudUtilisateursTests.test_modification`, `DesactivationTests.test_le_dernier_admin_actif_garde_ses_droits` et `ProfilTests.test_email_obligatoire_invalide_ou_deja_pris` ;
  - `utilisateurs.tests_corrections` : `P01HierarchieTests.test_admin_metier_gere_toujours_les_comptes_ordinaires`.
- **Après la tâche, premier passage :** 736 tests, 9 échecs. Ce sont les 7 connus, plus les 2 tests d'inventaire décrits plus haut (liste des gabarits d'e-mail et libellé non échappé), qui ont été adaptés.
- **Après correction :** les suites concernées (`core.tests`, `core.tests_metiers`, `utilisateurs.tests_cles_acces`, `tests_profil` et `tests_emails`) passent : 125 tests, OK. La suite complète a été relancée pour confirmation : voir la dernière ligne de ce rapport.

---

## Comptes de démo (`python manage.py seed_demo`)

| Identifiant | Mot de passe | Rôle |
|---|---|---|
| `accueil` | `Demo12345!` | Agent d'accueil, affecté au « Tunis Summer Festival » et au « Forum IA & Logiciel » |
| `logistique` | `Demo12345!` | Responsable logistique |
| `commercial` | `Demo12345!` | Chargé de clientèle |
| `comptable` | `Demo12345!` | Comptable |

Les événements de l'agent ont lieu dans 12 et 20 jours : sa page « Contrôle d'entrée » reste vide jusqu'à la veille. Pour la démonstration, affectez-le à un événement du jour depuis le formulaire de l'événement.

---

## Partie 5 : vérification visuelle (ce qui a été fait)

- Le serveur a été lancé sur `http://localhost:8765`, puis arrêté. J'ai visité chaque page avec les comptes de démo par de vraies requêtes HTTP, connexion comprise.
- Toutes les pages autorisées répondent **200** : connexion, vue d'ensemble des 4 rôles, Contrôle d'entrée, Planning, Affectations, Demandes clients, Catalogue, Inviter un client, Comptabilité, ainsi que les exports CSV et PDF.
- Les pages interdites testées répondent **403**.
- Relecture avec le skill `ui-ux-pro-max` :
  - la connexion propose une clé d'accès en plus du mot de passe, ce qui va dans le sens de la règle WCAG 2.2 sur l'authentification accessible ;
  - les statuts ne reposent jamais sur la couleur seule ;
  - les cibles font au moins 38 px ;
  - le focus or est conservé ;
  - `prefers-reduced-motion` est respecté ;
  - un état « occupé » (`aria-busy`) a été ajouté au bouton d'activation.
  - Il n'y a aucune couleur en dur dans `metiers.css`.
- **Limite :** je n'avais pas de navigateur pilotable dans cette session. Je n'ai donc pas pu faire de contrôle à l'œil (captures), ni de parcours réel au clavier : la navigation au clavier est vérifiée **dans le code** (boutons et `<details>` natifs, `:focus-visible`, libellés). Une relecture à l'écran reste à faire.

---

## Comment tester Face ID

1. Dans `.env`, indiquez `EVENZA_URL_PUBLIQUE=http://localhost:8000`, puis lancez `python manage.py runserver`.
2. Ouvrez **`http://localhost:8000`**, et non `127.0.0.1` : la norme WebAuthn refuse une adresse IP comme identifiant de site. Une autre solution est de passer par HTTPS.
3. Connectez-vous avec un mot de passe, puis ouvrez « Mon profil » → Sécurité → « Activer Face ID sur cet appareil ». Nommez l'appareil et validez avec Touch ID, Windows Hello ou l'empreinte.
4. Déconnectez-vous, puis cliquez sur « Se connecter avec Face ID ou empreinte » sur la page de connexion.
5. **Sur un iPhone**, il faut une adresse HTTPS, par exemple un tunnel (`cloudflared tunnel --url http://localhost:8000` ou ngrok). Mettez cette adresse dans `EVENZA_URL_PUBLIQUE`, puis redémarrez le serveur.

---

## Ce qui reste à faire

- Relecture visuelle à l'écran (desktop et mobile) et parcours complet au clavier dans un vrai navigateur.
- Tester Face ID sur de vrais appareils : iPhone par tunnel HTTPS, Android, Windows Hello. Les tests automatiques simulent la réponse cryptographique de l'authentificateur.
- Les 7 échecs de tests connus, antérieurs à cette tâche.
- Éventuellement, ajouter au modèle des demandes une date d'acceptation du devis, pour dater les montants comptables plus précisément que la « dernière mise à jour ».
- Éventuellement, journaliser le check-in (aujourd'hui, le journal ne porte que sur les comptes).

**Suite complète finale : 736 tests, 7 échecs, exactement les mêmes 7 que la référence. Aucune régression.**

## Correctifs après relecture (onglet Sécurité de « Mon profil »)

- `login.html` et `profil.html` : les deux commentaires `{# … #}` écrits sur plusieurs lignes s'affichaient à l'écran. Ils sont remplacés par `{% comment %} … {% endcomment %}`.
- `static/js/cles_acces.js` : après l'activation, la page est vraiment rechargée. Si l'adresse est déjà `?onglet=securite`, l'ancre est fixée avec `history.replaceState`, puis la page est rechargée avec `reload()`. Sinon, le script appelle `location.replace(...#pf-cles)`. Les gabarits chargent maintenant `cles_acces.js?v=2`.
  Le renommage et le retrait passent par des formulaires POST suivis d'une redirection du serveur : la page est donc toujours rechargée.
- Nouveau test `core.tests_metiers.CommentairesDeGabaritTests` : il affiche 18 pages de la Tâche 16 (dont « Mon profil » avec un appareil enregistré) et vérifie qu'aucune ne contient `{#` ni `#}`. Avec l'ancien commentaire remis en place, le test échoue bien.
- Suite complète : 737 tests, les mêmes 7 échecs connus, aucune régression.
