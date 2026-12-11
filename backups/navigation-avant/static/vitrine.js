/* Évenza · la maison des prestataires en 3D (prestataires/vitrine.html), d'après la maquette « vitrine-maison ».
   Données : json_script « vz-maison » (vitrine.donnees_maison) ; envoi : POST JSON + CSRF vers vitrine/envoyer/.
   Une maison octogonale ouverte, une salle par service autour d'un patio ; des portants (cadres photo) par
   prestataire. Rendu à la demande (pause quand rien ne bouge ou quand l'onglet est caché). Sans WebGL : cartes. */
import * as THREE from 'three';

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const DATA = JSON.parse($('#vz-maison').textContent);
const CFG = $('#vzConfig');
const CSRF = (CFG.querySelector('[name=csrfmiddlewaretoken]') || {}).value || '';
const EVT = DATA.evenement;
const SALLES = DATA.salles;
const REDUIT = matchMedia('(prefers-reduced-motion: reduce)').matches;
const DPR = Math.min(window.devicePixelRatio || 1, 2);
const STATUTS = {libre: 'Libre', option: 'En option', complet: 'Complet', confirme: 'Confirmé', demande: 'Demandé'};
const UNITES = {PAR_PERSONNE: 'par pers.', PAR_AGENT: 'par agent', FORFAIT: 'forfait'};
const QTE_NOM = {PAR_PERSONNE: 'Invités', PAR_AGENT: 'Agents'};
const QTE_MAX = 10000;
const C = {ivoire: '#F7F2EA', creme: '#FFFDF8', sable: '#E5D5C3', or: '#C5A880', bronze: '#A58A68', encre: '#38302C',
  rouge: '#B5533C', nuit: '#241D1A'};

const dt = n => Math.round(n).toLocaleString('fr-FR') + ' DT';
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const estMobile = () => matchMedia('(max-width: 760px)').matches;
const cle = (id, service) => id + '-' + service;
const ITEMS = new Map();
SALLES.forEach((s, i) => s.items.forEach(it => { it.salle = i; ITEMS.set(cle(it.id, it.service), it); }));

/* ================================================================== messages */
function toast(html, erreur = false, duree = 3200) {
  const e = $('#vzToast');
  e.innerHTML = html;
  e.classList.toggle('vz-erreur', erreur);
  e.classList.add('vz-on');
  clearTimeout(e._t);
  e._t = setTimeout(() => e.classList.remove('vz-on'), duree);
}
const annonce = t => { $('#vzAnnonce').textContent = t; };
const evtSel = $('#vzEvt');
if (evtSel) evtSel.addEventListener('change', () => {
  location.href = CFG.dataset.vitrine + '?evenement=' + encodeURIComponent(evtSel.value);
});

/* ================================================================== ma sélection (sessionStorage, par événement) */
const CLE_SESSION = 'vz-selection-' + EVT.id;
const erreurs = new Map();                          // clé → raison du refus (après l'envoi)
let selection = lireSelection();

function lireSelection() {
  try {
    const l = JSON.parse(sessionStorage.getItem(CLE_SESSION) || '[]');
    return Array.isArray(l) ? l.filter(x => x && ITEMS.has(cle(x.id, x.service))) : [];
  } catch (e) { return []; }
}
function sauver() {
  try { sessionStorage.setItem(CLE_SESSION, JSON.stringify(selection)); } catch (e) { /* stockage plein ou bloqué */ }
}
const formuleDe = (it, fid) => it.formules.find(f => String(f.id) === String(fid)) || it.formules[0];
const montant = (f, q) => (f.unite === 'FORFAIT' ? f.prix : f.prix * q);
const ligneDe = it => selection.find(x => x.id === it.id && x.service === it.service);
const peutAjouter = it => DATA.peut_envoyer && it.statut === 'libre' && it.creneaux.some(Boolean);

function majSac() {
  const n = selection.length;
  const nb = $('#vzNb');
  nb.textContent = n;
  nb.style.display = n ? 'block' : 'none';
  $('#vzOuvreSac').setAttribute('aria-label', `Ma sélection, ${n} prestataire${n > 1 ? 's' : ''}`);
  $('#vzSacN').textContent = n ? `${n} prestataire${n > 1 ? 's' : ''}` : '';
  let total = 0;
  $('#vzSacL').innerHTML = n ? selection.map((x, i) => {
    const it = ITEMS.get(cle(x.id, x.service));
    const f = formuleDe(it, x.formule);
    const m = montant(f, x.quantite);
    total += m;
    const err = erreurs.get(cle(x.id, x.service));
    const qte = f.unite === 'FORFAIT' ? '' : ` · ${x.quantite} ${(QTE_NOM[f.unite] || '').toLowerCase()}`;
    return `<div class="vz-ligne"><div class="vz-im" style="background-image:url(&quot;${esc(encodeURI(it.photo))}&quot;)"></div>
      <div><b>${esc(it.nom)}</b><span>${esc(SALLES[it.salle].nom)} · ${esc(f.nom)}${qte} · ${esc(DATA.creneaux[x.creneau] || '')}</span></div>
      <div class="vz-p">${dt(m)}<button type="button" data-retire="${i}" aria-label="Retirer ${esc(it.nom)}">Retirer</button></div>
      ${err ? `<p class="vz-err" role="alert">${esc(err)}</p>` : ''}</div>`;
  }).join('') : '<p class="vz-vide">Ta sélection est vide.<br>Promène-toi dans la maison…</p>';
  $('#vzSacT').textContent = dt(total);
  const env = $('#vzEnvoyer');
  if (env) env.disabled = !n;
  sauver();
}
let focusAvantPanneau = null;
function ouvreSac() {
  focusAvantPanneau = document.activeElement;
  fermeTag();
  $('#vzSac').classList.add('vz-on');
  $('#vzSac').setAttribute('aria-hidden', 'false');
  $('#vzVoile').classList.add('vz-on');
  $('#vzOuvreSac').setAttribute('aria-expanded', 'true');
  $('#vzSac').focus({preventScroll: true});
}
function fermeSac() {
  if (!$('#vzSac').classList.contains('vz-on')) return;
  $('#vzSac').classList.remove('vz-on');
  $('#vzSac').setAttribute('aria-hidden', 'true');
  $('#vzVoile').classList.remove('vz-on');
  $('#vzOuvreSac').setAttribute('aria-expanded', 'false');
  if (focusAvantPanneau && focusAvantPanneau.focus) focusAvantPanneau.focus({preventScroll: true});
}
$('#vzOuvreSac').addEventListener('click', ouvreSac);
$('#vzSacX').addEventListener('click', fermeSac);
$('#vzVoile').addEventListener('click', fermeSac);
$('#vzSacL').addEventListener('click', e => {
  const b = e.target.closest('[data-retire]');
  if (!b) return;
  const x = selection.splice(+b.dataset.retire, 1)[0];
  if (x) erreurs.delete(cle(x.id, x.service));
  majSac();
  if (tagIt) majPrix();
});

