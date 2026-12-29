/* =====================================================================================
   Évenza · Tableau de bord de l'administrateur (« Épinglé au mur »)
   1. Count-up rapide des 4 chiffres (0 → valeur).
   2. Juste après la connexion (Polaroid marqué data-adm-arrivee, même drapeau que l'animation de bienvenue) :
      le Polaroid de l'utilisateur part de l'avatar de la barre et vient s'épingler sur le mur, une seule fois.
   « Réduire les animations » : rien ne bouge, les chiffres sont affichés tels quels.
   ===================================================================================== */
(() => {
  "use strict";
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;

  /* ---------- 1. Count-up ---------- */
  document.querySelectorAll(".adm [data-adm-compte]").forEach(el => {
    const fin = parseInt(el.dataset.admCompte, 10) || 0;
    if (!fin) return;
    const duree = 700, debut = performance.now();
    el.textContent = "0";
    const pas = t => {
      const k = Math.min(1, (t - debut) / duree);
      el.textContent = Math.round(fin * (1 - Math.pow(1 - k, 3)));
      if (k < 1) requestAnimationFrame(pas);
    };
    requestAnimationFrame(pas);
  });

  /* ---------- 2. Le Polaroid vole jusqu'au mur ---------- */
  const moi = document.querySelector(".adm [data-adm-arrivee]");
  if (!moi || !moi.animate) return;
  moi.style.visibility = "hidden";
  // l'animation de bienvenue (≈ 2 s) amène le Polaroid de connexion sur l'avatar : on repart de là
  const DELAI = document.getElementById("bv") ? 2000 : 150;
  setTimeout(() => {
    moi.style.visibility = "";
    const fin = moi.getBoundingClientRect();
    const avatar = [...document.querySelectorAll("[data-avatar]")].find(a => a.getBoundingClientRect().width > 0);
    const dep = avatar ? avatar.getBoundingClientRect() : { left: innerWidth - 80, top: 20, width: 40, height: 40 };
    const dx = dep.left + dep.width / 2 - (fin.left + fin.width / 2);
    const dy = dep.top + dep.height / 2 - (fin.top + fin.height / 2);
    const s = Math.max(.15, dep.width / fin.width);
    const finale = getComputedStyle(moi).transform;
    const base = finale === "none" ? "" : finale;
    moi.animate([
      { transform: `translate(${dx}px, ${dy}px) scale(${s}) rotate(-18deg)`, opacity: .3, offset: 0 },
      { transform: `translate(${dx * .15}px, ${dy * .15 - 30}px) scale(1.12) rotate(6deg)`, opacity: 1, offset: .75 },
      { transform: `${base} scale(1.04)`, offset: .9 },
      { transform: base || "none", offset: 1 },
    ], { duration: 950, easing: "cubic-bezier(.65,.05,.25,1)" });
    const punaise = moi.querySelector(".adm-punaise");
    if (punaise) punaise.animate([{ transform: "translateY(-16px) scale(1.4)", opacity: 0 }, { transform: "none", opacity: 1 }],
      { duration: 260, delay: 850, easing: "ease-out", fill: "backwards" });
  }, DELAI);
})();
