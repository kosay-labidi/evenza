/* Vue Carte + « Meilleurs matchs » (liste des prestataires, ?vue=carte). Leaflet auto-hébergé (lib/leaflet).
   - épingle encre déplaçable (ou clic sur la carte, ou une salle connue) + cercle du rayon en pointillés or ;
   - lieu / rayon modifiés → lieu enregistré (POST + CSRF), cadrage animé du cercle, scores recalculés ;
   - budget max → scores recalculés (non enregistré) ;
   - clic sur un élément de la liste ↔ sur un marqueur : les deux en valeur + ligne en pointillés vers le lieu ;
   - tuiles indisponibles : fond uni champagne, les points restent.
   La zone est remplacée en fetch quand l'invitation de devant change (liste.js) : réinitialisation sur pl:recharge. */
(() => {
  "use strict";
  const REDUIT = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const nb = v => Number(v).toLocaleString("fr-FR", {maximumFractionDigits: 0});
  const classe = s => (s >= 75 ? "s75" : s >= 50 ? "s50" : "s0");
  let carteActive = null;

  function init() {
    const z = document.querySelector("[data-cm]");
    if (!z || z.dataset.cmPret || !window.L) return;
    z.dataset.cmPret = "1";
    if (carteActive) { carteActive.remove(); carteActive = null; }        // ancienne zone remplacée
    const C = JSON.parse(document.getElementById("cm-config").textContent);
    const csrf = z.querySelector("input[name=csrfmiddlewaretoken]").value;
    const $ = s => z.querySelector(s);
    const elCarte = $("[data-cm-carte]"), zoneCarte = $(".cm-carte-z"), liste = $("[data-cm-liste]"), compte = $("[data-cm-compte]");
    const rayonIn = $("[data-cm-rayon]"), rayonTxt = $("[data-cm-rayon-txt]");
    const budgetIn = $("[data-cm-budget]"), budgetTxt = $("[data-cm-budget-txt]"), lieuTxt = $("[data-cm-lieu]");

    let lieu = {lat: C.lieu.lat, lng: C.lieu.lng, nom: C.lieu.nom}, rayon = Number(C.lieu.rayon) || 80;
    let items = [], choisi = null, budgetMaxFixe = false;

    // ---- carte ----
    const map = L.map(elCarte, {zoomControl: true, scrollWheelZoom: true, zoomSnap: 0.25});
    carteActive = map;
    map.setView([lieu.lat, lieu.lng], 8);
    // Tuiles OpenStreetMap : le site envoie « Referrer-Policy: same-origin », et OSM bloque les tuiles sans Referer
    // (« Access blocked ») → referrerPolicy sur les <img> des tuiles. Le fond CARTO Positron exige désormais une
    // clé d'API (tuiles « API KEY REQUIRED ») : il reste à demander à l'équipe. Couleurs : filtre CSS sans vert.
    const tuiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, className: "cm-tuiles", referrerPolicy: "strict-origin-when-cross-origin",
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);
    // tuile en échec (ou rien après 8 s) : fond uni champagne + contour de la Tunisie, les marqueurs restent
    let chargees = 0, sansFondFait = false;
    function sansFond() {
      if (sansFondFait) return;
      sansFondFait = true;
      map.removeLayer(tuiles);
      zoneCarte.classList.add("cm-sans-tuiles");
      const msg = document.createElement("p");
      msg.className = "cm-message"; msg.setAttribute("role", "status");
      msg.textContent = "fond de carte indisponible";
      zoneCarte.appendChild(msg);
      if (z.dataset.cmContour) {
        fetch(z.dataset.cmContour, {credentials: "same-origin"}).then(r => r.ok ? r.json() : null).then(g => {
          if (g && map === carteActive) {
            L.geoJSON(g, {interactive: false, style: {color: "#A58A68", weight: 1.4, fillColor: "#F1E9DE",
              fillOpacity: 1, opacity: 0.9}}).addTo(map).bringToBack();
          }
        }).catch(() => {});
      }
    }
    tuiles.on("tileerror", sansFond);
    tuiles.on("tileload", () => { chargees++; });
    setTimeout(() => { if (!chargees) sansFond(); }, 8000);   // hors ligne

    const epingle = L.marker([lieu.lat, lieu.lng], {
      draggable: true, keyboard: true, zIndexOffset: 1000, title: "Lieu de l'événement (déplaçable)",
      icon: L.divIcon({className: "cm-epingle", html: "<span></span>", iconSize: [30, 38], iconAnchor: [14, 36]}),
    }).addTo(map);
    const cercle = L.circle([lieu.lat, lieu.lng], {radius: rayon * 1000, color: "#C5A880", weight: 1.6, dashArray: "6 7",
      fillColor: "#C5A880", fillOpacity: 0.07, interactive: false}).addTo(map);
    const calque = L.layerGroup().addTo(map);
    let ligne = null;
    const marqueurs = new Map();

    function cadrer() {
      const b = cercle.getBounds();
      if (REDUIT) map.fitBounds(b, {padding: [24, 24], animate: false});
      else map.flyToBounds(b, {padding: [24, 24], duration: 0.9, easeLinearity: 0.3});
    }

    // ---- enregistrer le lieu / recalculer ----
    let tEnr = 0, tCharge = 0, requete = null;
    function enregistrer() {
      clearTimeout(tEnr);
      tEnr = setTimeout(async () => {
        const f = new FormData();
        f.append("lat", lieu.lat.toFixed(6)); f.append("lng", lieu.lng.toFixed(6));
        f.append("rayon", Math.round(rayon)); f.append("nom", lieu.nom || "");
        try {
          await fetch(C.enregistrer, {method: "POST", body: f, credentials: "same-origin",
            headers: {"X-CSRFToken": csrf, "X-Requested-With": "XMLHttpRequest"}});
        } catch (e) { /* hors ligne : on garde le lieu à l'écran */ }
      }, 350);
    }
    function charger(attente = 250) {
      clearTimeout(tCharge);
      tCharge = setTimeout(async () => {
        if (requete) requete.abort();
        requete = new AbortController();
        const p = new URLSearchParams({evenement: C.evenement, lat: lieu.lat.toFixed(6), lng: lieu.lng.toFixed(6),
          rayon: Math.round(rayon), budget: Number(budgetIn.value) > 0 ? budgetIn.value : ""});
        if (C.service) p.set("service", C.service);
        if (C.q) p.set("q", C.q);
        if (C.favoris !== null && C.favoris !== undefined) p.set("favoris", C.favoris);
        compte.textContent = "Calcul des scores…";
        try {
          const r = await fetch(`${C.matching}?${p}`, {signal: requete.signal, credentials: "same-origin",
            headers: {"X-Requested-With": "XMLHttpRequest"}});
          if (!r.ok) throw new Error(r.status);
          items = (await r.json()).items || [];
          ajusterBudget();
          dessiner();
        } catch (e) {
          if (e.name !== "AbortError") compte.textContent = "Les scores n'ont pas pu être calculés. Réessaie.";
        }
      }, attente);
    }
    function deplacer(latlng, nom) {
      lieu = {lat: latlng.lat, lng: latlng.lng, nom};
      epingle.setLatLng(latlng);
      cercle.setLatLng(latlng);
      lieuTxt.textContent = nom;
      z.querySelectorAll("[data-cm-salle]").forEach(b => b.setAttribute("aria-pressed", String(b.title.startsWith(nom + " ·"))));
      enregistrer(); cadrer(); charger();
    }
    epingle.on("dragend", () => deplacer(epingle.getLatLng(), "Point choisi sur la carte"));
    map.on("click", e => deplacer(e.latlng, "Point choisi sur la carte"));
    z.querySelectorAll("[data-cm-salle]").forEach(b => b.addEventListener("click", () => {
      const s = C.salles[Number(b.dataset.cmSalle)];
      deplacer(L.latLng(s.lat, s.lng), s.nom);
    }));
    rayonIn.addEventListener("input", () => {
      rayon = Number(rayonIn.value);
      rayonTxt.textContent = `${rayon} km`;
      cercle.setRadius(rayon * 1000);
    });
    rayonIn.addEventListener("change", () => { enregistrer(); cadrer(); charger(); });
    const majBudgetTxt = () => { budgetTxt.textContent = Number(budgetIn.value) > 0 ? `${nb(budgetIn.value)} DT` : "aucun"; };
    budgetIn.addEventListener("input", () => { majBudgetTxt(); charger(450); });

    // borne du curseur budget : au moins le double du budget, et au-delà du prestataire le plus cher
    function ajusterBudget() {
      if (budgetMaxFixe) return;
      budgetMaxFixe = true;
      const prix = items.map(i => i.prix || 0);
      const haut = Math.max(Number(budgetIn.value) * 2, ...prix.map(x => x * 1.25), 1000);
      budgetIn.max = String(Math.ceil(haut / 500) * 500);
      budgetIn.step = haut > 20000 ? "100" : "50";
    }

    // ---- marqueurs et liste ----
    function positions() {
      // plusieurs prestataires dans la même ville : on les répartit en cercle autour du centre
      const groupes = new Map(), pos = new Map();
      items.filter(i => i.lat !== null).forEach(i => {
        const k = `${i.lat.toFixed(3)},${i.lng.toFixed(3)}`;
        if (!groupes.has(k)) groupes.set(k, []);
        groupes.get(k).push(i);
      });
      groupes.forEach(g => g.forEach((i, n) => {
        if (g.length === 1) { pos.set(i.id, [i.lat, i.lng]); return; }
        const a = (n / g.length) * Math.PI * 2, r = 0.012 + 0.003 * g.length;
        pos.set(i.id, [i.lat + r * Math.sin(a), i.lng + r * Math.cos(a) * 1.2]);
      }));
      return pos;
    }
    function dessiner() {
      calque.clearLayers(); marqueurs.clear(); if (ligne) { ligne.remove(); ligne = null; }
      const pos = positions();
      items.forEach(i => {
        if (!pos.has(i.id)) return;
        const m = L.marker(pos.get(i.id), {
          keyboard: false, title: `${i.nom} · score ${i.score}`, riseOnHover: true, zIndexOffset: i.score,
          icon: L.divIcon({className: "cm-marqueur", iconSize: [34, 34], iconAnchor: [17, 17],
            html: `<span class="cm-pt ${classe(i.score)}${i.pale ? " pale" : ""}" data-cm-pt="${i.id}">${i.score}</span>`}),
        }).addTo(calque);
        m.on("click", () => choisir(i.id, true));
        marqueurs.set(i.id, m);
      });
      liste.innerHTML = items.map((i, n) => `
        <li class="cm-item${i.pale ? " pale" : ""}" tabindex="0" data-cm-item="${i.id}" aria-label="${esc(i.nom)}, score ${i.score} sur 100">
          ${n === 0 && !i.pale ? '<span class="cm-meilleur">meilleur match ✦</span>' : ""}
          <span class="cm-anneau ${classe(i.score)}" style="--p:${i.score}"><b>${i.score}</b></span>
          <div>
            <h3>${esc(i.nom)}</h3>
            <p class="cm-sous">${esc(i.service)}${i.ville ? ` · ${esc(i.ville)}` : ""}</p>
            <ul class="cm-raisons">${i.raisons.map(r => `<li class="${r.ton}">${esc(r.texte)}</li>`).join("")}</ul>
            <div class="cm-bas">
              <span class="cm-prix">${i.prix !== null ? `dès <b>${nb(i.prix)} DT</b>` : "prix sur demande"}</span>
              <a class="cm-reserver" href="${esc(i.url_reserver)}">Réserver</a>
            </div>
          </div>
        </li>`).join("") || '<li class="cm-vide">Aucun prestataire ne correspond à ces filtres.</li>';
      const n = items.filter(i => !i.pale).length;
      compte.textContent = `${items.length} prestataire${items.length > 1 ? "s" : ""} · ${n} dans le rayon et disponible${n > 1 ? "s" : ""}`;
      if (choisi && marqueurs.has(choisi)) choisir(choisi, false);
    }
    function choisir(id, defiler) {
      choisi = id;
      liste.querySelectorAll("[data-cm-item]").forEach(li => li.classList.toggle("on", Number(li.dataset.cmItem) === id));
      elCarte.querySelectorAll("[data-cm-pt]").forEach(p => p.classList.toggle("on", Number(p.dataset.cmPt) === id));
      if (ligne) { ligne.remove(); ligne = null; }
      const m = marqueurs.get(id);
      if (m) {
        ligne = L.polyline([m.getLatLng(), epingle.getLatLng()], {color: "#38302C", weight: 1.4, dashArray: "4 6",
          opacity: 0.7, interactive: false}).addTo(map);
        map.panInside(m.getLatLng(), {padding: [40, 40], animate: !REDUIT});
      }
      if (defiler) {
        const li = liste.querySelector(`[data-cm-item="${id}"]`);
        if (li) li.scrollIntoView({block: "nearest", behavior: REDUIT ? "auto" : "smooth"});
      }
    }
    liste.addEventListener("click", e => {
      if (e.target.closest("a")) return;                    // « Réserver » : lien normal
      const li = e.target.closest("[data-cm-item]");
      if (li) choisir(Number(li.dataset.cmItem), false);
    });
    liste.addEventListener("keydown", e => {
      const li = e.target.closest("[data-cm-item]");
      if (li && (e.key === "Enter" || e.key === " ") && e.target === li) { e.preventDefault(); choisir(Number(li.dataset.cmItem), false); }
    });

    majBudgetTxt();
    setTimeout(() => { map.invalidateSize(); cadrer(); }, 60);
    charger(0);
  }

  init();
  document.addEventListener("pl:recharge", init);
})();
