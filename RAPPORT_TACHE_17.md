# Rapport — Tâche 17 : fonctionnalités de compte

Parties 0 à 6 faites dans l'ordre, sans question. Aucun commit, aucun push. La base a été copiée avant de commencer
dans `backups/db_avant_tache17.sqlite3`.

---

## Partie 0 — Retrait des 4 rôles métiers

Agent d'accueil, Logistique, Commercial et Comptable sont retirés partout. Tout ce qui concerne Face ID (Tâche 16)
et le centre de sécurité (Tâche 16 B) est gardé.

| Fichiers | Ce qui a changé |
|---|---|
| `core/` (context_processors, mixins, navigation, urls, views, dashboard.html, seed_demo) ; `evenements/` (forms, models, navigation, views) ; `participants/`, `prestataires/`, `ressources/` (navigation, urls, views, services, checkin.html) ; `static/css/style.css` ; `utilisateurs/` (navigation, roles, forms) | Remis comme avant la Tâche 16 (commit 227ea84). Seules les parties propres aux rôles métiers sont retirées. |
| `core/comptabilite.py`, `core/templates/core/comptabilite.html`, `core/templates/core/_dashboard_metier.html`, `participants/templates/participants/accueil_agent.html`, `accueil_liste.html`, `prestataires/templates/prestataires/catalogue_lecture.html`, `ressources/templates/ressources/planning.html`, `utilisateurs/templates/utilisateurs/inviter_client.html`, `static/css/metiers.css`, `core/tests_metiers.py` | Supprimés. |
| `utilisateurs/models.py` | Les 4 choix de rôle et les propriétés `est_*` sont retirés. |
| `core/permissions.py` | Le bloc des rôles métiers est retiré. Restent `peut_revoquer_cles` et `incitation_cle_acces` (administrateur seulement). |
| `utilisateurs/views.py`, `urls.py`, `journal.py`, `utilisateurs.css`, `templates/partials/icon.html` | Retrait de « Inviter un client », des pastilles de rôle et des icônes devenues inutiles. |
| `static/css/cles_acces.css` (nouveau) | Les styles Face ID qui étaient dans `metiers.css` (bandeau d'incitation, bouton de connexion, ajout d'appareil). |
| `utilisateurs/migrations/0006_roles_metiers_vers_participant.py` | Migration de données : les 4 rôles deviennent PARTICIPANT. |
| `utilisateurs/migrations/0007_…`, `evenements/migrations/0006_…` | Choix de rôle mis à jour ; le champ `Evenement.agents_accueil` est supprimé. |
| `core/tests_gabarits.py` (nouveau) | `CommentairesDeGabaritTests` déplacé ici, sans les pages retirées. |
| `README.md` | Tableau des rôles et comptes de démo remis comme avant. |

- **Base locale :** les 4 comptes de démonstration sont supprimés (Rania, Ines, Hichem, Walid).
- **Vérification :** une recherche dans tout le projet ne trouve plus aucune trace (anciennes migrations exceptées).

## Partie 1 — Double authentification (code à 6 chiffres par e-mail)

| Fichiers | Rôle |
|---|---|
| `utilisateurs/double_auth.py` | Codes (hachés, 10 min, usage unique, 5 essais, renvoi toutes les 60 s), étape « code » après le mot de passe, activation, désactivation, page « Renforcez votre connexion ». |
| `utilisateurs/connexion.py` | `ouvrir_session()` est partagé par le code et le lien magique ; `adresse_suivante()` n'accepte un `next` que sur ce site. |
| `utilisateurs/securite.py` | Règles : `doit_renforcer_connexion`, `motif_refus_desactivation_double_auth`, `motif_refus_lien_magique`, `motif_refus_dissociation_google`, `a_une_cle_acces`. |
| `utilisateurs/views.py` (`ConnexionView.form_valid`) | Si la double authentification est active : la personne n'est pas connectée, un code part par e-mail, puis redirection vers « Vérification en deux étapes ». |
| `utilisateurs/notifications.py` | Ajout de `envoyer_code`, `envoyer_lien_connexion` et `envoyer_lien_connexion_refuse`. |
| `templates/emails/code_verification.html/.txt` | E-mail « Évenza : votre code de connexion ». |
| `utilisateurs/templates/utilisateurs/_code_saisie.html`, `verification_deux_etapes.html`, `double_auth_confirmer.html`, `double_auth_desactiver.html`, `renforcer_connexion.html` | Pages (gabarit `auth_base`). |
| `static/js/code_verification.js`, `static/css/auth.css` | Champ chiffres seulement (collage accepté) et décompte de « Renvoyer le code ». |
| `utilisateurs/centre_securite.py`, `profil.html` | Score sur 4 et tuile « Double authentification ». |
| `utilisateurs/models.py`, `migrations/0008_…` | Champ `double_auth_active`, modèle `CodeVerification` et actions DOUBLE_AUTH_ACTIVEE, DOUBLE_AUTH_DESACTIVEE et CODE_ECHOUE. |

