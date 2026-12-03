# Prompt pour Claude Code : permissions des rôles CLIENT et PRESTATAIRE (projet Évenza)

> Copie ce fichier dans Claude Code, à la racine du projet `evenza`, avec par exemple :
> « Lis `PROMPT_PERMISSIONS_CLIENT_PRESTATAIRE.md` et réalise toutes les tâches dans l'ordre. »

---

## 0. Contexte : à lire avant de coder

Évenza est un projet **Django** d'agence événementielle. Il a 6 applications : `evenements`, `participants`, `programmes`, `prestataires`, `ressources` et `utilisateurs`, plus `core` pour le code commun.

Les rôles sont définis par le champ `Utilisateur.role` dans `utilisateurs/models.py` : `ADMIN`, `ORGANISATEUR`, `PARTICIPANT`, `CLIENT`, `PRESTATAIRE`.
Le modèle fournit les propriétés `est_admin`, `est_organisateur` (vraie aussi pour un admin), `est_client`, `est_participant` et `est_prestataire`.

### Architecture à respecter (OBLIGATOIRE)

1. **Une seule source de vérité.** Toute règle d'accès est une fonction `(user) -> bool` ou `(user, objet) -> bool` dans `core/permissions.py`. N'écris jamais une règle de rôle directement dans une vue ou un template quand une fonction peut la porter.
2. **Les vues utilisent les mixins** de `core/mixins.py` (`PermissionRequiseMixin`, `ClientRequiredMixin`, `PrestataireRequiredMixin`, `OrganisateurRequiredMixin`, `ProprietaireEvenementMixin`, `AdminRequiredMixin`). Un visiteur anonyme est redirigé vers la connexion ; un utilisateur connecté sans le droit reçoit une **403**.
3. **Le menu et le contrôle serveur appliquent la même fonction.** Chaque application déclare son module dans `<app>/navigation.py` (variable `MODULE`). Les pages personnelles d'un rôle se déclarent dans la variable facultative `ESPACE` (tuple de `core.navigation.Module`), qui est déjà lue par `core.navigation.espace_personnel()`.
4. `utilisateurs/roles.py` **calcule** les accès de chaque rôle à partir de la navigation. Mets à jour uniquement ses textes (`TEXTES`, `PREPAREES`) ; ne recopie aucune règle dedans.
5. Respecte le style du projet : code et commentaires **en français**, docstrings courtes, CBV Django, messages `django.contrib.messages`. Les templates étendent les bases existantes (`templates/app_base.html`, `list_base.html`, `form_base.html`, `detail_base.html`) et réutilisent les partials (`partials/empty_state.html`, `partials/pagination.html`…).
6. Ne modifie **aucune** règle existante de l'admin, de l'organisateur ou du participant, sauf indication explicite ci-dessous.
7. Fais une migration propre par application modifiée (`python manage.py makemigrations <app>`), puis vérifie `python manage.py check` et `python manage.py test`.

### Ce qui ne va pas aujourd'hui

- `ClientRequiredMixin`, `PrestataireRequiredMixin` (`core/mixins.py`), `peut_traiter_reservation` et `fiche_prestataire` (`core/permissions.py`) existent mais **aucune vue ne les utilise**.
- CLIENT et PRESTATAIRE ont exactement l'espace d'un participant (« Mes billets », « Mon profil »). Ils peuvent donc **réserver des billets**, car les vues de `participants/views.py` n'exigent que `LoginRequiredMixin` et le lien « Mes billets » utilise `est_connecte`.
- Un prestataire ne peut pas confirmer ou refuser ses propres réservations : `ReservationStatutView` utilise `ProprietaireEvenementMixin`.
- Le client n'a aucune fonctionnalité : pas de demande d'organisation, pas de lien entre un événement et son client.
- `core/views.py` → `DashboardView` ne distingue que « organisateur » et « les autres ».

---

## 1. Règles métier décidées

### Rôle CLIENT (commanditaire)

Le client confie l'organisation de **son** événement à l'agence. Il ne crée pas d'événement lui-même et n'achète pas de billets.

Cycle de vie d'une **demande d'organisation** :

```
SOUMISE ──(agence : prendre en charge)──► EN_ETUDE ──(agence : proposer un devis)──► DEVIS_PROPOSE
   │                                         │                                          │
   │(client : annuler)                       │(agence : refuser + motif)                ├─(client : accepter)──► ACCEPTEE ──(agence : créer l'événement)──► EN_ORGANISATION
   ▼                                         ▼                                          └─(client : refuser + motif)──► DEVIS_REFUSE
ANNULEE                                   REFUSEE
```

