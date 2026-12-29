/* =====================================================================
   Évenza · agenda « chemin doré en S » (page liste des événements uniquement)
   Les cartes sont rendues par Django ; ce script, limité au conteneur .chemin :
   1. trace le SVG (pointillés, trait doré, halo) à partir de la position réelle des nœuds (.ch-noeud) ;
   2. fait avancer l'étoile selon le défilement (getPointAtLength), avec une traînée d'étincelles ;
   3. allume chaque ligne quand l'étoile passe son nœud (.ch-allume : onde, photo « développée »,
      titre écrit lettre par lettre, date en couleur, cercle « % réservé ») ;
   4. inclinaison 3D au survol, parallaxe des photos, barre de filtres flottante.
   Seuls les titres des cartes (.chemin .ch-titre) sont découpés en lettres (.ch-lettre) : jamais les boutons,
   que boutons.js découpe de son côté (<span class="ch">).
   Recalcul au redimensionnement et quand les polices sont chargées.
   ===================================================================== */
(() => {
  const racine = document.querySelector(".chemin");
  if (!racine) return;
  racine.classList.add("ch-js");
  const calme = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const survolFin = matchMedia("(hover: hover) and (pointer: fine)").matches;
  const $ = (s, r = racine) => r.querySelector(s), $$ = (s, r = racine) => [...r.querySelectorAll(s)];

  /* ---------- barre de filtres ---------- */
  const barre = $(".ch-barre");
  if (barre) {
    const montrer = () => barre.classList.toggle("ch-visible", scrollY > 40);
    addEventListener("scroll", montrer, { passive: true }); montrer();
    const envoyer = () => (barre.requestSubmit ? barre.requestSubmit() : barre.submit());
    $$("select[data-auto]", barre).forEach(s => s.addEventListener("change", () => {
      if (s.id === "ch-tarif") {          // Prix : prix=0 (gratuit) ou prix_max=100
        $$("[data-tarif]", barre).forEach(i => i.remove());
        if (s.value) {
          const h = document.createElement("input"); h.type = "hidden"; h.dataset.tarif = "";
          h.name = s.value === "0" ? "prix" : "prix_max"; h.value = s.value === "0" ? "0" : "100";
          barre.appendChild(h);
        }
      }
      envoyer();
    }));
    const zone = $(".ch-recherche", barre), loupe = $(".ch-loupe", barre), champ = $(".ch-q", barre);
    if (zone && loupe && champ) loupe.addEventListener("click", () => {
      const ouvert = zone.classList.toggle("ch-ouvert");
      loupe.setAttribute("aria-expanded", ouvert ? "true" : "false");
      if (ouvert) champ.focus(); else if (champ.value) envoyer();
    });
  }

  const trace = $(".ch-trace");
  if (!trace) return;
  const svg = $(".ch-svg", trace), fond = $(".ch-fond", trace), or = $(".ch-or", trace), halo = $(".ch-halo", trace), etoile = $(".ch-etoile", trace);
  const lignes = $$(".ch-ligne", trace);

  /* ---------- titres des cartes écrits lettre par lettre (texte lisible gardé pour les lecteurs d'écran) ---------- */
  if (!calme) $$(".ch-titre", trace).forEach(h => {
    const texte = h.textContent.trim(); if (!texte) return;
    let i = 0;
    const visuel = document.createElement("span"); visuel.setAttribute("aria-hidden", "true");
    texte.split(/\s+/).forEach((mot, k) => {
      if (k) visuel.append(" ");
      const m = document.createElement("span"); m.className = "ch-mot";
      [...mot].forEach(c => { const l = document.createElement("span"); l.className = "ch-lettre"; l.style.setProperty("--i", i++); l.textContent = c; m.appendChild(l); });
      visuel.appendChild(m);
    });
    const lu = document.createElement("span"); lu.className = "sr-only"; lu.textContent = texte;
    h.replaceChildren(lu, visuel);
  });

  /* ---------- tracé ---------- */
  let total = 0, noeuds = [], precedent = -1;
  const tracer = () => {
    const mobile = innerWidth < 760;
    const boite = trace.getBoundingClientRect(), W = trace.clientWidth, H = trace.offsetHeight;
    noeuds = lignes.map(r => {
      const b = $(".ch-noeud", r).getBoundingClientRect();
      return { x: b.left + b.width / 2 - boite.left, y: b.top + b.height / 2 - boite.top, r, len: 0 };
    });
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    if (!noeuds.length) { [fond, or, halo].forEach(p => p.setAttribute("d", "")); total = 0; return; }
    const debut = mobile ? noeuds[0].x : W / 2, n0 = noeuds[0];
    let d = mobile ? `M ${debut} 0 L ${n0.x} ${n0.y}`
                   : `M ${debut} 0 C ${debut} ${n0.y * .5}, ${n0.x} ${n0.y * .5}, ${n0.x} ${n0.y}`;
    for (let i = 1; i < noeuds.length; i++) {
      const a = noeuds[i - 1], b = noeuds[i], dy = b.y - a.y;
      d += mobile ? ` L ${b.x} ${b.y}` : ` C ${a.x} ${a.y + dy * .62}, ${b.x} ${b.y - dy * .62}, ${b.x} ${b.y}`;
    }
    const z = noeuds[noeuds.length - 1];
    d += mobile ? ` L ${z.x} ${H}` : ` C ${z.x} ${z.y + 120}, ${W / 2} ${H - 120}, ${W / 2} ${H}`;
    [fond, or, halo].forEach(p => p.setAttribute("d", d));
    total = or.getTotalLength();
    // longueur du chemin à chaque nœud (le chemin descend toujours : on avance jusqu'à atteindre son y)
    let k = 0;
    for (let l = 0; l <= total && k < noeuds.length; l += 5) {
      while (k < noeuds.length && or.getPointAtLength(l).y >= noeuds[k].y - 1) noeuds[k++].len = l;
    }
    for (; k < noeuds.length; k++) noeuds[k].len = total;
    [or, halo].forEach(p => { p.style.strokeDasharray = `${total} ${total}`; });
    precedent = -1;
    if (calme) lignes.forEach(r => r.classList.add("ch-allume"));
    animer();
  };

  /* ---------- défilement ---------- */
  let dernier = 0, derniereEtincelle = 0;
  const etincelles = (x, y) => {
    for (let i = 0; i < 2; i++) {
      const s = document.createElement("span"), a = Math.random() * Math.PI * 2, r = 14 + Math.random() * 22;
      s.className = "ch-etincelle";
      s.style.cssText = `--x:${x}px;--y:${y}px;--dx:${Math.cos(a) * r}px;--dy:${Math.sin(a) * r + 10}px`;
      trace.appendChild(s); setTimeout(() => s.remove(), 1100);
    }
  };
  const visibles = new Set();
  const io = "IntersectionObserver" in window ? new IntersectionObserver(es => es.forEach(e =>
    e.isIntersecting ? visibles.add(e.target) : visibles.delete(e.target)), { rootMargin: "100px 0px" }) : null;
  $$(".ch-img", trace).forEach(i => io ? io.observe(i) : visibles.add(i));

  const animer = () => {
    if (!total) return;
    const b = trace.getBoundingClientRect();
    const prog = Math.max(0, Math.min(1, (innerHeight * .55 - b.top) / b.height));
    const len = calme ? total : prog * total;
    or.style.strokeDashoffset = halo.style.strokeDashoffset = total - len;
    if (calme) return;
    const pt = or.getPointAtLength(len);
    etoile.style.transform = `translate3d(${pt.x}px,${pt.y}px,0)`;
    // lignes allumées : mise à jour seulement quand leur nombre change
    let allumees = 0; while (allumees < noeuds.length && len >= noeuds[allumees].len - 2) allumees++;
    if (allumees !== precedent) { noeuds.forEach((n, i) => n.r.classList.toggle("ch-allume", i < allumees)); precedent = allumees; }
    const t = performance.now();
    if (Math.abs(len - dernier) > 2 && t - derniereEtincelle > 40) { derniereEtincelle = t; etincelles(pt.x, pt.y); }
    dernier = len;
    // parallaxe des photos visibles
    visibles.forEach(img => {
      const r = img.parentElement.getBoundingClientRect();
      img.style.setProperty("--py", ((r.top + r.height / 2 - innerHeight / 2) / innerHeight * -18).toFixed(1) + "px");
    });
  };
  let attente = false;
  addEventListener("scroll", () => { if (attente) return; attente = true; requestAnimationFrame(() => { attente = false; animer(); }); }, { passive: true });

  let minuterie;
  addEventListener("resize", () => { clearTimeout(minuterie); minuterie = setTimeout(tracer, 120); });
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(tracer);
  addEventListener("load", tracer);
  tracer();

  /* ---------- inclinaison 3D au survol (ordinateur seulement) ---------- */
  if (!calme && survolFin) $$(".ch-carte-lien", trace).forEach(c => {
    c.addEventListener("pointermove", e => {
      if (innerWidth < 760) return;
      const b = c.getBoundingClientRect(), x = (e.clientX - b.left) / b.width - .5, y = (e.clientY - b.top) / b.height - .5;
      c.style.setProperty("--ry", (x * 10).toFixed(2) + "deg"); c.style.setProperty("--rx", (-y * 8).toFixed(2) + "deg");
    });
    c.addEventListener("pointerleave", () => { c.style.setProperty("--ry", "0deg"); c.style.setProperty("--rx", "0deg"); });
  });
})();