## Partie 2 — Sessions actives

| Fichiers | Rôle |
|---|---|
| `utilisateurs/sessions_actives.py` | Description de l'appareil (sans bibliothèque), IP masquée, signaux de connexion et de déconnexion, `ComptesMiddleware`, fermeture d'une session ou de toutes les autres. |
| `utilisateurs/apps.py` | Chargement des signaux (`ready`). |
| `evenza/settings.py` | `ComptesMiddleware` ajouté après `MessageMiddleware`. |
| `utilisateurs/views.py` | Changer de mot de passe ferme les autres sessions. Un nouveau mot de passe choisi depuis le lien « oublié » ferme toutes les sessions. |
| `utilisateurs/cles_acces.py` | Une ligne : la méthode « Face ID » est notée avant `login()`. |
| `profil.html`, `securite.css` | Bloc « Sessions actives » entre « Vos appareils » et « Activité de sécurité ». |
| `models.py` | Modèle `SessionActive` et actions SESSION_FERMEE et SESSIONS_FERMEES. |

## Partie 3 — Lien magique

| Fichiers | Rôle |
|---|---|
| `utilisateurs/lien_magique.py` | Demande, lien signé (15 min, usage unique, seul le haché est stocké), limite de 3 demandes par heure, confirmation par POST. |
| `templates/emails/lien_connexion.*`, `lien_connexion_refuse.*` | Le lien, ou l'explication sans lien. |
| `utilisateurs/templates/utilisateurs/lien_demander.html`, `lien_ouvrir.html` | Pages. |
| `login.html`, `cles_acces.css` | Lien « Recevoir un lien de connexion par e-mail ». |
| `models.py` | Modèle `LienConnexion` et action CONNEXION_LIEN. |

## Partie 4 — Télécharger mes données

| Fichiers | Rôle |
|---|---|
| `utilisateurs/export_donnees.py` | Contenu JSON, contrôle par mot de passe ou Face ID, limite d'un export toutes les 10 minutes, journal. |
| `profil.html` (onglet « Mes données »), `securite.css` | Carte « Télécharger mes données », au-dessus de « Supprimer mon compte ». |
| `static/js/cles_acces.js` | Vérification Face ID pour un compte sans mot de passe. |
| `models.py` | Action EXPORT_DONNEES. |

## Partie 5 — Continuer avec Google

