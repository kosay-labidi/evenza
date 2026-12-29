# Guide de démonstration — 13 métiers simples (Gestion des participants)

Préparé le 04/12/2026, mis à jour après correction de la règle des présences. Toutes les heures sont en heure de Tunis. Tout est dans la base locale `db.sqlite3` ; aucun e-mail réel n'est envoyé (les e-mails s'affichent dans le terminal du serveur).

## 0. Avant de commencer

1. Serveur : `venv\Scripts\python.exe manage.py runserver` (adresse http://127.0.0.1:8000). Il est déjà lancé si vous n'avez rien fermé.
2. Deux fenêtres indépendantes (deux sessions séparées, déjà connectées) :
   `py -3.11 participants/demo_prof_fenetres.py` → fenêtre de gauche = **Participant**, fenêtre de droite = **Organisateur**.
   Si le script ne marche pas : ouvrez une fenêtre normale et une fenêtre **de navigation privée** (ou deux navigateurs), et connectez-vous à http://127.0.0.1:8000/comptes/connexion/ avec les comptes ci-dessous.
3. Le QR code du billet et du badge utilise une bibliothèque en ligne : **gardez Internet actif** (sinon seul le code court s'affiche).

## 1. Comptes (aucun mot de passe modifié)

| Rôle | Identifiant | Mot de passe | Utilisation |
|---|---|---|---|
| **Participant principal** (Front-office) | `participant5` (Lina Mansour) | `Demo12345!` | Fenêtre 1 |
| **Organisateur** (Back-office) | `organisateur` (Koussay Organisateur) | `Demo12345!` | Fenêtre 2 |
| Secondaires | `participant` (Sara), `participant2` (Yassine), `participant3` (Amira), `participant4` (Omar) | `Demo12345!` | Déjà inscrits, ne pas utiliser en direct |

Ces mots de passe sont ceux de démonstration du README. Les comptes `ranim.khemir` et `molka.hammami` (comptes réels) n'ont pas été touchés.

## 2. Événements préparés

| Lettre | Événement (titre exact) | Date et horaire | Id | État pour Lina (`participant5`) |
|---|---|---|---|---|
| A | **Gala ÉVENZA** | 16/01/2027, 19:00–23:30 | 8 | Non inscrite. Billets Standard 40 DT / VIP 100 DT. 97 places libres (3 inscrits secondaires) |
| B | **Conférence Innovation** | 16/01/2027, 20:00–22:00 (chevauche A) | 9 | Non inscrite |
| C | **Festival culturel** | 30/01/2027, 15:00–22:00 | 10 | Non inscrite. **Complet** : 4 places / 4 occupées (Sara, Yassine, Amira, Omar) |
| D | **Forum professionnel** | 20/11/2026, 09:00–17:00 (terminé) | 11 | Présente, **sans avis** |
| E | **Soirée Networking** | 21/01/2027, 18:30–21:30 | 13 | Non inscrite, aucune invitation |
| F | **Salon des entreprises** | 10/02/2027, 09:00–17:00 | 14 | Réservation confirmée (Standard) |
| G | **Journée portes ouvertes** | **En cours** : du 04/12/2026 08:00 au 11/12/2026 20:00 | 15 | Réservation confirmée, **billet non scanné** (QR valide) |
| (H) | Séminaire Leadership | 12/11/2026, 14:00–18:00 (terminé) | 12 | Présente, avis 4/5 déjà déposé |

Événement G : Sara = présente, Yassine = absent, Amira / Omar / Lina = non pointés (Lina est le billet à scanner en direct).

**Règle des présences (corrigée)** : on ne peut marquer un participant présent ou absent (check-in par QR ou saisie, ou page Présences) **qu'à partir de l'heure de début** de l'événement. « Assisté » = réservation confirmée + présence enregistrée + événement commencé. Les événements futurs apparaissent « À venir », un événement terminé sans pointage « Non pointé », une réservation annulée n'est jamais « assistée ». C'est pourquoi la Journée portes ouvertes est réglée « en cours » jusqu'au 11/12/2026 20:00 : **si votre présentation a lieu après cette date, décalez ses dates** (Back-office → Événements → Journée portes ouvertes → modifier, ou demandez-moi), sinon le check-in sera refusé (« n'a pas encore commencé » avant, ou événement passé).

## 3. Données

**Réutilisées** (déjà dans la base, créées lors de votre simulation précédente) : compte `participant5` et ses données : 3 invitations (acceptée, refusée, **en attente** pour « Festival Jazz de Tabarka », VIP), 3 documents PDF/PNG fictifs (2 validés, 1 refusé) rattachés à la réservation n° 13, **1 document « À vérifier »** (réservation n° 16, « Tunis Summer Festival », `DEMO_carte_etudiant_FICTIVE.pdf`), 4 favoris (Mariage, Forum IA, Gala ESPRIT, Jazz), badges personnalisés, 2 réclamations (**1 résolue avec réponse, 1 ouverte** « Demande de précision sur l'accès VIP »), catégories VIP / Invité / Intervenant / Standard, réservations confirmée / annulée / en attente (Gala ESPRIT). Événements existants inchangés.

**Corrigées le 04/12/2026** (autorisé) : les présences / absences enregistrées avant le début de l'événement ont été remises à zéro (Forum IA, Tunis Summer Festival, Mariage Ines & Karim pour Lina) ; aucune réservation supprimée.

**Anciens avis** : les avis n°1 (Forum IA & Logiciel, 5/5) et n°2 (Tunis Summer Festival, 4/5) de Lina sont **antérieurs à la nouvelle règle d'éligibilité** (avis réservé aux présents d'un événement terminé) ; ils sont conservés tels quels, sans modification. Si on vous demande pourquoi : ils datent d'avant la règle.

**Créées** pour cette démonstration : les 7 événements A à G (+ H) ci-dessus avec leurs types de billets, les réservations des comptes secondaires (A, B, C, E, F, G), les participations de Lina à D, H, F, G, les présences / absence de G (Sara présente, Yassine absent), l'avis de Lina sur H et l'avis de Sara sur D.

**Modification de code** : un seul changement, dans `participants/models.py` : le message de conflit d'horaire affichait les heures en UTC (18:00 au lieu de 19:00) ; il utilise maintenant l'heure de Tunis. 240 tests passent.

## 4. Déroulé (ordre conseillé)

« Participant » = fenêtre 1 (`participant5`), « Organisateur » = fenêtre 2 (`organisateur`). Menu participant : barre de pastilles en haut de « Mes billets » : *Mes billets · Découvrir · Mes favoris · Invitations · Réclamations · Historique*. Menu organisateur : barre latérale *Participants → Synthèse · Inscriptions · Invitations · Réclamations · Avis · Types de billets*.

| Ordre | Métier | Compte | Événement | Page | Action à effectuer | Résultat attendu |
|---|---|---|---|---|---|---|
| 1 | 01 Participants (tableau de bord) | Organisateur | Tous, puis Journée portes ouvertes | Participants → **Synthèse**, puis un événement → tableau de bord | Montrer les statistiques ; ouvrir le tableau de bord de « Journée portes ouvertes » (`/participants/evenement/15/tableau-de-bord/`) | Chiffres, graphiques et statuts remplis (5 réservations, 1 entrée, 20 % de présence) |
| 2 | 01 Participants (liste, filtres, recherche, catégories) | Organisateur | Gala ÉVENZA | Participants → **Inscriptions** ou `/participants/evenement/8/liste/` | Utiliser la recherche, le filtre « Catégorie » (VIP / Standard…) et les autres filtres | Liste filtrée ; catégories variées (Yassine = VIP au Gala) |
| 3 | 01 Participants (ajout manuel) | Organisateur | Soirée Networking | `/participants/evenement/13/participants/ajouter/` | Choisir **Omar (participant4)**, catégorie « Intervenant », cliquer **Ajouter** | Message « a été ajouté », fiche de l'inscription |
| 4 | 01 Participants (modification) | Organisateur | Gala ÉVENZA | Fiche d'une inscription (Yassine ou Amira) | Bouton **Modifier la participation** : changer la catégorie en « Invité » (ou le nombre de places), enregistrer | Catégorie mise à jour dans la liste |
| 5 | 03 Inscriptions + 08 Billet/QR | Participant | Gala ÉVENZA | **Découvrir** → Gala ÉVENZA → Réserver (`/participants/evenement/8/reserver/`) | Choisir **Standard** (ou VIP), 1 place, suivre les 3 étapes jusqu'à la confirmation | Animation d'impression du billet, QR code, code court |
| 6 | 08 Badges | Participant puis Organisateur | Gala ÉVENZA | Participant : billet → **Badge** ; Organisateur : `/participants/evenement/8/badges/` | Personnaliser le nom / l'organisation, imprimer ; côté organisateur ouvrir la planche | Badge 100×140 mm avec QR ; planche de tous les badges |
| 7 | 03 Inscriptions (conflit horaire) | Participant | Conférence Innovation | **Découvrir** → Conférence Innovation → Réserver (`/participants/evenement/9/reserver/`) — **après l'étape 5** | Tenter la réservation | Refus : « Vous êtes déjà inscrit à « Gala ÉVENZA » (du 16/01/2027 19:00 au 23:30) … en même temps » |
| 8 | 09 Documents | Participant puis Organisateur | Tunis Summer Festival (réservation 16) | Participant : Mes billets → réservation → **Documents** ; Organisateur : `/participants/inscription/16/` → **Documents** | Participant : montrer le dépôt d'un PDF (un `.exe` est refusé). Organisateur : **Valider** (ou Refuser avec remarque) le document « À vérifier » | Statut « Validé » (ou « Refusé » + remarque) visible des deux côtés |
| 9 | 04 Listes d'attente | Participant | Festival culturel | **Découvrir** → Festival culturel → Réserver (`/participants/evenement/10/reserver/`), type Standard | Réserver | Statut **Liste d'attente**, **position 1** |
| 10 | 04 Listes d'attente + 13 Annulations (promotion) | Organisateur puis Participant | Festival culturel | Organisateur : `/participants/evenement/10/liste/` | Sur la ligne d'**Omar (participant4)** (réservation à annuler) : **Annuler l'inscription** puis confirmer. Participant : recharger Mes billets | Lina passe automatiquement de « Liste d'attente » à **Confirmée** (e-mail de promotion visible dans le terminal du serveur) |
| 11 | 02 Invitations | Organisateur puis Participant | Soirée Networking | Organisateur : `/participants/evenement/13/invitations/envoyer/` (ou Participants → Invitations) ; Participant : **Invitations** | Organisateur : inviter **Lina Mansour** (catégorie VIP, message libre). Participant : **Accepter** | Invitation « En attente » → « Acceptée » ; réservation confirmée avec catégorie VIP. *Autre invitation prête (Jazz de Tabarka) si besoin* |
| 12 | 05 Catégories | Participant / Organisateur | Journée portes ouvertes ou Historique | Participant : Mes billets (VIP, Invité, Intervenant, Standard) ; Organisateur : liste + filtre | Montrer les 4 catégories et le filtre | Catégories affichées sur les billets et filtrables |
| 13 | 06 Présences (check-in) | Participant puis Organisateur | Journée portes ouvertes | Participant : Mes billets → billet de la Journée portes ouvertes (QR). Organisateur : `/participants/evenement/15/checkin/` | Saisir (ou scanner) le code du billet de Lina → **Valider** ; **recommencer avec le même code** | 1re fois : « Bienvenue Lina Mansour ! Entrée enregistrée » ; 2e fois : « est déjà entré » (double check-in refusé). Le compteur passe de 1 à 2 entrées. *(Possible car l'événement est en cours ; avant son début, le check-in est refusé : « n'a pas encore commencé ».)* |
| 14 | 06 Présences (absences) | Organisateur | Journée portes ouvertes | `/participants/evenement/15/presences/` | Marquer Omar **Absent**, Amira **Présent** ; **Réinitialiser** une ligne | Compteurs et statuts mis à jour (au départ : 1 présent, 1 absent, 3 attendus). Sur un événement **à venir**, la page affiche « À venir » et refuse tout pointage |
| 15 | 07 Avis | Participant | Forum professionnel | Mes billets → ligne « Forum professionnel » → **Donner un avis** (`/participants/inscription/25/avis/`) | Note 5 + commentaire, envoyer | « Merci pour votre avis ! » ; avis visible (et côté organisateur : menu **Avis**) |
| 16 | 10 Favoris | Participant | Gala ÉVENZA, Conférence Innovation… | **Découvrir** puis **Mes favoris** | Cliquer le cœur sur un événement non favori (ex. Gala ÉVENZA) ; l'enlever d'un autre | Cœur sans rechargement ; liste « Mes favoris » mise à jour (4 favoris au départ) |
| 17 | 11 Réclamations | Participant puis Organisateur | Festival culturel (ou autre) | Participant : **Réclamations** → Déposer ; Organisateur : Participants → **Réclamations** | Participant : déposer une réclamation. Organisateur : ouvrir la réclamation « Demande de précision sur l'accès VIP » → répondre → statut « Résolue » | Réponse visible côté participant ; l'autre réclamation (déjà résolue) sert d'exemple |
| 18 | 13 Annulations + 12 Historique | Participant | Salon des entreprises | Mes billets → billet du Salon → **Annuler** (confirmer) ; réserver à nouveau (`/participants/evenement/14/reserver/`) ; puis **Historique** | Annuler, constater l'état du billet, se réinscrire, ouvrir Historique | Billet désactivé (réservation « Annulée ») ; après réinscription, nouvelle réservation **et** ancienne ligne conservée dans l'Historique |
| 19 | 12 Historique | Participant | — | **Historique** | Utiliser les filtres Assisté / Confirmées / En attente / Annulées | « Assisté » : Forum professionnel et Séminaire Leadership seulement (2). « En cours » : Journée portes ouvertes. « À venir » : tous les événements futurs (Forum IA, Tunis Summer Festival, Mariage…), jamais « Assisté ». Confirmées, en attente (Gala ESPRIT), annulées |

Couverture des 13 métiers : 01 Participants (1-4), 02 Invitations (11), 03 Inscriptions (5, 7), 04 Listes d'attente (9-10), 05 Catégories (12), 06 Présences (13-14), 07 Avis (15), 08 Badges (6), 09 Documents (8), 10 Favoris (16), 11 Réclamations (17), 12 Historique (18-19), 13 Annulations (10, 18).

## 5. Scénarios laissés intacts pour le direct

Gala ÉVENZA non réservé · Conférence Innovation non réservée · Festival culturel complet, Lina absente · Forum professionnel sans avis de Lina · Soirée Networking sans invitation · invitation Jazz en attente · document « À vérifier » · réclamation ouverte · Salon des entreprises réservé et annulable · billet de Lina à la Journée portes ouvertes (en cours) non scanné · réservation d'Omar au Festival culturel à annuler.

Vérifié sur la base réelle **sans rien consommer** (pages ouvertes par Playwright en lecture seule), et les actions consommatrices ont été simulées dans une transaction annulée (résultats : conflit refusé avec message correct ; liste d'attente position 1 puis promotion automatique ; invitation envoyée puis acceptée ; annulation puis réinscription = 2 lignes conservées).

## 6. Limites / points d'attention

- **Rejouer la démo** : après une première passe, restaurez `db.sqlite3.demo-prete-v2` (état prêt **après** la correction des présences, serveur arrêté) : `copy db.sqlite3.demo-prete-v2 db.sqlite3`. `db.sqlite3.avant-correction-presences` = état juste avant la correction ; `db.sqlite3.avant-demo-prof` = état d'avant toute intervention. (L'ancien `db.sqlite3.demo-prete` contient les présences incohérentes : ne pas l'utiliser.)
- **Bouton Favori sur la fiche événement** : absent (fichier hors de `participants/`) ; utilisez « Découvrir » et « Mes favoris ».
- **Menu latéral du participant** : les nouvelles pages passent par la barre de pastilles en haut de « Mes billets » (la barre latérale est hors périmètre).
- **Soirée Networking (E)** : l'événement existant « [DÉMO] Atelier Networking Évenza » (06/12/2026, 13:00–15:00) chevauche le « Forum IA & Logiciel » de Lina, d'où la création d'un événement distinct.
- **Données héritées de votre simulation** : Lina a un avis sur « Forum IA & Logiciel » et sur « Tunis Summer Festival », deux événements pas encore passés : ces avis (conservés) sont antérieurs à la règle d'éligibilité. Les présences incohérentes associées ont été remises à zéro : ces événements s'affichent « À venir ».
- **Chevauchement de la Journée portes ouvertes (en cours jusqu'au 11/12)** avec le « Forum IA & Logiciel » (06/12, 10:00–18:00) pour Sara, Yassine et Lina, déjà inscrits aux deux : sans effet sur la démo (le contrôle de conflit ne joue que lors d'une nouvelle réservation), mais ne tentez pas de réserver l'un des deux pour un autre compte.
- L'e-mail d'invitation et de promotion s'affiche dans le terminal du serveur (backend console) : aucun envoi externe.
- Les événements A, B, C, E et F sont en 2027 pour rester « à venir » ; **G est volontairement en cours** (04/12 → 11/12/2026) pour permettre le check-in ; D et H sont au statut « Terminé ».
- Tests : 256 tests Django et 4 tests E2E Playwright passent (`EVENZA_E2E=1 venv\Scripts\python.exe manage.py test participants.tests_e2e --settings=participants.test_settings`).
