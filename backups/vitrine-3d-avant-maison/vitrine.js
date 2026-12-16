/* =====================================================================
   Évenza · vitrine 3D des prestataires (prestataires/vitrine.html)
   Reprise de la maquette « maquette-vitrine.html » : les données en dur sont remplacées par le JSON
   de vitrine/donnees/?evenement=PK ; la sélection est envoyée à vitrine/envoyer/ (POST JSON + CSRF).
   - Three.js r170 (fichier local, importmap « three ») chargé seulement si WebGL est disponible ;
     sinon la vue Liste s'ouvre directement (elle n'utilise pas WebGL).
   - Clavier : ← → (prestataire), Échap (fermer), 1 à 6 (salle). prefers-reduced-motion respecté.
   - L'animation s'arrête quand l'onglet est caché ou en mode Liste.
   - Ma sélection est gardée en sessionStorage, une par événement.
   ===================================================================== */
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const cssUrl = u => `url("${String(u).replace(/["\\\n]/g, '')}")`;
const dt = n => Math.round(n).toLocaleString('fr-FR') + ' DT';
const toast = t => { const e = $('#vzToast'); e.innerHTML = t; e.classList.add('vz-on'); clearTimeout(e._t); e._t = setTimeout(() => e.classList.remove('vz-on'), 3200); };
const reduit = matchMedia('(prefers-reduced-motion: reduce)').matches;
const CFG = $('#vzConfig').dataset;
const CSRF = $('#vzConfig [name=csrfmiddlewaretoken]').value;
const EVTS = JSON.parse($('#vz-evenements').textContent);

/* ================= ÉTAT ================= */
let SERVICES = [], evt = null, svc = null, sel = null, page = 0, enListe = false, peutEnvoyer = CFG.peutEnvoyer === '1';
const F = {ville: 'Toutes', budget: Infinity, note: 0, libre: false};
let selection = [];
const comparer = [];
const STATUT = {libre: ['Libre', '#5E7A5A'], option: ['En option', '#C5A880'], complet: ['Complet', '#B5533C']};
const unite = it => it.unite === 'PAR_PERSONNE' ? ' / pers.' : it.unite === 'PAR_AGENT' ? ' / agent' : '';
const forfait = it => it.unite === 'FORFAIT';
const prixBase = it => it.formules[0].prix * (forfait(it) ? 1 : it.quantite);
const noteTxt = it => it.note == null ? 'Nouveau' : '★ ' + String(it.note).replace('.', ',');
const correspond = it => (F.ville === 'Toutes' || it.ville === F.ville) && prixBase(it) <= F.budget
  && (F.note === 0 || (it.note ?? 0) >= F.note) && (!F.libre || it.statut === 'libre');
const meilleur = s => s.items.find(i => i.meilleur) || null;
const titreSvc = s => s.titre;
const trouver = (type, id) => { const s = SERVICES.find(x => x.type === type); return s ? s.items.find(i => i.id === id) : null; };

/* ================= 3D (chargé seulement avec WebGL) ================= */
let THREE = null, G = null;   // G : tout ce qui concerne la scène
function webglDispo() {
  try { const c = document.createElement('canvas'); return !!(window.WebGLRenderingContext && (c.getContext('webgl2') || c.getContext('webgl'))); }
  catch (e) { return false; }
}

