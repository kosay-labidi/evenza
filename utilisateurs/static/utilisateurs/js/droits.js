/* Tâche 22 : matrice « Rôles et droits ». Confort seulement (le serveur revalide tout) :
   cocher un droit coche aussi ceux qu'il requiert ; décocher un droit requis décoche ceux qui en dépendent. */
(function () {
  "use strict";
  var form = document.querySelector("[data-rd-matrice]");
  if (!form) return;
  function parNom(nom) { return form.querySelector('input[type="checkbox"][name="' + nom + '"]'); }
  form.addEventListener("change", function (e) {
    var c = e.target;
    if (!c.matches('input[type="checkbox"]')) return;
    if (c.checked && c.dataset.requiert) {
      c.dataset.requiert.split(" ").forEach(function (nom) {
        var dep = parNom(nom);
        if (dep && !dep.checked) { dep.checked = true; dep.dispatchEvent(new Event("change", { bubbles: true })); }
      });
    }
    if (!c.checked) {
      form.querySelectorAll('input[data-requiert]').forEach(function (autre) {
        if (autre.checked && autre.dataset.requiert.split(" ").indexOf(c.name) !== -1) {
          autre.checked = false; autre.dispatchEvent(new Event("change", { bubbles: true }));
        }
      });
    }
  });
})();
