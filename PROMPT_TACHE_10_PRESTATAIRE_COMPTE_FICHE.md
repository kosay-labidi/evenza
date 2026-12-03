# Prompt pour Claude Code : Tâche 10, un prestataire = un compte + une fiche (projet Évenza)

> Dans Claude Code, à la racine du projet `evenza` :
> « Lis `PROMPT_TACHE_10_PRESTATAIRE_COMPTE_FICHE.md`, propose-moi d'abord un plan, puis réalise les tâches dans l'ordre. »

---

## 0. Contexte

Les tâches 1 à 8 de `PROMPT_PERMISSIONS_CLIENT_PRESTATAIRE.md` sont faites et commitées. **Les mêmes règles d'architecture s'appliquent** (voir le §0 de ce fichier) :
- toute règle d'accès est écrite dans `core/permissions.py` ;
- les vues utilisent les mixins de `core/mixins.py` ;
- le menu est déclaré dans `<app>/navigation.py` ;
- code et commentaires en français ;
- une migration par application modifiée.

**Base de tests :** 8 tests échouaient déjà avant ce travail (3 dans `evenements`, 2 dans `programmes`, 3 dans `utilisateurs`). Seul un échec **en plus** de ces 8 compte comme une régression.

### Le problème

Aujourd'hui, le **compte** (`Utilisateur` de rôle `PRESTATAIRE`) et la **fiche** (`prestataires.Prestataire`, rattachée par `Prestataire.compte`, OneToOne, `related_name="prestataire"`) sont indépendants. On peut donc créer un compte prestataire « vide », sans fiche, qui ne peut rien faire : la page affiche seulement « Aucune fiche prestataire rattachée, contactez l'agence ». Ce n'est pas logique.

### La règle à faire respecter

> **Tout compte de rôle PRESTATAIRE a une fiche rattachée.** Le compte et la fiche se créent ensemble, et aucune action de l'application ne doit pouvoir produire un compte prestataire sans fiche.

Le circuit de validation des fiches existe déjà et doit être **réutilisé**, pas recodé :
- `Prestataire.statut_validation` : `EN_ATTENTE` / `APPROUVE` / `REFUSE` ;
- les méthodes `approuver(par)` et `refuser(par, motif)` ;
- la page admin `prestataires:a_valider` (`PrestatairesAValiderView`, `PrestataireValidationView`) ;
- `PrestataireQuerySet.approuves()` / `en_attente()`.

`ReservationForm` ne propose déjà que les fiches approuvées.

---

## 1. Règles métier

### A. Le prestataire s'inscrit lui-même (inscription publique)

