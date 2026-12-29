/* =====================================================================
   Évenza · Accueil (d'après docs/maquette-accueil.html)
   - panneaux « Nos prestataires » : JS sans dépendance (fonctionnent même si GSAP ne charge pas)
   - carrousel et animations : GSAP 3.13 (ScrollTrigger, SplitText, DrawSVGPlugin, InertiaPlugin, Draggable) + Lenis 1.3.17
   - hero : colonnes de photos animées en CSS (accueil.css) ; « réduire les animations » : colonnes immobiles, pas de rotation, tout visible
   ===================================================================== */
(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const html = document.documentElement;
  const RM = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const FINE = matchMedia("(hover:hover) and (pointer:fine)").matches;
  const main = $(".ac-main"); if (!main) return;

  const showAll = () => {
    html.setAttribute("data-page-ready", "");
    $$("[data-text-reveal],[data-scroll-reveal]").forEach(e => e.style.visibility = "visible");
    $("#ac-wipe")?.setAttribute("data-transition-ready", "");
  };
  setTimeout(() => { if (!html.hasAttribute("data-page-ready")) showAll(); }, 4000);

  /* ---------- sections de l'accueil ciblées par le menu (#univers, #prestataires, #contact) ---------- */
  const NAV_H = 76;
  const SECTIONS = ["univers", "prestataires"];   // Contact mène à sa propre page
  if ("scrollRestoration" in history) history.scrollRestoration = "manual";
  const cibleDe = a => {
    const href = a.getAttribute("href") || "", i = href.indexOf("#"); if (i < 0) return null;
    const chemin = href.slice(0, i) || location.pathname;
    if (new URL(chemin, location.href).pathname !== location.pathname) return null;   // autre page : navigation normale
    return document.getElementById(href.slice(i + 1));
  };
  // lien actif : Événements / Prestataires / Contact selon la section visible
  const marquerActif = id => $$("[data-section]").forEach(a => {
    const actif = a.dataset.section === id; a.classList.toggle("active", actif);
    actif ? a.setAttribute("aria-current", "true") : a.removeAttribute("aria-current");
  });

  /* =====================================================================
     NOS PRESTATAIRES : panneaux extensibles (sans dépendance : marche même si GSAP ne charge pas)
     chaque panneau est un lien vers la fiche ; survol / focus / premier toucher = ouvre ;
     ouverture automatique du suivant toutes les 4 s, en pause au survol (et 6 s après un toucher)
     ===================================================================== */
  (function panneaux() {
    const box = $("#ac-pans"); if (!box) return;
    const pans = $$(".ac-pan", box); let ouvert = 0, survol = false, visible = true, pauseJusqua = 0;
    const ouvrir = i => {
      if (i === ouvert && pans[i].classList.contains("is-open")) return;
      ouvert = i; pans.forEach((p, k) => p.classList.toggle("is-open", k === i));
    };
    pans.forEach((p, i) => {
      p.addEventListener("pointerenter", e => { if (e.pointerType === "mouse") ouvrir(i); });   // au doigt : c'est le toucher qui ouvre
      p.addEventListener("focus", () => ouvrir(i));
      // le panneau est un lien : au doigt, un panneau fermé s'ouvre d'abord ; ouvert, il mène à la fiche.
      // L'état est lu quand le doigt se pose (le focus qui suit ouvre déjà le panneau). Clavier (detail 0) : lien direct.
      let dejaOuvert = false;
      p.addEventListener("pointerdown", () => { dejaOuvert = p.classList.contains("is-open"); });
      p.addEventListener("click", e => {
        if (e.detail !== 0 && !dejaOuvert) { e.preventDefault(); ouvrir(i); pauseJusqua = Date.now() + 6000; }
      });
    });
    box.addEventListener("pointerenter", e => { if (e.pointerType === "mouse") survol = true; });
    box.addEventListener("pointerleave", e => { if (e.pointerType === "mouse") survol = false; });
    if ("IntersectionObserver" in window) new IntersectionObserver(es => es.forEach(e => visible = e.isIntersecting)).observe(box);
    if (!RM && pans.length > 1) setInterval(() => {
      if (survol || !visible || document.hidden || Date.now() < pauseJusqua || box.contains(document.activeElement)) return;
      ouvrir((ouvert + 1) % pans.length);
    }, 4000);
  })();

  /* =====================================================================
     Animations GSAP (sans GSAP : tout reste affiché)
     ===================================================================== */
  /* =====================================================================
     NOS UNIVERS : un seul état « univers actif » (la carte de face du carrousel) ; la liste et la fiche le suivent.
     Survol / focus d'un nom → le carrousel tourne jusqu'à sa carte (branché par carousel() quand GSAP est là).
     ===================================================================== */
  const univers = (function () {
    const btns = $$(".ac-ulist-btn"), liste = $("#ac-ulist"), fiche = $("#ac-ufiche"); if (!btns.length) return null;
    const nom = fiche && $(".ac-ufiche-nom", fiche), desc = fiche && $(".ac-ufiche-desc", fiche), info = fiche && $(".ac-ufiche-info", fiche);
    let actif = 0, fondu = null, allerA = null;
    const definir = i => {
      if (i === actif) return; actif = i;
      btns.forEach((b, k) => { const a = k === i; b.classList.toggle("is-active", a); a ? b.setAttribute("aria-current", "true") : b.removeAttribute("aria-current"); });
      if (!fiche) return;
      clearTimeout(fondu); fiche.classList.add("is-out");                     // sort en fondu…
      fondu = setTimeout(() => {                                               // …change de contenu, puis revient (0,5 s)
        nom.textContent = btns[i].dataset.nom; desc.textContent = btns[i].dataset.desc; info.textContent = btns[i].dataset.info;
        fiche.classList.remove("is-out");
      }, RM ? 0 : 260);
    };
    const choisir = i => {
      if (allerA) { allerA(i); return; }
      definir(i);                                                              // sans carrousel animé : la fiche suit quand même
      if (RM) $$(".ac-card")[i]?.scrollIntoView({ block: "nearest", inline: "center", behavior: "auto" });
    };
    btns.forEach((b, i) => {
      b.addEventListener("pointerenter", e => { if (e.pointerType === "mouse") choisir(i); });
      b.addEventListener("focus", () => choisir(i));
      b.addEventListener("click", () => choisir(i));
    });
    return { definir, liste, brancher: f => { allerA = f; } };
  })();

  if (!window.gsap || !window.ScrollTrigger || !window.SplitText || !window.DrawSVGPlugin || !window.InertiaPlugin || !window.Draggable) { showAll(); return; }
  gsap.registerPlugin(ScrollTrigger, SplitText, DrawSVGPlugin, InertiaPlugin, Draggable);

  /* ---------- défilement doux (Lenis laisse la molette au carrousel : data-lenis-prevent-wheel) ---------- */
  let lenis = null;
  if (!RM && window.Lenis) {
    lenis = new Lenis({ lerp: .165, wheelMultiplier: 1.25 });
    lenis.on("scroll", ScrollTrigger.update);
    gsap.ticker.add(t => lenis.raf(t * 1000)); gsap.ticker.lagSmoothing(0);
  }
  const defilerVers = (el, duree = 1.2) => {
    if (lenis) lenis.scrollTo(el, { offset: -NAV_H, duration: duree });
    else scrollTo({ top: el.getBoundingClientRect().top + scrollY - NAV_H, behavior: RM ? "auto" : "smooth" });
  };
  document.addEventListener("click", e => {
    const a = e.target.closest("a[href*='#']"); if (!a) return;
    const el = cibleDe(a); if (!el) return;
    e.preventDefault(); history.replaceState(null, "", "#" + el.id); defilerVers(el);
  });

  /* ---------- découpe du texte ---------- */
  const split = (el, mode) => new SplitText(el, {
    type: mode === "chars" ? "chars,words,lines" : "lines,words", linesClass: "ac-line", charsClass: "ac-char", mask: "lines", autoSplit: false,
  });
  function revealTl(el, delay = 0) {
    const m = el.dataset.textReveal || el.dataset.scrollReveal;
    el.style.visibility = "visible";
    const s = split(el, m); el._split = s;
    return gsap.from(m === "chars" ? s.chars : s.lines, { yPercent: 135, duration: 1, ease: "expo.out", stagger: m === "chars" ? .0175 : .07, delay });
  }

  /* ---------- graisse qui suit le curseur (Bodoni Moda : repos 500 / italiques 400 → 900 près du curseur) ---------- */
  function fontHover() {
    if (!FINE || RM) return; const PRES = 900, chars = [];
    $$("[data-fw]").forEach(root => {
      const s = root._split || new SplitText(root, { type: "chars,words", charsClass: "ac-char", autoSplit: false });
      s.chars.forEach(c => {
        const repos = c.closest(".ac-alt") ? 400 : 500;
        c.style.setProperty("--wght", repos); c.style.fontVariationSettings = '"wght" var(--wght)';
        chars.push({ c, repos, cur: repos, q: gsap.quickTo(c, "--wght", { duration: .4, ease: "power2.out" }) });
      });
    });
    const measure = () => chars.forEach(o => { const r = o.c.getBoundingClientRect(); o.x = r.left + r.width / 2 + scrollX; o.y = r.top + r.height / 2 + scrollY; });
    let px = -9e3, py = -9e3, lastY = scrollY; measure();
    addEventListener("pointermove", e => { px = e.pageX; py = e.pageY; });
    addEventListener("scroll", () => { py += scrollY - lastY; lastY = scrollY; measure(); }, { passive: true });
    addEventListener("resize", measure);
    ScrollTrigger.addEventListener("refresh", measure);
    gsap.ticker.add(() => chars.forEach(o => {
      const d = Math.hypot(px - o.x, py - o.y), f = d >= 400 ? 0 : 1 - d / 400, t = o.repos + (PRES - o.repos) * f;
      if (Math.abs(t - o.cur) >= 1) { o.cur = t; o.q(t); }
    }));
  }

  /* ---------- lien actif du menu pendant le défilement ---------- */
  function sectionsActives() {
    SECTIONS.forEach(id => {
      const el = document.getElementById(id); if (!el) return;
      ScrollTrigger.create({ trigger: el, start: "top 55%", end: "bottom 55%", onToggle: st => { if (st.isActive) marquerActif(id); else if ($(`[data-section="${id}"].active`)) marquerActif(null); } });
    });
  }

  /* ---------- bandeau des catégories : change de sens avec le défilement ---------- */
  function marquee() {
    const mq = $("#ac-mq"); if (!mq) return; const w = $(".ac-mq-w", mq), c = $(".ac-mq-c", mq);
    w.append(c.cloneNode(true), c.cloneNode(true)); if (RM) return;
    const cols = $$(".ac-mq-c", mq), f = innerWidth < 479 ? .25 : innerWidth < 991 ? .5 : 1, dur = 30 * (c.offsetWidth / innerWidth) * f;
    gsap.set(cols, { xPercent: -100 });
    const tl = gsap.to(cols, { xPercent: -200, repeat: -1, ease: "none", duration: dur }); tl.totalProgress(.5);
    ScrollTrigger.create({ trigger: mq, start: "top bottom", end: "bottom top", onUpdate: s => tl.timeScale(s.direction === 1 ? 1 : -1) });
    gsap.fromTo(w, { x: "10vw" }, { x: "-10vw", ease: "none", scrollTrigger: { trigger: mq, start: "top bottom", end: "bottom top", scrub: 0 } });
  }

  /* ---------- nos univers : carrousel 3D en cylindre, rotation lente et continue (~40 s par tour) ----------
     survol d'une carte : la rotation ralentit, la carte avance en 3D et s'incline vers la souris, son nom apparaît ;
     molette sur le carrousel : le lance plus vite dans un sens ou dans l'autre, l'élan retombe doucement ;
     glisser à la souris ou au doigt (Draggable + InertiaPlugin) ; cartes de l'arrière plus sombres et floues */
  function carousel() {
    const box = $("#ac-carousel"), ring = $("#ac-ring"); if (!box || !ring || RM) return;
    const cards = $$(".ac-card", ring), n = cards.length, step = 360 / n;
    const BASE = 360 / 40, LENT = BASE * .12, K = innerWidth < 600 ? .45 : .28;   // degrés/seconde ; degrés par pixel glissé
    let angle = 0, speed = BASE, target = BASE, tenu = false, visible = true, aGlisse = false, survolee = null;
    let pilote = false, tw = null, face = 0;   // pilote : souris / focus sur la liste des univers
    const mod = (a, m) => ((a % m) + m) % m;

    const rendre = () => {
      gsap.set(ring, { rotationY: angle });
      cards.forEach((c, i) => {
        const f = (Math.cos((i * step + angle) * Math.PI / 180) + 1) / 2;   // 1 = de face, 0 = derrière
        c.style.filter = f > .97 || c === survolee ? "none" : `brightness(${(.42 + .58 * f).toFixed(3)}) blur(${((1 - f) * 3.2).toFixed(2)}px)`;
        c.style.pointerEvents = f < .35 ? "none" : "";
      });
      const i = mod(Math.round(-angle / step), n);   // carte de face = univers actif
      if (i !== face) { face = i; univers?.definir(i); }
    };
    new IntersectionObserver(es => es.forEach(e => visible = e.isIntersecting), { rootMargin: "100px" }).observe(box);
    gsap.ticker.add((t, dt) => {
      if (tenu || !visible || pilote || (tw && tw.isActive())) return;
      const s = Math.min(dt, 64) / 1000;
      speed += (target - speed) * Math.min(1, s * 1.4);   // l'élan retombe doucement vers la vitesse visée
      angle += speed * s; rendre();
    });
    rendre();

    // liste des univers : tourne jusqu'à la carte choisie (0,9 s), chemin le plus court ; pause tant qu'on est sur la liste
    if (univers) {
      univers.brancher(i => {
        const base = -i * step, cible = base + 360 * Math.round((angle - base) / 360), o = { v: angle };
        tw && tw.kill();
        tw = gsap.to(o, { v: cible, duration: .9, ease: "power3.inOut", onUpdate: () => { angle = o.v; rendre(); }, onComplete: () => { speed = 0; } });
      });
      const l = univers.liste;
      if (l) {
        l.addEventListener("pointerenter", e => { if (e.pointerType === "mouse") pilote = true; });
        l.addEventListener("pointerleave", e => { if (e.pointerType === "mouse" && !l.contains(document.activeElement)) { pilote = false; speed = 0; } });
        l.addEventListener("focusin", () => { pilote = true; });
        l.addEventListener("focusout", e => { if (!l.contains(e.relatedTarget) && !l.matches(":hover")) { pilote = false; speed = 0; } });
      }
    }

    // survol : ralentit, la carte avance (CSS) et s'incline vers la souris
    cards.forEach(c => {
      const inner = $(".ac-card-in", c);
      const rx = gsap.quickTo(inner, "--rx", { duration: .4, ease: "power3" }), ry = gsap.quickTo(inner, "--ry", { duration: .4, ease: "power3" });
      gsap.set(inner, { "--rx": "0deg", "--ry": "0deg" });
      c.addEventListener("pointerenter", e => { if (e.pointerType === "mouse") { target = LENT; survolee = c; } });
      c.addEventListener("mousemove", e => {
        const r = c.getBoundingClientRect();
        rx(-((e.clientY - r.top) / r.height - .5) * 14); ry(((e.clientX - r.left) / r.width - .5) * 16);   // degrés
      });
      c.addEventListener("mouseleave", () => { target = BASE; survolee = null; rx(0); ry(0); });
    });

    // molette sur le carrousel : accélère dans le sens de la molette ; la page ne défile pas seulement à cet endroit
    box.addEventListener("wheel", e => {
      if (tenu) return;
      e.preventDefault();
      const d = Math.abs(e.deltaY) >= Math.abs(e.deltaX) ? e.deltaY : e.deltaX;
      speed = gsap.utils.clamp(-220, 220, speed + d * .35);
    }, { passive: false });

    // un glissé n'ouvre pas la carte sous le doigt
    box.addEventListener("click", e => { if (aGlisse) { e.preventDefault(); e.stopPropagation(); } }, true);

    const proxy = document.createElement("div"); let depart = 0;
    Draggable.create(proxy, {
      type: "x", trigger: box, inertia: true, minimumMovement: 6, dragClickables: true, allowContextMenu: true,
      onPress() { gsap.killTweensOf(proxy); gsap.set(proxy, { x: 0 }); this.update(); depart = angle; },
      onDragStart() { tenu = true; aGlisse = true; box.classList.add("is-drag"); },
      onDrag() { angle = depart + this.x * K; rendre(); },
      onThrowUpdate() { angle = depart + this.x * K; rendre(); },   // l'élan (InertiaPlugin) continue de faire tourner
      onRelease() { box.classList.remove("is-drag"); if (!this.isThrowing) { tenu = false; speed = 0; } setTimeout(() => aGlisse = false, 60); },
      onThrowComplete() { tenu = false; speed = 0; },   // puis reprise progressive de la vitesse normale
    });
  }

  /* ---------- panneaux des prestataires : ils montent un par un à l'arrivée ---------- */
  function panneauxReveal() {
    const pans = $$(".ac-pan"); if (!pans.length || RM) return;
    gsap.from(pans, { y: 90, autoAlpha: 0, duration: .9, ease: "power3.out", stagger: .1, scrollTrigger: { trigger: "#ac-pans", start: "top 85%", once: true } });
  }

  /* ---------- apparitions au défilement ---------- */
  function scrollReveals() {
    if (RM) { $$("[data-scroll-reveal]").forEach(e => e.style.visibility = "visible"); return; }
    const groups = new Set();
    $$("[data-scroll-reveal]").forEach(el => {
      const g = el.closest("[data-scroll-reveal-group]"); if (g) { groups.add(g); return; }
      const t = revealTl(el); t.pause();
      ScrollTrigger.create({ trigger: el, start: "top 85%", once: true, onEnter: () => t.play() });
    });
    groups.forEach(g => {
      const tl = gsap.timeline({ paused: true });
      $$("[data-scroll-reveal]", g).forEach((el, i) => { const t = revealTl(el); t.pause(); tl.add(t.play(), i * .12); });
      ScrollTrigger.create({ trigger: g, start: "top 85%", once: true, onEnter: () => tl.play() });
    });
  }

  function init() {
    marquee(); carousel(); panneauxReveal(); scrollReveals(); fontHover(); sectionsActives();
    ScrollTrigger.refresh();
    // arrivée depuis une autre page sur /#univers, /#prestataires ou /#contact : l'accueil s'ouvre puis défile jusqu'à la section
    const vise = location.hash && document.getElementById(location.hash.slice(1));
    if (vise) setTimeout(() => defilerVers(vise), RM ? 0 : 700);
  }

  /* ---------- séquence de chargement : rideau doré puis titre ---------- */
  let started = false;
  const start = () => {
    if (started) return; started = true;
    if (RM) { showAll(); init(); return; }
    html.setAttribute("data-page-ready", "");
    const titres = $$("[data-text-reveal]");
    gsap.timeline()
      .set(main, { autoAlpha: 0 }).set("#ac-wp", { drawSVG: "0% 100%", strokeWidth: "30%" })
      .addLabel("reveal", .4).set(main, { autoAlpha: 1 }, "reveal")
      .add(() => { titres.forEach((t, i) => revealTl(t, .6 + i * .15)); init(); }, "reveal")
      .to("#ac-wp", { drawSVG: "100% 100%", strokeWidth: "5%", duration: 1.25, ease: "power1.inOut", onComplete: () => $("#ac-wipe").setAttribute("data-transition-ready", "") }, "reveal");
  };
  scrollTo(0, 0);   // on part du haut : l'arrivée sur #section défile ensuite en douceur
  document.fonts.ready.then(start); setTimeout(start, 1500);
})();
