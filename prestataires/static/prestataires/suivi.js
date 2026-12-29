/* « Mon événement » : onglets, budget modifiable (AJAX), relance / remplacement / réaffichage / avis sans
   rechargement, tiroir du prestataire (Récapitulatif · Mes notes · Historique), note privée enregistrée
   automatiquement (debounce), « Masquer ». Sans JavaScript, chaque formulaire s'envoie normalement. */
(() => {
  "use strict";
  const racine = document.querySelector("[data-su]");
  if (!racine) return;
  racine.classList.add("su-js");
  const $ = (s, el = racine) => el.querySelector(s);
  const $$ = (s, el = racine) => [...el.querySelectorAll(s)];
  const csrf = $("input[name=csrfmiddlewaretoken]").value;
  const fiches = JSON.parse(document.getElementById("su-fiches").textContent || "{}");
  const annonce = $("[data-su-annonce]");

  // ---- petit message ----
  let toastEl = null, toastT = 0;
  function toast(msg, urgent = false) {
    if (!toastEl) { toastEl = document.createElement("div"); toastEl.className = "su-toast"; racine.append(toastEl); }
    toastEl.textContent = msg;
    toastEl.classList.toggle("urgent", urgent);
    toastEl.classList.add("vu");
    annonce.textContent = msg;
    clearTimeout(toastT);
    toastT = setTimeout(() => toastEl.classList.remove("vu"), 3200);
  }

  async function envoyer(url, donnees) {
    const corps = donnees instanceof FormData ? donnees : new FormData();
    if (!(donnees instanceof FormData)) Object.entries(donnees || {}).forEach(([k, v]) => corps.append(k, v));
    const r = await fetch(url, {method: "POST", body: corps, credentials: "same-origin",
      headers: {"X-CSRFToken": csrf, "X-Requested-With": "XMLHttpRequest", "Accept": "application/json"}});
    let json = {};
    try { json = await r.json(); } catch (e) { json = {ok: false, message: "Réponse inattendue du serveur."}; }
    return json;
  }

  // ---- onglets de la page ----
  $$("[data-su-onglet]").forEach(t => t.addEventListener("click", e => {
    e.preventDefault();
    const nom = t.dataset.suOnglet;
    $$("[data-su-onglet]").forEach(x => x.setAttribute("aria-selected", String(x === t)));
    ["preparer", "apres"].forEach(n => { const p = document.getElementById(`su-${n}`); if (p) p.hidden = n !== nom; });
    history.replaceState(null, "", nom === "preparer" ? location.pathname : `?onglet=${nom}`);
  }));

  // ---- budget maximum, enregistré pendant la frappe ----
  const fBudget = $("[data-su-budget-form]");
  if (fBudget) {
    const carte = $("[data-su-budget]"), champ = $("[data-su-max]"), txt = $("[data-su-budget-txt]");
    const nb = v => Number(v).toLocaleString("fr-FR", {maximumFractionDigits: 0});
    let t = 0, dernier = champ.value;
    const sauver = async () => {
      clearTimeout(t);
      if (champ.value === dernier || champ.value === "") return;
      dernier = champ.value;
      const j = await envoyer(fBudget.action, new FormData(fBudget));
      if (!j.ok) { toast(j.message, true); return; }
      const b = j.budget;
      carte.classList.toggle("su-depasse", b.depasse);
      $("[data-su-b-conf]").style.width = `${b.pc_confirme}%`;
      $("[data-su-b-dem]").style.width = `${b.pc_demande}%`;
      txt.innerHTML = "";
      if (b.depasse) { const s = document.createElement("strong"); s.textContent = `Dépassement de ${nb(b.depassement)} DT`; txt.append(s); }
      else txt.textContent = `Reste ${nb(b.reste)} DT`;
      annonce.textContent = `Budget enregistré : ${txt.textContent}`;
    };
    champ.addEventListener("input", () => { clearTimeout(t); t = setTimeout(sauver, 700); });
    champ.addEventListener("change", sauver);
    fBudget.addEventListener("submit", e => { e.preventDefault(); dernier = null; sauver(); });
  }

  // ---- relancer, remplacer, réafficher, publier un avis ----
  racine.addEventListener("submit", async e => {
    const f = e.target;
    const type = ["suRelance", "suRemplacer", "suReafficher", "suAvis"].find(k => k in f.dataset);
    if (!type) return;
    e.preventDefault();
    const bouton = f.querySelector("button[type=submit]");
    if (bouton) bouton.disabled = true;
    const j = await envoyer(f.action, new FormData(f));
    toast(j.message, !j.ok);
    if (!j.ok) { if (bouton && type !== "suRelance") bouton.disabled = false; if (type === "suRelance" && bouton) bouton.textContent = "Relancé"; return; }
    if (type === "suRelance") { bouton.textContent = "Relancé"; bouton.title = "Une relance par 24 h"; }
    else if (type === "suReafficher") { f.remove(); if (!$(".su-masques form")) $(".su-masques").remove(); }
    else if (type === "suRemplacer") setTimeout(() => location.reload(), 900);
    else if (type === "suAvis") {
      const note = Number(new FormData(f).get("note")), carte = f.closest(".su-avis-carte");
      const etoiles = document.createElement("p");
      etoiles.className = "su-etoiles-fixes";
      etoiles.setAttribute("aria-label", `Note : ${note} sur 5`);
      etoiles.innerHTML = [1, 2, 3, 4, 5].map(i => `<span class="${i <= note ? "on" : ""}">★</span>`).join("");
      const merci = document.createElement("p");
      merci.className = "su-merci"; merci.textContent = "Merci, avis publié.";
      f.replaceWith(etoiles, merci);
      carte.classList.add("su-publie");
    }
  });

  // ---- tiroir du prestataire ----
  const tiroir = $("[data-su-tiroir]"), voile = $("[data-su-voile]");
  const REDUIT = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let fiche = null, avant = null;
  const remplir = (cle, v) => $$(`[data-t="${cle}"]`, tiroir).forEach(el => { el.textContent = v ?? ""; });
  const url = (modele, id) => modele.replace(/\/0\/$/, `/${id}/`);

  function ongletTiroir(nom) {
    $$("[data-su-t-onglet]", tiroir).forEach(b => b.setAttribute("aria-selected", String(b.dataset.suTOnglet === nom)));
    $$("[data-su-t-panneau]", tiroir).forEach(p => { p.hidden = p.dataset.suTPanneau !== nom; });
  }
  function ouvrir(id, declencheur) {
    fiche = fiches[id];
    if (!fiche) return;
    avant = declencheur || document.activeElement;
    $("[data-t=statut]", tiroir).className = `su-badge su-${fiche.statut_code}`;
    ["type", "nom", "statut", "evenement", "date", "creneau", "service", "unitaire", "quantite", "total"]
      .forEach(k => remplir(k, fiche[k]));
    $("[data-t-devis]", tiroir).href = url(racine.dataset.urlDevis, fiche.id);
    const note = $("[data-su-note]", tiroir);
    note.value = fiche.note || "";
    $("[data-su-note-etat]", tiroir).textContent = "";
    const h = fiche.historique || [];
    remplir("nb_histo", h.length);
    remplir("nb_histo_txt", h.length > 1 ? "événements ensemble" : "événement ensemble");
    const ul = $("[data-su-histo]", tiroir);
    ul.innerHTML = "";
    h.forEach(x => {
      const li = document.createElement("li");
      const t = document.createElement("b"); t.textContent = x.titre;
      const d = document.createElement("span"); d.textContent = x.date;
      const n = document.createElement("span"); n.className = "su-n";
      n.textContent = x.note != null ? `★ ${String(x.note).replace(".", ",")}` : "sans avis";
      const g = document.createElement("div"); g.append(t, document.createElement("br"), d);
      li.append(g, n); ul.append(li);
    });
    if (!h.length) { const li = document.createElement("li"); li.textContent = "Première collaboration."; ul.append(li); }
    const fm = $("[data-su-masquer]", tiroir);
    fm.action = url(racine.dataset.urlMasquer, fiche.prestataire);
    fm.querySelector("button").disabled = !!fiche.masque;
    fm.querySelector("button").textContent = fiche.masque ? "Déjà masqué" : "Masquer";
    ongletTiroir("recap");
    tiroir.hidden = voile.hidden = false;
    requestAnimationFrame(() => { tiroir.classList.add("ouvert"); voile.classList.add("ouvert"); });
    tiroir.focus();
  }
  function fermer() {
    if (tiroir.hidden) return;
    sauverNote(true);
    tiroir.classList.remove("ouvert"); voile.classList.remove("ouvert");
    setTimeout(() => { tiroir.hidden = voile.hidden = true; }, REDUIT ? 0 : 320);
    if (avant && avant.focus) avant.focus();
  }
  racine.addEventListener("click", e => {
    const b = e.target.closest("[data-su-fiche]");
    if (b) ouvrir(b.dataset.suFiche, b);
  });
  $$("[data-su-t-onglet]", tiroir).forEach(b => b.addEventListener("click", () => ongletTiroir(b.dataset.suTOnglet)));
  $("[data-su-fermer]", tiroir).addEventListener("click", fermer);
  voile.addEventListener("click", fermer);
  document.addEventListener("keydown", e => {
    if (tiroir.hidden) return;
    if (e.key === "Escape") { e.preventDefault(); fermer(); }
    if (e.key === "Tab") {                       // le focus reste dans le tiroir
      const f = $$("a[href],button:not([disabled]),textarea,input,[tabindex='0']", tiroir).filter(x => !x.closest("[hidden]"));
      if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    }
  });

  // ---- note privée : enregistrée 800 ms après la dernière frappe ----
  const note = $("[data-su-note]", tiroir), etat = $("[data-su-note-etat]", tiroir);
  let tNote = 0;
  async function sauverNote(tout_de_suite = false) {
    clearTimeout(tNote);
    if (!fiche || note.value === (fiche.note || "")) return;
    const f = fiche, texte = note.value;
    etat.textContent = "Enregistrement…";
    const j = await envoyer(url(racine.dataset.urlNote, f.prestataire), {texte});
    if (!j.ok) { etat.textContent = j.message; return; }
    Object.values(fiches).forEach(x => { if (x.prestataire === f.prestataire) x.note = texte; });  // même prestataire
    if (fiche === f) etat.textContent = `Enregistré à ${j.maj}`;
    if (tout_de_suite) annonce.textContent = "Note enregistrée.";
  }
  note.addEventListener("input", () => { clearTimeout(tNote); etat.textContent = "…"; tNote = setTimeout(sauverNote, 800); });
  note.addEventListener("blur", () => sauverNote());

  // ---- masquer (liste noire) ----
  $("[data-su-masquer]", tiroir).addEventListener("submit", async e => {
    e.preventDefault();
    const f = e.target;
    const j = await envoyer(f.action, new FormData(f));
    toast(j.message, !j.ok);
    if (j.ok) { fermer(); setTimeout(() => location.reload(), 1100); }
  });
})();
