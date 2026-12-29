/* « Mon profil » (Tâche 15) : amélioration progressive de profil.html.
   - onglets (tablist / tab / tabpanel, flèches, Début, Fin), onglet ouvert gardé dans l'URL (?onglet=) ;
   - menu du bouton appareil photo (Échap ou clic à côté pour fermer ; fichier envoyé dès qu'il est choisi) ;
   - formulaire de mot de passe déplié dans la carte, bouton œil, indicateur de force et règles cochées.
   L'indicateur n'est qu'une aide : le serveur applique AUTH_PASSWORD_VALIDATORS. */
(() => {
  const pf = document.querySelector('[data-profil]');
  if (!pf) return;
  pf.classList.add('is-js');

  // ---- onglets ----
  const barre = pf.querySelector('[data-pf-onglets]');
  const onglets = [...barre.querySelectorAll('[role=tab]')];
  const panneaux = [...pf.querySelectorAll('[data-panneau]')];
  barre.hidden = false;
  panneaux.forEach(p => p.setAttribute('aria-labelledby', 'pf-tab-' + p.dataset.panneau));

  const activer = (code, { focus = false, url = false } = {}) => {
    onglets.forEach(o => {
      const actif = o.dataset.onglet === code;
      o.setAttribute('aria-selected', String(actif));
      o.tabIndex = actif ? 0 : -1;
      if (actif && focus) o.focus();
    });
    panneaux.forEach(p => { p.hidden = p.dataset.panneau !== code; });
    if (url) {
      const adresse = new URL(location.href);
      if (code === 'informations') adresse.searchParams.delete('onglet');
      else adresse.searchParams.set('onglet', code);
      history.replaceState(null, '', adresse);
    }
  };
  activer(pf.dataset.onglet || 'informations');

  onglets.forEach((onglet, i) => {
    onglet.addEventListener('click', e => { e.preventDefault(); activer(onglet.dataset.onglet, { url: true }); });
    onglet.addEventListener('keydown', e => {
      const n = onglets.length;
      const cible = { ArrowRight: (i + 1) % n, ArrowLeft: (i - 1 + n) % n, Home: 0, End: n - 1 }[e.key];
      if (cible === undefined) return;
      e.preventDefault();
      activer(onglets[cible].dataset.onglet, { focus: true, url: true });
    });
  });

  // ---- bouton appareil photo et son menu ----
  const zone = pf.querySelector('[data-pf-photo]');
  if (zone) {
    zone.hidden = false;
    const bouton = zone.querySelector('[data-pf-photo-btn]');
    const menu = zone.querySelector('[data-pf-menu]');
    const fichier = zone.querySelector('[data-pf-fichier]');
    const ouvrir = (ouvert, focusMenu = false) => {
      menu.hidden = !ouvert;
      bouton.setAttribute('aria-expanded', String(ouvert));
      if (ouvert && focusMenu) menu.querySelector('button').focus();
    };
    bouton.addEventListener('click', () => ouvrir(menu.hidden, true));
    document.addEventListener('click', e => { if (!menu.hidden && !zone.contains(e.target)) ouvrir(false); });
    zone.addEventListener('keydown', e => {
      if (e.key === 'Escape' && !menu.hidden) { e.preventDefault(); ouvrir(false); bouton.focus(); }
    });
    zone.addEventListener('focusout', e => { if (!menu.hidden && !zone.contains(e.relatedTarget)) ouvrir(false); });
    zone.querySelector('[data-pf-choisir]').addEventListener('click', () => fichier.click());
    fichier.addEventListener('change', () => {
      if (!fichier.files.length) return;
      ouvrir(false);
      bouton.setAttribute('aria-busy', 'true');
      fichier.form.submit();                 // la vue profil_photo vérifie le fichier et revient au profil
    });
  }

  // ---- mot de passe ----
  const form = pf.querySelector('[data-pf-form-mdp]');
  const deplier = pf.querySelector('[data-pf-deplier]');
  if (!form || !deplier) return;

  const basculer = (ouvert, focus = false) => {
    form.hidden = !ouvert;
    deplier.setAttribute('aria-expanded', String(ouvert));
    if (ouvert && focus) form.querySelector('input:not([type=hidden])').focus();
  };
  deplier.setAttribute('role', 'button');
  basculer(form.hasAttribute('data-ouvert'));
  const enErreur = form.querySelector('.has-error input');           // retour du serveur avec erreurs
  if (enErreur && !form.hidden) enErreur.focus();
  deplier.addEventListener('click', e => { e.preventDefault(); basculer(form.hidden, true); });
  deplier.addEventListener('keydown', e => { if (e.key === ' ') { e.preventDefault(); deplier.click(); } });
  form.querySelector('[data-pf-annuler]').addEventListener('click', e => {
    e.preventDefault();
    form.reset();
    form.querySelectorAll('.err').forEach(el => el.remove());
    form.querySelectorAll('.has-error').forEach(el => el.classList.remove('has-error'));
    evaluer();
    basculer(false);
    deplier.focus();
  });

  form.querySelectorAll('[data-pf-oeil]').forEach(oeil => {
    const champ = document.getElementById(oeil.getAttribute('aria-controls'));
    oeil.hidden = false;
    oeil.addEventListener('click', () => {
      const afficher = champ.type === 'password';
      champ.type = afficher ? 'text' : 'password';
      oeil.setAttribute('aria-pressed', String(afficher));
      oeil.querySelector('[data-icone-voir]').hidden = afficher;
      oeil.querySelector('[data-icone-masquer]').hidden = !afficher;
    });
  });

  const nouveau = form.querySelector('[name=new_password1]');
  const force = form.querySelector('[data-pf-force]');
  const forceTxt = form.querySelector('[data-pf-force-txt]');
  const regles = form.querySelector('.pf-regles');
  const minimum = parseInt(regles.dataset.min, 10) || 8;
  const NIVEAUX = ['', 'Faible', 'Moyen', 'Bon', 'Fort'];

  function evaluer() {
    const v = nouveau.value;
    const ok = { longueur: v.length >= minimum, majuscule: /\p{Lu}/u.test(v), chiffre: /\p{Nd}/u.test(v) };
    regles.querySelectorAll('[data-regle]').forEach(li => {
      const respectee = Boolean(v) && ok[li.dataset.regle];
      li.classList.toggle('is-ok', respectee);
      li.querySelector('[data-regle-etat]').textContent = v ? (respectee ? ' : respectée' : ' : non respectée') : '';
    });
    let niveau = 0;
    if (v) {
      niveau = Math.max(1, Object.values(ok).filter(Boolean).length);
      if (niveau === 3 && (v.length >= minimum + 4 || /[^\p{L}\p{Nd}]/u.test(v))) niveau = 4;
    }
    force.hidden = !v;
    force.dataset.niveau = String(niveau);
    forceTxt.textContent = v ? 'Force : ' + NIVEAUX[niveau] : '';
  }
  nouveau.addEventListener('input', evaluer);
  evaluer();
})();