function initScene() {
  const canvas = $('#vzScene');
  const renderer = new THREE.WebGLRenderer({canvas, antialias: true});
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); renderer.setSize(innerWidth, innerHeight);
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.outputColorSpace = THREE.SRGBColorSpace;
  const scene = new THREE.Scene(); const FOND_J = new THREE.Color('#EADBC9'), FOND_S = new THREE.Color('#4E3F35'); scene.background = FOND_J.clone();
  const camera = new THREE.PerspectiveCamera(34, innerWidth / innerHeight, .1, 100);
  const hemi = new THREE.HemisphereLight('#FFF6EA', '#D9C2A8', 1.4); scene.add(hemi);
  const soleil = new THREE.DirectionalLight('#FFE2B8', 2.6); soleil.position.set(-6, 10, 8); soleil.castShadow = true; soleil.shadow.mapSize.set(2048, 2048);
  Object.assign(soleil.shadow.camera, {left: -8, right: 8, top: 8, bottom: -4, near: 1, far: 30}); soleil.shadow.bias = -.0005; scene.add(soleil);
  const M = (c, o = {}) => new THREE.MeshStandardMaterial({color: c, roughness: .85, ...o});
  const matOr = M('#C5A880', {metalness: .85, roughness: .3}), matBlanc = M('#FFFDF8', {roughness: .6}), matArgent = M('#E9E4DC', {metalness: 1, roughness: .18}), matPorc = M('#FBF8F2', {roughness: .35}), matNoir = M('#2c2522', {roughness: .45}), matEncre = M('#38302C', {roughness: .6}), matBois = M('#9A7356', {roughness: .7}), matVert = M('#8C9A6E');
  const lampes = [];
  const flamme = () => { const f = new THREE.Mesh(new THREE.SphereGeometry(.045, 8, 8), new THREE.MeshBasicMaterial({color: '#FFD27A'})); f.scale.y = 1.5; f.visible = false; lampes.push(f); return f; };
  const emissif = (c = '#FFF1D2') => { const m = new THREE.MeshStandardMaterial({color: c, emissive: '#FFC873', emissiveIntensity: .25}); lampes.push(m); return m; };

  /* --- la pièce --- */
  const fond = new THREE.Mesh(new THREE.PlaneGeometry(40, 20), M('#E9D9C6')); fond.position.set(0, 6, -3.2); fond.receiveShadow = true; scene.add(fond);
  const solP = new THREE.Mesh(new THREE.PlaneGeometry(40, 30), M('#E6D3BE')); solP.rotation.x = -Math.PI / 2; solP.receiveShadow = true; scene.add(solP);
  const s = new THREE.Shape(); s.moveTo(-3.6, 0); s.lineTo(-3.6, 5); s.absarc(0, 5, 3.6, Math.PI, 0, true); s.lineTo(3.6, 0); s.lineTo(-3.6, 0);
  const matNiche = M('#E2CDB6'); const niche = new THREE.Mesh(new THREE.ShapeGeometry(s, 32), matNiche); niche.position.set(0, 0, -3.18); niche.receiveShadow = true; scene.add(niche);
  const bord = new THREE.Mesh(new THREE.TorusGeometry(3.6, .06, 8, 60, Math.PI), matOr); bord.position.set(0, 5, -3.15); scene.add(bord);
  [-3.6, 3.6].forEach(x => { const p = new THREE.Mesh(new THREE.BoxGeometry(.12, 5, .12), matOr); p.position.set(x, 2.5, -3.15); scene.add(p); });
  [-7.2, 7.2].forEach(x => { const c = new THREE.Mesh(new THREE.CylinderGeometry(.35, .4, 9, 24), M('#EFE3D4')); c.position.set(x, 4.5, -1.8); c.castShadow = true; scene.add(c); });
  [[9, .7, 4.2, '#D9BEA4'], [6.6, 1.4, 2.8, '#DFC6AE'], [4.2, 2.1, 1.4, '#E5CFB9']].forEach(([w, h, d, c]) => { const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), M(c, {roughness: .95})); m.position.set(0, h / 2, -3 + d / 2); m.castShadow = true; m.receiveShadow = true; scene.add(m); });
  const chemin = new THREE.Mesh(new THREE.BoxGeometry(8.6, .02, .7), M('#F4ECE0')); chemin.position.set(0, .71, 1.0); scene.add(chemin);
  [-4.2, 4.2].forEach(x => {
    const pied = new THREE.Mesh(new THREE.CylinderGeometry(.05, .12, .9, 16), matOr); pied.position.set(x, 1.15, .4); scene.add(pied);
    const b = new THREE.Mesh(new THREE.CylinderGeometry(.06, .06, .4, 12), matBlanc); b.position.set(x, 1.8, .4); scene.add(b); const f = flamme(); f.position.set(x, 2.06, .4); scene.add(f);
    const pl = new THREE.PointLight('#FFB45E', 0, 5); pl.position.set(x, 2.2, .7); scene.add(pl); lampes.push(pl);
  });
  const guirl = new THREE.Group(); for (let i = 0; i < 15; i++) { const b = new THREE.Mesh(new THREE.SphereGeometry(.09, 12, 12), emissif()); b.position.set(-5.6 + i * .8, 6.4 - Math.sin(i / 14 * Math.PI) * .9, -1.6); guirl.add(b); } scene.add(guirl);
  const lampesBase = lampes.length;

  /* ================= OBJETS SIGNATURE ================= */
  function assiette(r = .55) { const g = new THREE.Group(); const a = new THREE.Mesh(new THREE.CylinderGeometry(r, r * .7, .06, 48), matPorc); a.position.y = .03; g.add(a);
    const l = new THREE.Mesh(new THREE.TorusGeometry(r * .97, .012, 6, 48), matOr); l.rotation.x = Math.PI / 2; l.position.y = .065; g.add(l); return g; }
  const add = (g, geo, mat, x = 0, y = 0, z = 0, rx = 0, ry = 0, rz = 0) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); m.rotation.set(rx, ry, rz); g.add(m); return m; };
  const C = (rt, rb, h, n = 32) => new THREE.CylinderGeometry(rt, rb, h, n), S = (r, n = 16) => new THREE.SphereGeometry(r, n, n), B = (x, y, z) => new THREE.BoxGeometry(x, y, z);
  const O = {
    /* traiteur */
    piece() { const g = new THREE.Group(); g.add(assiette(.62)); [[.5, .32], [.37, .3], [.25, .28]].reduce((y, [r, h]) => { add(g, C(r, r, h, 48), matBlanc, 0, y + h / 2); add(g, new THREE.TorusGeometry(r, .018, 8, 48), matOr, 0, y + .04, 0, Math.PI / 2);
      for (let i = 0; i < 10; i++) { const a = i / 10 * Math.PI * 2; add(g, S(.028, 8), matPorc, Math.cos(a) * r, y + h - .01, Math.sin(a) * r); } return y + h; }, .06);
      for (let i = 0; i < 9; i++) add(g, S(.06, 10), M(['#F3D9D0', '#FFFDF8', '#E9C3B4'][i % 3]), (Math.random() - .5) * .25, 1.0 + Math.random() * .08, (Math.random() - .5) * .25); return g; },
    couscous() { const g = new THREE.Group(); add(g, C(.7, .45, .16, 48), M('#B8785A', {roughness: .7}), 0, .08); add(g, new THREE.TorusGeometry(.69, .03, 8, 48), M('#9E6448'), 0, .16, 0, Math.PI / 2);
      const sem = add(g, new THREE.SphereGeometry(.6, 40, 20, 0, Math.PI * 2, 0, Math.PI / 2), M('#E8C987', {roughness: 1}), 0, .13); sem.scale.y = .55;
      const leg = [['#E07B3A', .09], ['#8FA06A', .08], ['#F2D16B', .07], ['#C9563C', .06]]; for (let i = 0; i < 14; i++) { const [c, r] = leg[i % 4]; const a = i / 14 * Math.PI * 2, d = .18 + Math.random() * .25; add(g, i % 4 === 0 ? C(r * .6, r * .4, .22, 10) : S(r, 10), M(c, {roughness: .6}), Math.cos(a) * d, .15 + Math.sqrt(Math.max(0, .36 - d * d)) * .55, Math.sin(a) * d, Math.random(), Math.random(), Math.random()); }
      const p = add(g, S(.16), M('#D8C7B0', {roughness: .5}), 0, .47); p.scale.set(1.8, .45, .7); return g; },
    patisserie() { const g = new THREE.Group(); add(g, C(.72, .72, .04, 48), matOr, 0, .02); add(g, C(.12, .2, .25, 20), matOr, 0, -.1); const cols = ['#C8B06A', '#F1E6D2', '#9DB07A', '#E8C9A8', '#B8865A']; let k = 0;
      [[.55, 14], [.36, 9], [.16, 4]].forEach(([r, n], ri) => { for (let i = 0; i < n; i++) { const a = i / n * Math.PI * 2 + ri * .3; const b = add(g, ri % 2 ? new THREE.OctahedronGeometry(.075) : B(.13, .06, .13), M(cols[k++ % 5], {roughness: .6}), Math.cos(a) * r, .08 + ri * .07, Math.sin(a) * r, 0, a); if (ri % 2) b.scale.y = .6; } });
      add(g, S(.14), matArgent, 0, .38); return g; },
    cloche() { const g = new THREE.Group(); g.add(assiette(.6)); add(g, C(.18, .2, .08, 24), M('#E7D4B8'), 0, .1); add(g, B(.28, .1, .16), M('#8B4A3A', {roughness: .5}), 0, .19, 0, 0, .4);
      for (let i = 0; i < 5; i++) add(g, S(.025, 8), M(['#8FA06A', '#E07B3A'][i % 2]), Math.cos(i) * .3, .08, Math.sin(i) * .3);
      const cl = new THREE.Group(); add(cl, new THREE.SphereGeometry(.48, 40, 20, 0, Math.PI * 2, 0, Math.PI / 2), matArgent); add(cl, S(.06), matOr, 0, .5); cl.position.y = .07; g.add(cl); g.userData.couvercle = cl; return g; },
    macarons() { const g = new THREE.Group(); g.add(assiette(.5)); const cols = ['#F3C9C0', '#C9D9B0', '#F7EBD5', '#E8B9A0', '#D9C2E0', '#F3D9D0']; add(g, new THREE.ConeGeometry(.36, 1.1, 24), M('#F4ECE0'), 0, .62);
      for (let y = 0; y < 10; y++) { const r = .37 * (1 - y / 10) + .04, n = Math.max(4, Math.round(r * 28)); for (let i = 0; i < n; i++) { const a = i / n * Math.PI * 2 + y * .4; const m = add(g, C(.06, .06, .05, 16), M(cols[(i + y) % 6], {roughness: .7}), Math.cos(a) * r, .12 + y * .105, Math.sin(a) * r); m.lookAt(0, m.position.y, 0); m.rotateX(Math.PI / 2); } }
      add(g, S(.06), matOr, 0, 1.2); return g; },
    buffet() { const g = new THREE.Group(); add(g, new THREE.SphereGeometry(.6, 40, 20, 0, Math.PI * 2, Math.PI / 2, Math.PI / 2), M('#FBF8F2', {side: THREE.DoubleSide, roughness: .4}), 0, .6); add(g, C(.15, .25, .08, 24), matPorc, 0, .04);
      const fr = [['#E04B3A', .14], ['#F2A93B', .15], ['#8FA06A', .13], ['#F7D25E', .12], ['#E07B3A', .13]]; for (let i = 0; i < 22; i++) { const [c, r] = fr[i % 5]; const a = Math.random() * Math.PI * 2, d = Math.random() * .4; add(g, S(r, 14), M(c, {roughness: .45}), Math.cos(a) * d, .6 + Math.random() * .25 + (.4 - d) * .3, Math.sin(a) * d); } return g; },
    /* son */
    platine() { const g = new THREE.Group(); add(g, B(1.3, .18, .75), matNoir, 0, .09); [-.32, .32].forEach(x => { add(g, C(.27, .27, .03, 40), M('#1a1513'), x, .2); add(g, C(.08, .08, .035, 24), matOr, x, .215);
      add(g, C(.012, .012, .36, 8), matArgent, x + .2, .24, -.05, Math.PI / 2, 0, .5); }); for (let i = 0; i < 4; i++) add(g, C(.03, .03, .03, 12), matOr, -.05 + i * .035, .2, .28); return g; },
    darbouka() { const g = new THREE.Group(); const pts = []; for (let i = 0; i <= 20; i++) { const t = i / 20; const r = t < .45 ? .13 + .02 : .13 + Math.pow((t - .45) / .55, 1.6) * .32; pts.push(new THREE.Vector2(t < .05 ? .22 : r, t * 1.1)); }
      pts[0] = new THREE.Vector2(.2, 0); g.add(new THREE.Mesh(new THREE.LatheGeometry(pts, 40), M('#B8785A', {roughness: .5, metalness: .2})));
      add(g, C(.46, .46, .02, 40), M('#F2E6D2'), 0, 1.1); add(g, new THREE.TorusGeometry(.46, .025, 8, 40), matOr, 0, 1.1, 0, Math.PI / 2);
      for (let i = 0; i < 8; i++) { const a = i / 8 * Math.PI * 2; add(g, S(.03, 8), matOr, Math.cos(a) * .33, .75, Math.sin(a) * .33); } g.rotation.z = .15; return g; },
    micro() { const g = new THREE.Group(); add(g, C(.25, .3, .05, 32), matNoir, 0, .025); add(g, C(.02, .02, 1.1, 10), matArgent, 0, .58);
      add(g, new THREE.CapsuleGeometry(.12, .2, 8, 16), matArgent, 0, 1.25); add(g, new THREE.TorusGeometry(.14, .015, 8, 30), matOr, 0, 1.25, 0, Math.PI / 2);
      for (let i = -2; i <= 2; i++) add(g, new THREE.TorusGeometry(.125, .004, 4, 24), matNoir, 0, 1.25 + i * .05, 0, Math.PI / 2); return g; },
    enceinte() { const g = new THREE.Group(); add(g, B(.75, 1.25, .6), M('#4a3f38'), 0, .62); [[.92, .13], [.45, .26]].forEach(([y, r]) => { add(g, C(r, r, .04, 32), matNoir, 0, y, .3, Math.PI / 2); add(g, new THREE.TorusGeometry(r, .02, 8, 32), matOr, 0, y, .32); });
      add(g, C(.06, .06, .04, 16), matOr, 0, .45, .33, Math.PI / 2); return g; },
    batterie() { const g = new THREE.Group(); add(g, C(.42, .42, .36, 40), M('#9E3B2F', {roughness: .35}), 0, .5, 0, Math.PI / 2); add(g, C(.43, .43, .01, 40), M('#F4ECE0'), 0, .5, .185, Math.PI / 2);
      [-.14, .14].forEach(x => add(g, new THREE.TorusGeometry(.42, .02, 8, 40), matArgent, 0, .5, x * 1.3));
      add(g, C(.2, .2, .2, 30), M('#9E3B2F', {roughness: .35}), .25, 1.0, 0); add(g, C(.21, .21, .01, 30), M('#F4ECE0'), .25, 1.105, 0);
      add(g, C(.01, .01, .55, 6), matArgent, -.35, .75, .1); add(g, C(.3, .3, .01, 40), matOr, -.35, 1.03, .1, .2);
      [-.08, .08].forEach(x => add(g, C(.012, .008, .5, 6), matBois, .2 + x, 1.15, .25, 1.1, 0, .4)); return g; },
    /* lumière */
    bougies() { const g = new THREE.Group(); add(g, C(.6, .6, .04, 40), matOr, 0, .02); for (let i = 0; i < 9; i++) { const a = i / 9 * Math.PI * 2, r = i % 3 ? .38 : .15, h = .25 + ((i * 37) % 5) * .12; add(g, C(.07, .07, h, 16), matBlanc, Math.cos(a) * r, .04 + h / 2, Math.sin(a) * r);
      const f = flamme(); f.position.set(Math.cos(a) * r, .04 + h + .06, Math.sin(a) * r); g.add(f); } const pl = new THREE.PointLight('#FFB45E', 0, 3); pl.position.y = .9; g.add(pl); lampes.push(pl); return g; },
    lanterne() { const g = new THREE.Group(); add(g, C(.3, .34, .08, 8), matOr, 0, .04); const verre = add(g, C(.26, .26, .7, 8), emissif('#F7E6C4'), 0, .45); verre.material.transparent = true; verre.material.opacity = .85;
      for (let i = 0; i < 8; i++) { const a = i / 8 * Math.PI * 2 + Math.PI / 8; add(g, C(.015, .015, .72, 6), matOr, Math.cos(a) * .27, .45, Math.sin(a) * .27); }
      add(g, new THREE.ConeGeometry(.33, .35, 8), matOr, 0, .98); add(g, new THREE.TorusGeometry(.07, .015, 8, 16), matOr, 0, 1.22); const pl = new THREE.PointLight('#FFB45E', 0, 3); pl.position.y = .45; g.add(pl); lampes.push(pl); return g; },
    lustre() { const g = new THREE.Group(); add(g, C(.02, .02, .35, 6), matOr, 0, 1.25); [[.5, .85], [.32, .6]].forEach(([r, y]) => { add(g, new THREE.TorusGeometry(r, .025, 8, 48), matOr, 0, y, 0, Math.PI / 2);
      const n = Math.round(r * 20); for (let i = 0; i < n; i++) { const a = i / n * Math.PI * 2; add(g, new THREE.OctahedronGeometry(.045), M('#FFFFFF', {metalness: .2, roughness: .05, transparent: true, opacity: .8}), Math.cos(a) * r, y - .1, Math.sin(a) * r);
        add(g, S(.04, 10), emissif(), Math.cos(a) * r, y + .06, Math.sin(a) * r); } }); add(g, S(.1, 16), matOr, 0, 1.05); add(g, new THREE.ConeGeometry(.12, .3, 16), M('#FFFFFF', {transparent: true, opacity: .6, roughness: .05}), 0, .35, 0, Math.PI); return g; },
    projecteur() { const g = new THREE.Group(); [0, 1, 2].forEach(i => { const a = i / 3 * Math.PI * 2; const j = add(g, C(.018, .018, 1.0, 8), matNoir, Math.cos(a) * .22, .45, Math.sin(a) * .22); j.lookAt(0, .95, 0); j.rotateX(Math.PI / 2); });
      add(g, C(.16, .22, .42, 24), matNoir, 0, 1.05, .05, 1.2); add(g, C(.16, .16, .02, 24), emissif('#FFF6E0'), 0, 1.0, .26, 1.2); add(g, new THREE.TorusGeometry(.17, .015, 8, 24), matOr, 0, 1.0, .26, 1.2); return g; },
    /* décor */
    bouquet() { const g = new THREE.Group(); const pts = [[.12, 0], [.2, .15], [.22, .35], [.13, .55], [.15, .62]].map(([r, y]) => new THREE.Vector2(r, y)); add(g, new THREE.LatheGeometry(pts, 30), M('#F4ECE0', {roughness: .3}));
      const cols = ['#FFFDF8', '#F3D9D0', '#E9C3B4', '#F7E6DA', '#D9A98F']; for (let i = 0; i < 22; i++) { const a = Math.random() * Math.PI * 2, d = Math.random() * .38; const f = add(g, S(.09 + Math.random() * .04, 12), M(cols[i % 5], {roughness: .9}), Math.cos(a) * d, .8 + Math.random() * .3 - d * .4, Math.sin(a) * d); f.scale.y = .8; }
      for (let i = 0; i < 12; i++) { const a = Math.random() * Math.PI * 2; add(g, new THREE.IcosahedronGeometry(.07, 0), matVert, Math.cos(a) * .42, .72 + Math.random() * .2, Math.sin(a) * .42); } return g; },
    arche() { const g = new THREE.Group(); add(g, new THREE.TorusGeometry(.75, .03, 10, 48, Math.PI), matOr, 0, .55); [-.75, .75].forEach(x => { add(g, C(.03, .03, .55, 8), matOr, x, .27); add(g, C(.12, .14, .06, 16), matOr, x, .03); });
      const cols = ['#FFFDF8', '#F3D9D0', '#FFF4E6']; for (let i = 0; i < 46; i++) { const t = Math.random() * Math.PI * .95, r = .75 + (Math.random() - .5) * .12; add(g, S(.07 + Math.random() * .03, 10), M(cols[i % 3]), Math.cos(t) * r, .55 + Math.sin(t) * r, (Math.random() - .5) * .12); }
      for (let i = 0; i < 24; i++) { const t = Math.random() * Math.PI; add(g, new THREE.IcosahedronGeometry(.06, 0), matVert, Math.cos(t) * .8, .55 + Math.sin(t) * .8, (Math.random() - .5) * .1); } return g; },
    miroir() { const g = new THREE.Group(); const forme = new THREE.Shape(); forme.moveTo(-.4, 0); forme.lineTo(-.4, .75); forme.absarc(0, .75, .4, Math.PI, 0, true); forme.lineTo(.4, 0); forme.lineTo(-.4, 0);
      add(g, new THREE.ExtrudeGeometry(forme, {depth: .06, bevelEnabled: true, bevelSize: .06, bevelThickness: .03, bevelSegments: 2}), matOr, 0, .12, -.03);
      const v = add(g, new THREE.ShapeGeometry(forme, 24), M('#DCE3E2', {metalness: 1, roughness: .05}), 0, .12, .07); v.scale.set(.88, .94, 1);
      add(g, C(.04, .06, .12, 16), matOr, 0, .06); [-.55, .55].forEach(x => { add(g, C(.03, .08, .6, 16), matOr, x, .3); add(g, C(.04, .04, .18, 12), matBlanc, x, .69); const f = flamme(); f.position.set(x, .82, 0); g.add(f); }); return g; },
    suspension() { const g = new THREE.Group(); add(g, C(.008, .008, .5, 4), matOr, 0, 1.05); add(g, new THREE.TorusGeometry(.4, .015, 8, 40), matOr, 0, .62, 0, Math.PI / 2);
      for (let i = 0; i < 70; i++) { const u = Math.random() * Math.PI * 2, v = Math.acos(2 * Math.random() - 1); const r = .38; add(g, new THREE.IcosahedronGeometry(.07, 0), M(['#8C9A6E', '#7A8A5E', '#9DAA7E'][i % 3]), Math.sin(v) * Math.cos(u) * r, .62 + Math.cos(v) * r, Math.sin(v) * Math.sin(u) * r); }
      for (let i = 0; i < 10; i++) { const u = Math.random() * Math.PI * 2; add(g, S(.06, 10), M(['#FFFDF8', '#F3D9D0'][i % 2]), Math.cos(u) * .4, .62 + (Math.random() - .5) * .5, Math.sin(u) * .4); }
      for (let i = 0; i < 6; i++) { const u = i / 6 * Math.PI * 2; add(g, C(.01, .005, .4, 4), matVert, Math.cos(u) * .25, .15, Math.sin(u) * .25); } return g; },
    vase() { const g = new THREE.Group(); [[.25, .0, '#E9DFD2'], [-.25, .05, '#D9C2A8'], [0, -.25, '#F4ECE0']].forEach(([x, z, c], i) => { const h = [.7, .5, .35][i]; const pts = [[.1, 0], [.16, h * .3], [.15, h * .7], [.06, h * .9], [.08, h]].map(([r, y]) => new THREE.Vector2(r, y));
      add(g, new THREE.LatheGeometry(pts, 24), M(c, {roughness: .9}), x, .04, z); for (let k = 0; k < 3; k++) add(g, C(.006, .006, .35, 4), M('#B8A07E'), x + (k - 1) * .03, .04 + h + .15, z, 0, 0, (k - 1) * .25); });
      add(g, B(1.2, .03, .7), M('#EFE6D8'), 0, .015, -.05); return g; },
    /* photo */
    appareil() { const g = new THREE.Group(); [0, 1, 2].forEach(i => { const a = i / 3 * Math.PI * 2; const j = add(g, C(.015, .015, 1.05, 8), matNoir, Math.cos(a) * .25, .48, Math.sin(a) * .25); j.lookAt(0, 1, 0); j.rotateX(Math.PI / 2); });
      add(g, B(.46, .3, .22), matNoir, 0, 1.15); add(g, B(.12, .07, .1), matNoir, -.12, 1.33); add(g, C(.12, .14, .28, 24), M('#2a2320'), 0, 1.15, .24, Math.PI / 2); add(g, new THREE.TorusGeometry(.13, .012, 8, 24), matOr, 0, 1.15, .38);
      add(g, C(.035, .035, .03, 12), matOr, .14, 1.31); return g; },
    camera() { const g = new THREE.Group(); add(g, B(.6, .42, .3), matNoir, 0, .75); [[-.14, 1.12], [.18, 1.12]].forEach(([x, y]) => { add(g, C(.19, .19, .06, 32), matNoir, x, y, 0, Math.PI / 2); add(g, C(.05, .05, .07, 12), matOr, x, y, 0, Math.PI / 2); });
      add(g, C(.09, .12, .3, 24), M('#2a2320'), .38, .75, 0, 0, 0, Math.PI / 2); add(g, new THREE.TorusGeometry(.1, .012, 8, 20), matOr, .53, .75, 0, 0, Math.PI / 2); add(g, C(.05, .08, .5, 12), matBois, 0, .27); add(g, C(.25, .25, .04, 24), matBois, 0, .02); return g; },
    polaroid() { const g = new THREE.Group(); add(g, B(.7, .5, .45), matBlanc, 0, .3); add(g, B(.7, .1, .45), M('#3d3430'), 0, .6);
      add(g, C(.15, .15, .06, 30), matNoir, 0, .32, .24, Math.PI / 2); add(g, new THREE.TorusGeometry(.15, .015, 8, 30), matOr, 0, .32, .27); add(g, C(.05, .05, .02, 16), M('#2a2320'), 0, .32, .28, Math.PI / 2);
      [['#E05A47', -.27], ['#F2A93B', -.2], ['#8FA06A', -.13], ['#5B8DB8', -.06]].forEach(([c, x]) => add(g, B(.06, .02, .01), M(c), x, .47, .226));
      add(g, B(.36, .02, .42), matBlanc, .05, .02, .38, 0, .2); add(g, B(.28, .021, .28), M('#C9A88A'), .05, .022, .35, 0, .2); return g; },
    objectif() { const g = new THREE.Group(); add(g, C(.26, .28, .75, 40), matNoir, 0, .4); [.1, .32, .55].forEach(y => add(g, new THREE.TorusGeometry(.275, .02, 8, 40), y === .32 ? matOr : M('#555'), 0, y + .05, 0, Math.PI / 2));
      add(g, C(.22, .22, .01, 40), M('#5A6A7A', {metalness: .9, roughness: .05}), 0, .78); add(g, new THREE.TorusGeometry(.23, .015, 8, 40), matOr, 0, .78, 0, Math.PI / 2); return g; },
    /* sécurité */
    bouclier() { const g = new THREE.Group(); const f = new THREE.Shape(); f.moveTo(0, 0); f.quadraticCurveTo(.5, .25, .45, .85); f.lineTo(0, 1); f.lineTo(-.45, .85); f.quadraticCurveTo(-.5, .25, 0, 0);
      add(g, new THREE.ExtrudeGeometry(f, {depth: .08, bevelEnabled: true, bevelSize: .03, bevelThickness: .03, bevelSegments: 3}), matEncre, 0, .15, 0);
      const e = new THREE.Shape(); e.absarc(0, 0, .18, 0, Math.PI * 2); add(g, new THREE.ExtrudeGeometry(e, {depth: .04, bevelEnabled: false}), matOr, 0, .72, .12);
      add(g, C(.25, .3, .08, 32), matOr, 0, .04); return g; },
    barriere() { const g = new THREE.Group(); [-.55, .55].forEach(x => { add(g, C(.2, .22, .05, 32), matOr, x, .025); add(g, C(.035, .035, .9, 16), matOr, x, .47); add(g, S(.07), matOr, x, .95); });
      const pts = []; for (let i = 0; i <= 20; i++) { const t = i / 20; pts.push(new THREE.Vector3(-.55 + t * 1.1, .85 - Math.sin(t * Math.PI) * .22, 0)); }
      add(g, new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 30, .035, 10), M('#8E2F2A', {roughness: .5})); return g; },
    talkie() { const g = new THREE.Group(); add(g, B(.36, .7, .18), matNoir, 0, .4); add(g, C(.03, .04, .5, 10), matNoir, .1, 1.0); add(g, B(.28, .18, .01), M('#8FA06A', {emissive: '#5E7A5A', emissiveIntensity: .3}), 0, .62, .095);
      for (let i = 0; i < 4; i++) add(g, B(.22, .015, .01), M('#555'), 0, .32 + i * .05, .095); add(g, C(.04, .04, .06, 16), matOr, -.1, .78, 0); return g; },
    cle() { const g = new THREE.Group(); add(g, B(1.1, .04, .8), M('#3d3430'), 0, .02); add(g, new THREE.TorusGeometry(.18, .04, 12, 32), matOr, -.15, .3, 0);
      add(g, C(.04, .04, .6, 12), matOr, .25, .3, 0, 0, 0, Math.PI / 2); [.4, .5].forEach(x => add(g, B(.04, .1, .05), matOr, x, .24, 0));
      add(g, B(.36, .22, .02), M('#FFFDF8'), -.15, .06, .25, -Math.PI / 2 + .2); return g; }
  };

  /* --- emplacements sur les marches selon le nombre --- */
  const PLACES = {1: [[0, .7, .9]], 2: [[-1.6, .7, .9], [1.6, .7, .9]], 3: [[-2.2, .7, .9], [0, .7, 1.0], [2.2, .7, .9]], 4: [[-2.0, .7, .9], [2.0, .7, .9], [-1.4, 1.4, -.5], [1.4, 1.4, -.5]], 5: [[-2.2, .7, .9], [0, .7, 1.0], [2.2, .7, .9], [-1.4, 1.4, -.5], [1.4, 1.4, -.5]], 6: [[-2.2, .7, .9], [2.2, .7, .9], [-1.6, 1.4, -.5], [1.6, 1.4, -.5], [-.95, 2.1, -2.0], [.95, 2.1, -2.0]]};
  const ombre = o => { o.traverse(m => { if (m.isMesh) { m.castShadow = true; m.receiveShadow = true; } }); return o; };
  const RISER = {'0.7': 1.215, '1.4': -.185, '2.1': -1.585};

  function carton(it) {
    const c = it._cv || (it._cv = document.createElement('canvas')); c.width = 420; c.height = 200; const x = c.getContext('2d'); const ok = correspond(it), st = it.statut;
    x.clearRect(0, 0, 420, 200); x.fillStyle = ok ? '#FFFDF8' : '#EDE6DC'; x.beginPath(); x.roundRect(4, 4, 412, 192, 14); x.fill(); x.strokeStyle = '#C5A880'; x.lineWidth = 3; x.beginPath(); x.roundRect(12, 12, 396, 176, 10); x.stroke();
    x.globalAlpha = ok ? 1 : .45; x.fillStyle = '#38302C'; x.textAlign = 'center';
    let taille = 38; do { x.font = `400 ${taille}px "Bodoni Moda"`; taille -= 2; } while (x.measureText(it.nom).width > 380 && taille > 18);
    x.fillText(it.nom, 210, 72);
    x.font = '600 22px Manrope'; x.fillStyle = '#A58A68'; x.fillText(`${noteTxt(it)}${it.ville ? ' · ' + it.ville : ''}`, 210, 108);
    x.font = 'italic 400 28px "Bodoni Moda"'; x.fillStyle = '#38302C'; x.fillText('dès ' + dt(it.formules[0].prix) + unite(it), 210, 148);
    const [lab, col] = STATUT[st]; x.font = '700 18px Manrope'; const w = x.measureText(lab).width + 36; x.fillStyle = col; x.beginPath(); x.roundRect(210 - w / 2, 160, w, 28, 14); x.fill(); x.fillStyle = '#fff'; x.fillText(lab, 210, 180);
    if (it.meilleur) { x.fillStyle = '#C5A880'; x.beginPath(); x.roundRect(20, 20, 128, 28, 14); x.fill(); x.fillStyle = '#fff'; x.font = '700 15px Manrope'; x.fillText('★ Mieux noté', 84, 40); }
    x.globalAlpha = 1; if (!it._tex) { it._tex = new THREE.CanvasTexture(c); it._tex.colorSpace = THREE.SRGBColorSpace; it._tex.anisotropy = 8; } else it._tex.needsUpdate = true; return it._tex;
  }

  function vider(objet) {
    scene.remove(objet);
    objet.traverse(m => { if (m.geometry) m.geometry.dispose(); });
  }
  let anciens = [];
  function construire() {
    anciens.forEach(it => { vider(it.sup); vider(it.plaque); it.plaque.material.dispose(); it._tex && it._tex.dispose(); });
    anciens = []; lampes.length = lampesBase;
    SERVICES.forEach(s => s.items.forEach((it, k) => {
      const surPage = Math.min(6, s.items.length - it.page * 6); const P = PLACES[surPage];
      const g = (O[it.objet] || O.piece)(); ombre(g); const sup = new THREE.Group(); const [x, y, z] = P[k % 6]; sup.position.set(x, y - 3, z); sup.add(g); sup.visible = false; scene.add(sup);
      const zone = new THREE.Mesh(C(.8, .8, 1.6, 12), new THREE.MeshBasicMaterial({visible: false})); zone.position.y = .7; zone.userData = {it}; sup.add(zone);
      const plaque = new THREE.Mesh(new THREE.PlaneGeometry(1.15, .55), new THREE.MeshStandardMaterial({map: carton(it), transparent: true, roughness: .8})); plaque.position.set(x, y - .36, RISER[String(y)]); plaque.userData = {it}; plaque.visible = false; scene.add(plaque);
      Object.assign(it, {g, sup, zone, plaque, base: new THREE.Vector3(x, y, z), survol: 0, rot: (Math.random() - .5) * .8, monte: 0, filtre: 1});
      anciens.push(it);
    }));
    appliqueSoir(soir);
  }

  /* --- jour / soir --- */
  const cJ = new THREE.Color('#FFE2B8'), cS = new THREE.Color('#FF9E5E');
  function appliqueSoir(t) {
    soleil.intensity = 2.6 - 1.6 * t; soleil.color.copy(cJ).lerp(cS, t); hemi.intensity = 1.4 - .75 * t; scene.background.copy(FOND_J).lerp(FOND_S, t); renderer.toneMappingExposure = 1.05 - .08 * t;
    lampes.forEach(l => { if (l.isPointLight) l.intensity = t * 9; else if (l.isMesh) l.visible = t > .3; else l.emissiveIntensity = .25 + t * 2.6; });
  }

  /* --- caméra --- */
  const VUE = {pos: new THREE.Vector3(0, 4.6, 10.4), cible: new THREE.Vector3(0, 2.35, -.6)};
  const camPos = VUE.pos.clone(), camCible = VUE.cible.clone(), cPV = new THREE.Vector3(0, 9, 18), cCV = VUE.cible.clone();
  const vueObj = it => { const b = it.base, d = innerWidth > 760 ? 1.6 * 1.15 : 0; return {pos: new THREE.Vector3(b.x + d, b.y + 2.5, b.z + 6.4), cible: new THREE.Vector3(b.x + d, b.y + .75, b.z)}; };
  const va = v => { camPos.copy(v.pos); camCible.copy(v.cible); };

  /* --- interaction --- */
  const ray = new THREE.Raycaster(), sv = new THREE.Vector2(); let survol = null;
  function pick(e) {
    if (!svc) return null;
    sv.set(e.clientX / innerWidth * 2 - 1, -(e.clientY / innerHeight) * 2 + 1); ray.setFromCamera(sv, camera);
    const vis = svc.items.filter(i => i.page === page && i.zone); const h = ray.intersectObjects([...vis.map(i => i.zone), ...vis.map(i => i.plaque)], false)[0]; return h ? h.object.userData.it : null;
  }
  canvas.addEventListener('pointermove', e => {
    const it = pick(e); survol = it; canvas.style.cursor = it ? 'pointer' : 'default';
    const f = $('#vzNomflot'); if (it && it !== sel) { f.innerHTML = `${esc(it.nom)}<small>dès ${dt(it.formules[0].prix)}${unite(it)}</small>`; f.classList.add('vz-on'); } else f.classList.remove('vz-on');
  });
  canvas.addEventListener('pointerleave', () => { survol = null; $('#vzNomflot').classList.remove('vz-on'); });
  canvas.addEventListener('click', e => { const it = pick(e); if (it) ouvrir(it); else if (sel) fermer(); });
  addEventListener('resize', () => { camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); renderer.setSize(innerWidth, innerHeight); });
  let px = 0, py = 0; addEventListener('pointermove', e => { px = e.clientX / innerWidth - .5; py = e.clientY / innerHeight - .5; });

  /* --- boucle (arrêtée si l'onglet est caché ou en mode Liste) --- */
  const horloge = new THREE.Clock(), proj = new THREE.Vector3(), cNiche = new THREE.Color('#E2CDB6');
  let soir = 0, soirC = 0, tourne = false;
  function boucle() {
    if (document.hidden || enListe) { tourne = false; return; }
    const d = Math.min(horloge.getDelta(), .05), t = horloge.elapsedTime, now = performance.now(), k = reduit ? 1 : 1 - Math.pow(.003, d);
    const par = !sel && !reduit ? new THREE.Vector3(px * .8, -py * .4, 0) : new THREE.Vector3();
    cPV.lerp(camPos.clone().add(par), k); cCV.lerp(camCible, k); camera.position.copy(cPV); camera.lookAt(cCV);
    soir += (soirC - soir) * (reduit ? 1 : 1 - Math.pow(.02, d)); appliqueSoir(soir); matNiche.color.lerp(cNiche, reduit ? 1 : .05);
    anciens.forEach(it => {
      if (!it.sup.visible) return;
      const but = it.cibleMonte && now > (it.delai || 0) ? 1 : 0; it.monte += (but - it.monte) * (1 - Math.pow(reduit ? 0 : .0008, d)); if (!it.cibleMonte && it.monte < .01) { it.sup.visible = false; it.plaque.visible = false; return; }
      const ok = correspond(it); it.filtre += ((ok ? 1 : 0) - it.filtre) * (reduit ? 1 : .1); it.plaque.material.opacity = it.monte; it.plaque.position.y = it.base.y - .36 - (1 - it.monte) * .4;
      const c = it === sel ? 1 : (it === survol ? .6 : 0); it.survol += (c - it.survol) * (reduit ? 1 : 1 - Math.pow(.004, d));
      it.sup.position.y = it.base.y - (1 - it.monte) * 2.5 + it.survol * .25 - (1 - it.filtre) * .15; const sc = 1.25 * it.monte * (1 + it.survol * .08) * (.55 + .45 * it.filtre); it.sup.scale.setScalar(Math.max(.001, sc));
      it.g.rotation.y = reduit ? 0 : it.rot + t * .15 * (it === sel ? 1.5 : it.survol) + (1 - it.monte) * 3;
      if (it.g.userData.couvercle) { const cl = it.g.userData.couvercle, o = it === sel ? 1 : it.survol * .35; cl.position.y += ((.07 + o * .9) - cl.position.y) * .1; cl.rotation.z += ((o * .35) - cl.rotation.z) * .1; cl.position.x += ((o * .35) - cl.position.x) * .1; }
    });
    if (survol && survol !== sel) { proj.copy(survol.base); proj.y += 1.7 + survol.survol * .25; proj.project(camera); const f = $('#vzNomflot'); f.style.left = (proj.x * .5 + .5) * innerWidth + 'px'; f.style.top = (-proj.y * .5 + .5) * innerHeight + 'px'; }
    renderer.render(scene, camera); requestAnimationFrame(boucle);
  }
  function demarrer() { if (tourne || document.hidden || enListe) return; tourne = true; horloge.getDelta(); requestAnimationFrame(boucle); }
  document.addEventListener('visibilitychange', demarrer);

  return {
    construire, demarrer, va, VUE, vueObj, majCartons: () => anciens.forEach(it => carton(it)),
    niche: c => cNiche.set(c), soir: v => { soirC = v; }
  };
}

