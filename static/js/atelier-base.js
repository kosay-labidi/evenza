/* ===== Outils communs (dans Django : static/js/atelier-base.js) ===== */
const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const wait=ms=>new Promise(r=>setTimeout(r,ms));
const reduce=matchMedia("(prefers-reduced-motion: reduce)").matches;
const DEMO=!window.EVZ_LIVE; // EVZ_LIVE est défini par les gabarits Django
const csrf=()=>document.querySelector("input[name=csrfmiddlewaretoken]")?.value||document.cookie.match(/csrftoken=([^;]+)/)?.[1]||"";
const fr=(d,o)=>d.toLocaleDateString("fr-FR",o),hh=d=>d.toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"});
const nb=(v,one,many)=>`${(+v).toLocaleString("fr-FR")} ${v>1?many:one}`;
const norm=s=>String(s).toLowerCase().normalize("NFD").replace(/\p{Diacritic}/gu,"");
const LBL={PUBLIE:"Publié",BROUILLON:"Brouillon",ANNULE:"Annulé",TERMINE:"Terminé"};
const rel=s=>{s=String(s);if(!/^[+-]/.test(s))return new Date(s);const now=new Date(),[j,h="00:00"]=s.split("T"),d=new Date(now);d.setDate(d.getDate()+ +j);const[H,M]=h.split(":");d.setHours(+H,+M,0,0);return d};
async function api(url,body){ // POST + CSRF ; en démo, réponse simulée
  if(DEMO){await wait(260);return {ok:true,id:Date.now()%100000}}
  try{const fd=body instanceof FormData?body:new URLSearchParams(body||{});
    const r=await fetch(url,{method:"POST",headers:{"X-CSRFToken":csrf(),"X-Requested-With":"XMLHttpRequest"},body:fd,credentials:"same-origin"});
    const j=await r.json().catch(()=>({ok:r.ok}));if(r.status===400&&j.erreurs)return j;if(!r.ok||j.ok===false){toast(j.erreur||j.message||"Action refusée par le serveur.","err");return null}return j}
  catch{toast("Connexion impossible. Réessayez.","err");return null}
}
function toast(m,kind="",o={}){const t=document.createElement("div");t.className="pg-toast"+(kind?" is-"+kind:"");t.setAttribute("role",kind==="err"?"alert":"status");
  t.innerHTML=`<span>${esc(m)}</span>`;if(o.action){const b=document.createElement("button");b.textContent=o.action;b.onclick=()=>{t.remove();o.onAction()};t.append(b)}
  $("#pg-toasts").append(t);setTimeout(()=>t.remove(),o.ms||(kind?5000:3200))}
function ask(k,t,p,ok,bad){return new Promise(res=>{const d=$("#pg-dlg");$("#pg-dk").textContent=k;$("#pg-dt").textContent=t;$("#pg-dp").textContent=p;$("#pg-dok").textContent=ok;$("#pg-dok").className="pg-btn "+(bad?"is-bad":"is-dark");d.returnValue="";d.showModal();d.addEventListener("close",()=>res(d.returnValue==="ok"),{once:true})})}
function go(url){if(DEMO&&window.evzOpen&&evzOpen(url))return;DEMO?toast(`Dans le projet : ouvre ${url}`):location.href=url}