| Fichiers | Rôle |
|---|---|
| `utilisateurs/google.py` | Adaptateur allauth (toutes les décisions, dont l'étape du code si la double authentification est active), dissociation, protection des adresses, context processor. |
| `utilisateurs/double_auth.py` | `demarrer_attente(…, origine="google")` : même étape « code » qu'après le mot de passe. |
| `utilisateurs/migrations/0009_methode_google_et_code.py` | Nouvelle méthode de session `GOOGLE_CODE` (« Google et code »). |
| `evenza/settings.py` | Applications allauth, `AccountMiddleware`, configuration Google lue dans `.env`. |
| `evenza/urls.py` | `/accounts/google/login/` et `/accounts/google/login/callback/` (404 si Google n'est pas configuré). |
| `templates/partials/bouton_google.html`, `logo_google.html`, `static/css/style.css` | Bouton « Continuer avec Google » (connexion et inscription). |
| `profil.html` | Tuile « Compte Google » (Associer / Dissocier). |
| `requirements.txt` | `django-allauth[socialaccount]>=65,<66`. |
| `.env.example` | `GOOGLE_CLIENT_ID=` et `GOOGLE_CLIENT_SECRET=`, sans valeur. |
| `README.md` | Section « Connexion avec Google » et variables d'environnement. |
| `models.py` | Actions GOOGLE_ASSOCIE, GOOGLE_DISSOCIE et CONNEXION_GOOGLE. |

## Partie 6 — Tests

| Fichier | Ce qui est testé |
|---|---|
| `utilisateurs/tests_double_auth.py` (30) | **Parcours normal :** code en e-mail (texte et HTML), code haché ; bon code connecte une seule fois ; `next` sûr gardé, `next` externe ignoré.<br>**Refus et limites :** 5 essais puis retour à la connexion ; les échecs comptent dans le blocage ; code expiré ; attente expirée ; renvoi limité à une fois par minute ; mauvais mot de passe = aucun code.<br>**Autres méthodes :** Face ID sans code.<br>**Activation et désactivation :** activation et désactivation ; administrateur sans clé refusé, avec clé accepté.<br>**Renforcement :** page « Renforcez votre connexion ».<br>**Journal :** aucun code dans `details`. |
| `utilisateurs/tests_sessions_actives.py` (13) | **Description :** User-Agent et IP masquée.<br>**Cycle de vie :** ligne créée à la connexion et supprimée à la déconnexion ; activité notée au plus toutes les 5 minutes.<br>**Bloc :** « Cette session » et liste affichée.<br>**Fermeture :** fermer une session déconnecte vraiment l'appareil ; la session d'un autre compte donne 404 ; « toutes les autres » ; changer de mot de passe ferme les autres sessions.<br>**Journal :** entrées attendues. |
| `utilisateurs/tests_lien_magique.py` (14) | **Parcours normal :** le GET ne consomme pas le lien, le POST connecte, usage unique.<br>**Refus :** 15 minutes ; lien falsifié.<br>**Même réponse partout :** compte existant, inconnu, administrateur ou inactif.<br>**Comptes refusés :** e-mail d'explication sans lien (administrateur, double authentification, inactif, bloqué, anonymisé) ; compte devenu inutilisable après l'envoi.<br>**Limite :** 3 demandes par heure et par adresse. |
| `utilisateurs/tests_export_donnees.py` (12) | **Fichier :** contenu, nom, indentation.<br>**Données secrètes :** aucune (mot de passe, clé publique, identifiant de clé, code de billet, clé de session).<br>**Refus et limites :** mauvais mot de passe ; un export toutes les 10 minutes ; GET sans autorisation.<br>**Face ID :** à usage unique ; la clé d'un autre compte est refusée.<br>**Journal :** entrée attendue. |
| `utilisateurs/tests_google.py` (22) | **Simulation :** parcours OAuth complet sans réseau.<br>**Sans configuration :** ni bouton ni adresses.<br>**Parcours normal :** nouveau compte = Participant sans mot de passe ; compte associé connecté ; `next`.<br>**Refus :** adresse non vérifiée ; compte existant jamais connecté automatiquement (message exact) ; administrateur, bloqué, inactif ou anonymisé refusé ; annulation chez Google.<br>**Associer et dissocier :** associer depuis le profil ; compte Google déjà pris ; administrateur refusé ; dissocier ; dissociation refusée sans mot de passe ni clé.<br>**Double authentification (4 tests) :** après Google, pas de connexion sans le code ; bon code = connexion « Google et code » et `next` gardé ; 5 codes faux = retour à la connexion, sans CONNEXION_GOOGLE ; sans double authentification, connexion directe. |
| `utilisateurs/tests_centre_securite.py` | Score sur 4. |
| `core/tests_gabarits.py` | Les nouvelles pages ne montrent aucun commentaire `{# #}`. |

**Résultats**

- `manage.py makemigrations --check` : « No changes detected ».
- `manage.py check` : aucun problème.
- `manage.py migrate` : toutes les migrations sont appliquées (dont allauth, `utilisateurs.0008` et `0009`).

**Suite complète : 828 tests** (après le passage de Google au code à 6 chiffres). Seuls les **7 échecs connus** restent, aucune régression :
`evenements.tests` (×3 : menu d'accueil, maison éditoriale), `utilisateurs.tests` (modification, dernier admin,
e-mail obligatoire) et `utilisateurs.tests_corrections.P01…admin_metier…`.

Un 8e échec est apparu au premier passage : `utilisateurs.tests_emails.GabaritsEmailsTests`. Ce test liste les
gabarits d'e-mail autorisés, et les 3 nouveaux e-mails n'y étaient pas encore. Ils y sont ajoutés, et le test vérifie
toujours qu'ils ont leurs deux versions (texte et HTML) et aucune image. Relancé seul : 36 tests, OK.

---

## Décisions prises seul

### Double authentification

1. **Hachage du code.**
   - Le code est haché par HMAC-SHA256 avec la `SECRET_KEY` (`salted_hmac`), puis comparé en temps constant.
   - Un code à 6 chiffres haché sans secret se retrouverait trop facilement.
2. **Essais.** Les 5 essais valent pour une tentative de connexion. « Renvoyer le code » invalide l'ancien code mais garde le compteur d'essais. Sinon, renvoyer un code toutes les minutes donnerait des essais sans fin.
3. **Délai de saisie.** L'étape « code » dure au plus 15 minutes après le mot de passe. Le code, lui, vaut 10 minutes.
4. **Après 5 échecs.**
   - Après 5 codes faux, il faut reprendre au mot de passe.
   - Chaque code faux compte aussi dans le blocage existant (5 échecs = 15 minutes de blocage), même compteur que les mots de passe faux.
5. **Activation et désactivation.**
   - Pour activer, il faut saisir un code reçu par e-mail : cela prouve que l'adresse fonctionne.
   - Pour désactiver, il faut le mot de passe. Un compte sans mot de passe utilisable ne voit donc pas « Désactiver ».
6. **Administrateur.**
   - La page « Renforcez votre connexion » ne s'affiche qu'après une vraie connexion (mot de passe, code, lien, Google). Elle ne s'affiche pas après `force_login()` : les tests existants ne changent pas.
   - Pages encore permises pendant ce temps : Mon profil, mot de passe, activation de la double authentification, ajout d'une clé Face ID, sessions, déconnexion.
   - Le blocage s'arrête dès que la double authentification ou une clé existe.
7. **Score sur 4.** 4/4 = « bien protégé », 3/4 = « presque protégé », 2 ou moins = « Renforcez votre compte », avec le bouton Face ID s'il n'y a aucune clé.

### Sessions actives

8. **Ancienne session.** Une session ouverte avant cette fonctionnalité apparaît dans la liste à la requête suivante, avec la méthode « Inconnue ».
9. **Changement de mot de passe.**
   - Depuis le profil : la session courante garde sa ligne, avec sa nouvelle clé de session.
   - Depuis le lien « mot de passe oublié » : toutes les sessions sont fermées, car la personne n'était pas connectée.
10. **Session courante.** Le bouton « Déconnecter » n'existe que sur les autres sessions. Pour la session courante, il y a « Déconnexion ».

### Lien magique

11. **Même réponse.**
    - La page affiche toujours le même message, avec le même code HTTP, que l'adresse existe ou non, que le compte soit refusé ou que la limite soit atteinte.
    - Une adresse inconnue ne reçoit aucun e-mail. Au-delà de 3 demandes, rien n'est envoyé.
12. **Comptes refusés.** Un compte refusé (administrateur, double authentification, inactif, bloqué) reçoit un e-mail d'explication. Un compte anonymisé ne reçoit rien : son adresse est fictive.
13. **Clic sur le lien.** Au moment du clic, les règles sont vérifiées de nouveau. Si le compte a changé entre-temps (double authentification activée, désactivé…), le lien est refusé.

### Télécharger mes données

14. **Face ID.** Si le compte n'a pas de mot de passe utilisable, Face ID donne une autorisation de téléchargement à usage unique, valable 2 minutes.
15. **Journal exporté.**
    - Le journal du fichier ne garde que la date, l'action, la phrase lisible et l'auteur, jamais les `details` bruts.
    - Le code de billet (QR d'entrée) n'est pas exporté : c'est un jeton qui permet d'entrer.
16. **Réservations.** Le fichier contient les réservations faites sur la fiche prestataire de la personne, et celles des événements qu'elle organise.

### Google

17. **Rôle d'allauth.** allauth ne gère que le dialogue avec Google. Toutes les décisions sont prises dans `AdaptateurGoogle.pre_social_login`. Les pages d'allauth (inscription, « connexions », réauthentification, connexion par mot de passe) ne sont jamais exposées, donc aucune porte d'entrée ne contourne le blocage ou la double authentification.
18. **Applications toujours installées.**
    - Les applications allauth sont toujours installées, avec leurs tables. Sans les deux variables Google, aucun bouton n'apparaît et `/accounts/google/…` répond 404.
    - Sinon, les migrations varieraient selon `.env`, et les tests ne pourraient pas simuler Google.
19. **Administrateur.** Il ne peut ni se connecter avec Google ni associer un compte Google. La tuile l'explique.
20. **Double authentification (choix changé à votre demande).**
    - Si la double authentification est active, Google remplace le mot de passe mais pas le code.
    - Après le retour de Google, le compte n'est pas connecté : un code à 6 chiffres part par e-mail, puis la page « Vérification en deux étapes » s'affiche. Les règles sont les mêmes qu'après le mot de passe : 10 minutes, 5 essais, renvoi une fois par minute, échecs comptés dans le blocage, CODE_ECHOUE au journal.
    - CONNEXION_GOOGLE n'est journalisé qu'une fois le bon code saisi.
    - La session est notée « Google et code » : nouvelle méthode `GOOGLE_CODE`, migration `utilisateurs/migrations/0009_methode_google_et_code.py`, qui ne change que les choix.
    - Seul Face ID est dispensé du code. Le lien magique reste refusé à ces comptes, comme le demande la consigne.
21. **Création d'un compte.** Identifiant tiré du début de l'adresse Gmail (rendu unique), rôle Participant, mot de passe inutilisable, aucun jeton Google stocké (`SOCIALACCOUNT_STORE_TOKENS=False`).
22. **Logo officiel.** Le logo « G » garde ses 4 couleurs officielles, dont du vert : les règles de marque Google interdisent de le recolorer. C'est la seule exception à « pas de vert ».
    - Le fond blanc du bouton, demandé, passe par une variable `--color-google-fond`, déclarée dans `:root`.

### Interface

23. **Messages de succès.** Les messages de succès gardent le style `.msg.success` existant du projet (teinte `--ok`, d'avant cette tâche). La page du lien magique utilise le style neutre `.msg`.

---

## Comment tester à la main (en local)

Lancez `python manage.py runserver` et ouvrez **http://localhost:8000**. Sans Gmail configuré, les e-mails
s'affichent dans le terminal : le code et le lien s'y trouvent.

**Double authentification**
1. Connectez-vous avec un compte participant, puis allez dans « Mon profil » → Sécurité → tuile « Double authentification » → « Activer ».
2. Recopiez le code reçu par e-mail. La tuile passe à « Actif » et le score augmente.
3. Déconnectez-vous et reconnectez-vous avec le mot de passe. La page « Vérification en deux étapes » apparaît. Saisissez le nouveau code : vous êtes connecté.
4. Essayez un code faux : le nombre d'essais restants baisse. Au 5e, retour à la connexion.
5. « Renvoyer le code » reste grisé pendant une minute.
6. Pour désactiver : tuile → « Désactiver » → mot de passe.

**Administrateur**
1. Connectez-vous avec un administrateur sans Face ID ni double authentification.
2. Toute page de l'espace professionnel mène à « Renforcez votre connexion ».
3. Activez la double authentification : l'accès est rendu.

**Sessions actives**
1. Connectez-vous avec le même compte dans deux navigateurs (par exemple Chrome et Edge).
2. Dans Mon profil → Sécurité → « Sessions actives », les deux apparaissent. « Cette session » marque la vôtre.
3. « Déconnecter » sur l'autre ligne, puis rechargez l'autre navigateur : il revient à la page de connexion.

**Lien magique**
1. Sur la page de connexion, choisissez « Recevoir un lien de connexion par e-mail » et entrez l'adresse d'un participant.
2. Ouvrez le lien du terminal : une page de confirmation s'affiche. Cliquez « Me connecter ».
3. Rouvrez le même lien : « Ce lien n'est plus valable ».
4. Une adresse inconnue donne exactement le même message.

**Télécharger mes données**
1. Allez dans Mon profil → « Mes données » → « Télécharger mes données », puis saisissez votre mot de passe.
2. Le fichier `evenza-mes-donnees-AAAA-MM-JJ.json` se télécharge.
3. Un second essai dans les 10 minutes est refusé.

**Google**
1. Ajoutez les deux variables dans `.env` (voir ci-dessous) et relancez le serveur.
2. Le bouton « Continuer avec Google » apparaît sur les pages de connexion et d'inscription.
3. Une adresse Gmail inconnue d'Évenza crée un compte Participant.
4. Pour un compte existant : connectez-vous avec le mot de passe, puis Mon profil → Sécurité → « Compte Google » → « Associer ».
5. Avec la double authentification active, « Continuer avec Google » mène à « Vérification en deux étapes » : saisissez le code reçu par e-mail.

## Obtenir des identifiants Google (sans partager de secret)

1. Ouvrez `https://console.cloud.google.com` avec votre compte Google, puis créez un projet.
2. Allez dans « API et services » → « Écran de consentement OAuth ».
   - Type : **Externe**, nom « Évenza ».
   - Champs d'application : `email`, `profile`, `openid`.
   - Ajoutez votre adresse Gmail dans « Utilisateurs test ».
3. Allez dans « Identifiants » → « Créer des identifiants » → « ID client OAuth » → **Application Web**.
   - Origine JavaScript autorisée : `http://localhost:8000`
   - URI de redirection autorisé, exactement : `http://localhost:8000/accounts/google/login/callback/`
4. Collez l'ID client dans `GOOGLE_CLIENT_ID` et le code secret dans `GOOGLE_CLIENT_SECRET`, dans votre fichier `.env`, jamais ailleurs. Ne les envoyez à personne, ni dans un message ni dans un commit.