/* ================= SERVICES (barre du bas), ÉTAGÈRES ================= */
function majNav() { $('#vzNav').innerHTML = SERVICES.map((s, i) => `<button type="button" class="${s === svc ? 'vz-on' : ''}" data-s="${s.id}" title="${i + 1}">${esc(s.nom)}<small class="vz-nb"> ${s.items.length}</small></button>`).join(''); }
function nbPages() { return Math.max(1, Math.ceil(svc.items.length / 6)); }
function montrer() {
  SERVICES.forEach(x => x.items.forEach((it, k) => {
    const on = x === svc && it.page === page; it.cibleMonte = on ? 1 : 0;
    if (on && it.sup) { it.sup.visible = true; it.plaque.visible = true; it.delai = performance.now() + (reduit ? 0 : 300 + (k % 6) * 90); }
  }));
  majUi();
}
function majUi() {
  if (!svc) return;
  const n = nbPages(); $('#vzEtagere').style.display = n > 1 && !enListe ? 'flex' : 'none'; $('#vzEpTxt').textContent = `Étagère ${page + 1} / ${n}`;
  $('#vzVide3d').style.display = !svc.items.length && G && !enListe ? 'block' : 'none';
  majCompte();
}
function changePage(d) { const n = nbPages(); if (n < 2) return; fermer(); page = (page + d + n) % n; montrer(); }
function choisir(s, garderPage) {
  if (!s) return;
  if (s === svc && !garderPage && !enListe) return;
  fermer(false); svc = s; if (!garderPage) page = 0; majNav(); if (enListe) rendListe();
  $('#vzTitre').classList.add('vz-cache');
  setTimeout(() => { $('#vzTiSur').textContent = s.sur; $('#vzTiH').textContent = titreSvc(s); $('#vzFilSvc').textContent = s.nom; $('#vzTiP').textContent = s.phrase; $('#vzTitre').classList.remove('vz-cache'); }, reduit ? 0 : 380);
  if (G) { G.niche(s.niche); G.va(G.VUE); } montrer();
}
$('#vzNav').onclick = e => { const b = e.target.closest('button'); b && choisir(SERVICES.find(s => s.id === b.dataset.s)); };

