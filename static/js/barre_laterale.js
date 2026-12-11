/* =====================================================================
   Évenza · Barre latérale réduite en mode « icônes seulement » (ordinateur, 1025 px et plus).
   - Bouton « Réduire / Agrandir la barre latérale » (aria-expanded) et raccourci Ctrl + B.
   - Le choix est mémorisé dans localStorage (try/catch : stockage parfois indisponible) ; la classe
     html.side-reduite est déjà posée avant l'affichage par le petit script en ligne de app_base.html.
   - En dessous de 1025 px, la barre est un tiroir (menu burger) : rien ne change, le raccourci est ignoré.
   ===================================================================== */
(() => {
  "use strict";
  const bouton = document.querySelector("[data-side-replier]");
  if (!bouton) return;
  const racine = document.documentElement;
  const CLE = "evenza:barre-laterale";
  const ordinateur = window.matchMedia("(min-width: 1025px)");

  const afficher = () => {
    const reduite = racine.classList.contains("side-reduite");
    bouton.setAttribute("aria-expanded", reduite ? "false" : "true");
    bouton.setAttribute("aria-label", reduite ? "Agrandir la barre latérale" : "Réduire la barre latérale");
  };
  const basculer = () => {
    const reduite = racine.classList.toggle("side-reduite");
    try { localStorage.setItem(CLE, reduite ? "reduite" : "large"); } catch (e) { /* choix non mémorisé */ }
    afficher();
  };

  bouton.addEventListener("click", basculer);
  document.addEventListener("keydown", (e) => {
    if (!ordinateur.matches || !(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey) return;
    if (e.key.toLowerCase() !== "b") return;
    e.preventDefault();                                  // sinon : panneau des favoris du navigateur
    basculer();
  });
  afficher();
})();
