/* Tâche 28 : fiche d'un utilisateur (v2), panneau latéral et barre d'actions groupées. JS natif ; sans JS, tout
   fonctionne : menus <details>, onglets = liens ?onglet=, résumé ouvert, boutons « copier » cachés. */
(function () {
  "use strict";

  /* ---- Menus « Plus d'actions » / « Actions » : rôles ARIA, flèches, Origine/Fin, Échap (focus rendu) ---- */
  function menu(details) {
    if (details.dataset.fvPret) return;
    details.dataset.fvPret = "1";
    var bouton = details.querySelector("summary");
    var liste = details.querySelector("ul");
    liste.setAttribute("role", "menu");
    liste.querySelectorAll("li").forEach(function (li) { li.setAttribute("role", li.classList.contains("fv-sep") ? "separator" : "none"); });
    var items = function () { return Array.prototype.slice.call(liste.querySelectorAll("[data-fv-item]")); };
    items().forEach(function (i) { i.setAttribute("role", "menuitem"); });
    bouton.setAttribute("aria-haspopup", "menu");
    bouton.setAttribute("aria-expanded", "false");
    details.addEventListener("toggle", function () {
      bouton.setAttribute("aria-expanded", details.open ? "true" : "false");
      if (details.open && items()[0]) items()[0].focus();
    });
    details.addEventListener("keydown", function (ev) {
      if (!details.open) return;
      if (ev.key === "Escape") { ev.preventDefault(); details.open = false; bouton.focus(); return; }
      var l = items(), i = l.indexOf(document.activeElement), cible = null;
      if (ev.key === "ArrowDown") cible = l[(i + 1) % l.length];
      else if (ev.key === "ArrowUp") cible = l[(i - 1 + l.length) % l.length];
      else if (ev.key === "Home") cible = l[0];
      else if (ev.key === "End") cible = l[l.length - 1];
      else if (ev.key === "Tab") { details.open = false; }
      if (cible) { ev.preventDefault(); cible.focus(); }
    });
    document.addEventListener("click", function (ev) { if (details.open && !details.contains(ev.target)) details.open = false; });
  }

  /* ---- Onglets : liens réels ; avec JS, tablist + flèches (le lien est suivi avec Entrée) ---- */
  function onglets(nav) {
    var liens = Array.prototype.slice.call(nav.querySelectorAll("a"));
    var panneau = document.querySelector("[data-fv-panneau]");
    nav.setAttribute("role", "tablist");
    liens.forEach(function (a) {
      var actif = a.getAttribute("aria-current") === "page";
      a.setAttribute("role", "tab");
      a.setAttribute("aria-selected", actif ? "true" : "false");
      a.tabIndex = actif ? 0 : -1;
      if (actif && panneau) { a.setAttribute("aria-controls", panneau.id); panneau.setAttribute("role", "tabpanel"); }
      a.addEventListener("keydown", function (ev) {
        var i = liens.indexOf(a), cible = null;
        if (ev.key === "ArrowRight") cible = liens[(i + 1) % liens.length];
        else if (ev.key === "ArrowLeft") cible = liens[(i - 1 + liens.length) % liens.length];
        else if (ev.key === "Home") cible = liens[0];
        else if (ev.key === "End") cible = liens[liens.length - 1];
        else if (ev.key === " ") { ev.preventDefault(); a.click(); }
        if (cible) { ev.preventDefault(); liens.forEach(function (l) { l.tabIndex = -1; }); cible.tabIndex = 0; cible.focus(); }
      });
    });
    // Tâche 29 (1.4) : centrer l'onglet actif en réglant seulement le défilement HORIZONTAL de la barre.
    // scrollIntoView() faisait aussi défiler la page (la fiche s'ouvrait déjà défilée sur mobile).
    var actif = nav.querySelector("[aria-selected=true]");
    if (actif && nav.scrollWidth > nav.clientWidth) {
      var g = actif.offsetLeft, d = g + actif.offsetWidth;            // .fv-defile est positionnée : offsetLeft relatif à la barre
      if (g < nav.scrollLeft || d > nav.scrollLeft + nav.clientWidth) nav.scrollLeft = g - (nav.clientWidth - actif.offsetWidth) / 2;
    }
  }

  /* ---- Bandes défilantes (onglets, puces de rôle) : fondu à droite / à gauche seulement s'il reste du contenu ---- */
  function defile(el) {
    var maj = function () {
      var reste = el.scrollWidth - el.clientWidth - el.scrollLeft;
      el.classList.toggle("has-suite", reste > 2);
      el.classList.toggle("has-avant", el.scrollLeft > 2);
    };
    el.addEventListener("scroll", maj, {passive: true});
    window.addEventListener("resize", maj);
    maj();
  }

  /* ---- Résumé : ouvert sur ordinateur, replié par défaut sur mobile ---- */
  function resume(details) {
    var large = window.matchMedia("(min-width: 981px)");
    var ajuster = function () { details.open = large.matches; };
    ajuster();
    if (large.addEventListener) large.addEventListener("change", ajuster);
    details.querySelector("summary").addEventListener("click", function (ev) { if (large.matches) ev.preventDefault(); });
  }

  /* ---- Copier (bouton visible seulement si le presse-papiers est disponible) ---- */
  function copier(bouton) {
    if (!navigator.clipboard) return;
    bouton.hidden = false;
    var libelle = bouton.getAttribute("aria-label");
    bouton.addEventListener("click", function () {
      navigator.clipboard.writeText(bouton.dataset.fvCopier).then(function () {
        bouton.setAttribute("aria-label", "Copié");
        bouton.classList.add("is-copie");
        setTimeout(function () { bouton.setAttribute("aria-label", libelle); bouton.classList.remove("is-copie"); }, 1800);
      });
    });
  }

  function initialiser(racine) {
    racine.querySelectorAll("[data-fv-menu]").forEach(menu);
    racine.querySelectorAll("[data-fv-copier]").forEach(copier);
  }
  initialiser(document);
  document.documentElement.classList.add("fv-js");
  var nav = document.querySelector("[data-fv-onglets]");
  if (nav) onglets(nav);
  document.querySelectorAll(".fv-defile").forEach(defile);
  var r = document.querySelector("[data-fv-resume]");
  if (r) resume(r);
  /* Le panneau latéral de la liste est rechargé sans recharger la page : on réinitialise son contenu. */
  document.addEventListener("fv:contenu", function (ev) { initialiser(ev.target); });
  window.EvenzaFiche = {initialiser: initialiser};
})();