/* ================= FICHE ================= */
let creneau = 0, qte = 1;
function ouvrir(it) {
  if (it.svc !== svc) choisir(it.svc, true);
  if (it.page !== page) { page = it.page; montrer(); }
  sel = it; if (G && !enListe) G.va(G.vueObj(it));
  $('#vzTitre').classList.add('vz-cache'); $('#vzAstuce').classList.add('vz-cache'); $('#vzNomflot').classList.remove('vz-on'); const s = it.svc;
  $('#vzTSur').textContent = s.nom + (it.ville ? ' · ' + it.ville : ''); $('#vzTNom').textContent = it.nom; const st = it.statut;
  $('#vzTMeta').innerHTML = `<span class="vz-pastille" style="background:${STATUT[st][1]}"></span>${STATUT[st][0]} le ${esc(evt.date)} · ${noteTxt(it)}${it.nb_avis ? ` (${it.nb_avis} avis)` : ''} · ${it.nb_evenements} événement${it.nb_evenements > 1 ? 's' : ''}`;
  $('#vzTSpec').textContent = it.specialite; $('#vzTSpec').style.display = it.specialite ? '' : 'none';
  $('#vzTGal').innerHTML = it.photos.map((im, k) => `<div role="button" tabindex="0" aria-label="Agrandir la photo ${k + 1}" style="background-image:${esc(cssUrl(im))}" data-im="${k}"></div>`).join('');
  $('#vzTCrL').textContent = `Créneau le ${evt.date}`;
  creneau = it.creneaux.findIndex(Boolean);
  $('#vzTCr').innerHTML = s.creneaux.map((n, k) => `<button type="button" data-k="${k}" ${it.creneaux[k] ? '' : 'disabled'} class="${k === creneau ? 'vz-on' : ''}">${esc(n)}</button>`).join('');
  qte = it.quantite; $('#vzTQteZ').style.display = forfait(it) ? 'none' : 'flex'; $('#vzTQteL').textContent = it.unite === 'PAR_AGENT' ? 'Agents' : 'Invités';
  $('#vzTCode').textContent = it.code; $('#vzTLien').href = it.url;
  majFiche(); document.body.classList.add('vz-fiche'); $('#vzTag').classList.add('vz-on'); $$('.vz-fleche').forEach(f => f.classList.add('vz-on'));
}
const total = it => it.formules[it.f].prix * (forfait(it) ? 1 : qte);
function dansSelection(it) { return selection.find(x => x.pid === it.id && x.sid === it.service); }
function majFiche() {
  const it = sel; if (!it) return;
  $('#vzTForm').innerHTML = it.formules.map((f, k) => `<button type="button" class="vz-formule ${k === it.f ? 'vz-on' : ''}" data-k="${k}"><div><b>${esc(f.nom)}</b><span>${esc(f.detail)}</span></div><i>${dt(f.prix)}${unite(it)}</i></button>`).join('');
  const f = it.formules[it.f];
  $('#vzTMenu').innerHTML = `<div><b>Formule</b>${esc(f.nom)}</div><div><b>Détail</b>${esc(f.detail || '—')}</div><div><b>Tarif</b>${dt(f.prix)}${unite(it)}${forfait(it) ? '' : ` × ${qte} ${it.unite === 'PAR_AGENT' ? 'agent' : 'invité'}${qte > 1 ? 's' : ''}`}</div>`;
  $('#vzTQte').textContent = qte; $('#vzTTot').textContent = dt(total(it));
  const dans = dansSelection(it), st = it.statut; const b = $('#vzAjout');
  b.classList.toggle('vz-ok', !!dans || !!it.deja); b.classList.toggle('vz-alerte', !dans && !it.deja && st !== 'libre');
  b.innerHTML = it.deja ? `✓ Déjà ${it.deja === 'CONFIRMEE' ? 'confirmé' : 'demandé'} pour cet événement`
    : dans ? (dans.envoye ? '✓ Demande envoyée' : '✓ Dans ma sélection')
    : st === 'libre' ? '♡ Ajouter à ma sélection' : st === 'option' ? '◐ En option · m\'alerter s\'il se libère' : '○ Complet · rejoindre la file d\'attente';
  const amis = it.amis.map(a => ({a, x: trouver(a.type, a.id)})).filter(o => o.x);
  $('#vzTAmis').innerHTML = amis.length ? `<span class="vz-lab">Parce que tu regardes ${esc(it.nom)}</span><div class="vz-amis">${amis.map(({a, x}) => `<button type="button" data-t="${esc(a.type)}" data-i="${a.id}"><div style="background-image:${esc(cssUrl(x.photos[0]))}"></div><b>${esc(x.nom)}</b><span>${esc(x.svc.nom)} · ${a.communs} événement${a.communs > 1 ? 's' : ''} ensemble</span></button>`).join('')}</div>` : '';
  $('#vzCmpAdd').innerHTML = comparer.includes(it) ? '✓ Dans le comparateur' : '⇄ Ajouter au comparateur';
}
function fermer(revenir = true) {
  sel = null; document.body.classList.remove('vz-fiche'); if (revenir && G && !enListe) G.va(G.VUE);
  $('#vzTag').classList.remove('vz-on'); $$('.vz-fleche').forEach(f => f.classList.remove('vz-on')); $('#vzTitre').classList.remove('vz-cache');
}
$('#vzTagX').onclick = () => fermer();
$('#vzTForm').onclick = e => { const b = e.target.closest('.vz-formule'); if (!b) return; sel.f = +b.dataset.k; majFiche(); };
$('#vzTCr').onclick = e => { const b = e.target.closest('button'); if (!b || b.disabled) return; creneau = +b.dataset.k; $$('#vzTCr button').forEach(x => x.classList.toggle('vz-on', x === b)); };
const pas = () => sel.unite === 'PAR_PERSONNE' ? 10 : 1;
$('#vzMoins').onclick = () => { qte = Math.max(1, qte - pas()); majFiche(); };
$('#vzPlus').onclick = () => { qte = Math.min(10000, qte + pas()); majFiche(); };
const zoom = d => { if (!d || !sel) return; $('#vzZoom img').src = sel.photos[+d.dataset.im]; $('#vzZoom').classList.add('vz-on'); };
$('#vzTGal').onclick = e => zoom(e.target.closest('[data-im]'));
$('#vzTGal').onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); zoom(e.target.closest('[data-im]')); } };
$('#vzZoom').onclick = () => $('#vzZoom').classList.remove('vz-on');
function voisin(d) { const L = svc.items.filter(correspond).length ? svc.items.filter(correspond) : svc.items; if (!L.length) return; const k = L.indexOf(sel); ouvrir(L[(k + d + L.length) % L.length]); }
$('#vzFg').onclick = () => voisin(-1); $('#vzFd').onclick = () => voisin(1);
$('#vzTAmis').onclick = e => {
  const b = e.target.closest('[data-t]'); if (!b) return; const it = trouver(b.dataset.t, +b.dataset.i); if (!it) return;
  fermer(false); choisir(it.svc); setTimeout(() => ouvrir(it), enListe || !G || reduit ? 0 : 650);
};
$('#vzAjout').onclick = () => {
  const it = sel; if (it.deja) return; if (dansSelection(it)) return ouvreSac(); const f = it.formules[it.f]; const st = it.statut;
  if (st !== 'libre') { toast(st === 'option' ? `On te prévient si <b>${esc(it.nom)}</b> se libère pour le ${esc(evt.date)}.` : `Tu es dans la file d'attente de <b>${esc(it.nom)}</b> pour le ${esc(evt.date)}.`); $('#vzAjout').innerHTML = '✓ C\'est noté'; return; }
  selection.push({pid: it.id, sid: it.service, type: it.type, formule: f.id, fNom: f.nom, q: forfait(it) ? 1 : qte, cr: creneau >= 0 ? it.svc.creneaux[creneau].toLowerCase() : '',
    m: total(it), nom: it.nom, svcNom: it.svc.nom, img: it.photos[0], unite: it.unite});
  sauverSac(); majSac(); majFiche();
  if (!reduit) $('#vzOuvreSac').animate([{transform: 'scale(1)'}, {transform: 'scale(1.25)'}, {transform: 'scale(1)'}], {duration: 400});
  toast(`♡ <b>${esc(it.nom)}</b> · formule ${esc(f.nom)} ajoutée`);
};

