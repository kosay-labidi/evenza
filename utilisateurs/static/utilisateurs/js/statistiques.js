/* Tâche 24 : confort seulement (la page fonctionne sans JavaScript : bouton « Afficher », tableaux de données). */
(function () {
  "use strict";
  var form = document.querySelector("[data-st-periode]");
  if (form) {
    var bouton = form.querySelector("[data-st-afficher]");
    form.querySelector("select").addEventListener("change", function () { form.submit(); });
    if (bouton) bouton.classList.add("sr-only");          // reste accessible au clavier et aux lecteurs d'écran
  }
  var bulle = document.querySelector("[data-st-bulle]");
  if (!bulle) return;
  function montrer(el) {
    var r = el.getBoundingClientRect();
    bulle.textContent = el.getAttribute("data-info");
    bulle.style.left = (r.left + r.width / 2) + "px";
    bulle.style.top = r.top + "px";
    bulle.hidden = false;
  }
  function cacher() { bulle.hidden = true; }
  document.querySelectorAll("[data-st-graphe] [data-info]").forEach(function (el) {
    el.addEventListener("mouseenter", function () { montrer(el); });
    el.addEventListener("mouseleave", cacher);
  });
  window.addEventListener("scroll", cacher, { passive: true });
})();
