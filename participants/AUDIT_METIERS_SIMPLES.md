# Audit des 13 métiers simples — module Participants

Branche `branch_ranim`. Tout le travail est dans `participants/`. Rien n'est commité, aucune migration n'est appliquée à `db.sqlite3`.

## 1. État avant / après

| N° | Métier | Statut avant | Action réalisée | Tests | Statut final |
|---|---|---|---|---|---|
| 01 | Participants | INCOMPLET (liste/détail seulement) | Ajout d'un compte existant à un événement, modification de la participation (catégorie, billet, places), retrait (annulation, compte conservé) | M01 (7) + E2E | **VALIDE** |
| 02 | Invitations | INEXISTANT | Modèle `Invitation`, envoi (e-mail), suivi organisateur, « Mes invitations », accepter / refuser | M02 (10) + E2E | **VALIDE** |
| 03 | Inscriptions | INCOMPLET | Détection des chevauchements (même compte, même e-mail ou téléphone), messages clairs, billet/QR/animation inchangés | M03 (8) + E2E | **VALIDE** |
| 04 | Listes d'attente | VALIDE probable | Aucune modification ; preuves par tests | existants + M04 (3) | **VALIDE** |
| 05 | Catégories | INEXISTANT | Catégorie par participation (VIP, Invité, Intervenant, Standard), défaut VIP si billet « VIP », filtre, affichage | M05 (4) + E2E | **VALIDE** |
| 06 | Présences | INCOMPLET | Page Présences, absent / présent / réinitialiser, check-in existant conservé | M06 (5) + E2E | **VALIDE** |
| 07 | Avis | VALIDE probable | Aucune modification ; preuves par tests | existants + M07 (2) | **VALIDE** |
| 08 | Badges | INEXISTANT | Badge 100 × 140 mm imprimable (nom, catégorie, événement, QR), personnalisation, planche par événement | M08 (5) + E2E | **VALIDE** |
| 09 | Documents | INEXISTANT | Modèle `Document`, dépôt, téléchargement protégé, remplacement, suppression, validation par l'organisateur | M09 (7) + E2E | **VALIDE** |
| 10 | Favoris | INEXISTANT | Modèle `Favori`, pages « Découvrir » et « Mes favoris », cœur en un clic | M10 (6) + E2E | **VALIDE** (limite : voir §5) |
| 11 | Réclamations | INEXISTANT | Modèle `Reclamation`, dépôt, suivi, traitement, réponse, confidentialité | M11 (4) + E2E | **VALIDE** |
| 12 | Historique | INCOMPLET | Page Historique (assisté / confirmé / attente / annulé), consultation admin, réinscription sans perte | M12 (3) + E2E | **VALIDE** |
| 13 | Annulations | VALIDE probable | Aucune modification de la logique ; réinscription désormais sans perte d'historique | existants + M13 (5) + E2E | **VALIDE** |

Bilan : 3 métiers déjà valides (04, 07, 13), 4 complétés (01, 03, 06, 12), 6 créés (02, 05, 08, 09, 10, 11), 0 bloqué, **13 / 13 validés (100 %)**, avec la réserve du §5 sur le bouton Favori de la fiche événement.

## 2. Modèles et migration

`participants/migrations/0006_categories_invitations_documents_favoris_reclamations.py` (non appliquée) :
- `Inscription` : `categorie`, `absent`, `badge_nom`, `badge_organisation`, `date_annulation` ; la contrainte `une_inscription_par_evenement` devient `une_inscription_active_par_evenement` (unique seulement hors réservations annulées).
- Nouveaux : `Invitation`, `Document`, `Favori`, `Reclamation`.

**Changement de comportement voulu** : `Inscription.inscrire()` et `transferer()` ne suppriment plus l'ancienne ligne annulée ; une réinscription crée une nouvelle ligne et l'historique est conservé.

## 3. Fichiers

Modifiés : `admin.py`, `forms.py`, `models.py`, `navigation.py`, `notifications.py`, `urls.py`, `views.py`, `tests.py`, gabarits `inscription_detail.html`, `inscription_list.html`, `mes_inscriptions.html`. Déjà modifiés avant mon intervention et conservés : `billet.html`, `reservation_recap.html`, `tests.py` (voir ci-dessous).

Créés : `views_metiers.py`, `tests_metiers.py`, `tests_e2e.py`, `test_settings.py`, `templatetags/espace_participant.py`, migration 0006, e-mails `invitation*.txt`, gabarits `form_generique`, `_espace_nav`, `_pe_style`, `_carte_evenement`, `_badge_carte`, `badge`, `badges_evenement`, `presences`, `invitation_list`, `mes_invitations`, `documents`, `decouvrir`, `favoris`, `mes_reclamations`, `reclamations_gestion`, `reclamation_detail`, `historique`, captures `captures_audit/` (anciennes) et `captures_audit_v2/`.

