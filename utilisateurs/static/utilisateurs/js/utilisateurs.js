/* Gestion des utilisateurs : recherche et statut sans bouton, liste avec panneau de détail, aperçu du rôle.
   Amélioration progressive : sans JavaScript, Entrée envoie la recherche et le nom reste un lien. */
(() => {
  // ---------- Liste : recherche envoyée après 400 ms sans frappe, statut envoyé dès le changement ----------
  const recherche = document.querySelector("[data-u-recherche]");
  if (recherche) {
    const champ = recherche.querySelector("input[name=q]");
    const CLE = "utilisateurs:focus";
    const aRestaurer = sessionStorage.getItem(CLE);
    if (aRestaurer) {                        // rechargement dû au formulaire : le focus reste sur le même champ
      sessionStorage.removeItem(CLE);
      const el = recherche.elements.namedItem(aRestaurer);
      if (el) {
        el.focus();
        if (el === champ) champ.setSelectionRange(champ.value.length, champ.value.length);
      }
    }
    const envoyer = nom => { sessionStorage.setItem(CLE, nom); recherche.requestSubmit(); };
    let minuterie;
    let envoyee = champ.value;
    champ.addEventListener("input", () => {
      clearTimeout(minuterie);
      minuterie = setTimeout(() => {
        if (champ.value.trim() === envoyee.trim()) return;
        envoyee = champ.value;
        envoyer("q");
      }, 400);
    });
    recherche.querySelectorAll("[data-u-auto]").forEach(s => s.addEventListener("change", () => envoyer(s.name)));
    recherche.addEventListener("submit", () => clearTimeout(minuterie));
  }

  // ---------- Liste + panneau : sélection sans rechargement (1024 px et plus) ----------
  // Sans JavaScript, chaque ligne est un lien « ?…&selection=<pk> » : la page se recharge avec ce compte.
  const liste = document.querySelector("[data-u-liste]");
  const panneau = document.querySelector("[data-u-panneau]");
  if (liste && panneau) {
    const large = window.matchMedia("(min-width: 1024px)");
    const reduit = window.matchMedia("(prefers-reduced-motion: reduce)");
    const options = () => [...liste.querySelectorAll(".u-opt")];
    let requete = null;
    let minuterie;

    const marquer = opt => {
      options().forEach(o => {
        const actif = o === opt;
        o.classList.toggle("is-selection", actif);
        if (large.matches) o.setAttribute("aria-selected", actif ? "true" : "false");
        const lien = o.querySelector("a");
        if (actif) lien.setAttribute("aria-current", "true"); else lien.removeAttribute("aria-current");
      });
      if (opt && large.matches) {
        liste.setAttribute("aria-activedescendant", opt.id);
        opt.scrollIntoView({ block: "nearest" });
      }
    };

    const charger = async opt => {
      if (!opt) return;
      const url = new URL(window.location.href);
      url.searchParams.set("selection", opt.dataset.pk);
      history.replaceState(null, "", url);
      if (requete) requete.abort();
      requete = new AbortController();
      panneau.classList.add("is-chargement");
      try {
        const rep = await fetch(opt.dataset.panneau, { signal: requete.signal, credentials: "same-origin",
                                                        headers: { "X-Requested-With": "XMLHttpRequest" } });
        if (!rep.ok) throw new Error(rep.status);
        const html = await rep.text();
        const remplacer = () => { panneau.innerHTML = html; panneau.classList.remove("is-chargement");
          panneau.dispatchEvent(new CustomEvent("fv:contenu", {bubbles: true})); };   // Tâche 28 : boutons « copier »
        if (reduit.matches) remplacer(); else setTimeout(remplacer, 120);   // léger fondu
      } catch (e) {
        if (e.name !== "AbortError") window.location.href = opt.querySelector("a").href;   // repli : rechargement
      }
    };

    const choisir = (opt, differe) => {
      if (!opt || opt.classList.contains("is-selection")) return;
      marquer(opt);
      clearTimeout(minuterie);
      if (differe) minuterie = setTimeout(() => charger(opt), 180); else charger(opt);
    };

    // Motif « listbox » (aria-selected, aria-activedescendant) uniquement quand le panneau est affiché.
    const appliquerMode = () => {
      const panneauVisible = large.matches;
      if (panneauVisible) {
        liste.setAttribute("role", "listbox");
        liste.setAttribute("tabindex", "0");
        liste.setAttribute("aria-describedby", "u-aide-liste");
      } else {
        ["role", "tabindex", "aria-activedescendant", "aria-describedby"].forEach(a => liste.removeAttribute(a));
      }
      options().forEach(o => {
        const lien = o.querySelector("a");
        if (panneauVisible) {
          o.setAttribute("role", "option");
          o.setAttribute("aria-selected", o.classList.contains("is-selection") ? "true" : "false");
          lien.setAttribute("tabindex", "-1");
        } else {
          o.removeAttribute("role"); o.removeAttribute("aria-selected"); lien.removeAttribute("tabindex");
        }
      });
      if (panneauVisible) marquer(liste.querySelector(".u-opt.is-selection"));
    };
    if (!document.getElementById("u-aide-liste")) {
      const aide = document.createElement("p");
      aide.id = "u-aide-liste"; aide.className = "sr-only";
      aide.textContent = "Flèches haut et bas : afficher un compte. Entrée : ouvrir la fiche complète.";
      liste.after(aide);
    }
    appliquerMode();
    large.addEventListener("change", appliquerMode);

    liste.addEventListener("click", e => {
      const opt = e.target.closest(".u-opt");
      if (!opt || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;   // nouvel onglet : lien normal
      e.preventDefault();
      if (!large.matches) { window.location.href = opt.dataset.fiche; return; }    // pas de panneau : la fiche
      choisir(opt, false);
      liste.focus({ preventScroll: true });
    });

    liste.addEventListener("keydown", e => {
      if (!large.matches) return;
      const toutes = options();
      const i = toutes.findIndex(o => o.classList.contains("is-selection"));
      const cible = { ArrowDown: toutes[Math.min(i + 1, toutes.length - 1)], ArrowUp: toutes[Math.max(i - 1, 0)],
                      Home: toutes[0], End: toutes[toutes.length - 1] }[e.key];
      if (cible) { e.preventDefault(); choisir(cible, true); return; }
      if (e.key === "Enter" && toutes[i]) { e.preventDefault(); window.location.href = toutes[i].dataset.fiche; }
    });

    // Suppression avec « Annuler » (static/js/suppression.js) : la ligne supprimée laisse la place à la suivante.
    document.addEventListener("suppression:confirmee", e => {
      const pan = panneau.querySelector("[data-u-panneau-pk]");
      if (!pan || !e.detail.cible || e.detail.cible.id !== `u-opt-${pan.dataset.uPanneauPk}`) return;
      const suivante = options().find(o => o.isConnected && !o.hidden);
      if (suivante) { suivante.classList.remove("is-selection"); choisir(suivante, false); }
      else panneau.innerHTML = "";
    });
  }

  // ---------- Formulaire : aperçu dynamique des autorisations du rôle ----------
  const donnees = document.getElementById("catalogue-roles");
  const select = document.querySelector("select[name=role]");
  const apercu = document.querySelector("[data-role-apercu]");
  if (donnees && select && apercu) {
    const catalogue = JSON.parse(donnees.textContent);
    const remplir = (sel, items, vide) => {
      const ul = apercu.querySelector(sel);
      ul.replaceChildren(...(items.length ? items : [vide]).map(t => {
        const li = document.createElement("li"); li.textContent = t; return li;
      }));
    };
    const maj = () => {
      const r = catalogue[select.value];
      if (!r) return;
      apercu.querySelector("[data-role-libelle]").textContent = r.libelle;
      apercu.querySelector("[data-role-description]").textContent = r.description;
      apercu.querySelector("[data-role-niveau]").textContent = r.niveau;
      remplir("[data-role-modules]", r.modules, "Aucun module de gestion");
      remplir("[data-role-espace]", [...r.espace_personnel, ...r.espaces_dedies], "—");
      if (apercu.querySelector("[data-role-droits]")) remplir("[data-role-droits]", r.droits || [], "Aucun");
      remplir("[data-role-fonctions]", r.fonctions, "—");
      remplir("[data-role-restrictions]", r.restrictions, "—");
    };
    select.addEventListener("change", maj);
    maj();
  }
})();
