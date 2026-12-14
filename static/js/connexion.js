/* =====================================================================
   Évenza · Connexion « Polaroid » (d'après docs/maquette-connexion.html)
   - identifiant saisi : la photo (ou les initiales) du compte se charge, non développée (apercu_photo) ;
   - pendant la saisie du mot de passe, elle se développe (flou + sépia + sombre → net), 85 % au plus avant l'envoi ;
   - à l'envoi : flash, photo nette, prénom écrit au feutre puis la date, et le formulaire part VRAIMENT vers Django (~1,2 s) ;
   - erreur renvoyée par Django : Polaroid voilé + tremblement (classe .cx-erreur posée par le template) ;
   - « réduire les animations » : envoi immédiat, sans animation.
   ===================================================================== */
(() => {
  const $ = s => document.querySelector(s);
  const RM = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const page = $("#cx-page"), form = $("#cx-form"), pol = $("#cx-pol"); if (!page || !form || !pol) return;
  const ident = form.querySelector("[name=username]"), mdp = form.querySelector("[name=password]"), err = $("#cx-err");

  /* afficher / masquer le mot de passe */
  document.querySelectorAll("[data-eye]").forEach(b => b.addEventListener("click", () => {
    const i = document.getElementById(b.dataset.eye); i.type = i.type === "password" ? "text" : "password";
    b.setAttribute("aria-pressed", i.type === "text"); b.textContent = i.type === "text" ? "Masquer" : "Afficher";
  }));

  /* photo (ou initiales) du compte saisi : demandée à utilisateurs:apercu_photo (POST + CSRF)
     quand on quitte le champ identifiant ou après une pause de 600 ms — voir le RISQUE ASSUMÉ dans views.py */
  const ph = $("#cx-ph"), img = $("#cx-photo"), init = $("#cx-init"), url = form.dataset.apercu;
  const csrf = form.querySelector("[name=csrfmiddlewaretoken]");
  const afficher = (mode, valeur) => {
    ph.dataset.mode = mode;
    img.hidden = mode !== "photo"; init.hidden = mode !== "initiales";
    if (mode === "photo" && img.getAttribute("src") !== valeur) img.src = valeur;
    if (mode === "initiales") init.textContent = valeur;
  };
  let demande = 0, dernier = null, minuteur = null;
  const chercher = async () => {
    clearTimeout(minuteur);
    const valeur = ident ? ident.value.trim() : "";
    if (valeur === dernier) return;
    dernier = valeur;
    if (!valeur || !url) { afficher("vide"); return; }
    const n = ++demande;
    try {
      const corps = new FormData(); corps.append("identifiant", valeur);
      const r = await fetch(url, { method: "POST", body: corps, credentials: "same-origin", headers: { "X-CSRFToken": csrf ? csrf.value : "" } });
      const d = r.ok ? await r.json() : {};
      if (n !== demande) return;                            // une réponse plus récente est attendue
      if (d.photo) afficher("photo", d.photo);
      else if (d.initiales) afficher("initiales", d.initiales);
      else afficher("vide");
    } catch (e) { if (n === demande) afficher("vide"); }
  };
  if (ident) {
    ident.addEventListener("input", () => { clearTimeout(minuteur); minuteur = setTimeout(chercher, 600); });
    ident.addEventListener("blur", chercher);
  }

  /* développement pendant la saisie du MOT DE PASSE : à chaque caractère, moins flou, sépia et sombre (85 % au plus) */
  const developper = () => {
    const p = mdp ? mdp.value.length : 0;
    pol.style.setProperty("--b", (1 - Math.min(p, 10) / 10 * .85).toFixed(3));
    page.classList.toggle("cx-saisie", p > 0);            // « Votre souvenir se révèle… » s'efface dès la 1re lettre
  };
  form.addEventListener("input", () => {
    if (page.classList.contains("cx-erreur")) page.classList.remove("cx-erreur");   // on retape : le voile se lève
    if (err && err.textContent) err.textContent = "";
    developper();
  });
  developper();
  if (ident && ident.value.trim()) chercher();             // page rechargée après une erreur : identifiant déjà rempli

  /* envoi : animation puis envoi réel du formulaire à Django */
  let envoye = false;
  form.addEventListener("submit", e => {
    if (envoye) { e.preventDefault(); return; }
    // champs vides ou « réduire les animations » : Django répond tout de suite (erreurs de champ, etc.)
    if (RM || !ident || !mdp || !ident.value.trim() || !mdp.value) return;
    e.preventDefault(); envoye = true;
    const bouton = form.querySelector("[type=submit]"); if (bouton) bouton.disabled = true;
    const base = ident.value.trim().split("@")[0].split(/[._\-0-9]+/).filter(Boolean)[0] || "";
    $("#cx-nm").textContent = base ? base[0].toUpperCase() + base.slice(1) : "Bienvenue";
    $("#cx-dt").textContent = new Date().toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
    const flash = $("#cx-flash"); flash.classList.remove("on"); void flash.offsetWidth; flash.classList.add("on");
    page.classList.remove("cx-erreur"); pol.style.setProperty("--b", 0); page.classList.add("cx-done");
    setTimeout(() => form.submit(), 1200);   // form.submit() ne redéclenche pas l'événement submit
  });
})();