`tests.py` : 3 ajustements imposés par les nouvelles règles — événement « Autre soirée » décalé d'un jour dans `GestionBase`, un événement décalé dans `test_modification_evenement_sans_types`, et `test_ligne_annulee_du_destinataire_remplacee` devenu `..._conservee`.

## 4. Tests exécutés

- `python manage.py check` : aucun problème. `makemigrations --check --dry-run` : « No changes detected ».
- `python manage.py test participants --settings=participants.test_settings` : 240 tests, OK (4 E2E ignorés sans `EVENZA_E2E`) — 166 existants + 70 nouveaux.
- E2E Playwright (Chromium) : `EVENZA_E2E=1 python manage.py test participants.tests_e2e --settings=participants.test_settings` : 4 tests, OK. Vérifient : cœur favori sans rechargement et persistance, invitation envoyée puis acceptée, billet (largeur ≥ 580 px, téléchargement PNG, impression), badge (100 × 140 mm, impression PDF), dépôt et téléchargement de document, refus d'un `.exe`, réclamation traitée, présences, chevauchement, annulation avec confirmation puis réinscription ; absence de débordement horizontal en 1440 px et 390 px.
- Captures : `participants/captures_audit_v2/`.
- Suite avec les réglages réels du projet (`python manage.py test participants`, base de test isolée) : voir le résultat dans le terminal.

## 5. Limites

- **Bouton Favori sur la fiche événement** : il faudrait modifier un gabarit de `evenements/` (interdit). Les favoris sont accessibles via « Découvrir » et « Mes favoris » (cœur sur chaque carte).
- **Liens du menu latéral du participant** : la barre latérale « Espace personnel » est dans `core/navigation.py` (hors périmètre). Les nouvelles pages participant sont atteintes par la barre de pastilles « Mes billets · Découvrir · Mes favoris · Invitations · Réclamations · Historique », en haut de « Mes billets ». Côté organisateur, « Invitations » et « Réclamations » sont dans le menu latéral (`participants/navigation.py`).
- **Comptes utilisateurs** : on ajoute à un événement un compte existant ; créer ou supprimer un compte relève de `utilisateurs/`.
- **QR code** : généré dans le navigateur avec la même bibliothèque CDN que le billet ; hors connexion, seul le code court s'affiche.
- **E-mail d'invitation** : testé uniquement avec la boîte e-mail en mémoire ; en production il utilise le backend e-mail du projet.
- **Documents** : stockés dans `storage/documents_participants/` (privé, sans URL publique). Ce dossier n'est pas dans `.gitignore` : à ajouter par vous, hors de mon périmètre.
- Le test « un même e-mail » ne peut concerner que des comptes sans e-mail unique (l'e-mail est unique par compte) ; le rapprochement par téléphone est le cas utile.

## 6. Appliquer la migration (sur votre machine)

```
copy db.sqlite3 db.sqlite3.avant-0006        (sauvegarde)
python manage.py migrate participants
```

## 7. Tester à la main

- **01** Organisateur → Participants → un événement → « Ajouter un participant » ; sur une inscription : « Modifier la participation », puis « Annuler l'inscription ».
- **02** Participants → un événement → « Inviter » ; côté invité : « Mes billets » → Invitations → Accepter / Refuser.
- **03** Réservez deux événements qui se chevauchent : message « en même temps ».
- **04** Événement plein → liste d'attente ; annulez une place confirmée → promotion.
- **05** Liste des inscrits : colonne et filtre « Catégorie ».
- **06** Participants → « Présences » : Présent / Absent / Réinitialiser ; check-in par code.
- **07** Après l'événement : « Donner un avis » depuis « Mes billets ».
- **08** « Mes billets » → Badge (personnaliser, imprimer) ; organisateur → « Badges » (planche).
- **09** « Mes billets » → Documents : déposer un PDF/PNG/JPG ≤ 5 Mo ; l'organisateur le valide.
- **10** « Mes billets » → Découvrir → cœur ; Mes favoris.
- **11** Réclamations → « Déposer une réclamation » ; organisateur : menu Réclamations → Traiter.
- **12** Historique : filtres Assisté / Confirmées / En attente / Annulées.
- **13** « Mes billets » → Annuler (confirmation) ; se réinscrire ; l'ancienne ligne reste dans l'historique.