/* --- comparateur (même service) --- */
$('#vzCmpAdd').onclick = () => {
  const it = sel; if (comparer.length && comparer[0].svc !== it.svc) { comparer.length = 0; toast('Le comparateur repart à zéro : on compare des prestataires du même service.'); }
  const i = comparer.indexOf(it); if (i >= 0) comparer.splice(i, 1); else { if (comparer.length >= 3) comparer.shift(); comparer.push(it); } majCmp(); majFiche();
};
function majCmp() { $('#vzCmp').classList.toggle('vz-on', comparer.length > 0); $('#vzCmpAv').innerHTML = comparer.map(t => `<div style="background-image:${esc(cssUrl(t.photos[0]))}" title="${esc(t.nom)}"></div>`).join(''); $('#vzCmpGo').style.opacity = comparer.length < 2 ? .5 : 1; }
$('#vzCmpGo').onclick = () => {
  if (comparer.length < 2) return toast('Ajoute au moins 2 prestataires au comparateur.'); const Cc = comparer, n = Cc.length;
  const rows = [['Formule', t => t.formules[t.f].nom], ['Prix', t => t.formules[t.f].prix, 'min', v => dt(v) + unite(Cc[0])], ['Note', t => t.note ?? 0, 'max', v => v ? '★ ' + String(v).replace('.', ',') : 'Nouveau'],
    ['Expérience', t => t.nb_evenements, 'max', v => v + ' événement' + (v > 1 ? 's' : '')], ['Ville', t => t.ville || '—'], ['Disponibilité', t => STATUT[t.statut][0]], ['Détail', t => t.formules[t.f].detail || '—']];
  let h = '<div></div>' + Cc.map(t => `<div class="vz-h">${esc(t.nom)}</div>`).join('');
  rows.forEach(([lab, f, best, fmt]) => { const vals = Cc.map(f); const b = best ? (best === 'min' ? Math.min(...vals) : Math.max(...vals)) : null; h += `<div class="vz-t">${esc(lab)}</div>` + vals.map(v => `<div class="${best && v === b ? 'vz-best' : ''}">${esc(fmt ? fmt(v) : v)}</div>`).join(''); });
  $('#vzGrille').style.gridTemplateColumns = `140px repeat(${n},1fr)`; $('#vzGrille').innerHTML = h; $('#vzTableau').classList.add('vz-on'); $('#vzVoile').classList.add('vz-on');
};
$('#vzTabX').onclick = () => { $('#vzTableau').classList.remove('vz-on'); $('#vzVoile').classList.remove('vz-on'); };

