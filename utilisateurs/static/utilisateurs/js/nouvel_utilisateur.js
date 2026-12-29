/* =====================================================================
   Évenza · Page « Nouvel utilisateur » (Tâche 21) : aperçu tenu à jour pendant la saisie.
   - mini carte : initiales, nom complet (ou « Nouveau membre »), pastille du rôle, « @identifiant » (valeur reçue
     de identifiant_apercu.js par l'événement « identifiant » : même règle que le serveur) ;
   - « Accès de ce rôle » : lu dans #catalogue-roles (calculé par utilisateurs/roles.py, aucune règle recopiée) ;
   - barre d'action : « Une invitation sera envoyée à … ».
   Sans JavaScript, le serveur a déjà rendu l'aperçu du rôle par défaut (ou choisi) : la page reste utilisable.
   ===================================================================== */
(() => {
  "use strict";
  const page = document.querySelector("[data-nu]");
  const donnees = document.getElementById("catalogue-roles");
  if (!page || !donnees) return;
  const catalogue = JSON.parse(donnees.textContent);
  const $ = (sel) => page.querySelector(sel);
  const champ = (nom) => document.getElementById(`id_${nom}`);
  const prenom = champ("first_name"), nom = champ("last_name"), email = champ("email");

  const majIdentite = () => {
    const p = prenom.value.trim(), n = nom.value.trim();
    $("[data-nu-nom]").textContent = [p, n].filter(Boolean).join(" ") || "Nouveau membre";
    $("[data-nu-initiales]").textContent = ((p.charAt(0) + n.charAt(0)) || "NM").toUpperCase();
  };

  const majInvitation = () => {
    const cible = $("[data-nu-invitation]"), v = email.value.trim();
    if (!v) { cible.textContent = "Saisissez l'e-mail : l'invitation y sera envoyée."; return; }
    const b = document.createElement("b");
    b.textContent = v;                                 // texte, jamais du HTML
    cible.replaceChildren("Une invitation sera envoyée à ", b);
  };

  const majRole = () => {
    const coche = page.querySelector("[data-nu-role]:checked");
    const r = coche && catalogue[coche.value];
    if (!r) return;
    const pastille = $("[data-nu-pastille]");
    pastille.className = `u-role u-role-${r.code.toLowerCase()}`;
    pastille.textContent = r.libelle;
    $("[data-nu-libelle]").textContent = r.libelle;
    $("[data-nu-description]").textContent = r.description;
    const droits = $("[data-nu-droits]");
    if (droits) {
      droits.hidden = !(r.droits && r.droits.length);
      droits.textContent = droits.hidden ? "" : `Droits sur les comptes : ${r.droits.join(", ")}`;
    }
    const ul = $("[data-nu-modules]");
    ul.replaceChildren(...(r.modules.length ? r.modules : ["Aucun module de gestion"]).map((m) => {
      const li = document.createElement("li");
      li.textContent = m;
      if (!r.modules.length) li.className = "is-vide";
      return li;
    }));
  };

  page.addEventListener("identifiant", (e) => {
    $("[data-nu-identifiant]").textContent = `@${e.detail}`;
  });
  [prenom, nom].forEach((c) => c.addEventListener("input", majIdentite));
  email.addEventListener("input", majInvitation);
  page.querySelectorAll("[data-nu-role]").forEach((r) => r.addEventListener("change", majRole));
  majIdentite(); majRole();
})();
