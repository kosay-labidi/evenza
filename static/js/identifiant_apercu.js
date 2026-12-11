/* =====================================================================
   Évenza · Aperçu en direct de l'identifiant généré (Tâche 20).
   Même règle de nettoyage que utilisateurs/identifiants.py : prénom.nom en minuscules, sans accents, seulement
   a-z, 0-9 et le point ; sans prénom ni nom, la partie de l'e-mail avant « @ » ; sinon « membre ». 30 caractères
   au plus ; un mot réservé reçoit « 2 ». Le serveur garde le dernier mot (numéro ajouté si l'identifiant est pris).
   ===================================================================== */
(() => {
  "use strict";
  const apercu = document.querySelector("[data-identifiant-apercu]");
  if (!apercu) return;
  const valeur = apercu.querySelector("[data-identifiant-valeur]");
  const champ = (nom) => document.getElementById(`id_${nom}`);
  const prenom = champ("first_name"), nom = champ("last_name"), email = champ("email");
  const RESERVES = new Set(["admin", "administrateur", "root", "evenza", "support", "contact"]);

  const nettoyer = (texte) => (texte || "").normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase()
    .replace(/œ/g, "oe").replace(/æ/g, "ae").replace(/ß/g, "ss")
    .replace(/[\s\-_]+/g, ".").replace(/[^a-z0-9.]/g, "").replace(/\.{2,}/g, ".").replace(/^\.+|\.+$/g, "");

  const calculer = () => {
    let base = [nettoyer(prenom && prenom.value), nettoyer(nom && nom.value)].filter(Boolean).join(".");
    if (!base) base = nettoyer(((email && email.value) || "").split("@")[0]);
    base = base.slice(0, 30).replace(/\.+$/, "") || "membre";
    const reserve = RESERVES.has(base) || base.startsWith("supprime-") || base.startsWith("supprime.");
    return reserve ? `${base}2` : base;
  };
  // l'événement « identifiant » permet à une page d'afficher la même valeur ailleurs (Tâche 21 : mini carte)
  const maj = () => {
    const v = calculer();
    valeur.textContent = v;
    apercu.dispatchEvent(new CustomEvent("identifiant", { detail: v, bubbles: true }));
  };

  // sous les champs Prénom et Nom : après le bloc qui contient le champ Nom (ou la ligne qui les regroupe)
  if (nom) {
    const bloc = nom.closest(".two") || nom.closest(".field, .afield");
    if (bloc) bloc.after(apercu);
  }
  [prenom, nom, email].forEach((c) => c && c.addEventListener("input", maj));
  maj();
  apercu.hidden = false;
})();
