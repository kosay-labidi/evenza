/* =====================================================================
   Évenza · page détail d'un événement : galerie fixe
   Clic sur une miniature : la grande photo change en fondu (CSS .ed-big img.on).
   Défilement automatique toutes les 4,5 s (repart de zéro après un clic ; en pause si l'onglet est masqué ;
   désactivé avec « réduire les animations »).
   ===================================================================== */
(() => {
  const big = document.getElementById("ed-big"), thumbs = document.getElementById("ed-thumbs");
  if (!big || !thumbs) return;
  const imgs = [...big.querySelectorAll("img")], btns = [...thumbs.querySelectorAll("button")];
  if (imgs.length < 2) { thumbs.hidden = imgs.length < 2; return; }
  const DELAI = 4500;
  const calme = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let i = 0, minuteur = null;

  const montrer = k => {
    i = (k + imgs.length) % imgs.length;
    imgs.forEach((m, n) => m.classList.toggle("on", n === i));
    btns.forEach((b, n) => { b.classList.toggle("on", n === i); b.setAttribute("aria-pressed", n === i ? "true" : "false"); });
  };
  const lancer = () => {
    clearInterval(minuteur);
    if (!calme && !document.hidden) minuteur = setInterval(() => montrer(i + 1), DELAI);
  };

  btns.forEach((b, n) => b.addEventListener("click", () => { montrer(n); lancer(); }));
  document.addEventListener("visibilitychange", lancer);
  lancer();
})();
