# Rapport — Tâche 19 : carte de membre 3D

Aucune logique existante modifiée : ajout d'un bouton, d'une fenêtre, de deux petites vues (page de secours et
vérification), d'une action de journal et d'une règle d'accès. Aucun commit.

## Fichiers

| Fichier | Rôle |
|---|---|
| `utilisateurs/carte_membre.py` (nouveau) | jeton signé, QR code SVG (segno), contexte de la carte, vues `CarteView` et `VerifierCarteView` |
| `utilisateurs/urls.py` | `profil/carte/` (`carte_membre`) et `carte/verifier/<jeton>/` (`carte_verifier`) |
| `utilisateurs/views.py` | `ProfilView.get_context_data` ajoute le contexte de la carte (une ligne) |
| `core/permissions.py` | `peut_verifier_carte` = administrateur ou organisateur (`peut_organiser`) |
| `utilisateurs/models.py`, `journal.py`, migration `0010_carte_verifiee` | action `CARTE_VERIFIEE` (icône « coche », phrase lisible) |
| `templates/partials/icon.html` | icône « carte » |
| `utilisateurs/templates/utilisateurs/_carte_recto.html`, `_carte_verso.html`, `_carte_resume.html` | la carte, partagée par la fenêtre et la page de secours |
| `utilisateurs/templates/utilisateurs/profil.html` | bouton « Ma carte » + `<dialog>` |
| `utilisateurs/templates/utilisateurs/carte_membre.html` | page sans JavaScript (carte à plat, recto puis verso) |
| `utilisateurs/templates/utilisateurs/carte_verifier.html` | page ouverte par le QR code |
| `utilisateurs/static/utilisateurs/css/carte_membre.css`, `static/js/carte_membre.js` (nouveaux) | style et effet 3D, chargés seulement sur Mon profil (et ses deux pages) |
| `static/css/style.css` (v15) | jeton `--color-qr-fond` (blanc du QR code) |
| `requirements.txt` | `segno>=1.6,<2` |
| `utilisateurs/tests_carte_membre.py` (nouveau) | 17 tests |

## Décisions

- **Bouton « Ma carte »** : un vrai `<button type="submit" aria-haspopup="dialog">` dans un petit formulaire GET vers
  `/comptes/profil/carte/`. Avec JavaScript, le clic est intercepté et ouvre la fenêtre ; sans JavaScript, le même
  bouton mène à la page de secours. La ligne d'identité `pf-meta` est passée de `<p>` à `<div>`, car un formulaire ne
  peut pas se trouver dans un paragraphe (même rendu : c'était déjà une boîte flex).
- **Fenêtre** : `<dialog>` natif ouvert par `showModal()`. Il gère le piège du focus, Échap et l'inertie du reste de
  la page. Le clic sur le fond (cible = le `<dialog>` lui-même) ferme la fenêtre. L'évènement `close` remet la carte à
  plat sur son recto et rend le focus à « Ma carte ». L'ouverture est animée en Web Animations API : translation
  depuis le bouton, `scale(.6) rotate(-6deg)` → `none`, 450 ms, `cubic-bezier(.2,.7,.2,1)`.
- **La carte est un `<button>`** (focusable, Entrée/Espace natifs) ; donc tout son contenu est en `<span>` (contenu
  phrasé). Un résumé caché (`aria-describedby`) donne aux lecteurs d'écran nom, rôle, ancienneté, numéro et score.
- **Tailles en `cqw`** : `.cm-scene` est un conteneur (`container-type:inline-size`) ; toutes les tailles internes
  sont relatives à sa largeur. La carte garde ainsi exactement la même composition de 540 px à `88vw`.
- **QR code** : segno (pur Python, aucune bibliothèque front). Le SVG est intégré ; le trait est
  `stroke="currentColor"` (couleur encre via CSS), le fond blanc arrondi est celui du conteneur. Aucune couleur en dur.
  Le QR ne contient **que** l'adresse `…/comptes/carte/verifier/<jeton>/`. Le jeton est
  `signing.dumps(pk, salt="evenza.carte_membre")` : l'identifiant signé, rien d'autre, impossible à forger sans la
  `SECRET_KEY`. L'origine est celle de confiance (`url_absolue` : `EVENZA_URL_PUBLIQUE`, sinon l'hôte local), jamais
  l'en-tête Host d'un inconnu.
- **Vérification** : réservée à l'administrateur et à l'organisateur (403 pour les autres, connexion pour un visiteur
  anonyme). « Carte non valide » pour un jeton modifié, un compte inexistant, inactif ou anonymisé, sans jamais afficher
  le nom dans ce cas. Chaque vérification d'un compte existant est journalisée (`CARTE_VERIFIEE`, cible = compte
  vérifié, détail `resultat` = `valide` / `non_valide` ; jamais le jeton).
- **Score** : repris de `centre_securite.score()` (même calcul que le Centre de sécurité), anneau SVG de 36 px.
- **3D** : perspective 1100 px sur la scène, `preserve-3d`, `backface-visibility:hidden`, verso à 180°.
  Deux niveaux séparés : la carte (inclinaison `--rx/--ry`) et un calque intérieur `.cm-retourne` (retournement),
  pour que l'inclinaison et le retournement ne se gênent pas. Transition 0,12 s pendant le mouvement, 0,7 s pour revenir
  à plat. Les valeurs sont écrites dans une seule `requestAnimationFrame` par image ; seuls `transform` et `opacity`
  sont animés.
