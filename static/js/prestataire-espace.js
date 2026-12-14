/* =====================================================================================
   Évenza · Espace prestataire et évaluation (chargé seulement par les gabarits de prestataires/).
   Tout fonctionne sans JavaScript (formulaires classiques) ; ce script ajoute :
   1. l'interrupteur actif / inactif en AJAX (Mes services) ;
   2. les prix du calendrier qui « respirent » quand on règle le prix ou la majoration (Mes tarifs) ;
   3. le planning : clic ou glisser sur plusieurs cases pour ouvrir / fermer (AJAX + CSRF) ;
   4. le mini-calendrier de la fiche : les 3 créneaux du jour choisi ;
   5. le montant de réservation pré-rempli avec le tarif du prestataire.
   ===================================================================================== */
(() => {
  "use strict";
  const csrf = form => (form && form.querySelector("[name=csrfmiddlewaretoken]") || document.querySelector("[name=csrfmiddlewaretoken]") || {}).value || "";
  const annoncer = (zone, texte, erreur) => {
    if (!zone) return;
    zone.textContent = texte || "";
    zone.classList.toggle("est-erreur", !!erreur);
  };
  const envoyer = (url, donnees, form) => fetch(url, {
    method: "POST", body: donnees, credentials: "same-origin",
    headers: { "X-CSRFToken": csrf(form), "X-Requested-With": "XMLHttpRequest", "Accept": "application/json" },
  }).then(r => r.ok ? r.json() : Promise.reject(r));
  const nf = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 });
  const nf2 = new Intl.NumberFormat("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

  /* ---------- 1. Mes services : interrupteur ---------- */
  document.querySelectorAll("[data-pr-switch]").forEach(form => {
    form.addEventListener("submit", e => {
      e.preventDefault();
      const btn = form.querySelector(".pr-esp-switch");
      const champ = form.querySelector("[name=actif]");
      const carte = form.closest("[data-pr-offre]");
      const zone = document.querySelector("[data-pr-annonce]");
      btn.setAttribute("aria-busy", "true");
      envoyer(form.action || location.href, new FormData(form), form).then(rep => {
        btn.setAttribute("aria-checked", rep.actif ? "true" : "false");
        champ.value = rep.actif ? "0" : "1";
        const txt = btn.querySelector(".pr-esp-switch-txt");
        txt.textContent = rep.actif ? txt.dataset.on : txt.dataset.off;
        if (carte) carte.classList.toggle("est-inactif", !rep.actif);
        annoncer(zone, rep.message);
      }).catch(() => form.submit()).finally(() => btn.removeAttribute("aria-busy"));
    });
  });

  /* ---------- 2. Mes tarifs : le prix qui respire ---------- */
  const tarifs = document.querySelector("[data-pr-tarifs]");
  if (tarifs) {
    const prix = tarifs.querySelector("[data-pr-prix]");
    const maj = tarifs.querySelector("[data-pr-majoration]");
    const sortie = tarifs.querySelector("[data-pr-majoration-sortie]");
    const apercu = document.querySelector("[data-pr-apercu-prix]");
    const apercuUnite = document.querySelector("[data-pr-apercu-unite]");
    const legendeUnite = document.querySelector("[data-pr-legende-unite]");
    const unites = { FORFAIT: ["le forfait", "la prestation"], PAR_PERSONNE: ["par personne", "1 personne"], PAR_HEURE: ["par heure", "1 heure"] };
    const calme = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const maj_ = () => {
      const base = parseFloat(String(prix.value).replace(",", ".")) || 0;
      const m = Math.max(0, Math.min(50, parseInt(maj.value, 10) || 0));
      if (sortie) sortie.textContent = `+${m} %`;
      maj.style.setProperty("--pe-rempli", `${m * 2}%`);
      if (apercu) apercu.textContent = base > 0 ? nf.format(base) : "—";
      tarifs.querySelectorAll("[data-pr-prix-jour]").forEach(cel => {
        const majore = cel.closest("td").hasAttribute("data-majore");
        const val = base > 0 ? nf.format(Math.round(base * (majore ? 1 + m / 100 : 1))) : "—";
        if (cel.textContent !== val) {
          cel.textContent = val;
          if (!calme) { cel.classList.remove("respire"); void cel.offsetWidth; cel.classList.add("respire"); }
        }
      });
    };
    [prix, maj].forEach(el => el && el.addEventListener("input", maj_));
    tarifs.querySelectorAll("[data-pr-unite], input[name=unite]").forEach(r => r.addEventListener("change", () => {
      const u = unites[r.value]; if (!u) return;
      if (apercuUnite) apercuUnite.textContent = u[0];
      if (legendeUnite) legendeUnite.textContent = u[1];
    }));
    if (prix && maj) maj.style.setProperty("--pe-rempli", `${(parseInt(maj.value, 10) || 0) * 2}%`);
  }

  /* ---------- 3. Mes disponibilités : planning ---------- */
  const planning = document.querySelector("[data-pr-planning]");
  if (planning) {
    const url = planning.dataset.url;
    const form = planning.querySelector("form");
    const zone = planning.querySelector("[data-pr-annonce]");
    const statOuverts = document.querySelector('[data-pr-stat="ouverts"]');
    let glisse = null;   // { cible: "ferme" | "ouvert", choix: Set<button> }

    const peindre = (btn, etat) => {
      btn.dataset.etat = etat;
      btn.classList.toggle("est-ferme", etat === "ferme");
      btn.classList.toggle("est-ouvert", etat === "ouvert");
      btn.setAttribute("aria-pressed", etat === "ferme" ? "true" : "false");
      btn.querySelector(".pr-esp-case-etat").textContent = etat === "ferme" ? "Fermé" : "Ouvert";
      const label = btn.getAttribute("aria-label").replace(/ : .*$/, "");
      btn.setAttribute("aria-label", `${label} : ${etat === "ferme" ? "fermé" : "ouvert"}`);
      btn.setAttribute("formaction", `${url}?etat=${etat === "ferme" ? "ouvert" : "ferme"}`);
    };
    const compter = () => {
      if (statOuverts) statOuverts.textContent = planning.querySelectorAll('button.pr-esp-case[data-etat="ouvert"]').length;
    };
    const valider = (boutons, cible) => {
      if (!boutons.length) return;
      const avant = boutons.map(b => [b, b.dataset.etat]);
      boutons.forEach(b => { b.classList.remove("est-selection"); peindre(b, cible); });
      compter();
      const fd = new FormData();
      boutons.forEach(b => fd.append("cases", b.dataset.cle));
      fd.append("etat", cible);
      fd.append("semaine", planning.dataset.semaine);
      envoyer(url, fd, form).then(rep => {
        (rep.refuses || []).forEach(r => {
          const b = planning.querySelector(`button[data-cle="${r.cle}"]`);
          const ancien = avant.find(([x]) => x === b);
          if (b && ancien) { peindre(b, ancien[1]); b.classList.add("est-refuse"); setTimeout(() => b.classList.remove("est-refuse"), 500); }
        });
        compter();
        const n = (rep.modifies || []).length;
        if (rep.refuses && rep.refuses.length) annoncer(zone, rep.refuses[0].raison, true);
        else annoncer(zone, `${n} créneau${n > 1 ? "x" : ""} ${cible === "ferme" ? "fermé" : "ouvert"}${n > 1 ? "s" : ""}.`);
      }).catch(() => {
        avant.forEach(([b, e]) => peindre(b, e)); compter();
        annoncer(zone, "Enregistrement impossible : vérifiez votre connexion et réessayez.", true);
      });
    };

    planning.addEventListener("pointerdown", e => {
      const b = e.target.closest("button.pr-esp-case");
      if (!b || b.disabled || e.button !== 0) return;
      e.preventDefault();
      if (b.hasPointerCapture && b.hasPointerCapture(e.pointerId)) b.releasePointerCapture(e.pointerId);
      glisse = { cible: b.dataset.etat === "ferme" ? "ouvert" : "ferme", choix: new Set([b]) };
      b.classList.add("est-selection");
    });
    planning.addEventListener("pointermove", e => {
      if (!glisse) return;
      const el = document.elementFromPoint(e.clientX, e.clientY);
      const b = el && el.closest("button.pr-esp-case");
      if (b && !b.disabled && planning.contains(b) && !glisse.choix.has(b)) { glisse.choix.add(b); b.classList.add("est-selection"); }
    });
    const finir = () => {
      if (!glisse) return;
      const { cible, choix } = glisse; glisse = null;
      valider([...choix].filter(b => b.dataset.etat !== cible), cible);
      choix.forEach(b => b.classList.remove("est-selection"));
    };
    document.addEventListener("pointerup", finir);
    document.addEventListener("pointercancel", () => { if (glisse) { glisse.choix.forEach(b => b.classList.remove("est-selection")); glisse = null; } });
    // clavier (Entrée / Espace) : un créneau à la fois ; la souris passe par pointerdown / pointerup
    planning.addEventListener("click", e => {
      const b = e.target.closest("button.pr-esp-case");
      if (!b) return;
      e.preventDefault();
      if (e.detail === 0 && !b.disabled) valider([b], b.dataset.etat === "ferme" ? "ouvert" : "ferme");
    });
  }

  /* ---------- 4. Fiche du prestataire : créneaux du jour choisi ---------- */
  const dispo = document.querySelector("[data-pr-dispo]");
  const donnees = document.getElementById("pr-dispo-donnees");
  if (dispo && donnees) {
    const jours = JSON.parse(donnees.textContent);
    const titre = dispo.querySelector("[data-pr-jour-titre]");
    dispo.addEventListener("click", e => {
      const b = e.target.closest("button[data-jour]");
      if (!b) return;
      const d = jours[b.dataset.jour]; if (!d) return;
      dispo.querySelectorAll("button[data-jour]").forEach(x => x.setAttribute("aria-pressed", x === b ? "true" : "false"));
      titre.textContent = d.titre.charAt(0).toUpperCase() + d.titre.slice(1);
      dispo.querySelectorAll("[data-creneau]").forEach(li => {
        const libre = !!d.creneaux[li.dataset.creneau];
        li.classList.toggle("est-libre", libre); li.classList.toggle("est-pris", !libre);
        li.querySelector(".pr-esp-creneau-etat").textContent = libre ? "libre" : "pris";
      });
    });
  }

  /* ---------- 5. Réservation : montant pré-rempli avec le tarif ---------- */
  const tarifsEvt = document.getElementById("pr-tarifs-evenement");
  if (tarifsEvt) {
    const table = JSON.parse(tarifsEvt.textContent);
    const p = document.getElementById("id_prestataire");
    const s = document.getElementById("id_service");
    const m = document.getElementById("id_montant");
    const aide = document.querySelector("[data-pr-tarif-aide]");
    // le montant est remplacé seulement s'il est vide ou s'il vient lui-même d'un tarif (jamais une saisie)
    const egal = (a, b) => a !== "" && b !== undefined && parseFloat(a) === parseFloat(b);
    let auto = m && p && s && egal(m.value, table[`${p.value}-${s.value}`]) ? m.value : "";
    const remplir = () => {
      if (!p || !s || !m) return;
      const prix = table[`${p.value}-${s.value}`];
      if (aide) {
        aide.hidden = !prix;
        if (prix) aide.textContent = `Tarif du prestataire pour cet événement : ${nf2.format(parseFloat(prix))} DT (majoration du week-end comprise).`;
      }
      if (prix && (m.value === "" || m.value === auto)) { m.value = prix; auto = prix; }
    };
    [p, s].forEach(el => el && el.addEventListener("change", remplir));
    remplir();
  }
})();
