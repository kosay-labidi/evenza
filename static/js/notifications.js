/* Messages de l'application (Évenza) : cartes encre empilées en bas au centre.
   Le serveur les rend dans templates/partials/messages.html (dans le flux de la page : c'est l'affichage sans
   JavaScript). Ce script les déplace dans une pile fixe : 3 au maximum à la fois, fermeture automatique après
   5 secondes (pause au survol et au focus), sauf les erreurs, qui restent jusqu'à ce qu'on les ferme.
   La pile accueille aussi la carte de suppression (static/js/suppression.js). */
(() => {
  const MAX = 3;
  const DUREE = 5000;
  const file = [];

  const pile = () => {
    let p = document.getElementById("notifs");
    if (!p) {
      p = document.createElement("div");
      p.id = "notifs";
      p.className = "notifs";
      document.body.append(p);
    }
    return p;
  };
  window.EvenzaNotifs = { pile };

  const visibles = () => pile().querySelectorAll("[data-toast]:not(.is-sortie)").length;

  const fermer = toast => {
    if (toast.classList.contains("is-sortie")) return;
    cancelAnimationFrame(toast._boucle);
    const avaitFocus = toast.contains(document.activeElement);
    toast.classList.add("is-sortie");
    toast.classList.remove("is-visible");
    setTimeout(() => {
      toast.remove();
      if (file.length) montrer(file.shift());
    }, window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 400);
    if (avaitFocus) document.getElementById("contenu")?.focus?.({ preventScroll: true });
  };

  const minuter = toast => {
    if (toast.hasAttribute("data-toast-persistant")) return;      // erreurs : pas de fermeture automatique
    const barre = toast.querySelector(".toast-barre i");
    let restant = DUREE;
    let dernier = null;
    let pause = 0;
    ["mouseenter", "focusin"].forEach(ev => toast.addEventListener(ev, () => { pause += 1; }));
    ["mouseleave", "focusout"].forEach(ev => toast.addEventListener(ev, () => { pause = Math.max(0, pause - 1); }));
    const tic = t => {
      if (dernier !== null && !pause) restant -= t - dernier;
      dernier = t;
      if (barre) barre.style.transform = `scaleX(${Math.max(0, restant) / DUREE})`;
      if (restant <= 0) { fermer(toast); return; }
      toast._boucle = requestAnimationFrame(tic);
    };
    toast._boucle = requestAnimationFrame(tic);
  };

  function montrer(toast) {
    if (visibles() >= MAX) { file.push(toast); return; }
    const texte = toast.querySelector(".toast-texte");
    const contenu = texte.innerHTML;
    texte.textContent = "";                    // inséré vide puis rempli : annoncé par les lecteurs d'écran
    const zoneSuppression = pile().querySelector("[data-suppression-zone]");
    pile().insertBefore(toast, zoneSuppression);   // la carte de suppression reste tout en bas
    setTimeout(() => { texte.innerHTML = contenu; }, 60);
    requestAnimationFrame(() => toast.classList.add("is-visible"));
    minuter(toast);
  }

  const prendre = conteneur => {
    conteneur.querySelectorAll("[data-toast]").forEach(toast => {
      toast.querySelector("[data-toast-fermer]")?.addEventListener("click", () => fermer(toast));
      montrer(toast);
    });
    conteneur.remove();
  };

  document.addEventListener("keydown", e => {
    if (e.key !== "Escape") return;
    const toast = document.activeElement?.closest?.("[data-toast]");
    if (toast) fermer(toast);
  });

  document.querySelectorAll("[data-toasts]").forEach(prendre);
  // Messages insérés plus tard (pages mises à jour sans rechargement) : même traitement.
  new MutationObserver(mutations => mutations.forEach(m => m.addedNodes.forEach(n => {
    if (n.nodeType !== 1) return;
    if (n.matches("[data-toasts]")) prendre(n);
    else n.querySelectorAll?.("[data-toasts]").forEach(prendre);
  }))).observe(document.body, { childList: true, subtree: true });
})();