- **Reflet** : calque `mix-blend-mode:screen`, `pointer-events:none`, halo doré radial au point du pointeur et bande
  lumineuse diagonale dont l'angle suit l'inclinaison (`--angle`). Il apparaît en fondu (opacité) au survol.
- **Tactile** : `touch-action:none` sur la carte ; un glissé de plus de 10 px incline sans retourner, un tapotement
  retourne. Aucun capteur d'orientation.
- **`prefers-reduced-motion`** : ni inclinaison (le JavaScript ne suit plus le pointeur), ni reflet, retournement et
  ouverture instantanés.

## Vérifications visuelles

Edge sans interface, 1366 × 900 et 600 × 900 : bouton « Ma carte » dans le bandeau d'identité ; fenêtre ouverte (recto),
verso (QR, « Pass d'accès Évenza », 2/4 protections, bouton « Voir le recto ») ; page à plat ; vérification « Compte
actif » et « Carte non valide ». L'entrée de journal créée par la capture dans la base locale a été supprimée.

## Relecture ui-ux-pro-max

- Accessibilité : vrais boutons partout, `aria-haspopup`, `aria-controls`, titre de fenêtre (`aria-labelledby`),
  bouton × avec `aria-label`, annonce `aria-live` « Verso : QR code » / « Recto », focus visible (or sur la carte,
  crème dans la fenêtre), focus rendu au bouton à la fermeture.
- Cibles ≥ 44 px (Ma carte, ×, Retourner la carte) ; contrastes : crème sur encre, encre sur crème/blanc.
- Couleurs : uniquement les variables de DESIGN.md (encre, crème, sable, or, bronze, erreur) ; aucun vert ;
  Bodoni Moda + Manrope.
- Mouvement : durées différenciées (0,12 s suivi, 0,45 s ouverture, 0,7 s retour/retournement), réduit sur demande.

## Tests

`utilisateurs/tests_carte_membre.py` (17 tests) : bouton présent pour tous les rôles et sur les trois onglets, fenêtre
fermée au chargement, contenu de la carte (nom, rôle, « Membre depuis », numéro, initiales ou photo, score), QR SVG
identique à celui de l'adresse de vérification et sans nom, e-mail ni téléphone, jeton signé, vérification (200 admin et
organisateur, 403 participant/client/prestataire, redirection anonyme, jeton modifié ou forgé, compte inactif,
anonymisé, journal), page sans JavaScript, aucun `{#` dans les pages rendues.

`manage.py check` : aucun problème. `makemigrations --check` : « No changes detected ».

Suite complète : 851 tests, les 7 échecs connus, et eux seuls :
`EvenementTests` et `ScenePageTests.test_menu_accueil_sans_programmes_conserve_les_autres_modules`,
`RechercheTests.test_accueil_maison_editoriale`, `CrudUtilisateursTests.test_modification`,
`DesactivationTests.test_le_dernier_admin_actif_garde_ses_droits`,
`ProfilTests.test_email_obligatoire_invalide_ou_deja_pris`,
`P01HierarchieTests.test_admin_metier_gere_toujours_les_comptes_ordinaires`.

## Tester à la main

1. `pip install -r requirements.txt`, `python manage.py migrate`, `python manage.py runserver`.
2. **Ouverture** : se connecter, aller sur *Mon profil*, cliquer « Ma carte » : la carte grandit depuis le bouton.
   Fermer par ×, Échap ou un clic sur le fond flou ; le focus revient sur « Ma carte ».
3. **Inclinaison** : survoler la carte à la souris : elle s'incline et le reflet doré suit le pointeur ; en sortant,
   elle revient à plat. Sur téléphone : glisser le doigt.
4. **Retournement** : cliquer sur la carte, ou « Retourner la carte », ou Tab jusqu'à la carte puis Entrée/Espace.
   Le bouton devient « Voir le recto ».
5. **Sans JavaScript** : désactiver JavaScript, cliquer « Ma carte » → `/comptes/profil/carte/`.
6. **Scanner le QR avec un téléphone** : le téléphone doit pouvoir joindre le serveur. Lancer
   `python manage.py runserver 0.0.0.0:8000`, ajouter l'adresse IP du PC à `ALLOWED_HOSTS` et définir dans `.env`
   `EVENZA_URL_PUBLIQUE=http://<ip-du-pc>:8000` (ou l'adresse d'un tunnel) ; recharger Mon profil : le QR encode
   alors cette adresse. Scanner avec l'appareil photo, puis se connecter sur le téléphone avec un compte
   administrateur ou organisateur.
7. **Page de vérification** : « Compte actif » avec photo, nom et rôle. Avec un compte participant : 403. Désactiver
   le compte de la carte (ou modifier un caractère du jeton dans l'adresse) : « Carte non valide ». L'entrée
   « Carte de membre vérifiée » apparaît dans l'historique du compte vérifié.
