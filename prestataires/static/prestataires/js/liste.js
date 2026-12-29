/* Liste des prestataires : pile d'invitations « Disponibilités pour » (défilement auto, recharge de la grille en
   fetch), ♡ favoris, ⇄ comparateur (3 au plus), alertes « m'alerter », tri envoyé dès qu'il change.
   Tout est gardé dans le navigateur (localStorage), sans modèle. « Mes favoris » recharge la liste avec
   ?favoris=3,8,12 : le serveur filtre alors toutes les pages, pas seulement celle affichée.
   Une alerte retient (prestataire, événement) ; à la visite suivante, si le prestataire n'est plus complet
   pour cet événement, un message le signale et l'alerte s'efface. */
(function () {
  "use strict";
  const racine = document.querySelector("[data-pl]");
  if (!racine) return;
  const $ = s => racine.querySelector(s), $$ = s => [...racine.querySelectorAll(s)];
  const CLE = "evenza.prestataires.";
  const lire = (nom, defaut) => { try { return JSON.parse(localStorage.getItem(CLE + nom)) ?? defaut; } catch (e) { return defaut; } };
  const ecrire = (nom, valeur) => { try { localStorage.setItem(CLE + nom, JSON.stringify(valeur)); } catch (e) { /* stockage plein ou bloqué */ } };
  const echap = t => String(t ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const LIB = { libre: "Libre", option: "En option", complet: "Complet" };

  let favoris = new Set(lire("favoris", []).map(String));
  let comparer = lire("comparer", []).filter(x => x && x.id);
  const seulFav = new URLSearchParams(location.search).has("favoris");
  let evtPk = racine.dataset.evenementPk;
  const REDUIT = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let alertes = lire("alertes", {});
  if (Array.isArray(alertes) || typeof alertes !== "object" || !alertes) alertes = {};

  // ---- toast ----
  const toast = texte => {
    const t = $("[data-pl-toast]");
    t.textContent = texte;
    t.classList.add("on");
    clearTimeout(t._t);
    t._t = setTimeout(() => t.classList.remove("on"), 2400);
  };

  // ---- cartes (la grille peut être remplacée par le fetch : on les relit à chaque fois) ----
  const cartes = () => $$("[data-pl-carte]");
  const fiche = li => ({
    id: li.dataset.plCarte, nom: li.dataset.nom, img: li.dataset.img, ville: li.dataset.ville,
    statut: li.dataset.statut, deja: li.dataset.deja, prix: li.dataset.prix ? parseFloat(li.dataset.prix) : null, unite: li.dataset.unite,
    note: li.dataset.note ? parseFloat(li.dataset.note.replace(",", ".")) : null, nb: parseInt(li.dataset.nb || "0", 10),
    services: li.dataset.services, evenement: racine.dataset.evenement,
  });
  // les fiches du comparateur se mettent à jour avec la page (statut pour l'événement choisi, prix…)
  comparer = comparer.map(c => { const li = cartes().find(x => x.dataset.plCarte === String(c.id)); return li ? fiche(li) : c; }).slice(0, 3);
  ecrire("comparer", comparer);

  function majCartes() {
    cartes().forEach(li => {
      const id = li.dataset.plCarte, fav = favoris.has(id);
      const coeur = li.querySelector("[data-pl-fav]"), cmp = li.querySelector("[data-pl-cmp]");
      if (coeur) { coeur.setAttribute("aria-pressed", fav); coeur.textContent = fav ? "♥" : "♡"; }
      if (cmp) cmp.setAttribute("aria-pressed", comparer.some(c => String(c.id) === id));
      // « Mes favoris » : une carte retirée des favoris disparaît tout de suite
      li.classList.toggle("pl-carte-cachee", seulFav && !fav);
      const alerte = li.querySelector("[data-pl-alerte]");
      if (alerte && alertes[id] === evtPk) { alerte.textContent = "alerte activée ✓"; alerte.disabled = true; }
    });
    const nb = $("[data-pl-nb-fav]");
    if (nb) nb.textContent = favoris.size;
  }

  // ---- alertes : le prestataire attendu s'est-il libéré pour cet événement ? ----
  function verifierAlertes() {
    cartes().forEach(li => {
      const id = li.dataset.plCarte;
      if (alertes[id] && alertes[id] === evtPk && li.dataset.statut && li.dataset.statut !== "complet") {
        setTimeout(() => toast(`Bonne nouvelle : ${li.dataset.nom} n'est plus complet à ta date.`), 600);
        delete alertes[id];
      }
    });
    ecrire("alertes", alertes);
  }
  verifierAlertes();

  function majComparateur() {
    const barre = $("[data-pl-barre]");
    barre.hidden = comparer.length === 0;
    $("[data-pl-mini]").innerHTML = comparer.map(c => `<span style="background-image:url('${echap(c.img)}')" title="${echap(c.nom)}"></span>`).join("");
    $("[data-pl-go]").disabled = comparer.length < 2;
  }

  // ---- clics sur les cartes ----
  racine.addEventListener("click", e => {
    const f = e.target.closest("[data-pl-fav]"), c = e.target.closest("[data-pl-cmp]"), a = e.target.closest("[data-pl-alerte]");
    if (f) {
      const id = f.dataset.plFav;
      favoris.has(id) ? favoris.delete(id) : favoris.add(id);
      ecrire("favoris", [...favoris]);
      majCartes();
      toast(favoris.has(id) ? "♥ Ajouté à tes coups de cœur" : "Retiré de tes coups de cœur");
    }
    if (c) {
      const id = c.dataset.plCmp, i = comparer.findIndex(x => String(x.id) === id);
      if (i >= 0) comparer.splice(i, 1);
      else if (comparer.length >= 3) return toast("3 prestataires maximum dans le comparateur");
      else comparer.push(fiche(c.closest("[data-pl-carte]")));
      ecrire("comparer", comparer);
      majCartes(); majComparateur();
    }
    if (a && evtPk) {
      alertes[a.dataset.plAlerte] = evtPk;
      ecrire("alertes", alertes);
      majCartes();
      toast("Alerte activée : tu seras prévenu ici dès qu'il se libère pour cet événement.");
    }
  });

  // ---- « Mes favoris » : recharge la liste filtrée par le serveur (toutes les pages) ----
  // (délégation : la zone des outils est remplacée quand l'événement de devant change)
  racine.addEventListener("click", e => {
    if (!e.target.closest("[data-pl-seul-fav]")) return;
    const params = new URLSearchParams(location.search);
    params.delete("page");
    if (seulFav) params.delete("favoris");
    else params.set("favoris", [...favoris].join(","));
    location.search = params.toString();
  });

  // ---- tri : envoyé dès qu'il change ----
  racine.addEventListener("change", e => { const t = e.target.closest("[data-pl-tri]"); if (t) t.form.submit(); });

  // ---- comparateur ----
  $("[data-pl-vider]").addEventListener("click", () => { comparer = []; ecrire("comparer", comparer); majCartes(); majComparateur(); });
  const tableau = $("[data-pl-tableau]"), voile = $("[data-pl-voile]");
  const fermer = () => { tableau.hidden = voile.hidden = true; $("[data-pl-go]").focus(); };
  $("[data-pl-go]").addEventListener("click", () => {
    const dt = v => Math.round(v).toLocaleString("fr-FR") + " DT";
    const lignes = [
      ["Disponibilité", c => c.deja ? (c.deja === "CONFIRMEE" ? "Confirmé pour l'événement" : "Déjà demandé") : c.statut, null,
        v => LIB[v] || v || "—"],
      ["Prix de départ", c => c.prix, "min", (v, c) => v == null ? "Sur demande" : dt(v) + (c.unite ? " " + c.unite : "")],
      ["Note", c => c.note, "max", v => v ? "★ " + v.toLocaleString("fr-FR") : "Nouveau"],
      ["Réservé", c => c.nb, "max", v => v + " fois"],
      ["Ville", c => c.ville, null, v => v || "—"],
      ["Services", c => c.services, null, v => v || "—"],
    ];
    let h = "<div></div>" + comparer.map(c => `<div class="h">${echap(c.nom)}</div>`).join("");
    lignes.forEach(([lib, f, sens, fmt]) => {
      const vals = comparer.map(f), nums = vals.filter(v => typeof v === "number" && !isNaN(v) && v > 0);
      const best = sens && nums.length > 1 ? (sens === "min" ? Math.min(...nums) : Math.max(...nums)) : null;
      h += `<div class="t">${lib}</div>` + vals.map((v, i) => `<div class="${best !== null && v === best ? "best" : ""}">${echap(fmt(v, comparer[i]))}</div>`).join("");
    });
    const g = $("[data-pl-grille-c]");
    g.style.gridTemplateColumns = `130px repeat(${comparer.length}, minmax(0,1fr))`;
    g.innerHTML = h;
    tableau.hidden = voile.hidden = false;
    $("[data-pl-fermer]").focus();
  });
  $("[data-pl-fermer]").addEventListener("click", fermer);
  voile.addEventListener("click", fermer);
  document.addEventListener("keydown", e => { if (e.key === "Escape" && !tableau.hidden) fermer(); });

  majCartes();
  majComparateur();

  /* ================================================================================================
     Pile d'invitations : l'événement de devant décide des disponibilités affichées dans la grille.
     Défilement auto toutes les 4,5 s (pause au survol, onglet caché, bouton) ; rien si mouvement réduit.
     ================================================================================================ */
  const pile = $("[data-pl-pile]");
  if (!pile) return;
  const invs = [...pile.querySelectorAll("[data-pl-inv]")];
  const DUREE = 4500, ENVOL = 600;
  const zone = $("[data-pl-pile-z]"), barre = $("[data-pl-temps]"), bPause = $("[data-pl-pause]");
  // ordre de la pile : l'événement actif devant, puis les suivants (ordre des billets, en boucle)
  const iActif = Math.max(0, invs.findIndex(a => a.classList.contains("on")));
  let ordre = invs.slice(iActif).concat(invs.slice(0, iActif));
  const placer = () => ordre.forEach((a, i) => {
    a.dataset.pos = i;
    a.tabIndex = i === 0 ? 0 : -1;
    a.toggleAttribute("aria-hidden", i !== 0);
    a.classList.toggle("on", i === 0);
    if (i === 0) a.setAttribute("aria-current", "true"); else a.removeAttribute("aria-current");
  });
  placer();

  // ---- recharge la grille (et les chiffres, les outils) pour l'événement de devant, sans recharger la page ----
  let requete = null, attente = 0;
  function recharger(a) {
    clearTimeout(attente);
    attente = setTimeout(async () => {          // on attend que la carte soit posée (pas de fetch à chaque clic rapide)
      if (requete) requete.abort();
      requete = new AbortController();
      const url = new URL(a.dataset.plFiltre || a.href, location.href);   // href : page « Mon événement »
      url.searchParams.delete("page");
      const res = $("[data-pl-zone='resultats']");
      if (res) res.classList.add("pl-charge");
      try {
        const r = await fetch(url, {signal: requete.signal, headers: {"X-Requested-With": "XMLHttpRequest"}, credentials: "same-origin"});
        if (!r.ok) throw new Error(r.status);
        const doc = new DOMParser().parseFromString(await r.text(), "text/html");
        const neuf = doc.querySelector("[data-pl]");
        if (!neuf) throw new Error("page inattendue");
        ["kpis", "outils", "resultats"].forEach(z => {
          const vieux = $(`[data-pl-zone='${z}']`), nouveau = neuf.querySelector(`[data-pl-zone='${z}']`);
          if (vieux && nouveau) vieux.replaceWith(document.importNode(nouveau, true));
        });
        const v = $("[data-pl-vitrine]"), nv = neuf.querySelector("[data-pl-vitrine]");
        if (v && nv) v.href = nv.getAttribute("href");
        racine.dataset.evenement = neuf.dataset.evenement || "";
        racine.dataset.evenementPk = evtPk = neuf.dataset.evenementPk || "";
        history.replaceState(null, "", url.pathname + url.search);
        // cartes une par une (fondu qui monte, 70 ms de décalage) ; .reveal n'est suivi que par main.js au chargement
        cartes().forEach((li, i) => {
          li.classList.remove("reveal");
          if (!REDUIT) { li.style.setProperty("--d", `${i * 70}ms`); li.classList.add("pl-apparait"); }
        });
        const nb = $("[data-pl-nb-fav]");
        if (nb) nb.textContent = favoris.size;
        comparer = comparer.map(c => { const li = cartes().find(x => x.dataset.plCarte === String(c.id)); return li ? fiche(li) : c; });
        ecrire("comparer", comparer);
        majCartes(); majComparateur(); verifierAlertes();
        document.dispatchEvent(new CustomEvent("pl:recharge"));   // vue Carte : carte.js se réinitialise
      } catch (err) {
        if (err.name !== "AbortError") location.href = a.dataset.plFiltre || a.href;   // repli : navigation classique
      } finally {
        const z = $("[data-pl-zone='resultats']");
        if (z) z.classList.remove("pl-charge");
      }
    }, REDUIT ? 0 : ENVOL + 80);
  }

  // ---- avancer / reculer ----
  let occupe = false;
  function annoncer() {
    const a = ordre[0], t = $("[data-pl-annonce]");
    if (t) t.textContent = a.getAttribute("aria-label") || "";
  }
  function suivant() {
    if (occupe || ordre.length < 2) return;
    const devant = ordre[0];
    if (REDUIT) { ordre.push(ordre.shift()); placer(); annoncer(); recharger(ordre[0]); return; }
    occupe = true;
    devant.classList.add("pl-envol");                         // s'envole à gauche en tournant
    ordre.push(ordre.shift());
    ordre.slice(0, -1).forEach((a, i) => { a.dataset.pos = i; });   // les autres avancent
    setTimeout(() => {
      devant.classList.remove("pl-envol");                    // puis repasse derrière
      placer(); occupe = false;
    }, ENVOL);
    annoncer(); recharger(ordre[0]);
  }
  function precedent() {
    if (occupe || ordre.length < 2) return;
    const dernier = ordre.pop();
    ordre.unshift(dernier);
    if (!REDUIT) {
      dernier.classList.add("pl-retour");                     // revient depuis la gauche
      dernier.dataset.pos = 0;
      void dernier.offsetWidth;
      dernier.classList.remove("pl-retour");
    }
    placer(); annoncer(); recharger(ordre[0]);
  }

  // ---- minuterie : barre dorée, pauses (survol, onglet caché, bouton) ----
  const pauses = new Set();
  let minuterie = 0, debut = 0, reste = DUREE;
  // vue Carte : pas de défilement automatique (la carte se rechargerait sur un autre événement)
  const auto = !REDUIT && ordre.length > 1 && new URLSearchParams(location.search).get("vue") !== "carte";
  function lancerBarre(ms) {
    if (!barre) return;
    barre.style.animation = "none";
    void barre.offsetWidth;
    barre.style.animation = `pl-temps ${DUREE}ms linear forwards`;
    barre.style.animationDelay = `${ms - DUREE}ms`;            // reprend là où elle en était
    barre.style.animationPlayState = pauses.size ? "paused" : "running";
  }
  function cycle(ms = DUREE) {
    clearTimeout(minuterie);
    reste = ms; lancerBarre(ms);
    if (pauses.size) return;
    debut = performance.now();
    minuterie = setTimeout(() => { suivant(); cycle(); }, ms);
  }
  function pause(raison, oui) {
    if (!auto) return;
    const avant = pauses.size;
    oui ? pauses.add(raison) : pauses.delete(raison);
    if (!avant && pauses.size) {                               // on s'arrête : on garde le temps restant
      clearTimeout(minuterie);
      reste = Math.max(0, reste - (performance.now() - debut));
      if (barre) barre.style.animationPlayState = "paused";
    } else if (avant && !pauses.size) {
      debut = performance.now();
      if (barre) barre.style.animationPlayState = "running";
      minuterie = setTimeout(() => { suivant(); cycle(); }, reste);
    }
    if (bPause) {
      const manuel = pauses.has("bouton");
      bPause.setAttribute("aria-pressed", String(manuel));
      bPause.textContent = manuel ? "▶ défiler" : "❚❚ pause";
    }
  }
  const relancer = () => { if (auto) cycle(); };              // une action manuelle remet le compteur à zéro
  const bSuiv = $("[data-pl-suiv]"), bPrec = $("[data-pl-prec]");
  if (bSuiv) bSuiv.addEventListener("click", () => { suivant(); relancer(); });
  if (bPrec) bPrec.addEventListener("click", () => { precedent(); relancer(); });
  if (zone) {
    zone.addEventListener("keydown", e => {
      if (e.key === "ArrowRight") { e.preventDefault(); suivant(); relancer(); }
      if (e.key === "ArrowLeft") { e.preventDefault(); precedent(); relancer(); }
    });
  }
  if (!auto) {
    const d = $(".pl-defile");
    if (d) d.hidden = true;
    return;
  }
  bPause.addEventListener("click", () => pause("bouton", !pauses.has("bouton")));
  pile.addEventListener("pointerenter", () => pause("survol", true));
  pile.addEventListener("pointerleave", () => pause("survol", false));
  zone.addEventListener("focusin", e => { if (e.target.matches(":focus-visible")) pause("focus", true); });   // clavier seulement
  zone.addEventListener("focusout", e => { if (!zone.contains(e.relatedTarget)) pause("focus", false); });
  document.addEventListener("visibilitychange", () => pause("onglet", document.hidden));
  cycle();
})();
