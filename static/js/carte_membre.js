/* =====================================================================
   Évenza · Carte de membre 3D (Tâche 19). JavaScript natif, chargé seulement sur « Mon profil ».
   - « Ma carte » ouvre le <dialog> natif (showModal : focus, Échap, reste de la page inerte) ; sans JavaScript,
     le bouton envoie son formulaire GET vers /comptes/profil/carte/ (même carte, à plat).
   - Ouverture : la carte grandit depuis le bouton (scale .6 → 1, légère rotation, 450 ms).
   - Fermeture : ×, Échap ou clic sur le fond ; le focus revient sur « Ma carte ».
   - Inclinaison (±13° / ±10°) et reflet doré qui suivent le pointeur (souris ou doigt), mis à jour par
     requestAnimationFrame ; clic, tapotement, Entrée ou Espace : retournement (0,7 s) annoncé par aria-live.
   - prefers-reduced-motion : ni inclinaison ni reflet, retournement instantané, ouverture sans animation.
   ===================================================================== */
(() => {
  "use strict";
  const fenetre = document.querySelector("[data-carte-fenetre]");
  const ouvrir = document.querySelector("[data-carte-ouvrir]");
  if (!fenetre || !ouvrir || typeof fenetre.showModal !== "function") return;   // sans <dialog> : page de secours

  const calme = window.matchMedia("(prefers-reduced-motion: reduce)");
  const scene = fenetre.querySelector("[data-carte-scene]");
  const carte = fenetre.querySelector("[data-carte]");
  const retourner = fenetre.querySelector("[data-carte-retourner]");
  const annonce = fenetre.querySelector("[data-carte-annonce]");
  const INCLINAISON_X = 13, INCLINAISON_Y = 10;      // degrés

  /* ---------- ouverture / fermeture ---------- */
  const animerOuverture = () => {
    if (calme.matches || typeof scene.animate !== "function") return;
    const b = ouvrir.getBoundingClientRect(), s = scene.getBoundingClientRect();
    const dx = (b.left + b.width / 2) - (s.left + s.width / 2);
    const dy = (b.top + b.height / 2) - (s.top + s.height / 2);
    scene.animate([
      { transform: `translate(${dx}px, ${dy}px) scale(.6) rotate(-6deg)`, opacity: 0 },
      { transform: "none", opacity: 1 },
    ], { duration: 450, easing: "cubic-bezier(.2,.7,.2,1)" });
  };

  ouvrir.addEventListener("click", (e) => {
    e.preventDefault();                               // pas d'envoi du formulaire de secours
    remettreAPlat(true);
    fenetre.showModal();
    animerOuverture();
  });
  fenetre.querySelector("[data-carte-fermer]").addEventListener("click", () => fenetre.close());
  fenetre.addEventListener("click", (e) => { if (e.target === fenetre) fenetre.close(); });   // clic sur le fond
  fenetre.addEventListener("close", () => { remettreAPlat(true); ouvrir.focus(); });

  /* ---------- retournement ---------- */
  const basculer = () => {
    const verso = carte.classList.toggle("est-retournee");
    retourner.textContent = verso ? "Voir le recto" : "Retourner la carte";
    annonce.textContent = verso ? "Verso : QR code" : "Recto";
  };
  carte.addEventListener("click", () => {
    if (glisse) { glisse = false; return; }           // le doigt a glissé pour incliner : pas de retournement
    basculer();
  });
  retourner.addEventListener("click", basculer);

  /* ---------- inclinaison et reflet ---------- */
  let cadre = 0, cible = null, depart = null, glisse = false;
  const appliquer = () => {
    cadre = 0;
    if (!cible) return;
    const { x, y } = cible;                           // 0…1 dans la carte
    const ry = (x - .5) * 2 * INCLINAISON_X, rx = -(y - .5) * 2 * INCLINAISON_Y;
    carte.style.setProperty("--rx", `${rx.toFixed(2)}deg`);
    carte.style.setProperty("--ry", `${ry.toFixed(2)}deg`);
    carte.style.setProperty("--mx", `${(x * 100).toFixed(1)}%`);
    carte.style.setProperty("--my", `${(y * 100).toFixed(1)}%`);
    carte.style.setProperty("--angle", `${(115 + ry * 2.5).toFixed(1)}deg`);
  };
  const suivre = (e) => {
    if (calme.matches) return;
    const r = scene.getBoundingClientRect();
    cible = { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)),
              y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) };
    if (depart && Math.hypot(e.clientX - depart.x, e.clientY - depart.y) > 10) glisse = true;
    carte.classList.add("cm-suit", "cm-survol");
    if (!cadre) cadre = requestAnimationFrame(appliquer);
  };
  function remettreAPlat(sansRetour) {
    cible = null;
    if (cadre) { cancelAnimationFrame(cadre); cadre = 0; }
    carte.classList.remove("cm-suit", "cm-survol");    // transition de 0,7 s pour revenir à plat
    ["--rx", "--ry"].forEach((p) => carte.style.setProperty(p, "0deg"));
    if (sansRetour === true && carte.classList.contains("est-retournee")) basculer();
  }
  carte.addEventListener("pointermove", suivre);
  carte.addEventListener("pointerdown", (e) => { depart = { x: e.clientX, y: e.clientY }; glisse = false; });
  carte.addEventListener("pointerup", () => { depart = null; });
  carte.addEventListener("pointerleave", () => remettreAPlat(false));
  carte.addEventListener("pointercancel", () => remettreAPlat(false));
})();
