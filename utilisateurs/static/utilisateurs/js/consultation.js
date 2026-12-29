/* Tâche 27 : décompte du bandeau « Voir en tant que » (JS natif ; sans JS, la valeur affichée par le serveur reste). */
(function () {
  "use strict";
  var el = document.querySelector("[data-vt-reste]");
  if (!el) return;
  var fin = Date.parse(el.getAttribute("data-fin"));
  if (isNaN(fin)) return;
  function maj() {
    var minutes = Math.max(0, Math.ceil((fin - Date.now()) / 60000));
    el.textContent = minutes + " min";
    if (minutes === 0) { window.clearInterval(minuteur); window.location.reload(); }
  }
  var minuteur = window.setInterval(maj, 30000);
})();
