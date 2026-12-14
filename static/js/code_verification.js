/* Tâche 17 : saisie d'un code à 6 chiffres. JavaScript natif, amélioration progressive :
   - le champ ne garde que les chiffres (collage « 123 456 » accepté) ;
   - « Renvoyer le code » reste désactivé pendant le délai, avec un décompte annoncé poliment. */
(() => {
  "use strict";
  const champ = document.querySelector("[data-code-saisie]");
  if (champ) {
    champ.addEventListener("input", () => {
      const chiffres = champ.value.replace(/\D/g, "").slice(0, 6);
      if (chiffres !== champ.value) champ.value = chiffres;
    });
  }
  const renvoi = document.querySelector("[data-code-renvoi]");
  if (!renvoi) return;
  const bouton = renvoi.querySelector("[data-code-renvoi-btn]");
  const aide = renvoi.querySelector("[data-code-renvoi-aide]");
  let reste = parseInt(renvoi.dataset.attente, 10) || 0;
  if (!reste) return;
  bouton.disabled = true;
  const minuterie = window.setInterval(() => {
    reste -= 1;
    if (reste <= 0) {
      window.clearInterval(minuterie);
      bouton.disabled = false;
      aide.textContent = "Vous pouvez demander un nouveau code.";
    } else if (reste % 10 === 0) {
      aide.textContent = `Vous pourrez demander un nouveau code dans ${reste} secondes.`;
    }
  }, 1000);
})();
