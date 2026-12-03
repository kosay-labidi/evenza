# Prompt pour Claude Code : Tâche 11, événements publics et privés (projet Évenza)

> À lancer **après** la Tâche 10, une fois qu'elle est terminée et vérifiée.
> Dans Claude Code, à la racine du projet `evenza` :
> « Lis `PROMPT_TACHE_11_EVENEMENTS_PRIVES.md`, propose-moi d'abord un plan, puis réalise les tâches dans l'ordre. »

---

## 0. Contexte

Les tâches 1 à 10 sont faites. Les règles d'architecture du §0 de `PROMPT_PERMISSIONS_CLIENT_PRESTATAIRE.md` s'appliquent toujours :
- toute règle d'accès est écrite dans `core/permissions.py` ;
- les vues utilisent les mixins de `core/mixins.py` ;
- code et commentaires en français ;
- une migration par application modifiée ;
- **aucun commit** : je m'en occupe.

**Base de tests :** 8 tests échouaient déjà avant ce travail. Seul un échec **en plus** de ces 8 compte comme une régression.

### Le problème

Un client peut commander un **mariage** ou un **séminaire d'entreprise**. Aujourd'hui, dès que l'organisateur publie l'événement, celui-ci apparaît dans le catalogue public, et **n'importe quel participant** peut réserver une place. Ce n'est pas logique : un événement privé est réservé aux invités du client.

### Le parcours métier complet (pour rappel)

1. Le **client** envoie une demande (type, date, ville, nombre d'invités, budget, description).
2. L'**organisateur** prend la demande en charge, propose un devis, crée l'événement quand le client accepte, puis réserve les **prestataires** et affecte les **ressources**.
3. Le **prestataire** confirme ou refuse ses réservations.
4. Le **client** suit son événement en lecture seule.
5. Le **participant** réserve un billet pour un événement **public**, ou pour un événement **privé** auquel il est invité.
6. L'**admin** supervise tout.

---

## 1. Règles métier

### Deux visibilités

Nouveau champ `Evenement.visibilite` (TextChoices) :
- `PUBLIC` (« Public, billetterie ouverte ») : comportement actuel, inchangé ;
- `PRIVE` (« Privé, sur invitation »).

Le défaut est `PUBLIC`. La migration laisse **tous les événements existants en PUBLIC**.

### Un événement privé…

- **n'apparaît jamais dans les listes publiques** : catalogue (`EvenementListView`), page d'accueil, sections et cartes de `core/views.py` (`HomeView`), recherche de la barre du haut, agenda ou calendrier public, et tout autre endroit qui liste les événements publiés.
  - Ajoute à `EvenementQuerySet` une méthode `catalogue()` = `publies()` + `visibilite=PUBLIC`.
  - Utilise-la **partout** où une liste publique utilisait `publies()`. Cherche tous les usages ; ne laisse aucune fuite.
- **sa page de détail n'est accessible qu'à** :
  - l'admin ;
  - l'organisateur de l'événement ;
  - le client de l'événement (`Evenement.client`) ;
  - un utilisateur qui a déjà une inscription **non annulée** à cet événement ;
  - un utilisateur qui arrive avec un **lien d'invitation valide** (voir plus bas).
  - Pour tous les autres, réponds **404** et non 403, pour ne pas révéler qu'il existe.
- **la billetterie** (`InscrireView`, `ReservationView`, et toute vue qui crée une inscription) n'est possible que si l'utilisateur a un accès d'invité valide. Sinon : 404. Les règles existantes de la billetterie restent vraies (`peut_reserver_billet`, places, liste d'attente, types de billets).
- **un brouillon reste un brouillon** : un lien d'invitation ne donne **jamais** accès à un événement non publié ou annulé.

### Le lien d'invitation

- Nouveau champ `Evenement.code_invitation` : chaîne aléatoire, longue et non devinable (`secrets.token_urlsafe(16)` ou équivalent), unique, générée automatiquement pour un événement privé.
- Adresse du lien : `evenements/<pk>/invitation/<code>/`. La vue :
  - compare le code avec `secrets.compare_digest` ;
  - si le code est valide et l'événement publié, enregistre dans la session que l'utilisateur est invité à cet événement (une liste d'ids d'événements), puis redirige vers la page de détail ;
  - un visiteur **non connecté** est envoyé vers la connexion ou l'inscription avec `next=` pour revenir au lien, et l'accès est enregistré après connexion ;
  - si le code est invalide : 404.