async function envoyer() {
  const bouton = $('#vzEnvoyer');
  if (!selection.length || bouton.disabled) return;
  bouton.disabled = true;
  bouton.textContent = 'Envoi en cours…';
  try {
    const r = await fetch(CFG.dataset.envoyer, {
      method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-CSRFToken': CSRF, 'X-Requested-With': 'XMLHttpRequest'},
      body: JSON.stringify({evenement: EVT.id, selection: selection.map(x => ({
        prestataire: x.id, service: x.service, formule: x.formule, quantite: x.quantite,
        creneau: DATA.creneaux[x.creneau]}))}),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) { toast(esc(data.erreur || 'Envoi impossible pour le moment.'), true); return; }
    erreurs.clear();
    for (const c of data.crees || []) {
      const it = ITEMS.get(cle(c.prestataire, c.service));
      if (it) { it.statut = 'demande'; if (G3D) G3D.majStatut(it); }
      selection = selection.filter(x => !(x.id === c.prestataire && x.service === c.service));
    }
    for (const f of data.refuses || []) {
      if (f.prestataire != null) erreurs.set(cle(f.prestataire, f.service), f.raison);
    }
    majSac();
    if (G3D) G3D.majSalles();
    if (!G3D) rendCartes();
    if (tagIt) ouvreTag(tagIt, {focus: false});
    const nc = (data.crees || []).length, nr = (data.refuses || []).length;
    const ok = nc ? `✓ ${nc} demande${nc > 1 ? 's' : ''} envoyée${nc > 1 ? 's' : ''} : les prestataires vont confirmer.` : '';
    const ko = nr ? `${nr} refusée${nr > 1 ? 's' : ''} : le détail est sous chaque ligne.` : '';
    toast([ok, ko].filter(Boolean).join(' '), nr > 0 && !nc, nr ? 5200 : 3200);
    if (!nr) fermeSac();
  } catch (e) {
    toast('Connexion perdue : ta sélection est gardée, réessaie.', true);
  } finally {
    bouton.textContent = 'Envoyer les demandes';
    bouton.disabled = !selection.length;
  }
}
if ($('#vzEnvoyer')) $('#vzEnvoyer').addEventListener('click', envoyer);

/* ================================================================== étiquette (ticket) */
let tagIt = null, tagF = null, tagQ = 1, tagCr = -1, focusAvantTag = null;

function ouvreTag(it, {focus = true} = {}) {
  const dejaOuvert = $('#vzTag').classList.contains('vz-on');
  if (!dejaOuvert) focusAvantTag = document.activeElement;
  tagIt = it;
  const s = SALLES[it.salle];
  const ligne = ligneDe(it);
  tagF = ligne ? formuleDe(it, ligne.formule) : it.formules[0];
  tagQ = ligne ? ligne.quantite : tagF.quantite;
  tagCr = ligne && it.creneaux[ligne.creneau] ? ligne.creneau : it.creneaux.findIndex(Boolean);
  $('#vzTSur').textContent = [s.nom, it.service_nom, it.ville].filter(Boolean).join(' · ');
  $('#vzTNom').textContent = it.nom;
  $('#vzTNote').textContent = it.note != null
    ? `★ ${it.note.toLocaleString('fr-FR', {minimumFractionDigits: 1})} · ${it.nb_avis} avis` : 'pas encore d’avis';
  const st = $('#vzTStatut');
  st.dataset.s = it.statut;
  st.textContent = STATUTS[it.statut] || it.statut;
  $('#vzTSpec').textContent = it.specialite;
  $('#vzTForm').innerHTML = it.formules.map((f, k) => `<button type="button" role="radio" data-k="${k}"
    aria-checked="${f === tagF}"><span><b>${esc(f.nom)}</b><small>${esc(f.detail || '')}</small></span>
    <em>${dt(f.prix)} ${f.unite === 'FORFAIT' ? '' : esc(UNITES[f.unite])}</em></button>`).join('');
  $('#vzTCrL').textContent = 'Créneau le ' + EVT.date;
  $('#vzTCr').innerHTML = DATA.creneaux.map((n, k) => `<button type="button" role="radio" data-k="${k}"
    aria-checked="${k === tagCr}" ${it.creneaux[k] ? '' : 'disabled aria-disabled="true" title="Indisponible"'}>${esc(n)}</button>`).join('');
  $('#vzTLien').href = it.url;
  $('#vzTCode').textContent = it.code;
  majPrix();
  const tag = $('#vzTag');
  tag.classList.add('vz-on');
  tag.setAttribute('aria-hidden', 'false');
  tag.scrollTop = 0;
  const plusieurs = s.items.length > 1;
  $$('.vz-fleche').forEach(f => f.classList.toggle('vz-on', plusieurs));
  if (focus) tag.focus({preventScroll: true});
  if (G3D) G3D.ouvre(it);
  annonce(`${it.nom}, ${STATUTS[it.statut] || ''}, ${$('#vzTPx').textContent}`);
}
function fermeTag(revenir = true) {
  const tag = $('#vzTag');
  if (!tag.classList.contains('vz-on')) return;
  tag.classList.remove('vz-on');
  tag.setAttribute('aria-hidden', 'true');
  $$('.vz-fleche').forEach(f => f.classList.remove('vz-on'));
  tagIt = null;
  if (G3D) G3D.ferme(revenir);
  if (revenir && focusAvantTag && focusAvantTag.focus && document.contains(focusAvantTag)) {
    focusAvantTag.focus({preventScroll: true});
  }
}
function majPrix() {
  const it = tagIt;
  if (!it) return;
  const f = tagF;
  const forfait = f.unite === 'FORFAIT';
  const total = montant(f, tagQ);
  $('#vzTPx').textContent = dt(total);
  $('#vzTPxD').textContent = forfait ? 'forfait, pour ton événement' : `${dt(f.prix)} ${UNITES[f.unite]} × ${tagQ}`;
  $('#vzTQteZ').style.display = forfait ? 'none' : '';
  $('#vzTQteL').textContent = QTE_NOM[f.unite] || 'Quantité';
  $('#vzTQte').value = tagQ;
  const b = $('#vzAjout');
  const ligne = ligneDe(it);
  b.classList.toggle('vz-ok', !!ligne);
  let texte, actif = true;
  if (!DATA.peut_envoyer) { texte = 'Consultation seulement'; actif = false; }
  else if (it.statut === 'confirme') { texte = 'Déjà confirmé pour cet événement'; actif = false; }
  else if (it.statut === 'demande') { texte = 'Demande déjà envoyée'; actif = false; }
  else if (it.statut === 'complet') { texte = `Complet le ${EVT.date}`; actif = false; }
  else if (it.statut === 'option') { texte = `Déjà en option le ${EVT.date}`; actif = false; }
  else if (tagCr < 0) { texte = 'Aucun créneau libre'; actif = false; }
  else if (ligne) {
    const pareil = String(ligne.formule) === String(f.id) && ligne.quantite === tagQ && ligne.creneau === tagCr;
    texte = pareil ? '✓ Dans ma sélection' : `Mettre à jour ma sélection · ${dt(total)}`;
  } else texte = `♡ Ajouter à ma sélection · ${dt(total)}`;
  b.textContent = texte;
  b.disabled = !actif;
}
$('#vzTagX').addEventListener('click', () => fermeTag());
$('#vzTForm').addEventListener('click', e => {
  const b = e.target.closest('button');
  if (!b || !tagIt) return;
  const ancien = tagF;
  tagF = tagIt.formules[+b.dataset.k];
  if (tagF.unite !== ancien.unite) tagQ = tagF.quantite;     // invités ↔ agents : on repart du défaut
  $$('#vzTForm button').forEach(x => x.setAttribute('aria-checked', String(x === b)));
  majPrix();
});
$('#vzTCr').addEventListener('click', e => {
  const b = e.target.closest('button');
  if (!b || b.disabled) return;
  tagCr = +b.dataset.k;
  $$('#vzTCr button').forEach(x => x.setAttribute('aria-checked', String(x === b)));
  majPrix();
});
const pas = () => (tagF && tagF.unite === 'PAR_PERSONNE' ? 10 : 1);
const fixeQte = q => { tagQ = Math.max(1, Math.min(QTE_MAX, Math.round(q) || 1)); majPrix(); };
$('#vzMoins').addEventListener('click', () => fixeQte(tagQ - pas()));
$('#vzPlus').addEventListener('click', () => fixeQte(tagQ + pas()));
$('#vzTQte').addEventListener('change', e => fixeQte(parseInt(e.target.value, 10)));
$('#vzAjout').addEventListener('click', () => {
  const it = tagIt;
  if (!it || !peutAjouter(it) || tagCr < 0) return;
  const ligne = ligneDe(it);
  const val = {id: it.id, service: it.service, formule: tagF.id, quantite: tagF.unite === 'FORFAIT' ? 1 : tagQ, creneau: tagCr};
  if (ligne) Object.assign(ligne, val); else selection.push(val);
  erreurs.delete(cle(it.id, it.service));
  majSac();
  majPrix();
  if (!REDUIT) $('#vzOuvreSac').animate([{transform: 'scale(1)'}, {transform: 'scale(1.22)'}, {transform: 'scale(1)'}], {duration: 420});
  toast(ligne ? `Sélection mise à jour : <b>${esc(it.nom)}</b>` : `♡ <b>${esc(it.nom)}</b> ajouté à ta sélection`);
});
function voisin(d) {
  if (!tagIt) return;
  const items = SALLES[tagIt.salle].items;
  const i = (items.indexOf(tagIt) + d + items.length) % items.length;
  ouvreTag(items[i], {focus: false});
}
$('#vzFg').addEventListener('click', () => voisin(-1));
$('#vzFd').addEventListener('click', () => voisin(1));

addEventListener('keydown', e => {
  if (e.key === 'Escape') {
    if ($('#vzSac').classList.contains('vz-on')) fermeSac();
    else if (tagIt) fermeTag();
    else if (G3D) G3D.echap();
    return;
  }
  const champ = e.target.closest && e.target.closest('input, select, textarea');
  if (champ) return;
  if (tagIt && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) {
    e.preventDefault();
    voisin(e.key === 'ArrowLeft' ? -1 : 1);
  } else if (G3D) G3D.touche(e);
});

/* ================================================================== barre des salles */
const nav = $('#vzNav');
function majNav(actif) {
  $$('button', nav).forEach(b => b.setAttribute('aria-current', String(+b.dataset.i === actif)));
}
nav.addEventListener('click', e => {
  const b = e.target.closest('button');
  if (!b) return;
  const i = +b.dataset.i;
  if (G3D) G3D.aller(i);
  else {
    const cible = i < 0 ? $('#vzCartesL') : $('#vz-groupe-' + i);
    if (cible) cible.scrollIntoView({behavior: REDUIT ? 'auto' : 'smooth', block: 'start'});
    majNav(i);
  }
});

/* ================================================================== sans WebGL : cartes (mêmes données) */
function rendCartes() {
  $('#vzCartesL').innerHTML = SALLES.map((s, i) => `<section class="vz-groupe" id="vz-groupe-${i}" aria-labelledby="vz-gh-${i}">
    <small>${esc(s.sur)}</small><h2 id="vz-gh-${i}">${esc(s.nom)}</h2>
    ${s.items.length ? `<div class="vz-grille">${s.items.map((it, k) => `<button type="button" class="vz-carte" data-s="${i}" data-k="${k}">
      <div class="vz-im" style="background-image:url(&quot;${esc(encodeURI(it.photo))}&quot;)"></div>
      <div><b>${esc(it.nom)}</b><span>dès ${dt(it.des)}${it.ville ? ' · ' + esc(it.ville) : ''}</span><br>
      <span class="vz-pastille" data-s="${it.statut}">${STATUTS[it.statut]}</span></div></button>`).join('')}</div>`
    : '<p class="vz-carte-vide">Bientôt des prestataires ici.</p>'}</section>`).join('');
}
function modeCartes() {
  document.body.classList.add('vz-sans3d');
  $('#vzScene').hidden = true;
  $('#vzHero').hidden = true;
  $('#vzMoment').hidden = true;
  const ch = $('#vzCharge');
  if (ch) ch.remove();
  $('#vzCartes').hidden = false;
  rendCartes();
  $('#vzCartesL').addEventListener('click', e => {
    const b = e.target.closest('.vz-carte');
    if (b) ouvreTag(SALLES[+b.dataset.s].items[+b.dataset.k]);
  });
  majNav(-1);
}

/* ================================================================== 3D */
function webgl2() {
  try { return !!(window.WebGL2RenderingContext && document.createElement('canvas').getContext('webgl2')); }
  catch (e) { return false; }
}
let G3D = null;
majSac();
if (!webgl2()) modeCartes();
else {
  try { G3D = maison3D(); }
  catch (e) { console.error(e); G3D = null; modeCartes(); }
}

function maison3D() {
  const canvas = $('#vzScene');
  const renderer = new THREE.WebGLRenderer({canvas, antialias: true, powerPreference: 'high-performance'});
  renderer.setPixelRatio(DPR);
  renderer.setSize(innerWidth, innerHeight, false);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.0;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  const ANISO = renderer.capabilities.getMaxAnisotropy();
  const scene = new THREE.Scene();
  const FOND_J = new THREE.Color(C.ivoire), FOND_N = new THREE.Color(C.nuit);
  scene.background = FOND_J.clone();
  scene.fog = new THREE.Fog(FOND_J.clone(), 90, 170);
  const camera = new THREE.PerspectiveCamera(40, innerWidth / innerHeight, 0.1, 200);
  const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z);
  let alea = 7;                                     // hasard reproductible : la maison est la même à chaque visite
  const rnd = () => ((alea = (alea * 16807) % 2147483647) / 2147483647);

  /* ---- environnement doux (reflets du laiton) ---- */
  (function () {
    const pm = new THREE.PMREMGenerator(renderer);
    const sc = new THREE.Scene();
    const c = document.createElement('canvas'); c.width = 8; c.height = 256;
    const x = c.getContext('2d'), g = x.createLinearGradient(0, 0, 0, 256);
    g.addColorStop(0, C.creme); g.addColorStop(0.55, C.ivoire); g.addColorStop(1, C.bronze);
    x.fillStyle = g; x.fillRect(0, 0, 8, 256);
    const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace;
    sc.add(new THREE.Mesh(new THREE.SphereGeometry(10, 32, 16), new THREE.MeshBasicMaterial({map: t, side: THREE.BackSide})));
    const fen = new THREE.Mesh(new THREE.PlaneGeometry(7, 3), new THREE.MeshBasicMaterial({color: new THREE.Color(3.2, 2.9, 2.5)}));
    fen.position.set(-5, 6, 4); fen.lookAt(0, 0, 0); sc.add(fen);
    scene.environment = pm.fromScene(sc, 0.04).texture;
    scene.environmentIntensity = 0.55;
    pm.dispose(); t.dispose();
  })();

  /* ---- lumière chaude, ombres douces ---- */
  const hemi = new THREE.HemisphereLight('#FFF6EA', C.sable, 0.9);
  scene.add(hemi);
  const soleil = new THREE.DirectionalLight('#FFE6C4', 2.3);
  soleil.position.set(-14, 26, 12);
  soleil.castShadow = true;
  soleil.shadow.mapSize.set(2048, 2048);
  Object.assign(soleil.shadow.camera, {left: -19, right: 19, top: 19, bottom: -19, near: 4, far: 70});
  soleil.shadow.bias = -0.0004;
  soleil.shadow.normalBias = 0.02;
  soleil.shadow.radius = 5;
  scene.add(soleil);

  /* ---- matériaux ---- */
  const M = (c, o = {}) => new THREE.MeshStandardMaterial({color: c, roughness: 0.85, metalness: 0, ...o});
  const MAT = {
    platre: M('#F1E7DA', {roughness: 0.92}), sol: M('#F5EDE2', {roughness: 0.95}), laiton: M(C.or, {metalness: 0.85, roughness: 0.32}),
    bois: M('#DCC3A2', {roughness: 0.7}), sable: M(C.sable), creme: M(C.creme, {roughness: 0.7}), encre: M(C.encre, {roughness: 0.55}),
    bronze: M(C.bronze, {roughness: 0.6}), dehors: M(C.ivoire, {roughness: 1}),
  };
  const fenetres = M('#FFF4DE', {roughness: 0.3, emissive: '#FFC873', emissiveIntensity: 0});
  const ombre = o => { o.traverse(m => { if (m.isMesh) { m.castShadow = true; m.receiveShadow = true; } }); return o; };
  const mesh = (geo, mat, x = 0, y = 0, z = 0) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); return m; };
  const tourne = (m, axe, v) => { m.rotation[axe] = v; return m; };
  const toile = (w, h) => {
    const c = document.createElement('canvas'); c.width = Math.round(w * DPR); c.height = Math.round(h * DPR);
    const x = c.getContext('2d'); x.scale(DPR, DPR); return [c, x];
  };
  const texture = c => {
    const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = ANISO; return t;
  };
  const degradeRadial = (couleur, a0, a1) => {
    const [c, x] = toile(128, 128);
    const g = x.createRadialGradient(64, 64, 0, 64, 64, 64);
    g.addColorStop(0, couleur.replace('A', a0)); g.addColorStop(1, couleur.replace('A', a1));
    x.fillStyle = g; x.fillRect(0, 0, 128, 128);
    return texture(c);
  };
  const TEX_TACHE = degradeRadial('rgba(56,48,44,A)', 0.42, 0);        // occlusion douce (contact au sol)
  const TEX_HALO = degradeRadial('rgba(255,253,248,A)', 1, 0);
  const tache = (r, op = 0.35) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(r * 2, r * 2),
      new THREE.MeshBasicMaterial({map: TEX_TACHE, transparent: true, opacity: op, depthWrite: false}));
    m.rotation.x = -Math.PI / 2; m.position.y = 0.03; m.renderOrder = 1; return m;
  };

  /* ---- la maison : octogone ouvert ---- */
  const R = 15, N = 8, H = 6.4, RS = 10.4;
  const APOTHEME = R * Math.cos(Math.PI / N), COTE = 2 * R * Math.sin(Math.PI / N);
  const angleCote = i => i * 2 * Math.PI / N;            // milieu du côté i (0 = +x, 2 = +z face à la caméra)
  const dehors = mesh(new THREE.CircleGeometry(150, 48), MAT.dehors, 0, -0.02, 0);
  dehors.rotation.x = -Math.PI / 2; dehors.receiveShadow = true; scene.add(dehors);
  (function sol() {
    const [c, x] = toile(1024, 1024);
    x.fillStyle = '#F5EDE2'; x.fillRect(0, 0, 1024, 1024);
    x.strokeStyle = 'rgba(197,168,128,.16)'; x.lineWidth = 1.2;
    for (let i = 0; i <= 1024; i += 64) { x.beginPath(); x.moveTo(i, 0); x.lineTo(i, 1024); x.stroke(); x.beginPath(); x.moveTo(0, i); x.lineTo(1024, i); x.stroke(); }
    const ao = x.createRadialGradient(512, 512, 150, 512, 512, 512 * 0.93);   // occlusion : plus sombre au pied des murs
    ao.addColorStop(0, 'rgba(255,253,248,.35)'); ao.addColorStop(0.62, 'rgba(165,138,104,0)'); ao.addColorStop(1, 'rgba(165,138,104,.30)');
    x.fillStyle = ao; x.fillRect(0, 0, 1024, 1024);
    const m = mesh(new THREE.CircleGeometry(R + 0.3, N), new THREE.MeshStandardMaterial({map: texture(c), roughness: 0.95}));
    m.rotation.x = -Math.PI / 2; m.rotation.z = Math.PI / N; m.receiveShadow = true; scene.add(m);
    [[4.3, 4.37], [4.6, 4.63]].forEach(([a, b]) => {
      const r = mesh(new THREE.RingGeometry(a, b, 96), MAT.laiton, 0, 0.012, 0); r.rotation.x = -Math.PI / 2; scene.add(r);
    });
  })();
  const PLEINS = new Set([0, 4, 5, 6, 7]), BAS = new Set([1, 3]);
  for (let i = 0; i < N; i++) {
    const a = angleCote(i);
    const g = new THREE.Group();
    g.position.set(Math.cos(a) * APOTHEME, 0, Math.sin(a) * APOTHEME);
    g.lookAt(0, 0, 0);
    scene.add(g);
    if (PLEINS.has(i)) {
      g.add(mesh(new THREE.BoxGeometry(COTE + 0.3, H, 0.5), MAT.platre, 0, H / 2, 0));
      g.add(mesh(new THREE.BoxGeometry(COTE + 0.4, 0.22, 0.8), MAT.sable, 0, H, 0.1));
      g.add(mesh(new THREE.BoxGeometry(COTE + 0.3, 0.35, 0.56), MAT.sable, 0, 0.17, 0.03));     // plinthe
      [-4.55, 4.55].forEach(xf => {                                           // fenêtres hautes, en arc
        const f = new THREE.Group(); f.position.set(xf, 0, 0.27);
        f.add(mesh(new THREE.PlaneGeometry(0.9, 2.3), fenetres, 0, 2.95, 0));
        const arc = mesh(new THREE.CircleGeometry(0.45, 24, 0, Math.PI), fenetres, 0, 4.1, 0); f.add(arc);
        f.add(mesh(new THREE.BoxGeometry(0.04, 2.75, 0.03), MAT.laiton, 0, 3.2, 0.02));
        f.add(mesh(new THREE.BoxGeometry(0.9, 0.04, 0.03), MAT.laiton, 0, 3.3, 0.02));
        f.add(mesh(new THREE.BoxGeometry(1.06, 0.08, 0.12), MAT.sable, 0, 1.78, 0.04));
        g.add(f);
      });
    } else if (BAS.has(i)) {
      g.add(mesh(new THREE.BoxGeometry(COTE + 0.3, 1.1, 0.5), MAT.platre, 0, 0.55, 0));
      g.add(mesh(new THREE.BoxGeometry(COTE + 0.36, 0.06, 0.6), MAT.laiton, 0, 1.13, 0));
    } else {                                                                     // côté 2 : l'entrée, en arc
      const lg = (COTE - 3.4) / 2;
      [-1, 1].forEach(k => {
        g.add(mesh(new THREE.BoxGeometry(lg + 0.15, 1.1, 0.5), MAT.platre, k * (1.7 + lg / 2), 0.55, 0));
        g.add(mesh(new THREE.BoxGeometry(lg + 0.2, 0.06, 0.6), MAT.laiton, k * (1.7 + lg / 2), 1.13, 0));
        g.add(mesh(new THREE.BoxGeometry(0.5, 3.6, 0.62), MAT.platre, k * 1.85, 1.8, 0));
      });
      const arche = mesh(new THREE.TorusGeometry(1.85, 0.25, 12, 48, Math.PI), MAT.platre, 0, 3.6, 0);
      g.add(arche);
      g.add(mesh(new THREE.BoxGeometry(0.3, 0.42, 0.66), MAT.laiton, 0, 5.45, 0));
    }
    ombre(g);
  }

  /* ---- l'arbre du patio : feuillage champagne et sable (aucun vert) ---- */
  (function arbre() {
    const g = new THREE.Group();
    g.add(mesh(new THREE.CylinderGeometry(1.5, 1.2, 1.1, 48), MAT.sable, 0, 0.55, 0));
    g.add(tourne(mesh(new THREE.TorusGeometry(1.5, 0.05, 8, 64), MAT.laiton, 0, 1.08, 0), "x", Math.PI / 2));
    g.add(mesh(new THREE.CylinderGeometry(1.42, 1.42, 0.05, 48), MAT.bronze, 0, 1.08, 0));
    const tronc = mesh(new THREE.CylinderGeometry(0.12, 0.22, 3.4, 10), MAT.bois, 0, 2.7, 0); tronc.rotation.z = 0.07; g.add(tronc);
    [[0.6, 3.6, 0.9], [-0.7, 3.8, -0.6]].forEach(([x, y, r]) => {
      const b = mesh(new THREE.CylinderGeometry(0.04, 0.08, 1.3, 6), MAT.bois, x / 2, y, 0); b.rotation.z = -Math.sign(x) * r; g.add(b);
    });
    const n = 280, feuilles = new THREE.InstancedMesh(new THREE.IcosahedronGeometry(0.3, 0), M('#FFFFFF', {roughness: 0.8}), n);
    const d = new THREE.Object3D(), col = new THREE.Color();
    for (let i = 0; i < n; i++) {
      const t = rnd() * Math.PI * 2, r = Math.sqrt(rnd()) * 1.8;
      d.position.set(Math.cos(t) * r, 4.4 + (rnd() - 0.5) * 1.5 + (1.8 - r) * 0.4, Math.sin(t) * r);
      d.rotation.set(rnd() * 3, rnd() * 3, 0);
      const s = 0.6 + rnd() * 0.7; d.scale.set(s, s * 0.7, s); d.updateMatrix();
      feuilles.setMatrixAt(i, d.matrix);
      feuilles.setColorAt(i, col.setHSL(0.08 + rnd() * 0.035, 0.38 + rnd() * 0.17, 0.6 + rnd() * 0.16));   // champagne → sable
    }
    g.add(feuilles);
    g.add(mesh(new THREE.CylinderGeometry(0.025, 0.025, 1.9, 8), MAT.laiton, 0, 5.8, 0));             // mât des guirlandes
    g.add(tourne(mesh(new THREE.TorusGeometry(0.22, 0.03, 8, 24), MAT.laiton, 0, 6.72, 0), "x", Math.PI / 2));
    ombre(g); scene.add(g);
    scene.add(tache(2.6, 0.45));
  })();

  /* ---- guirlandes (allumées la nuit) ---- */
  const lampesNuit = [];
  const guirlande = (function () {
    const pts = [], fil = [];
    const haut = V(0, 6.7, 0);
    [22.5, 157.5, 202.5, 247.5, 292.5, 337.5].forEach(deg => {
      const a = deg * Math.PI / 180, b = V(Math.cos(a) * (R - 1.3), H - 0.1, Math.sin(a) * (R - 1.3));
      const p = u => haut.clone().lerp(b, u).add(V(0, -4 * 1.05 * u * (1 - u), 0));
      const ligne = []; for (let k = 0; k <= 30; k++) ligne.push(p(k / 30));
      fil.push(ligne);
      for (let k = 1; k < 20; k++) pts.push(p(0.04 + k * 0.048));
    });
    const matFil = new THREE.LineBasicMaterial({color: C.encre, transparent: true, opacity: 0.35});
    fil.forEach(l => scene.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(l), matFil)));
    const ampoules = new THREE.InstancedMesh(new THREE.SphereGeometry(0.075, 10, 8),
      M(C.creme, {roughness: 0.3, emissive: '#FFC873', emissiveIntensity: 0}), pts.length);
    const d = new THREE.Object3D();
    pts.forEach((p, i) => { d.position.copy(p); d.updateMatrix(); ampoules.setMatrixAt(i, d.matrix); });
    scene.add(ampoules);
    const halos = new THREE.Points(new THREE.BufferGeometry().setFromPoints(pts), new THREE.PointsMaterial({
      size: 1.1, map: TEX_HALO, color: '#FFC873', transparent: true, opacity: 0, depthWrite: false,
      blending: THREE.AdditiveBlending, sizeAttenuation: true, fog: false}));
    halos.visible = false; scene.add(halos);
    return {ampoules, halos};
  })();
  [[0, 5.2, 0, 40], [6, 2.6, -5, 22], [-6, 2.6, -5, 22]].forEach(([x, y, z, i]) => {
    const pl = new THREE.PointLight('#FFC27A', 0, 18, 2); pl.position.set(x, y, z); pl.userData.max = i;
    scene.add(pl); lampesNuit.push(pl);
  });

  /* ---- mobilier de chaque salle ---- */
  function marches() {
    const g = new THREE.Group();
    [[4.6, 0.4, 2.1, C.sable], [3.4, 0.8, 1.5, '#EDE1D2'], [2.2, 1.2, 0.95, '#F1E7DA']].forEach(([w, h, dd, c]) => g.add(mesh(new THREE.BoxGeometry(w, h, dd), M(c), 0, h / 2, 0)));
    return g;
  }
  function bouquet(n) {
    const g = new THREE.Group();
    g.add(mesh(new THREE.CylinderGeometry(0.12, 0.18, 0.45, 20), MAT.sable, 0, 0.22, 0));
    const fl = new THREE.InstancedMesh(new THREE.SphereGeometry(0.09, 10, 8), M('#FFFFFF'), n);
    const d = new THREE.Object3D(), col = new THREE.Color(), tons = [C.creme, C.sable, C.or, C.ivoire];
    for (let i = 0; i < n; i++) {
      d.position.set((rnd() - 0.5) * 0.35, 0.55 + rnd() * 0.3, (rnd() - 0.5) * 0.35); d.updateMatrix();
      fl.setMatrixAt(i, d.matrix); fl.setColorAt(i, col.set(tons[i % 4]));
    }
    g.add(fl); return g;
  }
  const flamme = () => new THREE.MeshBasicMaterial({color: '#FFD9A0'});
  const OBJETS = {
    traiteur() {
      const g = marches();
      g.add(mesh(new THREE.CylinderGeometry(0.85, 0.85, 0.06, 40), MAT.creme, 0, 1.23, 0));
      let y = 1.26;
      [[1, 0.5], [0.72, 0.42], [0.48, 0.36]].forEach(([r, h]) => {
        g.add(mesh(new THREE.CylinderGeometry(r * 0.5, r * 0.5, h, 40), MAT.creme, 0, y + h / 2, 0));
        g.add(tourne(mesh(new THREE.TorusGeometry(r * 0.5, 0.02, 8, 40), MAT.laiton, 0, y + 0.05, 0), "x", Math.PI / 2));
        y += h;
      });
      for (let i = 0; i < 3; i++) {
        g.add(mesh(new THREE.CylinderGeometry(0.02, 0.02, 0.18, 8), MAT.creme, -0.08 + i * 0.08, y + 0.09, 0));
        const f = mesh(new THREE.SphereGeometry(0.03, 8, 8), flamme(), -0.08 + i * 0.08, y + 0.21, 0); f.visible = false; g.add(f); lampesNuit.push(f);
      }
      [-1.5, 1.5].forEach(x => {
        g.add(mesh(new THREE.CylinderGeometry(0.22, 0.22, 0.02, 30), MAT.creme, x, 0.82, 0.2));
        g.add(mesh(new THREE.CylinderGeometry(0.06, 0.035, 0.22, 16), M(C.creme, {transparent: true, opacity: 0.6, roughness: 0.1}), x + 0.3, 0.92, 0));
      });
      const b = bouquet(10); b.position.set(-1.9, 0.4, 0.5); g.add(b);
      return g;
    },
    son() {
      const g = marches();
      g.add(mesh(new THREE.BoxGeometry(2.2, 0.6, 0.8), MAT.encre, 0, 1.5, 0));
      [-0.55, 0.55].forEach(x => {
        g.add(mesh(new THREE.CylinderGeometry(0.3, 0.3, 0.04, 40), MAT.encre, x, 1.82, 0));
        g.add(mesh(new THREE.CylinderGeometry(0.06, 0.06, 0.05, 20), MAT.laiton, x, 1.85, 0));
      });
      [-2, 2].forEach(x => {
        g.add(mesh(new THREE.BoxGeometry(0.8, 1.8, 0.7), MAT.bronze, x, 1.3, 0));
        [0.35, -0.25].forEach((yy, k) => {
          const c = mesh(new THREE.CylinderGeometry(k ? 0.28 : 0.16, k ? 0.28 : 0.16, 0.05, 30), MAT.laiton, x, 1.3 + yy, 0.36);
          c.rotation.x = Math.PI / 2; g.add(c);
        });
      });
      g.add(mesh(new THREE.CylinderGeometry(0.015, 0.015, 1.4, 8), MAT.laiton, 1.3, 1.1, 0.7));
      g.add(mesh(new THREE.SphereGeometry(0.07, 12, 12), MAT.encre, 1.3, 1.83, 0.7));
      return g;
    },
    lumiere() {
      const g = marches();
      const lustre = new THREE.Group();
      lustre.add(tourne(mesh(new THREE.TorusGeometry(0.9, 0.03, 8, 60), MAT.laiton), "x", Math.PI / 2));
      const verre = M('#FFF1D2', {emissive: '#FFC873', emissiveIntensity: 0.3, roughness: 0.2});
      for (let i = 0; i < 14; i++) { const a = i / 14 * Math.PI * 2; lustre.add(mesh(new THREE.SphereGeometry(0.07, 12, 12), verre, Math.cos(a) * 0.9, -0.1, Math.sin(a) * 0.9)); }
      lampesNuit.push(verre);
      lustre.add(mesh(new THREE.CylinderGeometry(0.01, 0.01, 1.4, 6), MAT.laiton, 0, 0.7, 0));
      lustre.position.y = 2.7; g.add(lustre);
      const pl = new THREE.PointLight('#FFC36B', 0, 7, 2); pl.position.y = 2.5; pl.userData.max = 10; g.add(pl); lampesNuit.push(pl);
      for (let i = 0; i < 7; i++) {
        const h = 0.2 + rnd() * 0.35;
        g.add(mesh(new THREE.CylinderGeometry(0.06, 0.06, h, 12), MAT.creme, -1.6 + i * 0.5, 1.2 + h / 2, (i % 2) * 0.3 - 0.15));
        const f = mesh(new THREE.SphereGeometry(0.045, 8, 8), flamme(), -1.6 + i * 0.5, 1.2 + h + 0.06, (i % 2) * 0.3 - 0.15);
        f.visible = false; g.add(f); lampesNuit.push(f);
      }
      return g;
    },
    decor() {
      const g = marches();
      g.add(mesh(new THREE.TorusGeometry(1.45, 0.05, 10, 60, Math.PI), MAT.laiton, 0, 1.2, 0));
      const n = 110, fl = new THREE.InstancedMesh(new THREE.SphereGeometry(0.13, 10, 10), M('#FFFFFF', {roughness: 0.9}), n);
      const d = new THREE.Object3D(), col = new THREE.Color(), tons = [C.creme, C.ivoire, C.sable, '#F1E7DA', C.or];
      for (let i = 0; i < n; i++) {
        const t = rnd() * Math.PI, r = 1.45 + (rnd() - 0.5) * 0.3;
        d.position.set(Math.cos(t) * r, 1.2 + Math.sin(t) * r, (rnd() - 0.5) * 0.35);
        d.scale.setScalar(0.6 + rnd() * 0.8); d.updateMatrix();
        fl.setMatrixAt(i, d.matrix); fl.setColorAt(i, col.set(tons[i % tons.length]));
      }
      g.add(fl);
      [-1.2, 1.2].forEach(x => { const b = bouquet(8); b.position.set(x, 1.2, 0.1); g.add(b); });
      return g;
    },
    photo() {
      const g = marches();
      const trep = new THREE.Group();
      for (let i = 0; i < 3; i++) {
        const a = i / 3 * Math.PI * 2, j = mesh(new THREE.CylinderGeometry(0.02, 0.02, 1.6, 8), MAT.encre, Math.cos(a) * 0.25, 0.75, Math.sin(a) * 0.25);
        j.lookAt(0, 1.6, 0); j.rotateX(Math.PI / 2); trep.add(j);
      }
      trep.add(mesh(new THREE.BoxGeometry(0.5, 0.34, 0.28), MAT.encre, 0, 1.65, 0));
      const obj = mesh(new THREE.CylinderGeometry(0.12, 0.14, 0.3, 24), MAT.encre, 0, 1.65, 0.28); obj.rotation.x = Math.PI / 2; trep.add(obj);
      trep.add(mesh(new THREE.TorusGeometry(0.13, 0.015, 8, 24), MAT.laiton, 0, 1.65, 0.42));
      trep.position.set(-0.3, 1.2, 0.1); trep.rotation.y = 0.5; g.add(trep);
      const parapluie = mesh(new THREE.ConeGeometry(0.7, 0.5, 16, 1, true), M(C.creme, {side: THREE.DoubleSide}), 1.4, 3.0, -0.2);
      parapluie.rotation.z = 0.9; g.add(parapluie);
      g.add(mesh(new THREE.CylinderGeometry(0.02, 0.02, 2.6, 8), MAT.encre, 1.6, 1.6, -0.2));
      const cadre = mesh(new THREE.BoxGeometry(1, 0.7, 0.04), MAT.laiton, -1.6, 0.75, 0.2); cadre.rotation.y = 0.3; g.add(cadre);
      return g;
    },
    securite() {
      const g = new THREE.Group();
      [-1.7, 0, 1.7].forEach(x => {                                   // potelets en laiton et cordon
        g.add(mesh(new THREE.CylinderGeometry(0.2, 0.24, 0.05, 24), MAT.laiton, x, 0.03, 0.6));
        g.add(mesh(new THREE.CylinderGeometry(0.035, 0.035, 0.95, 12), MAT.laiton, x, 0.5, 0.6));
        g.add(mesh(new THREE.SphereGeometry(0.07, 14, 12), MAT.laiton, x, 1.0, 0.6));
      });
      [[-1.7, 0], [0, 1.7]].forEach(([a, b]) => {
        const courbe = new THREE.QuadraticBezierCurve3(V(a, 0.95, 0.6), V((a + b) / 2, 0.62, 0.6), V(b, 0.95, 0.6));
        g.add(new THREE.Mesh(new THREE.TubeGeometry(courbe, 20, 0.03, 8), MAT.bronze));
      });
      g.add(mesh(new THREE.BoxGeometry(1.6, 1.0, 0.6), MAT.bois, 0, 0.5, -0.5));                    // pupitre d'accueil
      g.add(mesh(new THREE.BoxGeometry(1.7, 0.05, 0.7), MAT.laiton, 0, 1.02, -0.5));
      g.add(mesh(new THREE.SphereGeometry(0.1, 16, 10, 0, Math.PI * 2, 0, Math.PI / 2), MAT.laiton, 0.45, 1.05, -0.45));   // sonnette
      g.add(mesh(new THREE.BoxGeometry(0.4, 0.02, 0.28), MAT.creme, -0.35, 1.06, -0.45));                                  // registre
      return g;
    },
  };

  /* ---- étiquettes nettes (CanvasTexture × devicePixelRatio) ---- */
  function dessineNomSalle(s, x, nuit) {
    x.clearRect(0, 0, 640, 230);
    x.textAlign = 'center';
    x.shadowColor = nuit ? 'rgba(36,29,26,.6)' : 'rgba(247,242,234,.9)'; x.shadowBlur = 14;
    x.fillStyle = nuit ? C.ivoire : C.encre; x.font = "italic 400 104px 'Bodoni Moda', serif";
    x.fillText(s.nom, 320, 112);
    const n = s.items.length, l = s.libres;
    const sous = !n ? 'bientôt des prestataires ici' : !l ? 'tout est pris ce jour-là' : `${l} libre${l > 1 ? 's' : ''} ici`;
    x.fillStyle = nuit ? C.sable : C.bronze; x.font = "600 46px Caveat, cursive";
    x.fillText(sous, 320, 186);
  }
  function plaque(it, x) {
    const w = 540, h = 168;
    x.clearRect(0, 0, w, h);
    const g = x.createLinearGradient(0, 0, w, h);
    g.addColorStop(0, C.or); g.addColorStop(0.5, C.sable); g.addColorStop(1, C.or);
    x.fillStyle = g; x.fillRect(0, 0, w, h);
    x.strokeStyle = 'rgba(56,48,44,.35)'; x.lineWidth = 2; x.strokeRect(8, 8, w - 16, h - 16);
    const etat = it.statut, lab = (STATUTS[etat] || '').toUpperCase();
    x.font = '700 21px Manrope, sans-serif';
    const lw = x.measureText(lab).width + 46, lx = w - 24 - lw;
    x.fillStyle = etat === 'confirme' || etat === 'demande' ? C.encre : C.creme;
    x.beginPath(); x.roundRect(lx, 22, lw, 36, 18); x.fill();
    x.fillStyle = {libre: C.or, option: C.bronze, complet: C.rouge}[etat] || C.or;
    x.beginPath(); x.arc(lx + 19, 40, 6, 0, Math.PI * 2); x.fill();
    x.fillStyle = {option: C.bronze, complet: C.rouge, confirme: C.ivoire, demande: C.ivoire}[etat] || C.encre;
    x.textAlign = 'left'; x.fillText(lab, lx + 32, 48);
    x.fillStyle = C.encre; x.font = "600 46px 'Bodoni Moda', serif";
    let nom = it.nom;
    const max = w - 48;
    while (x.measureText(nom).width > max && nom.length > 4) nom = nom.slice(0, -2).trimEnd() + '…';
    if (x.measureText(nom).width > max) nom = nom.slice(0, -2) + '…';
    x.fillText(nom, 24, 112);
    x.font = '600 25px Manrope, sans-serif'; x.fillStyle = 'rgba(56,48,44,.82)';
    x.fillText(`dès ${dt(it.des)}`, 24, 148);
  }

  /* ---- photos : textures anisotropes, recadrées « cover » ---- */
  const chargeur = new THREE.TextureLoader();
  function photo(url, mat, ratio) {
    chargeur.load(url, t => {
      t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = ANISO;
      const ia = t.image.width / t.image.height;
      if (ia > ratio) { t.repeat.set(ratio / ia, 1); t.offset.set((1 - ratio / ia) / 2, 0); }
      else { t.repeat.set(1, ia / ratio); t.offset.set(0, (1 - ia / ratio) / 2); }
      mat.map = t; mat.color.set('#FFFFFF'); mat.needsUpdate = true; demande();
    }, undefined, () => {});
  }

  /* ---- les salles et leurs portants ---- */
  const ESP = 1.5, RAIL = 7.6, Y_RAIL = 4.7;
  const stations = [], zones = [];
  const geoCadre = new THREE.BoxGeometry(1.22, 1.62, 0.06), geoPhoto = new THREE.PlaneGeometry(1.06, 1.06);
  const geoPlaque = new THREE.PlaneGeometry(1.06, 0.33), geoLisere = new THREE.PlaneGeometry(1.36, 1.76);
  SALLES.forEach((s, i) => {
    const a = angleCote(s.cote);
    const g = new THREE.Group();
    g.position.set(Math.cos(a) * RS, 0, Math.sin(a) * RS);
    g.lookAt(0, 0, 0);
    scene.add(g);
    const contenu = new THREE.Group(); g.add(contenu);                   // ce qui monte du sol à l'entrée
    const tapis = mesh(new THREE.PlaneGeometry(7.8, 4.6), M(C.sable, {roughness: 1}), 0, 0.015, 0.6);
    tapis.rotation.x = -Math.PI / 2; tapis.receiveShadow = true; contenu.add(tapis);
    const lis = mesh(new THREE.PlaneGeometry(7.4, 4.2), M(C.ivoire, {roughness: 1}), 0, 0.03, 0.6);
    lis.rotation.x = -Math.PI / 2; lis.receiveShadow = true; contenu.add(lis);
    { const t = tache(3.2, 0.25); t.position.set(0, 0.045, 1.3); contenu.add(t); }
    const obj = OBJETS[s.id] ? OBJETS[s.id]() : new THREE.Group(); obj.position.z = 1.4; ombre(obj); contenu.add(obj);
    // portant en laiton
    const rail = new THREE.Group(); rail.position.set(0, Y_RAIL, -0.4); contenu.add(rail);
    const barre = mesh(new THREE.CylinderGeometry(0.035, 0.035, RAIL + 0.6, 16), MAT.laiton); barre.rotation.z = Math.PI / 2; rail.add(barre);
    [-1, 1].forEach(k => {
      rail.add(mesh(new THREE.CylinderGeometry(0.03, 0.03, Y_RAIL, 10), MAT.laiton, k * (RAIL / 2 + 0.3), -Y_RAIL / 2, 0));
      rail.add(mesh(new THREE.SphereGeometry(0.07, 12, 12), MAT.laiton, k * (RAIL / 2 + 0.3), 0, 0));
      rail.add(mesh(new THREE.CylinderGeometry(0.22, 0.26, 0.05, 24), MAT.laiton, k * (RAIL / 2 + 0.3), -Y_RAIL + 0.03, 0));
    });
    ombre(rail);
    // nom de la salle, flottant
    const [cn, xn] = toile(640, 230);
    dessineNomSalle(s, xn, false);
    const texNom = texture(cn);
    const nom = new THREE.Sprite(new THREE.SpriteMaterial({map: texNom, transparent: true, depthWrite: false}));
    nom.scale.set(4.4, 4.4 * 230 / 640, 1); nom.position.set(0, Y_RAIL + 1.45, -0.4); contenu.add(nom);
    // les cadres
    const cartes = [], cibles = [];
    const items = s.items.length ? s.items : [null];
    items.forEach((it, k) => {
      const c = new THREE.Group();
      c.add(mesh(new THREE.CylinderGeometry(0.006, 0.006, 0.28, 4), MAT.laiton, 0, -0.14, 0));
      c.add(tourne(mesh(new THREE.TorusGeometry(0.08, 0.012, 6, 16, Math.PI * 1.4), MAT.laiton, 0, -0.02, 0), "z", -0.4));
      const corps = new THREE.Group(); corps.position.y = -1.1; c.add(corps);
      const lisere = mesh(geoLisere, new THREE.MeshBasicMaterial({color: C.or, transparent: true, opacity: 0, toneMapped: false}), 0, 0, -0.034);
      corps.add(lisere);
      const cadre = mesh(geoCadre, MAT.bois); cadre.castShadow = true; corps.add(cadre);
      const matPhoto = M(C.sable, {roughness: 0.55});
      const ph = mesh(geoPhoto, matPhoto, 0, 0.2, 0.032); corps.add(ph);
      const [cp, xp] = toile(540, 168);
      let texPlaque = null;
      if (it) {
        photo(it.photo, matPhoto, 1);
        plaque(it, xp);
      } else {
        xp.fillStyle = C.creme; xp.fillRect(0, 0, 540, 168);
        xp.fillStyle = C.bronze; xp.font = '600 44px Caveat, cursive'; xp.textAlign = 'center';
        xp.fillText('bientôt des prestataires ici', 270, 98);
      }
      texPlaque = texture(cp);
      const pl = mesh(geoPlaque, M('#FFFFFF', {map: texPlaque, metalness: 0.35, roughness: 0.42}), 0, -0.6, 0.032); corps.add(pl);
      const carte = {it, groupe: c, corps, lisere, h: 0, k, x0: (k - (items.length - 1) / 2) * ESP, xp, texPlaque, station: i};
      [cadre, ph, pl].forEach(m => { m.userData.carte = carte; cibles.push(m); });
      if (it) it._carte = carte;
      rail.add(c); cartes.push(carte);
    });
    const zone = mesh(new THREE.CylinderGeometry(3.6, 3.6, 6, 16), new THREE.MeshBasicMaterial({visible: false}), 0, 3, 0.5);
    zone.userData.salle = i; g.add(zone); zones.push(zone);
    const carrousel = items.length * ESP > RAIL + 0.01;
    stations.push({s, g, contenu, rail, cartes, cibles, nom, xn, texNom, off: 0, offCible: 0, carrousel, a,
      revele: REDUIT ? 1 : 0, debut: Infinity});
    contenu.visible = !!REDUIT;
    contenu.position.y = REDUIT ? 0 : -6;
    placeCartes(stations[i]);
  });
  function placeCartes(st) {
    const n = st.cartes.length, L = n * ESP;
    st.cartes.forEach(c => {
      let x = c.x0;
      if (st.carrousel) x = (((c.k * ESP + st.off) % L) + L) % L - L / 2 + ESP / 2;
      c.groupe.position.x = x;
      const bord = Math.max(0, Math.abs(x) - (RAIL / 2 - 0.6));
      c.groupe.visible = Math.abs(x) < RAIL / 2 + 0.2;
      c.groupe.scale.setScalar(Math.max(0.01, 1 - bord * 0.7));
    });
  }

  /* ================================================================== caméra */
  const vue = {cible: V(), az: 0, pol: 1, dist: 30};        // vue de base (animée entre deux vues)
  const user = {az: 0, pol: 0, zoom: 1}, userC = {az: 0, pol: 0, zoom: 1};
  const par = {x: 0, y: 0}, parC = {x: 0, y: 0};
  let lim = {az: 0.6, pol: [0.5, 1.2]}, tween = null, vueCible = null;
  const ease = t => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
  const ecartAz = (a, b) => ((((b - a + Math.PI) % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI)) - Math.PI;
  const hfov = () => 2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(camera.fov) / 2) * camera.aspect);
  const distPour = largeur => largeur / 2 / Math.tan(hfov() / 2);

  function vuePatio() {
    const portrait = camera.aspect < 1;
    return {cible: V(0, 1.2, portrait ? 0 : -1), az: Math.PI / 2, pol: portrait ? 0.62 : 0.86,
      dist: Math.min(70, Math.max(30, distPour(34) * 0.92)), lim: {az: 0.9, pol: [0.35, 1.15]}};
  }
  function vueIntro() { const p = vuePatio(); return {...p, az: Math.PI / 2 + 0.55, pol: p.pol - 0.12, dist: p.dist * 1.25}; }
  function vueSalle(i) {
    const st = stations[i];
    const cible = st.g.localToWorld(V(0, 3.0, -0.2));
    const portrait = camera.aspect < 1;
    return {cible, az: st.a + Math.PI, pol: portrait ? 1.22 : 1.4, dist: Math.min(9.5, Math.max(7.4, distPour(9.2))),
      lim: {az: 0.45, pol: [1.05, 1.52]}};
  }
  function vueCarte(c) {
    const st = stations[c.station];
    const x = st.carrousel ? 0 : c.x0;
    const cible = st.g.localToWorld(V(x, Y_RAIL - 1.1, -0.1));
    const az = st.a + Math.PI;
    if (estMobile()) cible.y -= 1.6;
    else cible.add(V(Math.sin(az), 0, -Math.cos(az)).multiplyScalar(1.35));   // le cadre à gauche, l'étiquette à droite
    return {cible, az, pol: 1.5, dist: Math.max(4.6, distPour(estMobile() ? 2.6 : 6.4)), lim: {az: 0.25, pol: [1.35, 1.56]}};
  }
  function vers(v, {instant = false, duree = 1200} = {}) {
    vueCible = v; lim = v.lim;
    userC.az = 0; userC.pol = 0; userC.zoom = 1;
    if (instant || REDUIT) {
      vue.cible.copy(v.cible); vue.az = v.az; vue.pol = v.pol; vue.dist = v.dist; tween = null;
      Object.assign(user, userC);
    } else {
      tween = {de: {cible: vue.cible.clone(), az: vue.az, pol: vue.pol, dist: vue.dist}, a: v, t0: performance.now(), duree};
    }
    demande();
  }
  function majCamera(now, dts) {
    let bouge = false;
    if (tween) {
      const k = Math.min(1, (now - tween.t0) / tween.duree), e = ease(k), d = tween.de, a = tween.a;
      vue.cible.copy(d.cible).lerp(a.cible, e);
      vue.az = d.az + ecartAz(d.az, a.az) * e;
      vue.pol = d.pol + (a.pol - d.pol) * e;
      vue.dist = d.dist + (a.dist - d.dist) * e;
      if (k >= 1) tween = null;
      bouge = true;
    }
    if (mode === 'intro' && !REDUIT && !tween) { vue.az += dts * 0.045; bouge = true; }
    const f = REDUIT ? 1 : 1 - Math.exp(-dts * 9);
    for (const k of ['az', 'pol', 'zoom']) {
      user[k] += (userC[k] - user[k]) * f;
      if (Math.abs(userC[k] - user[k]) > 1e-4) bouge = true;
    }
    for (const k of ['x', 'y']) {
      par[k] += (parC[k] - par[k]) * (REDUIT ? 1 : 1 - Math.exp(-dts * 4));
      if (Math.abs(parC[k] - par[k]) > 1e-4) bouge = true;
    }
    const az = vue.az + user.az + par.x * 0.035;
    const pol = THREE.MathUtils.clamp(vue.pol + user.pol - par.y * 0.02, 0.2, 1.56);
    const dist = vue.dist * user.zoom;
    camera.position.set(vue.cible.x + dist * Math.sin(pol) * Math.cos(az), vue.cible.y + dist * Math.cos(pol),
      vue.cible.z + dist * Math.sin(pol) * Math.sin(az));
    camera.lookAt(vue.cible);
    return bouge;
  }

  /* ================================================================== navigation */
  let mode = 'intro', salle = -1, carteSel = null, entre = false, survol = null, survolSalle = -1;
  const astuce = $('#vzAstuce'), titre = $('#vzTitre');
  function montreAstuce(t) {
    astuce.textContent = t;
    astuce.classList.toggle('vz-cache', !t);
    astuce.classList.toggle('vz-astuce-haut', mode === 'patio');     // le patio : l'entrée occupe le bas
  }
  function montreTitre(i) {
    titre.classList.add('vz-cache');
    clearTimeout(titre._t);
    if (i < 0) return;
    titre._t = setTimeout(() => { $('#vzTiSur').textContent = SALLES[i].sur; $('#vzTiH').textContent = SALLES[i].nom; titre.classList.remove('vz-cache'); }, REDUIT ? 0 : 350);
  }
  function entrer() {
    if (entre) return;
    entre = true;
    const hero = $('#vzHero');
    hero.classList.add('vz-cache'); hero.setAttribute('aria-hidden', 'true'); $('#vzEntrer').tabIndex = -1;
    const t0 = performance.now();
    stations.forEach((st, k) => { st.debut = t0 + 250 + k * 160; st.contenu.visible = true; });   // en cascade
    if (REDUIT) stations.forEach(st => { st.revele = 1; st.contenu.position.y = 0; });
  }
  function allerPatio() {
    entrer();
    fermeTag(false);
    mode = 'patio'; salle = -1; carteSel = null;
    vers(vuePatio()); montreTitre(-1); majNav(-1);
    montreAstuce('glisse pour tourner · double-clic sur une salle pour y entrer');
    annonce('Le patio : six salles autour de l’arbre.');
  }
  function allerSalle(i, garderTag = false) {
    entrer();
    if (tagIt && !garderTag) fermeTag(false);
    mode = 'salle'; salle = i; carteSel = null;
    vers(vueSalle(i)); montreTitre(i); majNav(i);
    const s = SALLES[i], n = s.items.length;
    montreAstuce(n ? 'glisse pour tourner · clique un portant' : 'bientôt des prestataires ici');
    annonce(`${s.nom}, ${s.sur} : ${n} prestataire${n > 1 ? 's' : ''}, ${s.libres} libre${s.libres > 1 ? 's' : ''}. ${n ? 'Entrée pour ouvrir le premier portant.' : ''}`);
  }
  $('#vzEntrer').addEventListener('click', allerPatio);

  /* ================================================================== jour / nuit */
  let nuit = 0, nuitC = 0, nuitDessinee = false;
  const bMoment = $('#vzMoment');
  bMoment.addEventListener('click', () => {
    nuitC = nuitC ? 0 : 1;
    document.body.classList.toggle('vz-nuit', !!nuitC);
    bMoment.textContent = nuitC ? '☀' : '☾';
    bMoment.setAttribute('aria-pressed', String(!!nuitC));
    bMoment.setAttribute('aria-label', nuitC ? 'Revenir au jour' : 'Passer en mode nuit');
    bMoment.title = nuitC ? 'Mode jour' : 'Mode nuit';
    toast(nuitC ? '☾ La soirée commence : on allume les guirlandes.' : '☀ Retour à la lumière du jour.');
    demande();
  });
  const cSolJ = new THREE.Color('#FFE6C4'), cSolN = new THREE.Color(C.or), cHemiJ = new THREE.Color('#FFF6EA'), cHemiN = new THREE.Color(C.bronze);
  function appliqueNuit(t) {
    soleil.intensity = 2.3 - 2.05 * t; soleil.color.copy(cSolJ).lerp(cSolN, t);
    hemi.intensity = 0.9 - 0.72 * t; hemi.color.copy(cHemiJ).lerp(cHemiN, t);
    scene.environmentIntensity = 0.55 - 0.42 * t;
    scene.background.copy(FOND_J).lerp(FOND_N, t); scene.fog.color.copy(scene.background);
    MAT.dehors.color.set(C.ivoire).lerp(FOND_N, t * 0.8);
    fenetres.emissiveIntensity = 1.7 * t;
    guirlande.ampoules.material.emissiveIntensity = 2.4 * t;
    guirlande.halos.visible = t > 0.01; guirlande.halos.material.opacity = t * 0.85;
    lampesNuit.forEach(l => {
      if (l.isPointLight) l.intensity = t * l.userData.max;
      else if (l.isMesh) l.visible = t > 0.3;
      else if (l.emissiveIntensity !== undefined) l.emissiveIntensity = 0.3 + t * 2.2;
    });
    const n = t > 0.5;
    if (n !== nuitDessinee) {
      nuitDessinee = n;
      stations.forEach(st => { dessineNomSalle(st.s, st.xn, n); st.texNom.needsUpdate = true; });
    }
  }

  /* ================================================================== portants : étiquette, statuts */
  function centrer(c) {
    const st = stations[c.station];
    if (st.carrousel) st.offCible = st.off - c.groupe.position.x;
  }
  const api = {
    ouvre(it) {
      if (salle !== it.salle || mode === 'patio' || mode === 'intro') allerSalle(it.salle, true);
      const c = it._carte;
      if (!c) return;
      mode = 'zoom'; carteSel = c; centrer(c);
      vers(vueCarte(c), {duree: 900});
      montreTitre(-1); montreAstuce('');
    },
    ferme(revenir) {
      carteSel = null;
      if (revenir && mode === 'zoom') { mode = 'salle'; vers(vueSalle(salle), {duree: 900}); montreTitre(salle); montreAstuce('glisse pour tourner · clique un portant'); }
      demande();
    },
    aller(i) {
      if (i < 0) allerPatio();
      else if (i === salle && mode === 'salle' && SALLES[i].items.length) ouvreTag(SALLES[i].items[0]);   // Entrée : ouvrir
      else allerSalle(i);
    },
    echap() { if (mode === 'salle') allerPatio(); },
    touche(e) {
      if (mode !== 'salle') return;
      const st = stations[salle];
      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        e.preventDefault();
        const d = e.key === 'ArrowLeft' ? 1 : -1;
        if (st.carrousel) { st.offCible += d * ESP; demande(); }
      }
    },
    majStatut(it) {
      const c = it._carte;
      if (c) { plaque(it, c.xp); c.texPlaque.needsUpdate = true; }
      demande();
    },
    majSalles() {
      SALLES.forEach((s, i) => {
        s.libres = s.items.filter(it => it.statut === 'libre').length;
        dessineNomSalle(s, stations[i].xn, nuitDessinee); stations[i].texNom.needsUpdate = true;
      });
      demande();
    },
  };

  /* ================================================================== pointeur, molette, clavier */
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
  function vise(e, objets) {
    const r = canvas.getBoundingClientRect();
    ndc.set((e.clientX - r.left) / r.width * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, camera);
    return ray.intersectObjects(objets, false)[0] || null;
  }
  const ciblesSalle = () => (salle >= 0 ? stations[salle].cibles.filter(m => m.userData.carte.it && m.parent.parent.visible) : []);
  let appui = null;
  canvas.addEventListener('pointerdown', e => {
    if (e.button !== 0) return;
    const h = (mode === 'salle' || mode === 'zoom') ? vise(e, ciblesSalle()) : null;
    appui = {x: e.clientX, y: e.clientY, az: userC.az, pol: userC.pol, bouge: false, surCarte: !!h,
      off: salle >= 0 ? stations[salle].offCible : 0};
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener('pointermove', e => {
    if (!REDUIT && e.pointerType === 'mouse') { parC.x = (e.clientX / innerWidth - 0.5) * 2; parC.y = (e.clientY / innerHeight - 0.5) * 2; }
    if (appui) {
      const dx = e.clientX - appui.x, dy = e.clientY - appui.y;
      if (!appui.bouge && Math.hypot(dx, dy) > 6) { appui.bouge = true; montreAstuce(''); }
      if (appui.bouge && mode !== 'intro') {
        const st = salle >= 0 ? stations[salle] : null;
        if (appui.surCarte && st && st.carrousel && mode === 'salle') st.offCible = appui.off + dx / innerWidth * 9;
        else {
          userC.az = THREE.MathUtils.clamp(appui.az + dx * 0.005, -lim.az, lim.az);
          const base = vueCible ? vueCible.pol : vue.pol;
          userC.pol = THREE.MathUtils.clamp(base + appui.pol - dy * 0.004, lim.pol[0], lim.pol[1]) - base;
        }
      }
      demande();
      return;
    }
    let h = null, z = -1;
    if (mode === 'salle' || mode === 'zoom') h = vise(e, ciblesSalle());
    if (!h && mode !== 'intro') { const hz = vise(e, zones); z = hz ? hz.object.userData.salle : -1; }
    const c = h ? h.object.userData.carte : null;
    if (c !== survol || z !== survolSalle) { survol = c; survolSalle = z; }
    canvas.style.cursor = c || (mode === 'patio' && z >= 0) ? 'pointer' : (mode === 'intro' ? 'default' : 'grab');
    demande();
  });
  canvas.addEventListener('pointerleave', () => { parC.x = parC.y = 0; survol = null; survolSalle = -1; demande(); });
  canvas.addEventListener('pointerup', e => {
    const a = appui; appui = null;
    if (!a || a.bouge) {
      if (a && a.surCarte && salle >= 0 && stations[salle].carrousel) {
        const st = stations[salle]; st.offCible = Math.round(st.offCible / ESP) * ESP; demande();
      }
      return;
    }
    if (mode === 'intro') return;
    if (mode === 'patio') { const hz = vise(e, zones); if (hz) allerSalle(hz.object.userData.salle); return; }
    const h = vise(e, ciblesSalle());
    if (h) ouvreTag(h.object.userData.carte.it, {focus: false});
    else if (mode === 'zoom') fermeTag();
  });
  canvas.addEventListener('dblclick', e => {                       // double-clic sur une salle : on y entre
    if (mode === 'intro') return;
    const hz = vise(e, zones);
    if (hz && hz.object.userData.salle !== salle) allerSalle(hz.object.userData.salle);
  });
  canvas.addEventListener('wheel', e => {
    if (mode === 'intro') return;
    e.preventDefault();
    userC.zoom = THREE.MathUtils.clamp(userC.zoom * (e.deltaY > 0 ? 1.08 : 1 / 1.08), 0.7, 1.3);
    demande();
  }, {passive: false});
  addEventListener('resize', () => {
    camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix();
    renderer.setSize(innerWidth, innerHeight, false);
    const v = mode === 'intro' ? vueIntro() : mode === 'patio' ? vuePatio() : mode === 'salle' ? vueSalle(salle) : carteSel ? vueCarte(carteSel) : null;
    if (v) vers(v, {instant: true});
    demande();
  });

  /* ================================================================== boucle : rendu à la demande */
  let raf = 0, avant = performance.now();
  function demande() { if (!raf && !document.hidden) raf = requestAnimationFrame(image); }
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) { cancelAnimationFrame(raf); raf = 0; } else { avant = performance.now(); demande(); }
  });
  function image(now) {
    raf = 0;
    const dts = Math.min((now - avant) / 1000, 0.05); avant = now;
    let bouge = majCamera(now, dts);
    // la nuit tombe (ou se lève)
    const fn = REDUIT ? 1 : 1 - Math.exp(-dts * 3);
    if (Math.abs(nuitC - nuit) > 0.002) { nuit += (nuitC - nuit) * fn; bouge = true; } else nuit = nuitC;
    appliqueNuit(nuit);
    // salles : cascade, portants, survol
    const fk = REDUIT ? 1 : 1 - Math.exp(-dts * 10);
    stations.forEach((st, i) => {
      if (st.revele < 1 && now >= st.debut) {
        st.revele = Math.min(1, (now - st.debut) / 900);
        const e = 1 - Math.pow(1 - st.revele, 3);
        st.contenu.position.y = -6 * (1 - e); bouge = true;
      } else if (st.revele < 1 && st.debut < Infinity) bouge = true;
      if (Math.abs(st.offCible - st.off) > 1e-3) { st.off += (st.offCible - st.off) * (REDUIT ? 1 : 1 - Math.exp(-dts * 7)); bouge = true; }
      else st.off = st.offCible;
      placeCartes(st);
      st.cartes.forEach(c => {
        const cible = c === carteSel ? 1 : c === survol ? 0.8 : 0;
        if (Math.abs(cible - c.h) > 1e-3) { c.h += (cible - c.h) * fk; bouge = true; } else c.h = cible;
        c.corps.position.z = c.h * 0.28; c.corps.position.y = -1.1 + c.h * 0.09;   // se soulève un peu
        c.lisere.material.opacity = c.h;                                              // liseré or
      });
      const op = (mode === 'salle' || mode === 'zoom') && i === salle ? 0 : 1;   // dans la salle : le titre HTML prend le relais
      if (Math.abs(st.nom.material.opacity - op) > 1e-3) { st.nom.material.opacity += (op - st.nom.material.opacity) * fk; bouge = true; }
      else st.nom.material.opacity = op;
      const s = mode === 'patio' && survolSalle === i ? 1.035 : 1;
      if (Math.abs(st.g.scale.x - s) > 1e-3) { st.g.scale.setScalar(st.g.scale.x + (s - st.g.scale.x) * fk); bouge = true; }
    });
    renderer.render(scene, camera);
    if (bouge) demande();
  }

  // démarrage : polices prêtes (étiquettes nettes), puis on retire le rideau
  vers(vueIntro(), {instant: true});
  appliqueNuit(0);
  const polices = Promise.all(["italic 400 64px 'Bodoni Moda'", "600 32px 'Bodoni Moda'", '600 32px Caveat', '600 20px Manrope']
    .map(f => document.fonts.load(f).catch(() => null)));
  Promise.race([polices, new Promise(r => setTimeout(r, 2500))]).then(() => {
    stations.forEach(st => {
      dessineNomSalle(st.s, st.xn, false); st.texNom.needsUpdate = true;
      st.cartes.forEach(c => { if (c.it) { plaque(c.it, c.xp); c.texPlaque.needsUpdate = true; } });
    });
    demande();
    requestAnimationFrame(() => {
      const ch = $('#vzCharge');
      if (ch) { ch.style.opacity = 0; setTimeout(() => ch.remove(), REDUIT ? 0 : 800); }
    });
  });
  return api;
}
