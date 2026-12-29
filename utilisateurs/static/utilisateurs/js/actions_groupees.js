/* Tâche 23 : confort de la sélection multiple (le formulaire marche sans JavaScript ; le serveur revalide tout). */
(function () {
  "use strict";
  var barre = document.querySelector("[data-ag-barre]");
  if (!barre) return;
  var cases = Array.prototype.slice.call(document.querySelectorAll(".ag-case"));
  var tout = document.querySelector("[data-ag-tout]");
  var toutCase = document.querySelector("[data-ag-tout-case]");
  var nombre = barre.querySelector("[data-ag-nombre]");
  var annuler = barre.querySelector("[data-ag-annuler]");
  var max = 100;
  if (tout) tout.hidden = false;
  if (annuler) annuler.hidden = false;
  // Tâche 29 : une action qu'aucun compte coché ne peut recevoir est désactivée, avec la raison en infobulle
  // (simple confort : le serveur revalide tout et liste les comptes ignorés à l'étape de vérification).
  var actions = Array.prototype.slice.call(barre.querySelectorAll("[data-ag-action]"));
  var RAISONS = {desactiver: "Aucun compte coché n'est actif", reactiver: "Aucun compte coché n'est désactivé",
    renvoyer: "Aucun compte coché n'attend d'invitation", reinitialiser: "Aucun compte coché ne peut recevoir de lien"};
  function possibles(cochees) {
    var p = {};
    cochees.forEach(function (c) { (c.dataset.agPossibles || "").split(" ").forEach(function (a) { if (a) p[a] = true; }); });
    actions.forEach(function (b) {
      var cle = b.dataset.agAction, ok = cochees.length === 0 || !!p[cle];
      b.disabled = !ok;
      if (ok) b.removeAttribute("title"); else b.title = RAISONS[cle] || "Action impossible pour cette sélection";
    });
  }
  function maj() {
    var cochees = cases.filter(function (c) { return c.checked; });
    possibles(cochees);
    var n = cochees.length;
    barre.hidden = n === 0;
    nombre.textContent = n + " compte" + (n > 1 ? "s" : "") + " sélectionné" + (n > 1 ? "s" : "") +
      (n > max ? " : " + max + " au plus par action" : "");
    if (toutCase) {
      toutCase.checked = n > 0 && n === cases.length;
      toutCase.indeterminate = n > 0 && n < cases.length;
    }
  }
  cases.forEach(function (c) {
    c.addEventListener("change", maj);
    c.addEventListener("click", function (e) { e.stopPropagation(); });   // ne pas ouvrir le panneau
  });
  if (toutCase) toutCase.addEventListener("change", function () {
    cases.forEach(function (c) { c.checked = toutCase.checked; });
    maj();
  });
  if (annuler) annuler.addEventListener("click", function () {
    cases.forEach(function (c) { c.checked = false; });
    maj();
    if (cases[0]) cases[0].focus();
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && !barre.hidden && barre.contains(document.activeElement)) annuler.click();
  });
  maj();
})();