- **Le client** peut :
  - créer une demande ;
  - voir **ses** demandes (et seulement les siennes) ;
  - annuler une demande tant qu'elle est `SOUMISE` ou `EN_ETUDE` ;
  - accepter ou refuser un devis quand la demande est `DEVIS_PROPOSE`, avec un motif obligatoire en cas de refus ;
  - consulter **en lecture seule** l'événement créé pour lui : infos, statut, programme (séances), prestataires réservés (nom, service, statut ; **sans** les montants internes, sauf si le projet affiche déjà les montants ailleurs pour un tiers), ressources affectées, nombre d'inscrits et taux de remplissage ;
  - même si l'événement est en BROUILLON, il le voit, puisque c'est le sien.
- **L'agence**, c'est-à-dire **l'administrateur ET les organisateurs**, peut :
  - voir la liste des demandes. L'admin voit toutes les demandes. Un organisateur voit les demandes `SOUMISE` non prises en charge, plus celles qu'il a prises en charge ;
  - **prendre en charge** une demande `SOUMISE` → `EN_ETUDE`, avec `responsable = user`. Une fois prise en charge, seuls ce responsable et l'admin peuvent agir dessus ;
  - refuser une demande `SOUMISE` ou `EN_ETUDE`, avec un motif obligatoire ;
  - proposer un devis (`montant_devis` > 0, `message_devis` facultatif) → `DEVIS_PROPOSE`. Il peut re-proposer un devis après `DEVIS_REFUSE` → `DEVIS_PROPOSE` ;
  - quand la demande est `ACCEPTEE`, **créer l'événement** depuis la demande : le formulaire de création d'événement est pré-rempli (titre, description, dates, capacité = nb d'invités) ; l'événement est enregistré avec `client = demande.client` et `organisateur = demande.responsable` (l'utilisateur courant si c'est l'admin sans responsable) ; la demande passe à `EN_ORGANISATION` et garde le lien `demande.evenement`.
- **Le client ne réserve pas de billets.** Il est le commanditaire, pas un participant. Il ne voit donc ni « Mes billets », ni les boutons « Réserver » ou « S'inscrire ». À la place, il voit un lien « Suivre mon événement » s'il s'agit de son événement.

### Rôle PRESTATAIRE (fournisseur)

Un compte prestataire est relié à **une** fiche `prestataires.Prestataire` par `Prestataire.compte` (OneToOne, `related_name="prestataire"`).

- **Le prestataire** peut :
  - voir **ses** réservations, c'est-à-dire celles de la fiche rattachée à son compte, avec : événement, dates, lieu, service, montant, statut ;
  - **confirmer** ou **refuser** une réservation `DEMANDEE` (`DEMANDEE` → `CONFIRMEE` ou `ANNULEE`) ;
  - **ne pas** annuler une réservation déjà `CONFIRMEE` : seuls l'organisateur de l'événement et l'admin le peuvent (règle actuelle) ;
  - consulter sa fiche prestataire en lecture seule (page « Ma fiche »).
- Si le compte n'a **pas** de fiche rattachée, les pages affichent un état vide explicatif (« Votre compte n'est rattaché à aucune fiche prestataire, contactez l'agence »), **sans erreur 500**.
- **Le prestataire ne réserve pas de billets** et n'a aucun module de gestion de l'agence.

### Rôle PARTICIPANT, ORGANISATEUR, ADMIN

- La billetterie reste ouverte au **participant**, à l'**organisateur** et à l'**admin** (comportement actuel inchangé).
- L'admin garde l'accès aux espaces client et prestataire **pour la supervision** (`acces_espace_client` / `acces_espace_prestataire` incluent déjà l'admin). En revanche, les **liens du menu** de ces espaces ne s'affichent que pour le rôle concerné (`est_client` / `est_prestataire`), pour ne pas encombrer le menu de l'admin.

### Matrice finale

| Action | Admin | Organisateur | Participant | Client | Prestataire |
|---|:-:|:-:|:-:|:-:|:-:|
| Réserver / voir ses billets | ✓ | ✓ | ✓ | ✗ | ✗ |
| Créer une demande d'organisation | ✗ | ✗ | ✗ | ✓ | ✗ |
| Voir / annuler ses demandes, accepter/refuser un devis | supervision (lecture) | ✗ | ✗ | ✓ (les siennes) | ✗ |
| Traiter les demandes (prendre en charge, devis, refuser, créer l'événement) | ✓ (toutes) | ✓ (libres + les siennes) | ✗ | ✗ | ✗ |
| Suivre un événement en lecture seule (programme, prestataires, ressources) | ✓ | ✓ (les siens) | ✗ | ✓ (le sien) | ✗ |
| Voir ses réservations de prestation | supervision | ✗ | ✗ | ✗ | ✓ (les siennes) |
| Confirmer / refuser une réservation DEMANDEE | ✓ | ✓ (ses événements) | ✗ | ✗ | ✓ (les siennes) |
| Annuler une réservation CONFIRMEE | ✓ | ✓ (ses événements) | ✗ | ✗ | ✗ |
| Modules de gestion (Événements, Participants, Programmes, Prestataires, Ressources) | ✓ | ✓ | ✗ | ✗ | ✗ |
| Utilisateurs | ✓ | ✗ | ✗ | ✗ | ✗ |

---

## 2. Tâches (dans cet ordre)

### Tâche 1 : règles dans `core/permissions.py`

Ajoute ces fonctions avec une docstring courte, sans modifier les fonctions existantes :

```python
def peut_reserver_billet(user):
    """Billetterie : participant, organisateur et admin. Client et prestataire n'achètent pas de billets."""
    return est_connecte(user) and not (user.est_client or user.est_prestataire)


# --- Client / demandes d'organisation
def peut_traiter_demandes(user):
    """L'agence : administrateur et organisateurs."""
    return peut_organiser(user)

def peut_voir_demande(user, demande):
    if est_administrateur(user) or demande.client_id == user.id:
        return True
    return peut_organiser(user) and (demande.responsable_id in (None, user.id))

def peut_gerer_demande(user, demande):
    """Agir comme agence sur la demande : admin, ou organisateur responsable (ou demande encore libre)."""
    if est_administrateur(user):
        return True
    return peut_organiser(user) and demande.responsable_id in (None, user.id)

def demandes_visibles(user):
    """QuerySet des demandes visibles selon le rôle (client : les siennes ; organisateur : libres + les siennes ; admin : toutes)."""

def peut_suivre_evenement(user, evenement):
    """Lecture seule du suivi : le client de l'événement, l'organisateur propriétaire, l'admin."""
    return peut_gerer_evenement(user, evenement) or (est_client(user) and evenement.client_id == user.id)


# --- Prestataire
def reservations_prestataire(user):
    """Réservations de la fiche rattachée au compte (aucune si pas de fiche) ; toutes pour l'admin."""
```

Puis **modifie** `peut_traiter_reservation(user, reservation, statut=None)` pour prendre en compte le statut cible :

- `peut_gerer_evenement(user, reservation.evenement)` → True (comportement actuel) ;
- prestataire rattaché à la fiche réservée → True **seulement si** `reservation.statut == DEMANDEE` et que `statut` vaut `CONFIRMEE` ou `ANNULEE` ;
- sinon False.

Déplace ces règles hors de la section « préparées, pas encore appliquées », puisqu'elles seront utilisées.

### Tâche 2 : mixins dans `core/mixins.py`

```python
class BilletterieMixin(PermissionRequiseMixin):
    """Pages de billetterie (réserver, mes billets, billet, annuler, modifier, transférer, avis)."""
    permission = permissions.peut_reserver_billet

class AgenceDemandesMixin(PermissionRequiseMixin):
    """Traitement des demandes d'organisation : admin + organisateurs."""
    permission = permissions.peut_traiter_demandes
```

`ClientRequiredMixin` et `PrestataireRequiredMixin` existent déjà : utilise-les.

### Tâche 3 : fermer la billetterie au client et au prestataire (`participants`)

- Dans `participants/views.py`, remplace `LoginRequiredMixin` par `BilletterieMixin` dans :
  `InscrireView`, `AnnulerInscriptionView`, `TransfertInscriptionView`, `BilletIcsView`, `MesInscriptionsView`, `BilletView`, `AvisCreateView`, `ReservationView`, `ModifierInscriptionView`.
  - **Attention à `BilletView`** : un organisateur ou l'admin y accède aussi pour voir le billet d'un inscrit de son événement. Garde son `get_queryset` actuel.
  - Les vues d'avis existantes (`AvisUpdateView`, `AvisAccesMixin`) gardent leur logique.
- Dans `core/navigation.py`, le module `billets` de `ESPACE_PERSONNEL` utilise `acces=peut_reserver_billet` au lieu de `est_connecte`.
- Dans les templates qui affichent « Réserver », « S'inscrire » ou « Liste d'attente » (cherche dans `templates/evenements/` et `templates/participants/`, notamment le détail d'un événement), masque ces boutons si l'utilisateur ne peut pas réserver. Pour cela, ajoute une variable de contexte `peut_reserver_billet` dans `EvenementDetailView.get_context_data` ; ne mets pas de règle de rôle dans le template.
- Dans `EvenementDetailView`, si `peut_suivre_evenement(user, e)` et que l'utilisateur est le client, ajoute `suivi_url` et affiche un bouton « Suivre mon événement ». Inclus aussi les brouillons du client dans `get_queryset` (`Q(client=u)`).

### Tâche 4 : espace CLIENT, demandes d'organisation (application `evenements`)

**Modèles** (`evenements/models.py`) :

1. Ajoute sur `Evenement` un champ
   `client = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="evenements_commandes", limit_choices_to={"role": "CLIENT"})`.
2. Nouveau modèle `DemandeEvenement` :
   - `client` FK Utilisateur (`related_name="demandes_evenement"`, `limit_choices_to={"role": "CLIENT"}`, `on_delete=CASCADE`)
   - `titre`, `type_evenement` (FK `Categorie`, PROTECT, null/blank), `description` (TextField)
   - `date_souhaitee` (DateField, **doit être dans le futur**), `ville` (facultatif), `nb_invites` (PositiveIntegerField ≥ 1), `budget_indicatif` (Decimal ≥ 0, facultatif)
   - `statut` (TextChoices : `SOUMISE`, `EN_ETUDE`, `DEVIS_PROPOSE`, `ACCEPTEE`, `DEVIS_REFUSE`, `REFUSEE`, `ANNULEE`, `EN_ORGANISATION`), défaut `SOUMISE`
   - `responsable` FK Utilisateur (null, SET_NULL, `related_name="demandes_suivies"`)
   - `montant_devis` (Decimal ≥ 0, null), `message_devis` (TextField, blank), `motif_refus` (TextField, blank)
   - `evenement` OneToOne `Evenement` (null, SET_NULL, `related_name="demande"`)
   - `date_creation` (auto_now_add), `date_maj` (auto_now)
   - Un dictionnaire `TRANSITIONS`, dans le même esprit que `prestataires.Reservation.TRANSITIONS`, et des **méthodes métier** qui valident la transition et lèvent `ValidationError` sinon : `prendre_en_charge(user)`, `proposer_devis(montant, message)`, `accepter_devis()`, `refuser_devis(motif)`, `refuser(motif)`, `annuler()`, `lier_evenement(evenement)`.
   - `get_absolute_url()` vers le détail.
3. Lance `makemigrations evenements`.

**Formulaires** (`evenements/forms.py`) : `DemandeEvenementForm` (côté client), `DevisForm` (montant obligatoire > 0 + message), `MotifForm` (motif obligatoire).

**Vues** (`evenements/views.py`) :

Côté client :
- `MesDemandesView(ClientRequiredMixin, ListView)` : les demandes du client (toutes pour l'admin).
- `DemandeCreateView(ClientRequiredMixin, CreateView)` : `client = request.user`. Un admin **ne crée pas** de demande : 403.
- `DemandeDetailView(LoginRequiredMixin, UserPassesTestMixin, DetailView)` : utilise `peut_voir_demande`. Affiche les actions possibles selon le rôle et le statut.
- `DemandeClientActionView(ClientRequiredMixin, View)` en POST pour `annuler`, `accepter_devis` et `refuser_devis`. Vérifie que `demande.client == request.user`, sinon 403.

Côté agence :
- `DemandesAgenceView(AgenceDemandesMixin, ListView)` : `demandes_visibles(user)`, avec un filtre par statut et un onglet « À prendre en charge ».
- `DemandeAgenceActionView(AgenceDemandesMixin, View)` en POST pour `prendre_en_charge`, `proposer_devis` et `refuser`. Vérifie `peut_gerer_demande`, sinon 403.
- `EvenementDepuisDemandeView` : réutilise `EvenementCreateView` (même formulaire), avec `get_initial()` pré-rempli depuis la demande, ce qui n'est possible que si la demande est `ACCEPTEE` et que `peut_gerer_demande` est vrai. Dans `form_valid`, enregistre `client` et `organisateur`, puis appelle `demande.lier_evenement(evenement)`.

Suivi :
- `SuiviEvenementView(LoginRequiredMixin, UserPassesTestMixin, DetailView)` : utilise `peut_suivre_evenement`. Page en **lecture seule** qui affiche : statut et dates de l'événement, séances (`e.seances`), réservations prestataires (`e.reservations` : prestataire, service, statut), affectations de ressources (`e.affectations`), `nb_inscrits` et `taux_remplissage`. **Aucun** bouton de modification.

**URLs** (`evenements/urls.py`) : `demandes/`, `demandes/nouvelle/`, `demandes/<pk>/`, `demandes/<pk>/<action>/` (côté client), `agence/demandes/`, `agence/demandes/<pk>/<action>/`, `demandes/<pk>/creer-evenement/`, `<pk>/suivi/`.

**Navigation** (`evenements/navigation.py`) :
- `ESPACE = (Module("demandes", "Mes demandes", "evenements:mes_demandes", "evenements", est_client, namespace="evenements", urls_actives=("mes_demandes", "demande_creer", "demande_detail", "suivi")),)`
- Ajoute un sous-lien `Lien("Demandes clients", "evenements:demandes_agence", (...))` dans le `MODULE` Événements, que voient déjà l'admin et l'organisateur.
- Si `core.navigation.module_actif` donne un mauvais élément actif, ajuste seulement `urls_actives`. Ne change pas la logique commune.

**Templates** (`templates/evenements/`) : `mes_demandes.html`, `demande_form.html`, `demande_detail.html` (une frise des statuts, le devis et les boutons d'action selon le rôle), `demandes_agence.html`, `suivi_evenement.html`. Ils étendent les bases existantes et restent dans le style visuel actuel.

**Admin Django** (`evenements/admin.py`) : enregistre `DemandeEvenement`.

### Tâche 5 : espace PRESTATAIRE (application `prestataires`)

**Vues** (`prestataires/views.py`) :
- `MesReservationsPrestataireView(PrestataireRequiredMixin, ListView)` : `reservations_prestataire(user)` avec `select_related("evenement", "evenement__lieu", "service")`, filtrables par statut, triées avec les « Demandée » d'abord. Si le compte n'a pas de fiche, affiche un état vide explicatif.
- `MaFichePrestataireView(PrestataireRequiredMixin, TemplateView)` : la fiche rattachée (`fiche_prestataire(user)`) en lecture seule, ou un état vide.
- **Modifie `ReservationStatutView`** : remplace `ProprietaireEvenementMixin` par `LoginRequiredMixin` + `UserPassesTestMixin`, avec

  ```python
  def test_func(self):
      r = get_object_or_404(Reservation, pk=self.kwargs["pk"])
      return peut_traiter_reservation(self.request.user, r, self.kwargs["statut"])
  ```

  Après succès, si l'utilisateur est prestataire, redirige vers `prestataires:mes_reservations` au lieu de « Réservations de l'événement ». La redirection `next` sûre reste prioritaire.

**URLs** : `mes-reservations/` (`mes_reservations`) et `ma-fiche/` (`ma_fiche`).

**Navigation** (`prestataires/navigation.py`) :
```python
ESPACE = (
    Module("mes_reservations", "Mes réservations", "prestataires:mes_reservations", "prestataires", est_prestataire,
           namespace="prestataires", urls_actives=("mes_reservations",)),
    Module("ma_fiche", "Ma fiche", "prestataires:ma_fiche", "profil", est_prestataire,
           namespace="prestataires", urls_actives=("ma_fiche",)),
)
```

**Templates** : `templates/prestataires/mes_reservations.html` (boutons « Confirmer » et « Refuser » en POST avec `csrf_token`, seulement si `r.peut_confirmer`) et `templates/prestataires/ma_fiche.html`.

### Tâche 6 : vue d'ensemble selon le rôle (`core/views.py` → `DashboardView`)

Ajoute des branches **avant** le cas par défaut :
- `est_prestataire` : nombre de réservations demandées (à traiter), confirmées et à venir, avec la liste des 5 prochaines. Le calendrier est construit sur les dates des événements de ses réservations confirmées.
- `est_client` : demandes en cours (par statut), devis en attente de réponse (avec un appel à l'action), événements commandés (`evenements_commandes`) avec un lien de suivi. Le calendrier est construit sur ses événements commandés.
- Ni le client ni le prestataire ne doivent avoir de compteurs de billets (`mes_inscriptions`, `nb_billets`…).
- Pour l'organisateur et l'admin, ajoute le compteur « demandes clients à traiter » : `SOUMISE` + `EN_ETUDE` visibles.
- Adapte `templates/core/dashboard.html` avec des blocs `{% if %}` sur des variables de contexte, pas sur des rôles en dur.

### Tâche 7 : textes, documentation et sidebar

- `utilisateurs/roles.py` :
  - mets à jour `TEXTES[R.CLIENT]` et `TEXTES[R.PRESTATAIRE]` (fonctions et restrictions décrites ci-dessus) ;
  - vide `PREPAREES` ;
  - retire de `TEXTES[R.CLIENT]` la phrase « peut réserver des billets comme tout compte » ;
  - `ESPACES_A_VENIR` disparaît tout seul, puisqu'il est calculé, mais vérifie-le.
- `templates/partials/sidebar.html` : le lien « Administration Django » doit utiliser une variable de contexte basée sur `permissions.peut_acceder_admin_django` (ajoutée dans `core/context_processors.py`) au lieu de `user.est_admin`.
- `core/context_processors.py` → `LIBELLES_BIENVENUE` : vérifie que les libellés CLIENT et PRESTATAIRE restent cohérents.
- `ORGANISATION_EQUIPE.md` §7 : mets à jour le tableau d'accès et supprime le point « Client et Prestataire n'ont pas encore de fonctionnalités dédiées ».
- `README.md` : mets à jour la ligne « Participant, Client, Prestataire | Vue d'ensemble, Mes billets, Mon profil ».

### Tâche 8 : tests (`core/tests.py`, `evenements/tests.py`, `prestataires/tests.py`, `participants/tests.py`)

Écris des tests avec un compte de chaque rôle :

**Billetterie**
- client et prestataire : 403 sur `participants:reserver`, `participants:inscrire` (POST) et `participants:mes_inscriptions` ;
- participant, organisateur et admin : accès inchangé ;
- le lien « Mes billets » est absent du menu (`nav_espace`) pour client et prestataire.

**Client**
- un client crée une demande, la voit dans « Mes demandes » ; un autre client reçoit 403 ou 404 sur cette demande ;
- participant et prestataire : 403 sur `evenements:mes_demandes` ; anonyme : redirection vers la connexion ;
- admin : 403 sur la création de demande ;
- organisateur A prend en charge la demande → organisateur B reçoit 403 sur ses actions ; l'admin peut toujours agir ;
- transitions invalides refusées (ex. accepter un devis sur une demande `SOUMISE`, annuler une demande `DEVIS_PROPOSE`) : message d'erreur et statut inchangé ;
- refus sans motif refusé ;
- création de l'événement depuis une demande `ACCEPTEE` : `client` et `organisateur` corrects, demande `EN_ORGANISATION` ;
- suivi : le client accède à `suivi` de **son** événement, même en BROUILLON ; il reçoit 403 sur l'événement d'un autre client, sur `evenements:modifier` et sur `evenements:gestion` de son propre événement.

**Prestataire**
- il voit seulement les réservations de **sa** fiche ;
- il confirme une réservation `DEMANDEE` de sa fiche : OK ;
- il reçoit 403 en confirmant la réservation d'une autre fiche ;
- il reçoit 403 en annulant une réservation `CONFIRMEE` ;
- un compte prestataire **sans fiche** obtient une page 200 avec un état vide, jamais une 500 ;
- client et participant : 403 sur `prestataires:mes_reservations`.

**Non-régression** : tous les tests existants passent (`python manage.py test`).

---

## 3. Critères de fin

- [ ] `python manage.py makemigrations --check` ne détecte rien de nouveau après avoir créé les migrations.
- [ ] `python manage.py check` ne donne aucune erreur.
- [ ] `python manage.py test` : tous les tests passent, anciens et nouveaux.
- [ ] Aucune règle de rôle n'est écrite en dur dans un template ou une vue : tout passe par `core/permissions.py`.
- [ ] Le menu de chaque rôle correspond à la matrice du §1. Vérifie-le avec les comptes de démo du README (`client`, `prestataire`, `participant`, `organisateur`, `admin`).
- [ ] Résume à la fin les fichiers modifiés et créés, application par application, pour que chaque membre de l'équipe voie ce qui touche sa gestion (voir `ORGANISATION_EQUIPE.md`).
