/* Gestion des utilisateurs : recherche pendant la frappe, lignes cliquables, aperçu du rôle.
   Amélioration progressive : sans JavaScript, Entrée envoie la recherche et le nom reste un lien. */
(() => {
  // ---------- Liste : recherche envoyée après 400 ms sans frappe ----------
  const recherche = document.querySelector("[data-u-recherche]");
  if (recherche) {
    const champ = recherche.querySelector("input[name=q]");
    const CLE = "utilisateurs:recherche-focus";
    if (sessionStorage.getItem(CLE)) {        // rechargement dû à la frappe : le curseur reste dans le champ
      sessionStorage.removeItem(CLE);
      champ.focus();
      champ.setSelectionRange(champ.value.length, champ.value.length);
    }
    let minuterie;
    let envoyee = champ.value;
    champ.addEventListener("input", () => {
      clearTimeout(minuterie);
      minuterie = setTimeout(() => {
        if (champ.value.trim() === envoyee.trim()) return;
        envoyee = champ.value;
        sessionStorage.setItem(CLE, "1");
        recherche.requestSubmit();
      }, 400);
    });
    recherche.addEventListener("submit", () => clearTimeout(minuterie));
  }

  // ---------- Liste : toute la ligne ouvre la fiche (le nom reste le vrai lien) ----------
  document.querySelectorAll("[data-u-ligne]").forEach(ligne => {
    const lien = ligne.querySelector("a[href]");
    if (!lien) return;
    ligne.addEventListener("click", e => {
      if (e.target.closest("a, button, input") || window.getSelection().toString()) return;
      if (e.ctrlKey || e.metaKey) window.open(lien.href, "_blank", "noopener");
      else window.location.href = lien.href;
    });
  });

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
      remplir("[data-role-fonctions]", r.fonctions, "—");
      remplir("[data-role-restrictions]", r.restrictions, "—");
    };
    select.addEventListener("change", maj);
    maj();
  }
})();
