/* =====================================================================
   Animation de bienvenue après la connexion (templates/partials/bienvenue.html).
   0 s    : Polaroid au centre + « Bienvenue, … » et le libellé du rôle
   0,5 s  : le Polaroid rétrécit et vole (1 s) jusqu'à l'avatar de la barre ([data-avatar]) en devenant rond,
            puis s'efface (sans avatar visible : simple fondu)
   1,5 s  : le texte s'efface (0,4 s) ; 1,95 s : la couche est retirée du DOM — tout est fini en moins de 2 s
   Clic, Échap ou défilement : arrêt immédiat. « Réduire les animations » : seulement le message, retiré après 1,8 s.
   Animations : Web Animations API (pas de dépendance, GSAP n'est chargé que sur l'accueil).
   ===================================================================== */
(() => {
  const couche = document.getElementById("bv"); if (!couche) return;
  const RM = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const pol = document.getElementById("bv-pol"), txt = document.getElementById("bv-txt");
  const minuteurs = []; let fini = false;
  const plus_tard = (f, ms) => minuteurs.push(setTimeout(f, ms));

  const arreter = () => {
    if (fini) return; fini = true;
    minuteurs.forEach(clearTimeout);
    couche.remove();
    removeEventListener("keydown", surTouche, true);
    ["pointerdown", "wheel", "touchmove"].forEach(t => removeEventListener(t, arreter, true));
  };
  // Échap, ou une touche qui fait défiler la page
  const TOUCHES = ["Escape", "ArrowDown", "ArrowUp", "PageDown", "PageUp", " ", "Home", "End"];
  const surTouche = e => { if (TOUCHES.includes(e.key)) arreter(); };
  addEventListener("keydown", surTouche, true);
  // un clic ou un défilement fait par l'utilisateur (molette, doigt) arrête l'animation, et la page réagit normalement ;
  // pas d'écoute de « scroll » : la page elle-même peut faire défiler un élément au chargement
  ["pointerdown", "wheel", "touchmove"].forEach(t => addEventListener(t, arreter, { capture: true, passive: true }));

  if (RM) { plus_tard(arreter, 1800); return; }

  /* ---------- vol du Polaroid jusqu'à l'avatar ---------- */
  const EASE = "cubic-bezier(.65,.05,0,1)";
  plus_tard(() => {
    const avatar = [...document.querySelectorAll("[data-avatar]")].find(a => { const r = a.getBoundingClientRect(); return r.width > 0 && r.bottom > 0 && r.top < innerHeight; });
    if (!avatar) {   // pas d'avatar visible : simple fondu
      pol.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 400, easing: "ease", fill: "forwards" });
      return;
    }
    const ph = pol.querySelector(".bv-ph"), cap = pol.querySelector(".bv-cap");
    const ra = avatar.getBoundingClientRect();
    // positions de mise en page (sans l'inclinaison de -4°) : on vise le centre de la photo, pas celui du cadre
    const ox = ph.offsetLeft + ph.offsetWidth / 2, oy = ph.offsetTop + ph.offsetHeight / 2;   // dans le Polaroid
    const cx = pol.offsetLeft + ox, cy = pol.offsetTop + oy;                                   // à l'écran (.bv est fixe, plein écran)
    pol.style.transformOrigin = `${ox}px ${oy}px`;
    const dx = ra.left + ra.width / 2 - cx, dy = ra.top + ra.height / 2 - cy, s = ra.width / ph.offsetWidth;
    cap.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 250, fill: "forwards" });
    pol.animate([{ backgroundColor: "#fffdf9", boxShadow: "0 40px 70px -30px rgba(56,48,44,.55)" }, { backgroundColor: "rgba(255,253,249,0)", boxShadow: "0 0 0 rgba(56,48,44,0)" }],
      { duration: 350, fill: "forwards" });
    ph.animate([{ borderRadius: "0%" }, { borderRadius: "50%" }], { duration: 500, easing: EASE, fill: "forwards" });
    const vol = pol.animate([{ transform: "translate(0,0) scale(1)", rotate: "-4deg" }, { transform: `translate(${dx}px,${dy}px) scale(${s})`, rotate: "0deg" }],
      { duration: 1000, easing: EASE, fill: "forwards" });
    vol.onfinish = () => {
      pol.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 200, fill: "forwards" });   // laisse la vraie photo de profil
      avatar.animate([{ transform: "scale(1)" }, { transform: "scale(1.15)" }, { transform: "scale(1)" }], { duration: 400, easing: "ease-out" });
    };
  }, 500);

  plus_tard(() => txt.classList.add("bv-efface"), 1500);
  plus_tard(arreter, 1950);
})();
