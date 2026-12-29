/* =====================================================================
   Évenza · effet « calligraphie » de tous les boutons (styles : .cal-btn dans style.css)
   Pour chaque bouton, le texte est découpé en deux couches de lettres <span class="ch" style="--i:n"> :
   la normale (Manrope) et l'italique (Bodoni Moda, superposée, aria-hidden). Les icônes, flèches et badges
   ne sont pas découpés. Les boutons ajoutés plus tard (modales, AJAX) sont traités par un MutationObserver.
   ===================================================================== */
(() => {
  const SEL = ".btn, .nav-contact, .nav-compte, .ac-btn, .cx-go";
  // pas concernés : boutons-icônes, menu, accordéon, liste des univers, carrousel, pagination
  const EXCLUS = ".icon-btn, .pr-kbtn, .es-kbtn, .acc-btn, .ac-ulist-btn, .nav-menu-btn, .pagination .btn, [data-cal='non']";

  const lettres = (texte, classe, depart) => {
    const couche = document.createElement("span"); couche.className = classe;
    [...texte].forEach((c, k) => {
      const ch = document.createElement("span"); ch.className = "ch"; ch.style.setProperty("--i", depart + k); ch.textContent = c;
      couche.appendChild(ch);
    });
    return couche;
  };

  const decouper = btn => {
    if (btn.dataset.cal === "1" || btn.matches(EXCLUS)) return;
    // le texte : les nœuds de texte du bouton, ou d'un unique <span> qui ne contient que du texte (« Créer »…)
    let noeuds = [...btn.childNodes].filter(n => n.nodeType === 3 && n.textContent.trim());
    if (!noeuds.length) {
      const s = [...btn.children].filter(c => c.tagName === "SPAN" && !c.children.length && c.textContent.trim());
      if (s.length === 1) noeuds = [s[0].firstChild];
    }
    if (!noeuds.length) return;   // bouton-icône : pas d'effet
    btn.dataset.cal = "1";
    if (!btn.hasAttribute("aria-label")) {   // le texte reste lisible d'un bloc pour les lecteurs d'écran
      const t = btn.textContent.replace(/\s+/g, " ").trim(); if (t) btn.setAttribute("aria-label", t);
    }
    let i = 0;
    noeuds.forEach(n => {
      // les flèches et symboles en début / fin de texte (« Continuer → », « + Nouveau ») restent en place, non découpés
      const [, avant, mot, apres] = n.textContent.trim().match(/^([←→↑↓+✓]+\s*)?(.*?)(\s*[←→↑↓✓]+)?$/u);
      if (!mot) return;
      const cal = document.createElement("span"); cal.className = "cal";
      const italique = lettres(mot, "cal-i", i); italique.setAttribute("aria-hidden", "true");
      cal.append(lettres(mot, "cal-n", i), italique); i += mot.length;
      if (!avant && !apres) { n.replaceWith(cal); return; }
      const groupe = document.createElement("span"); groupe.className = "cal-groupe";   // un seul élément : l'espacement du bouton ne change pas
      if (avant) groupe.append(avant.replace(/\s+$/, " "));
      groupe.append(cal);
      if (apres) groupe.append(apres.replace(/^\s+/, " "));
      n.replaceWith(groupe);
    });
    btn.classList.add("cal-btn");
    if (parseFloat(getComputedStyle(btn).borderTopWidth) === 0) btn.classList.add("cal-sansbord");
    teinter(btn);
  };

  /* couleur de l'italique selon le bouton, mesurée AU REPOS (au survol, la règle a:hover du site change déjà la couleur
     du texte des liens) : au découpage, quand la souris quitte le bouton, et au défilement pour la barre (transparente / crème) */
  const rgb = c => (c.match(/[\d.]+/g) || []).map(Number);
  const lum = ([r, g, b]) => [r, g, b].map(v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; })
    .reduce((s, v, k) => s + v * [.2126, .7152, .0722][k], 0);
  const fond = el => {
    for (let e = el; e && e !== document.documentElement; e = e.parentElement) {
      const c = rgb(getComputedStyle(e).backgroundColor); if (c.length && (c[3] === undefined || c[3] > .5)) return c;
    }
    return [247, 242, 234];
  };
  const teinter = btn => {
    if (btn.matches(":hover")) return;                                  // on ne mesure jamais pendant le survol
    const texteClair = lum(rgb(getComputedStyle(btn).color)) > .5, f = lum(fond(btn));
    btn.classList.toggle("cal-sombre", texteClair);                     // texte clair = bouton foncé → italique sable
    btn.classList.toggle("cal-moyen", !texteClair && f > .3 && f < .6); // bouton or → italique encre
  };
  document.addEventListener("pointerout", e => {
    const b = e.target.closest && e.target.closest(".cal-btn");
    if (b && !b.contains(e.relatedTarget)) requestAnimationFrame(() => teinter(b));
  }, true);
  let attente = false;
  addEventListener("scroll", () => {
    if (attente) return; attente = true;
    requestAnimationFrame(() => { attente = false; document.querySelectorAll("#nav .cal-btn").forEach(teinter); });
  }, { passive: true });

  const tout = racine => { if (racine.matches && racine.matches(SEL)) decouper(racine); racine.querySelectorAll && racine.querySelectorAll(SEL).forEach(decouper); };
  tout(document);

  /* boutons ajoutés dynamiquement, ou dont un script a remplacé le texte */
  new MutationObserver(mutations => mutations.forEach(m => {
    m.addedNodes.forEach(n => { if (n.nodeType === 1) tout(n); });
    const b = m.target.nodeType === 1 && m.target.closest(SEL);
    if (b && b.dataset.cal === "1" && !b.querySelector(".cal")) { delete b.dataset.cal; decouper(b); }
  })).observe(document.body, { childList: true, subtree: true });
})();