1. Ajoute `PRESTATAIRE` à `utilisateurs/forms.py` → `ROLES_INSCRIPTION_PUBLIQUE`, et une 3e carte dans `utilisateurs/views.py` → `ROLES_INSCRIPTION` (« Prestataire » : « Je propose mes services (traiteur, son, lumière, photo…) aux événements de l'agence. »), avec une icône cohérente avec les deux autres cartes.
2. Si le rôle choisi est `PRESTATAIRE`, l'inscription demande **aussi** la fiche :
   - champs obligatoires : nom de l'entreprise, au moins un service ;
   - champs facultatifs : téléphone professionnel, e-mail professionnel (pré-rempli avec l'e-mail du compte), photo ou logo.
   - Réutilise au maximum `PrestataireForm` ou ses champs.
   - Respecte le parcours d'inscription existant (étapes, templates, validations, connexion automatique à la fin).
3. Le compte et la fiche sont créés **dans la même transaction** (`transaction.atomic`). Si la fiche est invalide, aucun compte n'est créé.
4. La fiche créée a `compte = user`, `cree_par = user` et `statut_validation = EN_ATTENTE`. Elle apparaît donc automatiquement dans « Prestataires à valider » pour l'admin.
5. Message après inscription : « Votre compte est créé. Votre fiche est en attente de validation par l'agence : vous apparaîtrez dans le catalogue dès qu'elle sera approuvée. »

### B. L'agence invite un prestataire existant (fiche sans compte)

Une fiche peut toujours être créée sans compte : par l'admin (approuvée d'office), ou proposée par un organisateur (en attente). C'est le comportement actuel.

1. Sur la page de détail d'une fiche **sans compte**, l'**admin uniquement** voit un bouton « Inviter le prestataire ». Ajoute la règle `peut_inviter_prestataire(user, fiche)` dans `core/permissions.py` : admin, fiche sans compte, fiche non refusée.
2. Le formulaire demande l'e-mail, pré-rempli avec `fiche.email`. Le prénom et le nom sont facultatifs. À la validation, en une transaction :
   - création d'un `Utilisateur` de rôle `PRESTATAIRE`, actif, avec `set_unusable_password()` et un identifiant généré à partir du nom de la fiche, rendu unique ;
   - rattachement : `fiche.compte = user` ;
   - envoi d'un e-mail d'activation avec un lien pour **choisir son mot de passe**. Réutilise le mécanisme de réinitialisation existant (`default_token_generator`, `NouveauMotDePasseView` / `utilisateurs:password_reset_confirm`), avec un objet et un texte d'e-mail propres à l'invitation : « Évenza : activez votre espace prestataire ».
3. **Sécurité :** si l'e-mail appartient déjà à un compte, **refuse** l'invitation avec un message clair. Ne rattache jamais une fiche à un compte existant à partir d'un simple e-mail : ce serait un risque de prise de contrôle (voir la logique de `utilisateurs/securite.py`).
4. Si l'invitation a été envoyée mais que le prestataire n'a pas encore activé son compte, l'admin peut « Renvoyer l'invitation ».
5. En développement, l'e-mail s'affiche dans la console (backend actuel). Ne change pas la configuration d'envoi.

### C. Interdire les comptes prestataires sans fiche

1. **Création d'un compte par l'admin** (`UtilisateurCreationAdminForm`) : le rôle `PRESTATAIRE` n'est plus proposé. Ajoute un texte d'aide : « Pour créer un prestataire, ouvrez sa fiche et utilisez « Inviter le prestataire ». » Un POST forcé avec `role=PRESTATAIRE` est refusé.
2. **Changement de rôle vers PRESTATAIRE** (`UtilisateurAdminForm.clean_role`, en s'appuyant sur `motif_refus_changement`) : refusé si le compte n'a pas déjà une fiche rattachée. Message : « Ce compte n'est rattaché à aucune fiche prestataire. Utilisez « Inviter le prestataire » depuis la fiche. »
3. **Changement de rôle depuis PRESTATAIRE vers un autre rôle :** la fiche est **détachée** (`fiche.compte = None`) dans la même transaction que le changement de rôle. L'avertissement de `utilisateurs/roles.py` → `consequences_changement` est mis à jour : « La fiche « X » sera détachée du compte ; elle reste dans le catalogue et pourra être rattachée de nouveau par une invitation. »
4. **Suppression d'une fiche rattachée à un compte** (`PrestataireDeleteView`) : la page de confirmation avertit que le compte lié sera **désactivé**. Après confirmation, la fiche est supprimée et le compte passe à `is_active = False`, dans la même transaction. Si la fiche est protégée (réservations, `PROTECT`), rien n'est modifié : c'est le message existant de `SuppressionMixin`.

### D. Espace du prestataire : « Ma fiche » devient modifiable

1. `MaFichePrestataireView` affiche :
   - le **statut de validation** de la fiche, en badge : « En attente de validation », « Approuvée » ou « Refusée », avec le motif s'il y en a un ;
   - un bouton « Modifier ma fiche ».
2. Nouvelle vue `MaFicheUpdateView(PrestataireRequiredMixin, UpdateView)` : le prestataire modifie **uniquement sa propre fiche** (objet = `fiche_prestataire(user)`). Il n'a jamais d'id dans l'URL, donc il ne peut pas modifier une autre fiche.
   - Le téléphone, l'e-mail et la photo se modifient librement.
   - Si le **nom** ou les **services** changent sur une fiche `APPROUVE` ou `REFUSE`, la fiche repasse `EN_ATTENTE` (il faut une nouvelle validation), avec un message explicite. Les réservations existantes ne sont **pas** modifiées.
   - Une fiche `REFUSE` modifiée repasse `EN_ATTENTE` : c'est le moyen de corriger et de soumettre à nouveau.
3. **Compte prestataire sans fiche** (anciens comptes, données existantes) : remplace l'état vide « contactez l'agence » par un formulaire « Créer ma fiche ». La fiche est créée `EN_ATTENTE` avec `compte = user`. Ce cas ne doit plus se produire avec un compte créé après cette tâche, mais il faut gérer les comptes déjà en base.
4. Tableau de bord du prestataire (`DashboardView`) : si la fiche est en attente ou refusée, affiche un bandeau en haut avec le statut et un lien vers « Ma fiche ».
5. Navigation (`prestataires/navigation.py`) : « Ma fiche » utilise une icône différente de « Mon profil » (par exemple l'icône des prestataires ou une icône de carte de visite, si elle existe dans `templates/partials/icon.html` ; sinon ajoute-la). Dans l'espace personnel, mets « Mon profil » **en dernier**, après les liens propres au rôle. Applique ce même ordre à tous les rôles dans `core/navigation.py` → `espace_personnel()`.

---

## 2. Vérification des compteurs du tableau de bord (bug possible)

Lors d'un test manuel, avec une demande client `SOUMISE` existante :
- le tableau de bord de l'**organisateur** affichait « 1 demande client à traiter » ;
- celui de l'**admin** affichait **0** ;
- celui du **client** auteur affichait « 0 demande en cours ».

Vérifie et corrige si besoin :
- l'admin voit **toutes** les demandes `SOUMISE` + `EN_ETUDE`, quel que soit le responsable (`demandes_visibles(admin)`) ;
- le client compte comme « en cours » ses demandes `SOUMISE`, `EN_ETUDE`, `DEVIS_PROPOSE` et `ACCEPTEE` ;
- ajoute un test pour chacun de ces compteurs.

---

## 3. Tests à écrire

**Inscription publique**
- inscription PRESTATAIRE valide → compte et fiche créés, fiche `EN_ATTENTE`, `compte` et `cree_par` corrects, utilisateur connecté, fiche visible dans `prestataires:a_valider` ;
- inscription PRESTATAIRE avec une fiche invalide (sans nom ou sans service) → **aucun** compte créé ;
- inscription PARTICIPANT et CLIENT : comportement inchangé, aucune fiche créée ;
- `ROLES_INSCRIPTION_PUBLIQUE` n'accepte toujours pas `ADMIN` ni `ORGANISATEUR` en POST forcé.

**Invitation**
- l'admin invite → compte PRESTATAIRE créé, mot de passe inutilisable, fiche rattachée, un e-mail dans `mail.outbox` contenant un lien de choix du mot de passe qui fonctionne ;
- e-mail déjà utilisé → refus, rien n'est créé, la fiche reste sans compte ;
- organisateur, client et prestataire → 403 sur l'invitation ; fiche déjà rattachée ou refusée → bouton absent et POST refusé.

**Comptes orphelins impossibles**
- création admin avec `role=PRESTATAIRE` → refusée ;
- changement de rôle vers PRESTATAIRE d'un compte sans fiche → refusé ;
- changement de rôle de PRESTATAIRE vers PARTICIPANT → fiche détachée ;
- suppression d'une fiche rattachée → compte désactivé ; fiche protégée par des réservations → rien ne change.

**Ma fiche**
- le prestataire modifie son téléphone → statut inchangé ;
- il modifie ses services sur une fiche approuvée → `EN_ATTENTE` ;
- il modifie une fiche refusée → `EN_ATTENTE` ;
- un compte prestataire sans fiche peut créer sa fiche (`EN_ATTENTE`) ;
- une fiche `EN_ATTENTE` n'est pas proposée dans `ReservationForm`.

**Compteurs** (§2) et **ordre du menu** (« Mon profil » en dernier pour chaque rôle).

---

## 4. Critères de fin

- [ ] `python manage.py makemigrations --check` ne détecte rien de nouveau après création des migrations, et `python manage.py check` ne donne aucune erreur.
- [ ] Suite complète : aucun échec en plus des 8 déjà connus.
- [ ] `seed_demo` fonctionne toujours, et peut être relancé sans erreur ni doublon.
- [ ] Mets à jour `utilisateurs/roles.py` (`TEXTES[R.PRESTATAIRE]` : inscription publique possible, fiche validée par l'agence), le tableau des rôles de `ORGANISATION_EQUIPE.md` (Prestataire : « Inscription publique : oui, fiche validée par l'admin ») et `README.md`.
- [ ] **Ne fais aucun commit** : je m'en occupe. Termine par la liste des fichiers modifiés et créés, application par application.