- **Qui voit et partage le lien :** le **client** de l'événement, sur sa page de suivi (`SuiviEvenementView`), avec un bouton « Copier le lien » (JavaScript simple, et un repli si le presse-papiers n'est pas disponible). L'**organisateur** et l'**admin** le voient aussi sur la page de gestion de l'événement.
- **Régénérer le lien :** le client, l'organisateur et l'admin peuvent **régénérer** le code, avec une confirmation : « L'ancien lien ne fonctionnera plus. Les invités déjà inscrits gardent leur billet. »
  - L'ancien code devient invalide immédiatement.
  - Les accès déjà enregistrés en session avec l'ancien code ne permettent **plus** de nouvelle réservation. Pour cela, enregistre en session le couple (id de l'événement, code) et vérifie que le code est toujours le bon.
  - Les inscriptions existantes restent valides.
- Règles à ajouter dans `core/permissions.py` :
  - `peut_voir_evenement(user, evenement, acces_session)` ;
  - `peut_reserver_evenement(user, evenement, acces_session)` ;
  - `peut_gerer_invitation(user, evenement)` : admin, organisateur propriétaire, client de l'événement.

### Le client voit ses invités

Sur la page de suivi d'un événement privé, le client voit en lecture seule :
- le lien d'invitation, avec les boutons « Copier » et « Régénérer » ;
- le nombre de places confirmées par rapport à la capacité ;
- la **liste de ses invités inscrits** : nom et statut (confirmé, liste d'attente). Il ne voit pas leur e-mail ni leur téléphone.

Il ne peut toujours **ni modifier l'événement, ni annuler une inscription**.

### Choix de la visibilité

- Dans `DemandeEvenement`, ajoute le champ `visibilite_souhaitee` (`PRIVE` par défaut), proposé au client dans le formulaire de demande : « Événement privé (sur invitation) » / « Événement public (billetterie ouverte) ».
- Quand l'organisateur crée l'événement depuis une demande (`EvenementDepuisDemandeView`), `visibilite` est pré-remplie avec ce souhait. L'organisateur peut la changer.
- Dans le formulaire classique de création ou de modification d'un événement, l'organisateur choisit la visibilité. Le défaut est `PUBLIC`.
- Passer un événement de **PRIVE à PUBLIC** le rend visible dans le catalogue : affiche un avertissement dans le formulaire. Passer de **PUBLIC à PRIVE** retire l'événement du catalogue, mais les inscriptions existantes restent valides.

### Affichage

- Badge « Privé » sur les cartes et les pages de l'organisateur, de l'admin et du client (gestion, suivi, mes événements, mes demandes).
- Sur la page de détail d'un événement privé vue par un invité, affiche une mention : « Événement privé : vous avez été invité par l'organisateur de l'événement. »
- « Mes billets » d'un participant affiche normalement ses billets pour des événements privés.

---

## 2. Tests à écrire

**Catalogue**
- un événement privé publié n'apparaît ni dans le catalogue, ni sur l'accueil, ni dans la recherche ;
- un événement public publié apparaît toujours.

**Détail**
- un participant sans invitation reçoit **404** sur la page de détail d'un événement privé ;
- l'admin, l'organisateur propriétaire et le client de l'événement y accèdent ;
- un participant déjà inscrit y accède.

**Lien d'invitation**
- un code valide donne accès au détail, puis à la réservation, qui réussit ;
- un code invalide → 404 ;
- un lien vers un brouillon ou un événement annulé → 404, même avec le bon code ;
- un visiteur anonyme est redirigé vers la connexion, puis obtient l'accès après s'être connecté.

**Billetterie**
- `InscrireView` et `ReservationView` sur un événement privé sans accès → 404, même en POST direct ;
- client et prestataire restent refusés par `peut_reserver_billet`, même avec un code valide.

**Régénération**
- l'ancien code → 404 ;
- un utilisateur qui avait l'ancien accès en session ne peut plus réserver ;
- les inscriptions existantes sont conservées ;
- seuls le client de l'événement, l'organisateur propriétaire et l'admin peuvent régénérer : un autre client ou un autre organisateur reçoit 403.

**Suivi du client**
- il voit le lien et la liste de ses invités ;
- il ne voit pas leurs e-mails ;
- un autre client reçoit 403.

**Demande**
- `visibilite_souhaitee` est reprise lors de la création de l'événement.

**Non-régression**
- les événements publics se comportent exactement comme avant.

---

## 3. Critères de fin

- [ ] `python manage.py makemigrations --check` ne détecte rien de nouveau après création des migrations, et `python manage.py check` ne donne aucune erreur.
- [ ] Suite complète : aucun échec en plus des 8 déjà connus.
- [ ] `seed_demo` : ajoute un événement **privé** commandé par le compte `client` (un mariage), avec deux invités inscrits. Il peut être relancé sans erreur ni doublon.
- [ ] Mets à jour `README.md` et `ORGANISATION_EQUIPE.md` (règles d'accès aux événements privés).
- [ ] **Aucun commit.** Termine par la liste des fichiers modifiés et créés, application par application.
