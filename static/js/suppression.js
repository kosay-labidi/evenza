/* Suppression avec « Annuler » (Évenza). Composant réutilisable, chargé par app_base.html.

   Un lien s'active ainsi : <a href="URL de confirmation" data-suppression-url="URL"
                                data-suppression-cible="#ligne">Supprimer</a>
   1. Clic : POST « verifier=1 » (le serveur contrôle tout et ne supprime rien). Refus ou informations à montrer :
      on va sur la page de confirmation habituelle.
   2. La ligne est remplacée par une trace, la carte compte 8 secondes. « Annuler », Ctrl + Z (⌘ + Z) ou
      « Annuler » sur la trace : rien n'est envoyé.
   3. Fin du décompte ou croix : vrai POST de suppression (contrôles refaits côté serveur).
   4. Page quittée pendant le décompte : vrai POST envoyé par navigator.sendBeacon.
   Sans JavaScript : les liens mènent aux pages de confirmation, sans changement. */
(() => {
  const zone = document.querySelector("[data-suppression-zone]");
  if (!zone) return;

  const DUREE = 8000;
  const CIRCONFERENCE = 2 * Math.PI * 19;
  const csrf = zone.dataset.csrf;
  const carte = zone.querySelector("[data-sup-carte]");
  const pilule = zone.querySelector("[data-sup-pilule]");
  const titre = carte.querySelector("[data-sup-titre]");
  const noms = carte.querySelector("[data-sup-noms]");
  const secondes = carte.querySelector("[data-sup-secondes]");
  const anneau = carte.querySelector("[data-sup-anneau]");
  const btnAnnuler = carte.querySelector("[data-sup-annuler]");
  const texteAnnuler = carte.querySelector("[data-sup-annuler-texte]");
  const btnX = carte.querySelector("[data-sup-confirmer]");
  const modeleTrace = zone.querySelector("[data-sup-trace]");
  const reduit = window.matchMedia("(prefers-reduced-motion: reduce)");

  // La carte rejoint la pile des notifications (static/js/notifications.js), en bas au centre.
  (window.EvenzaNotifs ? window.EvenzaNotifs.pile() : document.body).append(zone);
  zone.hidden = false;
  anneau.style.strokeDasharray = CIRCONFERENCE;

  let attente = [];          // { url, libelle, redirection, cible, trace }
  let restant = DUREE;
  let pause = 0;             // survol et focus : le décompte s'arrête
  let dernier = null;
  let boucle = null;
  let enErreur = false;

  const signaler = (nom, entree) => document.dispatchEvent(new CustomEvent(`suppression:${nom}`,
    { detail: { url: entree.url, cible: entree.cible } }));

  const poster = async (url, donnees = {}) => {
    const fd = new FormData();
    fd.append("csrfmiddlewaretoken", csrf);
    Object.entries(donnees).forEach(([k, v]) => fd.append(k, v));
    const rep = await fetch(url, { method: "POST", body: fd, credentials: "same-origin",
                                   headers: { Accept: "application/json", "X-Requested-With": "XMLHttpRequest" } });
    if (!rep.ok) throw new Error(String(rep.status));
    return rep.json();
  };

  // ---------- Carte ----------
  const afficher = el => {
    el.hidden = false;
    requestAnimationFrame(() => el.classList.add("is-visible"));
  };
  const masquer = (el, ensuite) => {
    el.classList.remove("is-visible");
    setTimeout(() => { el.hidden = true; if (ensuite) ensuite(); }, reduit.matches ? 0 : 420);
  };

  const rendre = () => {
    const n = attente.length;
    titre.textContent = n > 1 ? `${n} éléments supprimés` : "Supprimé";
    noms.textContent = attente.map(e => e.libelle).join(", ");
    noms.title = noms.textContent;
    texteAnnuler.textContent = n > 1 ? "Tout annuler" : "Annuler";
  };

  const dessiner = () => {
    secondes.textContent = Math.max(1, Math.ceil(restant / 1000));
    anneau.style.strokeDashoffset = CIRCONFERENCE * (1 - Math.max(0, restant) / DUREE);
  };

  const tic = t => {
    if (dernier !== null && !pause) restant -= t - dernier;
    dernier = t;
    dessiner();
    if (restant <= 0) { confirmer(); return; }
    boucle = requestAnimationFrame(tic);
  };

  const demarrer = () => {
    restant = DUREE;
    dernier = null;
    cancelAnimationFrame(boucle);
    boucle = requestAnimationFrame(tic);
  };

  const arreter = () => { cancelAnimationFrame(boucle); boucle = null; };

  ["mouseenter", "focusin"].forEach(ev => carte.addEventListener(ev, () => { pause += 1; }));
  ["mouseleave", "focusout"].forEach(ev => carte.addEventListener(ev, () => { pause = Math.max(0, pause - 1); }));

  // ---------- Trace dans la liste ----------
  const poserTrace = entree => {
    const { cible } = entree;
    if (!cible) return;
    let trace;
    if (cible.tagName === "TR") {
      trace = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = cible.cells.length || 1;
      trace.append(td);
      td.append(modeleTrace.content.cloneNode(true));
    } else {
      trace = document.createElement(cible.tagName === "LI" ? "li" : "div");
      trace.append(modeleTrace.content.cloneNode(true));
    }
    trace.classList.add("sup-trace");
    trace.querySelector("[data-sup-trace-nom]").textContent = entree.libelle;
    trace.querySelector("[data-sup-trace-annuler]").addEventListener("click", () => annuler(entree));
    const avaitFocus = cible.contains(document.activeElement);
    cible.before(trace);
    cible.hidden = true;
    entree.trace = trace;
    if (avaitFocus) trace.querySelector("[data-sup-trace-annuler]").focus();
  };

  const retirerTrace = (entree, eclat) => {
    if (entree.trace) { entree.trace.remove(); entree.trace = null; }
    const { cible } = entree;
    if (!cible) return;
    cible.hidden = false;
    if (eclat) {
      cible.classList.remove("sup-eclat");
      void cible.offsetWidth;                 // relance l'animation
      cible.classList.add("sup-eclat");
      setTimeout(() => cible.classList.remove("sup-eclat"), 1400);
    }
  };

  // ---------- Actions ----------
  const ajouter = entree => {
    if (enErreur) fermerErreur();
    attente.push(entree);
    poserTrace(entree);
    rendre();
    if (carte.hidden) afficher(carte);
    demarrer();
    signaler("debut", entree);
  };

  const annuler = entree => {
    const i = attente.indexOf(entree);
    if (i === -1) return;
    attente.splice(i, 1);
    const avaitFocus = entree.trace && entree.trace.contains(document.activeElement);
    retirerTrace(entree, true);
    signaler("annulee", entree);
    if (avaitFocus && entree.cible) (entree.cible.querySelector("a, button") || entree.cible).focus?.();
    if (attente.length) { rendre(); return; }
    arreter();
    const revenir = carte.contains(document.activeElement) && entree.cible;
    masquer(carte);
    if (revenir) (entree.cible.querySelector("a, button") || document.body).focus?.();
  };

  const annulerTout = () => [...attente].reverse().forEach(annuler);

  const montrerErreur = message => {
    enErreur = true;
    carte.classList.add("is-erreur");
    titre.textContent = "Non supprimé";
    noms.textContent = message;
    noms.title = message;
    btnX.setAttribute("aria-label", "Fermer");
    if (carte.hidden) afficher(carte);
  };

  function fermerErreur() {
    enErreur = false;
    carte.classList.remove("is-erreur");
    btnX.setAttribute("aria-label", "Confirmer la suppression maintenant");
  }

  async function confirmer() {
    arreter();
    const lot = attente;
    attente = [];
    if (!lot.length) return;
    carte.classList.add("is-envoi");
    const resultats = await Promise.all(lot.map(async entree => {
      try {
        const r = await poster(entree.url);
        return { entree, ok: r.ok, message: r.message };
      } catch (e) {
        return { entree, ok: false, message: "La suppression n'a pas pu être envoyée. Réessayez." };
      }
    }));
    carte.classList.remove("is-envoi");
    const echecs = resultats.filter(r => !r.ok);
    resultats.filter(r => r.ok).forEach(({ entree }) => {
      if (entree.trace) entree.trace.remove();
      if (entree.cible) entree.cible.remove();
      signaler("confirmee", entree);
    });
    echecs.forEach(({ entree }) => { retirerTrace(entree, false); signaler("annulee", entree); });
    if (echecs.length) {                       // la carte reste jusqu'à ce qu'on la ferme
      montrerErreur(echecs.map(r => r.message || "La suppression a été refusée.").join(" "));
      return;
    }
    const pageDeDetail = resultats.find(r => !r.entree.cible && r.entree.redirection);
    masquer(carte, () => {
      afficher(pilule);
      setTimeout(() => masquer(pilule), 2000);
      if (pageDeDetail) setTimeout(() => { window.location.href = pageDeDetail.entree.redirection; }, 900);
    });
  }

  btnAnnuler.addEventListener("click", annulerTout);
  btnX.addEventListener("click", () => {
    if (enErreur) { fermerErreur(); masquer(carte); return; }
    confirmer();
  });

  // Ctrl + Z (⌘ + Z) : annule la dernière suppression, sauf pendant une saisie.
  document.addEventListener("keydown", e => {
    if (!attente.length || e.shiftKey || e.altKey || !(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== "z") return;
    const el = document.activeElement;
    if (el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName))) return;
    e.preventDefault();
    annuler(attente[attente.length - 1]);
  });

  // Clic sur « Supprimer » : vérification côté serveur, puis décompte.
  document.addEventListener("click", async e => {
    const btn = e.target.closest("[data-suppression-url]");
    if (!btn || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    const url = btn.dataset.suppressionUrl;
    if (btn.dataset.supEnCours || attente.some(a => a.url === url)) return;
    btn.dataset.supEnCours = "1";
    try {
      const r = await poster(url, { verifier: "1" });
      if (!r.ok) { window.location.href = r.confirmation || btn.href; return; }
      const sel = btn.dataset.suppressionCible;
      ajouter({ url, libelle: r.libelle, redirection: r.redirection, cible: sel ? document.querySelector(sel) : null });
    } catch (err) {
      window.location.href = btn.href;           // repli : la page de confirmation habituelle
    } finally {
      delete btn.dataset.supEnCours;
    }
  });

  // Page quittée pendant le décompte : la suppression est envoyée (le serveur refait tous les contrôles).
  window.addEventListener("pagehide", () => {
    if (!attente.length || !navigator.sendBeacon) return;
    attente.forEach(entree => {
      const fd = new FormData();
      fd.append("csrfmiddlewaretoken", csrf);
      navigator.sendBeacon(entree.url, fd);
    });
    attente = [];
  });
})();
