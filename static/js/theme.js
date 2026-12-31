/* ===== Bascule clair/sombre (dans Django : static/js/theme.js) — choix gardé sur l'appareil ===== */
(() => {
/* Le bouton est ajouté dans la barre du haut (espace de gestion) ou dans la barre du site public, sans modifier leur gabarit. */
let btn=document.querySelector("[data-theme-toggle]");
if(!btn){const zone=document.querySelector(".app-top-actions")||document.querySelector(".nav .nav-actions");if(zone){zone.insertAdjacentHTML("afterbegin",'<button class="evz-theme" type="button" data-theme-toggle aria-pressed="false" aria-label="Mode sombre" title="Mode sombre"><svg class="moon" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/></svg><svg class="sun" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg></button>');btn=zone.firstElementChild}}
function apply(t,anim){const h=document.documentElement;if(anim){h.classList.add("theme-anim");setTimeout(()=>h.classList.remove("theme-anim"),400)}
  h.dataset.theme=t;if(btn){btn.setAttribute("aria-pressed",t==="dark");const l=t==="dark"?"Mode clair":"Mode sombre";btn.setAttribute("aria-label",l);btn.title=l}}
apply(document.documentElement.dataset.theme||"light");
btn?.addEventListener("click",()=>{const t=document.documentElement.dataset.theme==="dark"?"light":"dark";apply(t,true);try{localStorage.setItem("evz-theme",t)}catch{}});
addEventListener("storage",e=>{if(e.key==="evz-theme"&&e.newValue)apply(e.newValue,true)});
})();
