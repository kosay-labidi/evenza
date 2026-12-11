/* Clés d'accès WebAuthn (Tâche 16) : connexion par Face ID, Touch ID, empreinte ou Windows Hello.
 * JavaScript natif, sans bibliothèque. L'encodage base64url est fait à la main.
 * - Page de connexion  : [data-cle-connexion] (bouton masqué si window.PublicKeyCredential est absent).
 * - « Mon profil »     : [data-cles-profil] (« Vos appareils » : ajout, menu « ⋯ », badge « CET APPAREIL »).
 * Aucune donnée biométrique ne quitte l'appareil : seul le résultat signé est envoyé au serveur.
 */
(() => {
  "use strict";

  const prisEnCharge = () => typeof window.PublicKeyCredential === "function" && !!navigator.credentials;

  /* ---------- base64url <-> ArrayBuffer (sans bibliothèque) ---------- */
  const versB64url = (tampon) => {
    const octets = new Uint8Array(tampon);
    let binaire = "";
    for (let i = 0; i < octets.length; i += 1) binaire += String.fromCharCode(octets[i]);
    return btoa(binaire).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  };
  const depuisB64url = (texte) => {
    const base64 = texte.replace(/-/g, "+").replace(/_/g, "/");
    const complet = base64 + "===".slice((base64.length + 3) % 4);
    const binaire = atob(complet);
    const octets = new Uint8Array(binaire.length);
    for (let i = 0; i < binaire.length; i += 1) octets[i] = binaire.charCodeAt(i);
    return octets.buffer;
  };

  /* ---------- jeton CSRF (champ caché de la page, sinon cookie) ---------- */
  const jetonCsrf = () => {
    const champ = document.querySelector("input[name=csrfmiddlewaretoken]");
    if (champ) return champ.value;
    const morceau = document.cookie.split("; ").find((c) => c.startsWith("csrftoken="));
    return morceau ? decodeURIComponent(morceau.split("=")[1]) : "";
  };

  const envoyer = async (url, corps) => {
    const reponse = await fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": jetonCsrf(), Accept: "application/json" },
      body: JSON.stringify(corps || {}),
    });
    let donnees = {};
    try { donnees = await reponse.json(); } catch (e) { donnees = {}; }
    if (!reponse.ok || donnees.ok === false) {
      const erreur = new Error(donnees.message || "Le service est momentanément indisponible. Réessayez.");
      erreur.serveur = true;
      throw erreur;
    }
    return donnees;
  };

  /* ---------- messages clairs, en français ---------- */
  const messageErreur = (e) => {
    if (e && e.serveur) return e.message;
    switch (e && e.name) {
      case "NotAllowedError": return "Opération annulée ou délai dépassé. Réessayez quand vous voulez.";
      case "InvalidStateError": return "Cet appareil est déjà enregistré sur votre compte.";
      case "NotSupportedError": return "Cet appareil ne prend pas en charge Face ID ni l'empreinte.";
      case "SecurityError": return "Face ID n'est disponible qu'en HTTPS ou sur http://localhost.";
      case "AbortError": return "Opération interrompue. Réessayez.";
      default: return "La vérification n'a pas abouti. Réessayez, ou utilisez votre mot de passe.";
    }
  };

  /* ---------- conversion des options reçues du serveur ---------- */
  const optionsCreation = (o) => ({
    ...o,
    challenge: depuisB64url(o.challenge),
    user: { ...o.user, id: depuisB64url(o.user.id) },
    excludeCredentials: (o.excludeCredentials || []).map((c) => ({ ...c, id: depuisB64url(c.id) })),
  });
  const optionsConnexion = (o) => ({
    ...o,
    challenge: depuisB64url(o.challenge),
    allowCredentials: (o.allowCredentials || []).map((c) => ({ ...c, id: depuisB64url(c.id) })),
  });

  /* ---------- sérialisation de la réponse de l'authentificateur ---------- */
  const serialiser = (cred) => {
    const r = cred.response;
    const reponse = { clientDataJSON: versB64url(r.clientDataJSON) };
    if (r.attestationObject) {
      reponse.attestationObject = versB64url(r.attestationObject);
      if (typeof r.getTransports === "function") reponse.transports = r.getTransports();
    }
    if (r.authenticatorData) reponse.authenticatorData = versB64url(r.authenticatorData);
    if (r.signature) reponse.signature = versB64url(r.signature);
    if (r.userHandle) reponse.userHandle = versB64url(r.userHandle);
    return {
      id: cred.id, rawId: versB64url(cred.rawId), type: cred.type, response: reponse,
      clientExtensionResults: typeof cred.getClientExtensionResults === "function" ? cred.getClientExtensionResults() : {},
      authenticatorAttachment: cred.authenticatorAttachment || undefined,
    };
  };

  /* ---------- « CET APPAREIL » : empreinte SHA-256 de la clé, gardée dans ce navigateur ---------- */
  const CLE_STOCKAGE = "evenza:cle-appareil";
  const memoriserAppareil = async (rawId) => {
    try {
      const empreinte = versB64url(await window.crypto.subtle.digest("SHA-256", rawId));
      window.localStorage.setItem(CLE_STOCKAGE, empreinte);
    } catch (e) { /* stockage refusé (navigation privée…) : pas de badge, rien d'autre ne change */ }
  };

  /* Vrai rechargement vers « Vos appareils » : assign() vers la même adresse avec seulement une ancre en plus
     ne ferait que défiler, et la liste resterait vide. */
  const recharger = () => {
    const adresse = window.location.pathname + "?onglet=securite";
    if (window.location.pathname + window.location.search === adresse) {
      window.history.replaceState(null, "", adresse + "#appareils");
      window.location.reload();
    } else {
      window.location.replace(adresse + "#appareils");
    }
  };

  const afficher = (zone, texte, niveau) => {
    if (!zone) return;
    zone.textContent = texte;
    zone.hidden = !texte;
    zone.dataset.niveau = niveau || "info";
  };

  /* ---------- page de connexion ---------- */
  const connexion = document.querySelector("[data-cle-connexion]");
  if (connexion && prisEnCharge()) {
    connexion.hidden = false;
    const bouton = connexion.querySelector("[data-cle-connecter]");
    const zone = connexion.querySelector("[data-cle-message]");
    bouton.addEventListener("click", async () => {
      bouton.disabled = true;
      bouton.setAttribute("aria-busy", "true");
      afficher(zone, "");
      try {
        const { options } = await envoyer(connexion.dataset.urlOptions);
        const cred = await navigator.credentials.get({ publicKey: optionsConnexion(options) });
        if (!cred) throw Object.assign(new Error(), { name: "NotAllowedError" });
        const resultat = await envoyer(connexion.dataset.urlVerifier,
                                       { credential: serialiser(cred), next: connexion.dataset.next || "" });
        await memoriserAppareil(cred.rawId);
        window.location.assign(resultat.redirection);
      } catch (e) {
        afficher(zone, messageErreur(e), "erreur");
        bouton.disabled = false;
        bouton.removeAttribute("aria-busy");
      }
    });
  }

  /* ---------- Tâche 17 : vérifier son identité avec Face ID (« Télécharger mes données », compte sans mot de passe) */
  const reverifier = document.querySelector("[data-cle-reverifier]");
  if (reverifier) {
    const sansJs = reverifier.querySelector("[data-cle-sans-js]");
    if (sansJs) sansJs.hidden = true;
    const bouton = reverifier.querySelector("[data-cle-reverifier-btn]");
    const zone = reverifier.querySelector("[data-cle-message]");
    if (!prisEnCharge()) {
      afficher(zone, "Ce navigateur ne prend pas en charge Face ID. Choisissez un mot de passe avec « Mot de passe oublié ».", "erreur");
    } else {
      bouton.hidden = false;
      bouton.addEventListener("click", async () => {
        bouton.disabled = true;
        bouton.setAttribute("aria-busy", "true");
        afficher(zone, "Suivez les instructions de votre appareil…", "info");
        try {
          const { options } = await envoyer(reverifier.dataset.urlOptions);
          const cred = await navigator.credentials.get({ publicKey: optionsConnexion(options) });
          if (!cred) throw Object.assign(new Error(), { name: "NotAllowedError" });
          const resultat = await envoyer(reverifier.dataset.urlVerifier, { credential: serialiser(cred) });
          afficher(zone, "Identité vérifiée : le téléchargement commence.", "succes");
          window.location.assign(resultat.url);
        } catch (e) {
          afficher(zone, messageErreur(e), "erreur");
        } finally {
          bouton.disabled = false;
          bouton.removeAttribute("aria-busy");
        }
      });
    }
  }

  /* ---------- « Mon profil », onglet Sécurité (Tâche 16 B) ---------- */
  const profil = document.querySelector("[data-cles-profil]");
  if (profil) {
    const sansJs = profil.querySelector("[data-cle-sans-js]");
    if (sansJs) sansJs.hidden = true;

    /* « CET APPAREIL » : empreinte de la clé enregistrée sur ce navigateur (voir memoriserAppareil) */
    let courant = null;
    try { courant = window.localStorage.getItem(CLE_STOCKAGE); } catch (e) { courant = null; }
    if (courant) {
      profil.querySelectorAll("[data-cle-ident]").forEach((carte) => {
        if (carte.dataset.cleIdent !== courant) return;
        carte.classList.add("is-courant");
        const badge = carte.querySelector("[data-cle-courant]");
        if (badge) badge.hidden = false;
      });
    }

    /* Menu « ⋯ » : Renommer / Retirer. Sans JavaScript, les formulaires restent visibles (<details>). */
    profil.classList.add("is-js");
    profil.querySelectorAll("[data-cs-menu-zone]").forEach((zoneMenu) => {
      const bouton = zoneMenu.querySelector("[data-cs-menu-btn]");
      const menu = zoneMenu.querySelector("[data-cs-menu]");
      const items = [...menu.querySelectorAll("[role=menuitem]")];
      const carte = zoneMenu.closest(".cs-appareil");
      bouton.hidden = false;
      const ouvrir = (ouvert, focusItem) => {
        menu.hidden = !ouvert;
        bouton.setAttribute("aria-expanded", String(ouvert));
        if (ouvert && focusItem !== undefined) items[focusItem].focus();
      };
      bouton.addEventListener("click", () => ouvrir(menu.hidden, 0));
      bouton.addEventListener("keydown", (e) => {
        if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault();
          ouvrir(true, e.key === "ArrowDown" ? 0 : items.length - 1);
        }
      });
      menu.addEventListener("keydown", (e) => {
        const i = items.indexOf(document.activeElement);
        const n = items.length;
        const cible = { ArrowDown: (i + 1) % n, ArrowUp: (i - 1 + n) % n, Home: 0, End: n - 1 }[e.key];
        if (cible !== undefined) { e.preventDefault(); items[cible].focus(); return; }
        if (e.key === "Escape") { e.preventDefault(); ouvrir(false); bouton.focus(); }
        if (e.key === "Tab") ouvrir(false);
      });
      document.addEventListener("click", (e) => { if (!menu.hidden && !zoneMenu.contains(e.target)) ouvrir(false); });
      items.forEach((item) => item.addEventListener("click", () => {
        ouvrir(false);
        carte.querySelectorAll("[data-cs-action]").forEach((d) => { d.open = d.id === item.dataset.csOuvrir; });
        const champ = document.getElementById(item.dataset.csOuvrir).querySelector("input:not([type=hidden])");
        if (champ) { champ.focus(); if (champ.type === "text") champ.select(); }
      }));
      carte.querySelectorAll("[data-cs-fermer]").forEach((fermer) => {
        fermer.hidden = false;
        fermer.addEventListener("click", () => { fermer.closest("details").open = false; bouton.focus(); });
      });
      carte.querySelectorAll("[data-cs-action]").forEach((d) => d.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && d.open) { e.preventDefault(); d.open = false; bouton.focus(); }
      }));
    });

    /* Ajout d'un appareil (parcours WebAuthn de la Tâche 16, inchangé) */
    const activer = profil.querySelector("[data-cle-activer]");
    const ajout = profil.querySelector("[data-cle-ajout]");
    const nom = profil.querySelector("[data-cle-nom]");
    const confirmer = profil.querySelector("[data-cle-confirmer]");
    const annuler = profil.querySelector("[data-cle-annuler]");
    const zone = profil.querySelector("[data-cle-message]");
    if (!prisEnCharge()) {
      profil.querySelector("[data-cle-non-pris]").hidden = false;
      return;
    }
    activer.hidden = false;
    const nomParDefaut = () => {
      const ua = navigator.userAgent;
      if (/iPhone/.test(ua)) return "iPhone";
      if (/iPad/.test(ua)) return "iPad";
      if (/Android/.test(ua)) return "Téléphone Android";
      if (/Macintosh/.test(ua)) return "Mac";
      if (/Windows/.test(ua)) return "PC Windows";
      return "Mon appareil";
    };
    const ouvrirAjout = () => {
      ajout.hidden = false;
      activer.hidden = true;
      if (!nom.value) nom.value = nomParDefaut();
      nom.focus();
      nom.select();
    };
    activer.addEventListener("click", ouvrirAjout);
    /* « Activer Face ID » du bandeau et de la tuile : descend jusqu'à « Vos appareils » et ouvre le champ */
    document.querySelectorAll("[data-cle-lancer]").forEach((lien) => lien.addEventListener("click", (e) => {
      e.preventDefault();
      const doux = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      profil.scrollIntoView({ behavior: doux ? "smooth" : "auto", block: "start" });
      ouvrirAjout();
    }));
    annuler.addEventListener("click", () => {
      ajout.hidden = true;
      activer.hidden = false;
      activer.focus();
    });
    nom.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); confirmer.click(); } });
    confirmer.addEventListener("click", async () => {
      confirmer.disabled = true;
      confirmer.setAttribute("aria-busy", "true");
      afficher(zone, "Suivez les instructions de votre appareil…", "info");
      try {
        const { options } = await envoyer(profil.dataset.urlOptions);
        const cred = await navigator.credentials.create({ publicKey: optionsCreation(options) });
        if (!cred) throw Object.assign(new Error(), { name: "NotAllowedError" });
        const resultat = await envoyer(profil.dataset.urlVerifier,
                                       { credential: serialiser(cred), nom_appareil: nom.value.trim() });
        await memoriserAppareil(cred.rawId);
        afficher(zone, resultat.message, "succes");
        window.setTimeout(recharger, 900);
      } catch (e) {
        afficher(zone, messageErreur(e), "erreur");
        confirmer.disabled = false;
        confirmer.removeAttribute("aria-busy");
      }
    });
  }
})();