/* --- ma sélection (sessionStorage, une par événement) --- */
const cleSac = () => `vz-selection-${evt.id}`;
function chargerSac() { try { selection = JSON.parse(sessionStorage.getItem(cleSac()) || '[]'); if (!Array.isArray(selection)) selection = []; } catch (e) { selection = []; } }
function sauverSac() { try { sessionStorage.setItem(cleSac(), JSON.stringify(selection)); } catch (e) { /* stockage indisponible : la sélection reste en mémoire */ } }
function majSac() {
  const n = selection.length; $('#vzNb').textContent = n; $('#vzNb').style.display = n ? 'block' : 'none'; $('#vzSacN').textContent = n ? n + ' prestataire' + (n > 1 ? 's' : '') : '';
  $('#vzSacL').innerHTML = n ? selection.map((x, i) => `<div class="vz-ligne"><div class="vz-im" style="background-image:${esc(cssUrl(x.img))}"></div><div><b>${esc(x.nom)}</b><span>${esc(x.svcNom)} · ${esc(x.fNom)}${x.unite !== 'FORFAIT' ? ' · ' + x.q + ' ' + (x.unite === 'PAR_AGENT' ? 'agents' : 'invités') : ''}${x.cr ? ' · ' + esc(x.cr) : ''}</span>${x.refus ? `<span class="vz-refus">${esc(x.refus)}</span>` : ''}</div><div class="vz-p">${dt(x.m)}${x.envoye ? '<span class="vz-pill-dem">Demandée</span>' : `<button type="button" data-i="${i}">Retirer</button>`}</div></div>`).join('')
    : '<div class="vz-vide">Ta sélection est vide.<br>Promène-toi de salle en salle…</div>';
  $('#vzSacT').textContent = dt(selection.reduce((a, x) => a + x.m, 0)); const r = selection.filter(x => !x.envoye).length; const b = $('#vzEnvoyer');
  b.disabled = !r || !peutEnvoyer; b.textContent = !peutEnvoyer ? 'Consultation seule : seul l\'organisateur envoie les demandes' : r ? `Envoyer ${r} demande${r > 1 ? 's' : ''} pour « ${evt.nom} »` : 'Toutes les demandes sont envoyées';
}
const ouvreSac = () => { $('#vzSac').classList.add('vz-on'); $('#vzVoile').classList.add('vz-on'); };
const fermeSac = () => { $('#vzSac').classList.remove('vz-on'); $('#vzVoile').classList.remove('vz-on'); $('#vzTableau').classList.remove('vz-on'); };
$('#vzOuvreSac').onclick = ouvreSac; $('#vzSacX').onclick = fermeSac; $('#vzVoile').onclick = fermeSac;
$('#vzSacL').onclick = e => { const b = e.target.closest('[data-i]'); if (!b) return; selection.splice(+b.dataset.i, 1); sauverSac(); majSac(); sel && majFiche(); };
$('#vzEnvoyer').onclick = async () => {
  const L = selection.filter(x => !x.envoye); if (!L.length || !peutEnvoyer) return;
  const b = $('#vzEnvoyer'); b.disabled = true; b.textContent = 'Envoi…';
  try {
    const rep = await fetch(CFG.envoyer, {method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-CSRFToken': CSRF, 'X-Requested-With': 'XMLHttpRequest'},
      body: JSON.stringify({evenement: evt.id, selection: L.map(x => ({prestataire: x.pid, service: x.sid, formule: x.formule, quantite: x.q}))})});
    const data = await rep.json().catch(() => ({}));
    if (!rep.ok) { toast(esc(data.erreur || 'L\'envoi a échoué. Réessaie dans un instant.')); majSac(); return; }
    data.crees.forEach(c => { const x = L.find(y => y.pid === c.prestataire && y.sid === c.service); if (x) { x.envoye = true; x.m = c.montant; delete x.refus; } });
    data.refuses.forEach(r => { const x = L.find(y => y.pid === r.prestataire && y.sid === r.service); if (x) x.refus = r.raison; });
    sauverSac(); majSac();
    const n = data.crees.length;
    let msg = n ? `✓ ${n} réservation${n > 1 ? 's' : ''} créée${n > 1 ? 's' : ''} au statut « Demandée » pour ${esc(evt.nom)}.` : 'Aucune réservation créée.';
    if (data.refuses.length) msg += ` ${data.refuses.length} refusée${data.refuses.length > 1 ? 's' : ''} : ${data.refuses.map(r => esc(r.raison)).join(' ')}`;
    toast(msg);
    await charger(evt.id, true);        // statuts et « déjà demandé » recalculés par le serveur
  } catch (e) { toast('Connexion impossible : la sélection est gardée, réessaie.'); majSac(); }
};

