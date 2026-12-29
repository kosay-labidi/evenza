/* =====================================================================
   Évenza · agenda (liste des événements)
   - flèches ‹ › de chaque rangée : défilement d'une carte (et désactivées aux extrémités) ;
   - flèches gauche / droite du clavier quand la rangée (ou une de ses cartes) a le focus ;
   - liste des villes : rechargement immédiat (les autres filtres sont gardés par le formulaire).
   La recherche part à la touche Entrée (envoi natif du formulaire).
   ===================================================================== */
(() => {
  const calme = matchMedia("(prefers-reduced-motion: reduce)").matches;

  const pas = track => {
    const carte = track.querySelector(".ag-card");
    if (!carte) return track.clientWidth;
    return carte.getBoundingClientRect().width + (parseFloat(getComputedStyle(track).columnGap) || 16);
  };
  const defiler = (track, sens) => track.scrollBy({ left: sens * pas(track), behavior: calme ? "auto" : "smooth" });

  document.querySelectorAll(".ag-uni").forEach(rangee => {
    const track = rangee.querySelector(".ag-track");
    const [prec, suiv] = rangee.querySelectorAll(".ag-ctrl button");
    if (!track || !prec || !suiv) return;

    const maj = () => {
      const max = track.scrollWidth - track.clientWidth - 2;
      prec.disabled = track.scrollLeft <= 2;
      suiv.disabled = track.scrollLeft >= max;
      rangee.querySelector(".ag-ctrl").hidden = max <= 0;   // tout tient à l'écran : pas de flèches
    };
    prec.addEventListener("click", () => defiler(track, -1));
    suiv.addEventListener("click", () => defiler(track, 1));
    track.addEventListener("scroll", () => requestAnimationFrame(maj), { passive: true });
    addEventListener("resize", maj);
    track.addEventListener("keydown", e => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      defiler(track, e.key === "ArrowLeft" ? -1 : 1);
    });
    maj();
  });

  const form = document.getElementById("ag-form");
  if (form) form.querySelectorAll("[data-auto-submit]").forEach(sel =>
    sel.addEventListener("change", () => (form.requestSubmit ? form.requestSubmit() : form.submit())));
})();
