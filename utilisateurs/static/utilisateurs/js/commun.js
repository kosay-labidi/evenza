/* Tâche 29 : petits comportements communs de la gestion des utilisateurs (JS natif, amélioration progressive).
   Champ fichier : nom du fichier choisi et glisser-déposer. Sans JS, le champ natif reste utilisable. */
(function () {
  "use strict";
  document.querySelectorAll("[data-u-fichier]").forEach(function (zone) {
    var input = zone.querySelector("input[type=file]");
    var nom = zone.querySelector("[data-u-fichier-nom]");
    if (!input || !nom) return;
    var vide = nom.textContent;
    var maj = function () {
      var f = input.files && input.files[0];
      nom.textContent = f ? f.name : vide;
      nom.classList.toggle("is-choisi", !!f);
    };
    input.addEventListener("change", maj);
    ["dragenter", "dragover"].forEach(function (t) {
      zone.addEventListener(t, function (e) { e.preventDefault(); zone.classList.add("is-survol"); });
    });
    ["dragleave", "drop"].forEach(function (t) {
      zone.addEventListener(t, function (e) { e.preventDefault(); zone.classList.remove("is-survol"); });
    });
    zone.addEventListener("drop", function (e) {
      if (!e.dataTransfer || !e.dataTransfer.files.length) return;
      input.files = e.dataTransfer.files;
      maj();
    });
    maj();
  });

  /* Matrice « Rôles et droits » : fondu à droite tant qu'il reste des colonnes à faire défiler */
  document.documentElement.classList.add("fv-js");
  document.querySelectorAll("[data-rd-defilement]").forEach(function (zone) {
    var cadre = zone.closest("[data-rd-cadre]");
    if (!cadre) return;
    var maj = function () { cadre.classList.toggle("has-suite", zone.scrollWidth - zone.clientWidth - zone.scrollLeft > 2); };
    zone.addEventListener("scroll", maj, {passive: true});
    window.addEventListener("resize", maj);
    maj();
  });
})();
