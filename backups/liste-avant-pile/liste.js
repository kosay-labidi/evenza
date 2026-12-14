/* Liste des prestataires : ♡ favoris, ⇄ comparateur (3 au plus), alertes « m'alerter », tri envoyé dès qu'il change.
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
  const evtPk = racine.dataset.evenementPk;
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

  // ---- cartes ----
  const cartes = $$("[data-pl-carte]");
  const fiche = li => ({
    id: li.dataset.plCarte, nom: li.dataset.nom, img: li.dataset.img, ville: li.dataset.ville,
    statut: li.dataset.statut, deja: li.dataset.deja, prix: li.dataset.prix ? parseFloat(li.dataset.prix) : null, unite: li.dataset.unite,
    note: li.dataset.note ? parseFloat(li.dataset.note.replace(",", ".")) : null, nb: parseInt(li.dataset.nb || "0", 10),
    services: li.dataset.services, evenement: racine.dataset.evenement,
  });
  // les fiches du comparateur se mettent à jour avec la page (statut pour l'événement choisi, prix…)
  comparer = comparer.map(c => { const li = cartes.find(x => x.dataset.plCarte === String(c.id)); return li ? fiche(li) : c; }).slice(0, 3);
  ecrire("comparer", comparer);

  function majCartes() {
    cartes.forEach(li => {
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
  cartes.forEach(li => {
    const id = li.dataset.plCarte;
    if (alertes[id] && alertes[id] === evtPk && li.dataset.statut && li.dataset.statut !== "complet") {
      setTimeout(() => toast(`Bonne nouvelle : ${li.dataset.nom} n'est plus complet à ta date.`), 600);
      delete alertes[id];
    }
  });
  ecrire("alertes", alertes);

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
  $("[data-pl-seul-fav]").addEventListener("click", () => {
    const params = new URLSearchParams(location.search);
    params.delete("page");
    if (seulFav) params.delete("favoris");
    else params.set("favoris", [...favoris].join(","));
    location.search = params.toString();
  });

  // ---- tri : envoyé dès qu'il change ----
  const tri = $("[data-pl-tri]");
  if (tri) tri.addEventListener("change", () => tri.form.submit());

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
})();