/* --- jour / soir --- */
$('#vzMoment').onclick = e => { const b = e.target.closest('button'); if (!b) return; $$('#vzMoment button').forEach(x => x.classList.toggle('vz-on', x === b)); const s = b.dataset.m === 'soir'; G && G.soir(s ? 1 : 0); document.body.classList.toggle('vz-soir', s); };

/* --- clavier --- */
addEventListener('keydown', e => {
  if (e.target.closest('input, select, textarea') || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key === 'Escape') { $('#vzZoom').classList.remove('vz-on'); $('#vzFiltres').classList.remove('vz-on'); fermeSac(); if (sel) fermer(); return; }
  if (!svc) return;
  if (e.key === 'ArrowRight' && !e.target.closest('.vz-l-carte, .vz-tag button, .vz-cr button')) { if (sel) voisin(1); else if (svc.items[0]) ouvrir(svc.items.filter(i => i.page === page)[0] || svc.items[0]); }
  if (e.key === 'ArrowLeft' && sel && !e.target.closest('.vz-tag button, .vz-cr button')) voisin(-1);
  const n = +e.key; if (n >= 1 && n <= SERVICES.length) choisir(SERVICES[n - 1]);
});

/* ================= ÉVÉNEMENT, FILTRES, VUE LISTE ================= */
function majCompte() {
  if (!svc) return; const n = svc.items.filter(correspond).length;
  $('#vzFCompte').textContent = `${n} / ${svc.items.length} correspondent`;
  const actif = F.ville !== 'Toutes' || F.budget < Infinity || F.note > 0 || F.libre; $('#vzOuvreFiltres').classList.toggle('vz-actif', actif); $('#vzOuvreFiltres').textContent = actif ? `Filtres · ${n}` : 'Filtres';
}
function majCartons() { G && G.majCartons(); if (enListe) rendListe(); majCompte(); }
function majVilles() {
  const villes = ['Toutes', ...[...new Set(SERVICES.flatMap(s => s.items.map(i => i.ville)).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'fr'))];
  if (!villes.includes(F.ville)) F.ville = 'Toutes';
  $('#vzFVille').innerHTML = villes.map(v => `<option${v === F.ville ? ' selected' : ''}>${esc(v)}</option>`).join('');
}
$('#vzOuvreFiltres').onclick = () => { const on = $('#vzFiltres').classList.toggle('vz-on'); $('#vzOuvreFiltres').setAttribute('aria-expanded', on); };
$('#vzFVille').onchange = e => { F.ville = e.target.value; majCartons(); };
$('#vzFBudget').oninput = e => { const v = +e.target.value; F.budget = v >= 20000 ? Infinity : v; $('#vzFBudgetV').textContent = v >= 20000 ? 'Sans limite' : dt(v); majCartons(); };
$('#vzFNote').onclick = e => { const b = e.target.closest('button'); if (!b) return; F.note = +b.dataset.n; $$('#vzFNote button').forEach(x => x.classList.toggle('vz-on', x === b)); majCartons(); };
$('#vzFLibre').onchange = e => { F.libre = e.target.checked; majCartons(); };
$('#vzFReset').onclick = () => { Object.assign(F, {ville: 'Toutes', budget: Infinity, note: 0, libre: false}); $('#vzFVille').value = 'Toutes'; $('#vzFBudget').value = 20000; $('#vzFBudgetV').textContent = 'Sans limite'; $$('#vzFNote button').forEach((x, i) => x.classList.toggle('vz-on', !i)); $('#vzFLibre').checked = false; majCartons(); };
$('#vzEpPrev').onclick = () => changePage(-1); $('#vzEpNext').onclick = () => changePage(1);

function basculerListe(liste) {
  enListe = liste; $$('#vzVue button').forEach(x => x.classList.toggle('vz-on', (x.dataset.v === 'liste') === liste));
  $('.vz-liste').classList.toggle('vz-on', liste); document.body.classList.toggle('vz-mode-liste', liste);
  if (liste) rendListe(); else if (G) { if (sel) G.va(G.vueObj(sel)); G.demarrer(); }
  majUi();
}
$('#vzVue').onclick = e => { const b = e.target.closest('button'); if (b) basculerListe(b.dataset.v === 'liste'); };

function rendListe() {
  if (!svc) return;
  const ok = svc.items.filter(correspond), non = svc.items.filter(i => !correspond(i));
  const carte = (it, k) => { const st = it.statut; return `<article class="vz-l-carte ${correspond(it) ? '' : 'vz-hors'}" data-i="${it.idx}" tabindex="0" role="button" aria-label="${esc(it.nom)}, ${STATUT[st][0]}" style="animation-delay:${reduit ? 0 : k * .06}s">
  <div class="vz-l-img"><div style="background-image:${esc(cssUrl(it.photos[0]))}"></div><span class="vz-l-st" style="color:${STATUT[st][1]}"><span class="vz-pastille" style="background:${STATUT[st][1]}"></span>${STATUT[st][0]}</span>${it.meilleur ? '<span class="vz-l-best">★ MIEUX NOTÉ</span>' : ''}<span class="vz-l-num">${String(it.idx + 1).padStart(2, '0')}</span></div>
  <div class="vz-l-corps"><small>${it.ville ? esc(it.ville) + ' · ' : ''}${noteTxt(it)} · ${it.nb_evenements} événement${it.nb_evenements > 1 ? 's' : ''}</small><h3>${esc(it.nom)}</h3><p>${esc(it.specialite)}</p>
  <div class="vz-l-pied"><div><span>à partir de</span><b>${dt(it.formules[0].prix)}<span>${unite(it)}</span></b></div><span class="vz-l-voir">Voir la fiche →</span></div></div></article>`; };
  const nom = titreSvc(svc);
  $('#vzListeL').innerHTML = `<header class="vz-l-tete"><div><small>${esc(svc.sur)}</small><h2>${esc(nom.slice(0, -1))}<em>${esc(nom.slice(-1))}</em>.</h2></div><p><b>${esc(evt.nom)}</b>${esc(evt.date)} · ${evt.invites} invités<br>${ok.length} sur ${svc.items.length} correspondent à tes filtres</p></header>
 <div class="vz-l-grille">${svc.items.length ? '' : '<div class="vz-vide-svc">Aucun prestataire dans cette salle pour l\'instant.</div>'}${ok.map(carte).join('')}${non.length ? `<div class="vz-l-sep">Ne correspondent pas à tes filtres</div>${non.map((it, k) => carte(it, ok.length + k)).join('')}` : ''}</div>`;
}
$('#vzListeL').onclick = e => { const a = e.target.closest('.vz-l-carte'); if (a) ouvrir(svc.items[+a.dataset.i]); };
$('#vzListeL').onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { const a = e.target.closest('.vz-l-carte'); if (a) { e.preventDefault(); ouvrir(svc.items[+a.dataset.i]); } } };

/* ================= CHARGEMENT DES DONNÉES ================= */
async function charger(id, garder) {
  const url = `${CFG.donnees}?evenement=${encodeURIComponent(id)}`;
  const rep = await fetch(url, {credentials: 'same-origin', headers: {'Accept': 'application/json'}});
  const data = await rep.json().catch(() => ({}));
  if (!rep.ok) throw new Error(data.erreur || 'Les prestataires n\'ont pas pu être chargés.');
  const ancienType = svc ? svc.type : null, ancienSel = sel ? {type: sel.type, id: sel.id, f: sel.f} : null;
  evt = data.evenement; peutEnvoyer = !!data.peut_envoyer;
  SERVICES = data.services;
  SERVICES.forEach(s => s.items.forEach((it, i) => Object.assign(it, {svc: s, f: 0, idx: i, page: Math.floor(i / 6)})));
  comparer.length = 0; majCmp();
  sel = null; svc = SERVICES.find(s => s.type === ancienType) || SERVICES.find(s => s.items.length) || SERVICES[0];
  if (page >= nbPages() || !garder) page = 0;
  $('#vzEvtInfo') && ($('#vzEvtInfo').textContent = `${evt.date} · ${evt.invites} invités`);
  chargerSac(); majSac(); majVilles();
  G && G.construire();
  const s = svc; svc = null; choisir(s, true);
  majCartons();
  if (ancienSel && garder) { const it = trouver(ancienSel.type, ancienSel.id); if (it) { it.f = Math.min(ancienSel.f, it.formules.length - 1); ouvrir(it); } }
}
const selEvt = $('#vzEvt');
if (selEvt) selEvt.onchange = async e => {
  try { await charger(e.target.value, false); toast(`Disponibilités et prix recalculés pour « ${esc(evt.nom)} »`); }
  catch (err) { toast(esc(err.message)); }
};

function erreurPage(texte) {
  const d = document.createElement('div'); d.className = 'vz-erreur';
  d.innerHTML = `<div>${esc(texte)}<br><a href="${esc(CFG.liste)}">Retour à la liste des prestataires</a></div>`; document.body.appendChild(d);
}

/* ================= DÉMARRAGE ================= */
(async () => {
  const vide = document.createElement('div'); vide.className = 'vz-ui vz-vide3d'; vide.id = 'vzVide3d'; vide.textContent = 'Aucun prestataire dans cette salle pour l\'instant.'; document.body.appendChild(vide);
  const finCharge = () => { const c = $('#vzCharge'); if (!c) return; c.style.opacity = 0; setTimeout(() => c.remove(), reduit ? 0 : 800); };
  if (!EVTS.length) { finCharge(); erreurPage('Crée d\'abord un événement : la vitrine montre les prestataires disponibles à sa date.'); return; }
  if (webglDispo()) {
    try { THREE = await import('three'); G = initScene(); }
    catch (e) { console.warn('Vitrine : 3D indisponible, vue Liste.', e); G = null; }
  }
  if (!G) { document.body.classList.add('vz-sans3d'); $('#vzScene').style.display = 'none'; }
  await document.fonts.ready;
  try { await charger((EVTS.find(e => e.actif) || EVTS[0]).id, false); }
  catch (e) { finCharge(); erreurPage(e.message); return; }
  basculerListe(!G);
  if (G) G.demarrer();
  finCharge();
})();
