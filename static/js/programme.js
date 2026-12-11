/* Page « Mes événements ». Données : json_script « evz-data » (vue MesEvenementsView). */

(() => {
"use strict";
const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const wait=ms=>new Promise(r=>setTimeout(r,ms));
const reduce=matchMedia("(prefers-reduced-motion: reduce)").matches;
const narrow=()=>matchMedia("(max-width:1180px)").matches;
const DEMO=!window.EVZ_LIVE; // EVZ_LIVE est défini par les gabarits Django
const csrf=()=>document.querySelector("input[name=csrfmiddlewaretoken]")?.value||document.cookie.match(/csrftoken=([^;]+)/)?.[1]||"";
const now=new Date();

/* ---------- données (Django : dates ISO ; démo : dates relatives à aujourd'hui) ---------- */
const RAW=JSON.parse($("#evz-data").textContent);
const rel=s=>{s=String(s);if(!/^[+-]/.test(s))return new Date(s);const[j,h="00:00"]=s.split("T"),d=new Date(now);d.setDate(d.getDate()+ +j);const[H,M]=h.split(":");d.setHours(+H,+M,0,0);return d};
const CAT_IMG=RAW.images_categories; // = Categorie.image_url dans le modèle
function build(e){
  const ins=e.ins.map(([nom,billet,q,st,j,m,pk],k)=>({id:pk??k+1,nom,billet,q,st,date:rel(j),m}));
  return recalc({...e,debut:rel(e.debut),fin:rel(e.fin),cree:e.cree!=null?rel(e.cree):null,ventes:e.ventes?rel(e.ventes):null,options:e.options||[],promosActifs:Array.isArray(e.promos),promos:(e.promos||[]).map(([code,type,val,limite,util])=>({code,type,val,limite,util})),ins,img:e.image||e.affiche||CAT_IMG[e.categorie],parDefaut:!e.affiche});
}
/* places, recettes, attente : recalculées après chaque décision (même calcul que la vue Django) */
function recalc(e){const prix=Object.fromEntries(e.billets.map(([n,p])=>[n,p])),conf=e.ins.filter(i=>i.st==="CONFIRMEE");
  return Object.assign(e,{inscrits:conf.reduce((s,i)=>s+i.q,0),recettes:conf.reduce((s,i)=>s+(i.m??i.q*(prix[i.billet]??e.prix)),0),attente:e.ins.filter(i=>i.st==="ATTENTE").reduce((s,i)=>s+i.q,0)})}
let EV=RAW.events.map(build);

/* ---------- format ---------- */
const fr=(d,o)=>d.toLocaleDateString("fr-FR",o),hh=d=>d.toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"});
const money=n=>n?n.toLocaleString("fr-FR")+" DT":"—";
const pct=e=>e.capacite?Math.round(e.inscrits*100/e.capacite):0;
const ini=n=>n.replace(/^Famille /,"").split(/\s+/).map(w=>w[0]).join("").slice(0,2).toUpperCase();
const nb=(v,one,many)=>`${v.toLocaleString("fr-FR")} ${v>1?many:one}`;
const LBL={PUBLIE:"Publié",BROUILLON:"Brouillon",ANNULE:"Annulé",TERMINE:"Terminé"};
const PS={CONFIRMEE:"Confirmée",ATTENTE:"En attente",ANNULEE:"Annulée"};
const img=(e,size="")=>`<img src="${esc(e.img)}" alt="" loading="lazy" decoding="async">${e.parDefaut&&size!=="big"?'<span class="pg-def">photo de catégorie</span>':""}`;
/* badges calculés et popularité : rien n'est saisi à la main, tout vient des réservations */
const DAY=864e5;
const fresh=e=>e.cree&&now-e.cree<7*DAY;
function badge(e){if(e.statut==="ANNULE"||e.statut==="TERMINE")return null;const p=pct(e);
  if(e.statut==="PUBLIE"&&p>=100)return["Épuisé","is-out"];
  if(e.statut==="PUBLIE"&&p>=80)return["Dernières places","is-hot"];
  return fresh(e)?["Nouveau","is-new"]:null}
const badgeHTML=e=>{const b=badge(e);return b?`<span class="pg-badge ${b[1]}">${b[0]}</span>`:""};
const weekly=e=>e.ins.filter(i=>i.st==="CONFIRMEE"&&i.date<=now&&now-i.date<7*DAY).reduce((s,i)=>s+i.q,0);
const TREND='<svg class="pg-i" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 16l5-6 4 4 7-8"/><path d="M15 6h5v5"/></svg>';
const trend=e=>{const w=weekly(e);return w?`<span class="pg-trend" title="Places réservées ces 7 derniers jours">${TREND}${nb(w,"place","places")} cette semaine</span>`:""};
const toLocalInput=d=>new Date(d.getTime()-d.getTimezoneOffset()*6e4).toISOString().slice(0,16);

/* ---------- règles (copie de Evenement.clean / ChangerStatutView ; le serveur reste l'arbitre) ---------- */
const actives=e=>e.ins.filter(i=>i.st!=="ANNULEE").length;
const RULES={
  publier:e=>e.statut!=="BROUILLON"?"Seul un brouillon peut être publié.":e.debut<=new Date()?"La date de début est passée.":"",
  annuler:e=>e.statut==="PUBLIE"?"":"Seul un événement publié peut être annulé.",
  supprimer:e=>actives(e)?`${nb(actives(e),"réservation active","réservations actives")} : annulez plutôt l'événement.`:"",
};
function validate(e,f){ // mêmes règles que EvenementForm + Evenement.clean
  const err={},d=new Date(f.debut),fi=new Date(f.fin),cap=+f.capacite,px=+f.prix;
  if(!f.debut||isNaN(d))err.debut="Date obligatoire.";else if(+d!==+e.debut&&d<new Date())err.debut="La date de début ne peut pas être dans le passé.";
  if(!f.fin||isNaN(fi))err.fin="Date obligatoire.";else if(fi<=d)err.fin="La fin doit être après le début.";
  if(!Number.isInteger(cap)||cap<1)err.capacite="Nombre entier positif.";
  else if(cap>e.lieu_capacite)err.capacite=`Le lieu accepte au maximum ${e.lieu_capacite} personnes.`;
  else if(cap<e.inscrits)err.capacite=`${e.inscrits} places déjà réservées : impossible de descendre en dessous.`;
  if(isNaN(px)||px<0)err.prix="Prix positif ou nul.";
  return err;
}
const U0=RAW.urls,T=k=>id=>U0[k].replace("/0/",`/${id}/`);
const URLS=U0?{gestion:T("gestion"),public:T("public"),edit:T("modifier"),liste:T("participants"),publier:T("publier"),annuler:T("annuler"),supprimer:T("supprimer"),dupliquer:T("dupliquer"),rapide:T("rapide"),export:q=>`${U0.export}?${q}`}:{gestion:id=>`/evenements/${id}/gerer/`,public:id=>`/evenements/${id}/`,edit:id=>`/evenements/${id}/modifier/`,liste:id=>`/participants/evenement/${id}/liste/`,
  publier:id=>`/evenements/${id}/publier/`,annuler:id=>`/evenements/${id}/annuler/`,supprimer:id=>`/evenements/${id}/supprimer/`,
  dupliquer:id=>`/evenements/${id}/dupliquer/`,rapide:id=>`/evenements/${id}/modifier-rapide/`,export:q=>`/evenements/gestion/export.csv?${q}`};

/* ---------- état ↔ adresse de la page (partageable, bouton Retour) ---------- */
const S={q:"",st:"",cat:"",org:"",when:"",date:"",sort:"date",dens:"confort",cm:"",sel:null,face:"front",tab:"apercu",checked:new Set()};
const KEYS={q:"q",st:"statut",cat:"categorie",org:"organisateur",when:"periode",date:"depuis",sort:"tri",dens:"vue",cm:"mois",sel:"ev"};
const DEF={sort:"date",dens:"confort"};
function readURL(){const p=new URLSearchParams(location.search);for(const[k,u]of Object.entries(KEYS)){const v=p.get(u);S[k]=k==="sel"?(v?+v:null):(v??DEF[k]??"")}
  try{if(!p.get("vue")){const d=localStorage.getItem("pg-vue");if(d)S.dens=d}}catch{}}
function writeURL(push){const p=new URLSearchParams();for(const[k,u]of Object.entries(KEYS)){const v=S[k];if(v&&v!==DEF[k])p.set(u,v)}
  const url=location.pathname+(p.toString()?"?"+p:"");if(url!==location.pathname+location.search)history[push?"pushState":"replaceState"](null,"",url)}
addEventListener("popstate",()=>{readURL();syncInputs();render();S.sel?select(S.sel,{noURL:1}):closeInsp()});

/* ---------- en-tête, bandeau, alertes ---------- */
function head(){
  $("#pg-hello").textContent=`${now.getHours()<18?"Bonjour":"Bonsoir"} · ${fr(now,{weekday:"long",day:"numeric",month:"long"})}`;
  const live=EV.filter(e=>e.statut!=="ANNULE"),pend=EV.filter(e=>e.statut==="BROUILLON");
  const K=[["Événements",EV.length],["Publiés",EV.filter(e=>e.statut==="PUBLIE").length],["À valider",pend.length,pend.length?"is-alert":""],
    ["À venir",EV.filter(e=>e.debut>now&&e.statut!=="ANNULE").length],["Places réservées",live.reduce((s,e)=>s+e.inscrits,0)],["Recettes",live.reduce((s,e)=>s+e.recettes,0),"",1]];
  $("#pg-ribbon").innerHTML=K.map(([l,v,c,m])=>`<div class="${c||""}"><small>${l}</small><b>${m?money(v):v.toLocaleString("fr-FR")}</b></div>`).join("");
  // ce qui demande une action, calculé à partir des données
  const soon=pend.filter(e=>e.debut>now&&e.debut-now<21*864e5).sort((a,b)=>a.debut-b.debut);
  const full=EV.filter(e=>e.statut==="PUBLIE"&&e.debut>now&&pct(e)>=85).sort((a,b)=>pct(b)-pct(a));
  const wait_=EV.filter(e=>e.statut==="PUBLIE"&&e.attente>0&&e.acces!=="invitation"),dem=EV.filter(e=>e.statut==="PUBLIE"&&e.acces==="invitation"&&e.attente>0);
  const A=[];
  if(soon.length)A.push(["is-hot",soon.length,soon.length>1?"brouillons commencent bientôt":"brouillon commence bientôt",soon.map(e=>`${e.titre} (${fr(e.debut,{day:"numeric",month:"short"})})`).join(", "),soon.length===1?{ev:soon[0].id}:{st:"BROUILLON",when:"30j"}]);
  if(full.length)A.push(["",full.length,full.length>1?"événements presque complets":"événement presque complet",full.map(e=>`${e.titre} · ${pct(e)} %`).join(", "),full.length===1?{ev:full[0].id}:{st:"PUBLIE",sort:"-inscrits"}]);
  if(dem.length){const n=dem.reduce((s,e)=>s+e.ins.filter(i=>i.st==="ATTENTE").length,0);A.push(["is-hot",n,n>1?"demandes d'invitation à valider":"demande d'invitation à valider",dem.map(e=>`${e.titre} (${e.ins.filter(i=>i.st==="ATTENTE").length})`).join(", "),{ev:dem[0].id,tab:"demandes"}])}
  if(wait_.length)A.push(["is-info",wait_.reduce((s,e)=>s+e.attente,0),"places en liste d'attente",wait_.map(e=>`${e.titre} (${e.attente})`).join(", "),{ev:wait_[0].id,tab:"participants"}]);
  $("#pg-alerts").innerHTML=A.map(([c,n,t,d,go],i)=>`<button class="pg-alert ${c}" data-alert='${esc(JSON.stringify(go))}'><i>${n}</i><div><b>${esc(t)}</b><span>${esc(d)}</span></div></button>`).join("");
}

/* ---------- filtres ---------- */
function controls(){
  $("#pg-tabs").innerHTML=[["","Tous"],["PUBLIE","Publiés"],["BROUILLON","À valider"],["ANNULE","Annulés"],["TERMINE","Terminés"]]
    .map(([v,l])=>`<button data-st="${v}" aria-pressed="${S.st===v}">${l}<em>${EV.filter(e=>!v||e.statut===v).length}</em></button>`).join("");
  $("#pg-cat").innerHTML=RAW.categories.map(c=>`<button type="button" class="pg-chip" data-cat="${esc(c)}" aria-pressed="${S.cat===c}">${esc(c)}</button>`).join("");
  const o=$("#pg-org"),cur=S.org;o.length=1;[...new Set(EV.map(e=>e.organisateur))].sort().forEach(x=>o.add(new Option(x,x)));o.value=cur;
  const k=[S.cat,S.org,S.when,S.date].filter(Boolean).length;$("#pg-fn").hidden=!k;$("#pg-fn").textContent=k;
  const T=[];if(S.q)T.push(["q",`« ${S.q} »`]);if(S.st)T.push(["st",LBL[S.st]]);if(S.cat)T.push(["cat",S.cat]);if(S.org)T.push(["org",S.org]);
  if(S.when)T.push(["when",{avenir:"À venir","30j":"30 prochains jours",passes:"Passés"}[S.when]]);if(S.date)T.push(["date","dès le "+fr(new Date(S.date+"T00:00"),{day:"numeric",month:"short"})]);
  $("#pg-tags").innerHTML=T.map(([k,l])=>`<span class="pg-tag">${esc(l)}<button data-untag="${k}" aria-label="Retirer ${esc(l)}">✕</button></span>`).join("")+(T.length>1?`<button class="pg-btn is-sm is-plain" data-reset>Tout effacer</button>`:"");
  $$("[data-density]").forEach(b=>b.setAttribute("aria-pressed",b.dataset.density===S.dens));$("#pg").classList.toggle("is-compact",S.dens==="compact");$("#pg").classList.toggle("is-vitrine",S.dens==="vitrine");
}
function syncInputs(){$("#pg-q").value=S.q;$("#pg-org").value=S.org;$("#pg-when").value=S.when;$("#pg-date").value=S.date;$("#pg-sort").value=S.sort}
const norm=s=>s.toLowerCase().normalize("NFD").replace(/\p{Diacritic}/gu,"");
function filtered(){
  const q=norm(S.q.trim()),from=S.date?new Date(S.date+"T00:00"):null,desc=S.sort.startsWith("-"),key=S.sort.replace("-","");
  const val=(e)=>key==="date"?+e.debut:key==="titre"?norm(e.titre):e[key];
  return EV.filter(e=>(!S.st||e.statut===S.st)&&(!S.cat||e.categorie===S.cat)&&(!S.org||e.organisateur===S.org)&&(!from||e.debut>=from)
    &&(!S.when||(S.when==="avenir"?e.debut>=now:S.when==="passes"?e.debut<now:e.debut>=now&&e.debut-now<30*864e5))
    &&(!q||norm([e.titre,e.lieu,e.ville,e.organisateur].join(" ")).includes(q)))
   .sort((a,b)=>{const x=val(a),y=val(b);return(x>y?1:x<y?-1:0)*(desc?-1:1)});
}

/* ---------- programme par mois : liste, vitrine (zone E) ou calendrier ---------- */
const meters=()=>requestAnimationFrame(()=>$$(".pg-m i[data-w]").forEach(x=>x.style.width=x.dataset.w+"%"));
function render(){
  controls();head();const L=filtered(),box=$("#pg-list");
  for(const id of [...S.checked])if(!EV.some(e=>e.id===id))S.checked.delete(id);
  if(S.dens==="calendrier"){box.innerHTML=calHTML(L);bulk();return}
  if(!EV.length){box.innerHTML=`<div class="pg-empty"><b>Aucun événement pour l'instant</b>Créez le premier : il restera en brouillon jusqu'à sa publication.<br><br><a class="pg-btn is-dark" href="${(U0&&U0.creer)||"/evenements/nouveau/"}" data-go>Créer un événement</a></div>`;bulk();return}
  if(!L.length){box.innerHTML=`<div class="pg-empty"><b>Rien au programme</b>Aucun événement ne correspond à ces critères.<br><br><button class="pg-btn is-sm" data-reset>Réinitialiser les filtres</button></div>`;bulk();return}
  const groups=S.sort==="date"?L.reduce((g,e)=>{const k=fr(e.debut,{month:"long",year:"numeric"});(g[k]=g[k]||[]).push(e);return g},{}):{[{titre:"A → Z","-inscrits":"Inscrits","-recettes":"Recettes"}[S.sort]]:L};
  let i=0;const urgent=e=>e.statut==="BROUILLON"&&e.debut>now&&e.debut-now<21*864e5;
  const attrs=e=>`data-evitem role="option" id="pg-ev-${e.id}" data-id="${e.id}" aria-selected="${S.sel===e.id}" tabindex="${S.sel===e.id||(!S.sel&&i===0)?0:-1}" style="animation-delay:${(i++)*40}ms"`;
  const ck=e=>`<label class="pg-ck"><input type="checkbox" data-check="${e.id}" ${S.checked.has(e.id)?"checked":""} aria-label="Sélectionner ${esc(e.titre)}"></label>`;
  const row=e=>{const p=pct(e);return `<li class="pg-item${S.checked.has(e.id)?" is-checked":""}" ${attrs(e)}>
      ${ck(e)}
      <div class="pg-day"><b>${e.debut.getDate()}</b><small>${fr(e.debut,{weekday:"short"}).replace(".","")} · ${hh(e.debut)}</small></div>
      <div class="pg-shot"><div>${img(e)}</div></div>
      <div class="pg-info"><span class="pg-cat">${esc(e.categorie)}</span> <span class="pg-st ${e.statut}">${LBL[e.statut]}</span>${badgeHTML(e)}${urgent(e)?`<span class="pg-flag">⚠ dans ${Math.ceil((e.debut-now)/864e5)} j</span>`:""}
        <h3>${esc(e.titre)}</h3><p>${esc(e.lieu)}, ${esc(e.ville)} <span>· par ${esc(e.organisateur)}</span></p></div>
      <div class="pg-fill pg-fill-c"><b>${e.inscrits}</b> <span class="pg-sub">/ ${e.capacite}</span><div class="pg-m"><i class="${p>=100?"is-full":""}" data-w="${Math.min(p,100)}"></i></div>
        <span class="pg-sub">${p>=100?"Complet":`${p} %`}${e.recettes?` · ${money(e.recettes)}`:""}</span>${trend(e)}</div></li>`};
  const vit=e=>{const p=pct(e),w=weekly(e);return `<li class="pg-item pg-vit${S.checked.has(e.id)?" is-checked":""}${e.statut==="ANNULE"?" is-annule":""}" ${attrs(e)} aria-label="${esc(e.titre)}">
      <div class="pg-vit-img">${img(e,"big")}</div>${ck(e)}
      <div class="pg-vit-tags">${badgeHTML(e)}<span class="pg-st ${e.statut}">${LBL[e.statut]}</span></div>
      <div class="pg-vit-txt"><span class="pg-vit-date">${fr(e.debut,{weekday:"short",day:"numeric",month:"short"}).replace(/\./g,"")} · ${hh(e.debut)}</span>
        <h3>${esc(e.titre)}</h3><p>${esc(e.lieu)}, ${esc(e.ville)}</p>
        <div class="pg-vit-meta"><span>${e.inscrits} / ${e.capacite} · ${p>=100?"complet":p+" %"}</span><span>${w?`↗ ${nb(w,"place","places")} cette sem.`:esc(e.categorie)}</span></div>
        <div class="pg-m"><i class="${p>=100?"is-full":""}" data-w="${Math.min(p,100)}"></i></div></div></li>`};
  const V=S.dens==="vitrine";
  box.innerHTML=Object.entries(groups).map(([m,list])=>{const[mo,yr]=m.split(" ");return `<section class="pg-chapter"><h2>${esc(mo)}<small>${yr?esc(yr)+" · ":""}${nb(list.length,"événement","événements")}</small></h2>
    <ul class="${V?"pg-vgrid":"pg-list"}" role="listbox" aria-label="${esc(m)}">${list.map(V?vit:row).join("")}</ul></section>`}).join("");
  meters();bulk();
}
/* calendrier du mois : les filtres s'appliquent aussi ; un clic ouvre la fiche */
const ym=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}`;
function calHTML(L){
  if(!/^\d{4}-\d{2}$/.test(S.cm)){const f=L.find(e=>e.debut>=now)||L[0];S.cm=ym(f?f.debut:now)}
  const[y,m]=S.cm.split("-").map(Number),first=new Date(y,m-1,1),start=new Date(first);start.setDate(1-((first.getDay()+6)%7));
  const byDay={};L.forEach(e=>{const k=e.debut.toDateString();(byDay[k]=byDay[k]||[]).push(e)});
  const inMonth=L.filter(e=>e.debut.getFullYear()===y&&e.debut.getMonth()===m-1).length;
  let cells="",i=0;
  for(let k=0;k<42;k++){const d=new Date(start);d.setDate(start.getDate()+k);if(k%7===0&&k>=28&&d.getMonth()!==m-1)break;
    const evs=(byDay[d.toDateString()]||[]).sort((a,b)=>a.debut-b.debut),out=d.getMonth()!==m-1,today=d.toDateString()===now.toDateString(),we=d.getDay()===0||d.getDay()===6;
    cells+=`<div class="${out?"is-out":""}${today?" is-today":""}${we?" is-we":""}"${evs.length?` aria-label="${fr(d,{weekday:"long",day:"numeric",month:"long"})}, ${nb(evs.length,"événement","événements")}"`:""}><span class="pg-dn">${d.getDate()}</span>${evs.slice(0,3).map(e=>`<button type="button" class="pg-calev ${e.statut}" data-evitem data-id="${e.id}" id="pg-ev-${e.id}" aria-selected="${S.sel===e.id}" tabindex="${S.sel===e.id||(!S.sel&&i++===0)?0:-1}" title="${esc(e.titre)} · ${hh(e.debut)} · ${LBL[e.statut]}"><small>${hh(e.debut)}</small>${esc(e.titre)}</button>`).join("")}${evs.length>3?`<span class="pg-calmore">+ ${evs.length-3} autres</span>`:""}</div>`}
  return `<div class="pg-calh"><button type="button" class="pg-icon" data-calnav="-1" aria-label="Mois précédent">‹</button><h2>${fr(first,{month:"long"})}<small>${y} · ${nb(inMonth,"événement","événements")}</small></h2><button type="button" class="pg-btn is-sm" data-calnav="0">Aujourd'hui</button><button type="button" class="pg-icon" data-calnav="1" aria-label="Mois suivant">›</button></div>
  <div class="pg-cal">${["lun","mar","mer","jeu","ven","sam","dim"].map(x=>`<div class="pg-dow" aria-hidden="true">${x}</div>`).join("")}${cells}</div>
  <div class="pg-callg" aria-hidden="true"><span><i style="background:var(--pg-ok)"></i>Publié</span><span><i style="background:var(--pg-warn)"></i>Brouillon</span><span><i style="background:var(--pg-info)"></i>Terminé</span><span><i style="background:var(--pg-bad)"></i>Annulé</span>${L.length?"":`<span style="margin-left:auto">Aucun événement ne correspond aux filtres.</span>`}</div>`}
function bulk(){const n=S.checked.size;$("#pg-bulk").classList.toggle("is-on",n>0);$("#pg-bulk-n").textContent=nb(n,"sélectionné","sélectionnés")}

/* ---------- inspecteur ---------- */
let queue=Promise.resolve();
function select(id,{focusItem=false,noURL=false,tab="apercu"}={}){
  const e=EV.find(x=>x.id===id);if(!e)return;
  const same=S.sel===id&&$("#pg-card");S.sel=id;if(!same){S.face=tab!=="apercu"?"back":"front";S.tab=tab}else if(tab!=="apercu"){S.tab=tab;S.face="back";$("#pg-card").classList.add("is-flipped");pane()}
  if(!noURL)writeURL(false);
  $$("[data-evitem]").forEach(li=>{const on=+li.dataset.id===id;li.setAttribute("aria-selected",on);li.tabIndex=on?0:-1});
  const li=$(`#pg-ev-${id}`);if(focusItem&&li){li.focus({preventScroll:true});li.scrollIntoView({block:"nearest",behavior:reduce?"auto":"smooth"})}
  $("#pg-insp").classList.add("is-open");$("#pg-insp-k").textContent=`${e.categorie} · ${fr(e.debut,{day:"numeric",month:"long"})}`;
  if(same)return;
  queue=queue.then(async()=>{
    const desk=$("#pg-desk"),old=$(".pg-card,.pg-idle",desk);
    if(old&&!reduce){old.classList.add("is-leave");desk.classList.add("is-pulling");await wait(280)}
    old?.remove();desk.insertAdjacentHTML("afterbegin",cardHTML(e));
    const c=$("#pg-card");if(S.face==="back")c.classList.add("is-flipped");
    if(!reduce){c.classList.add("is-enter");setTimeout(()=>{c.classList.remove("is-enter");desk.classList.remove("is-pulling")},680)}
    pane();
  });
}
/* sur invitation : accepter ou refuser une demande (POST /evenements/<id>/demandes/<ins>/ dans Django) */
async function decide(k,insId){const e=EV.find(x=>x.id===S.sel);if(!e)return;
  const W=k==="tout"?e.ins.filter(i=>i.st==="ATTENTE"):e.ins.filter(i=>i.id===insId);const need=k==="non"?0:W.reduce((s,i)=>s+i.q,0),room=e.capacite-e.inscrits;
  if(need>room)return toast(`Plus assez de places : ${room} restante${room>1?"s":""} pour ${need} demandée${need>1?"s":""}.`,"err");
  if(!await api(`/evenements/${e.id}/demandes/`,{decision:k,ids:W.map(i=>i.id).join(",")}))return;
  W.forEach(i=>i.st=k==="non"?"ANNULEE":"CONFIRMEE");recalc(e);render();pane();$(`#pg-ev-${e.id}`)?.setAttribute("aria-selected","true");
  const dn=$("#pg-dn"),left=e.ins.filter(i=>i.st==="ATTENTE").length;if(dn){left?dn.textContent=left:dn.remove()}
  toast(k==="non"?`Demande de ${W[0].nom} refusée : un e-mail l'en informe.`:W.length>1?`${W.length} demandes acceptées : chacun reçoit son invitation.`:`${W[0].nom} est invité·e : un e-mail part avec son billet.`)}
function closeInsp(){$("#pg-insp").classList.remove("is-open");if(narrow()){S.sel=null;writeURL(false)}}
function cardHTML(e){
  return `<div class="pg-card" id="pg-card" data-id="${e.id}">
    <article class="pg-face pg-front" aria-label="Invitation">
      <div class="pg-ph">${img(e,"big")}${badgeHTML(e)}<span class="pg-st ${e.statut}">${LBL[e.statut]}</span></div>
      <div class="pg-txt"><div class="pg-lead">Vous êtes convié·e à</div><h2>${esc(e.titre)}</h2><div class="pg-orn">${esc(e.categorie)}</div>
        <div class="pg-when">${fr(e.debut,{weekday:"long",day:"numeric",month:"long"})} · ${hh(e.debut)}</div>
        <div class="pg-where">${esc(e.lieu)}, ${esc(e.ville)}</div></div>
      <button class="pg-btn is-sm is-dark pg-turn" data-flip>Gérer ↻</button>
    </article>
    <article class="pg-face pg-back" aria-label="Gestion de l'événement">
      <div class="pg-hd"><div class="pg-k">Organisé par ${esc(e.organisateur)}</div><h3>${esc(e.titre)}</h3>
        <div class="pg-vt" role="tablist" aria-label="Sections">${[["apercu","Aperçu"],["participants","Participants"],...(e.acces==="invitation"?[["demandes",`Demandes${e.ins.some(i=>i.st==="ATTENTE")?` <b class="pg-n" id="pg-dn">${e.ins.filter(i=>i.st==="ATTENTE").length}</b>`:""}`]]:[]),["billets","Réservations"],["stats","Statistiques"],["modifier","Modifier"]]
          .map(([k,l])=>`<button role="tab" data-tab="${k}" aria-selected="${S.tab===k}" tabindex="${S.tab===k?0:-1}">${l}</button>`).join("")}</div></div>
      <div class="pg-pane" id="pg-pane" role="tabpanel"></div>
      <div class="pg-acts" id="pg-acts"></div>
    </article></div>`;
}
function pane(){
  const e=EV.find(x=>x.id===S.sel);if(!e||!$("#pg-pane"))return;const p=pct(e);
  $$("#pg-card [role=tab]").forEach(t=>{const on=t.dataset.tab===S.tab;t.setAttribute("aria-selected",on);t.tabIndex=on?0:-1});
  const P={
    apercu:()=>`<p class="pg-desc">${esc(e.description)}</p><div class="pg-kv">
      <div><small>Réservées</small><b>${e.inscrits} / ${e.capacite}</b></div><div><small>Remplissage</small><b>${p} %</b></div>
      <div><small>En attente</small><b>${e.attente||"—"}</b></div><div><small>Recettes</small><b>${money(e.recettes)}</b></div></div>
      <div class="pg-sub">Du ${fr(e.debut,{day:"numeric",month:"long"})} ${hh(e.debut)} au ${fr(e.fin,{day:"numeric",month:"long"})} ${hh(e.fin)} · lieu de ${e.lieu_capacite} places</div>
      ${optsHTML(e)}
      ${weekly(e)?`<p class="pg-pop-line">${TREND}${nb(weekly(e),"place réservée","places réservées")} ces 7 derniers jours</p>`:""}`,
    participants:()=>e.ins.length?`<ul class="pg-pl">${e.ins.map(i=>`<li><span class="pg-av" aria-hidden="true">${esc(ini(i.nom))}</span><div><b>${esc(i.nom)}</b><small>${esc(i.billet)} × ${i.q} · ${fr(i.date,{day:"numeric",month:"short"})}</small></div><span class="pg-ps ${i.st}">${PS[i.st]}</span></li>`).join("")}</ul>
      <p class="pg-sub" style="margin-top:12px">Coordonnées et check-in : <a href="${URLS.liste(e.id)}" data-go><u>liste complète des participants</u></a></p>`
      :`<div class="pg-empty" style="padding:30px 0"><b>Aucune inscription</b>${e.statut==="BROUILLON"?"L'événement n'est pas encore publié.":""}</div>`,
    billets:()=>{const sold=nm=>e.ins.filter(i=>i.billet===nm&&i.st==="CONFIRMEE").reduce((s,i)=>s+i.q,0);
      return `<div class="pg-tk">${e.billets.map(([nm,px,qu])=>{const v=sold(nm);return `<div class="pg-r"><b>${esc(nm)}</b><span class="pg-sub">${v}${qu?` / ${qu}`:""} vendu${v>1?"s":""}</span><div class="pg-m"><i style="width:${Math.min(100,v*100/(qu||e.capacite||1))}%"></i></div><span class="pg-sub">${px?money(px):"Gratuit"}</span><span class="pg-sub">${money(v*px)}</span></div>`}).join("")}</div>
      <div class="pg-kv" style="margin-top:14px"><div><small>Places restantes</small><b>${Math.max(0,e.capacite-e.inscrits)}</b></div><div><small>Annulées</small><b>${e.ins.filter(i=>i.st==="ANNULEE").reduce((s,i)=>s+i.q,0)}</b></div></div>
      ${e.promosActifs&&(e.prix||e.billets.some(b=>b[1]))?promosHTML(e):""}`},
    demandes:()=>{const W=e.ins.filter(i=>i.st==="ATTENTE");return W.length?`<p class="pg-sub" style="margin:0 0 6px">Chaque personne reçoit un e-mail dès votre décision. Places restantes : <b>${Math.max(0,e.capacite-e.inscrits)}</b>.</p>
      <ul class="pg-pl">${W.map(i=>`<li class="pg-dem"><span class="pg-av" aria-hidden="true">${esc(ini(i.nom))}</span><div><b>${esc(i.nom)}</b><small>${nb(i.q,"personne","personnes")} · ${ago(i.date)}</small></div>
        <span class="pg-dem-b"><button class="pg-btn is-sm is-dark" data-dem="ok" data-ins="${i.id}">Accepter</button><button class="pg-btn is-sm is-bad" data-dem="non" data-ins="${i.id}" aria-label="Refuser la demande de ${esc(i.nom)}">Refuser</button></span></li>`).join("")}</ul>
      ${W.length>1?`<div style="margin-top:12px"><button class="pg-btn is-sm" data-dem="tout">Tout accepter (${nb(W.reduce((s,i)=>s+i.q,0),"place","places")})</button></div>`:""}`
      :`<div class="pg-empty" style="padding:30px 0"><b>Aucune demande en attente</b>Les nouvelles demandes apparaîtront ici.</div>`},
    stats:()=>{const conf=e.ins.filter(i=>i.st==="CONFIRMEE");if(!conf.length)return `<div class="pg-empty" style="padding:30px 0"><b>Pas encore de données</b>Elles apparaîtront avec les premières réservations.</div>`;
      return salesChart(e,conf)+`<div class="pg-kv"><div><small>Panier moyen</small><b>${money(Math.round(e.recettes/conf.length))}</b></div><div><small>Places / résa</small><b>${(e.inscrits/conf.length).toLocaleString("fr-FR",{maximumFractionDigits:1})}</b></div></div>`},
    modifier:()=>`<form class="pg-form" id="pg-qe" novalidate>
      <label>Début<input type="datetime-local" name="debut" value="${toLocalInput(e.debut)}" required></label>
      <label>Fin<input type="datetime-local" name="fin" value="${toLocalInput(e.fin)}" required></label>
      <label>Capacité<input type="number" name="capacite" min="1" step="1" value="${e.capacite}" required></label>
      <label>Prix de base (DT)<input type="number" name="prix" min="0" step="0.5" value="${e.prix}" required></label>
      <p class="pg-help">Lieu : ${esc(e.lieu)} (${e.lieu_capacite} places) · ${e.inscrits} places déjà réservées. Titre, description, lieu et photo : <a href="${URLS.edit(e.id)}" data-go><u>formulaire complet</u></a>.</p>
      <div class="pg-row"><button class="pg-btn is-dark" type="submit">Enregistrer</button><button class="pg-btn" type="reset">Rétablir</button></div></form>`};
  $("#pg-pane").innerHTML=P[S.tab]();
  const A=(k,l,c="")=>RULES[k]&&RULES[k](e)?"":`<button class="pg-btn is-sm ${c}" data-act="${k}">${l}</button>`;
  $("#pg-acts").innerHTML=A("publier","Publier","is-dark")+`<a class="pg-btn is-sm" href="${URLS.gestion(e.id)}" data-go>Gérer</a><a class="pg-btn is-sm" href="${URLS.edit(e.id)}" data-go>Modifier</a><button class="pg-btn is-sm" data-act="dupliquer">Dupliquer</button>`
    +A("annuler","Annuler","is-bad")+A("supprimer","Supprimer","is-bad")+`<a class="pg-btn is-sm is-plain" href="${URLS.public(e.id)}" data-go title="Ce que voient les participants">Page publique ↗</a><button class="pg-btn is-sm is-plain" data-flip style="margin-left:auto">↻ Invitation</button>`;
  if(S.tab==="modifier")bindQuickEdit(e);
  const pf=$("#pg-pcf");if(pf)pf.onsubmit=async ev=>{ev.preventDefault();const d=Object.fromEntries(new FormData(pf)),c=String(d.code).trim().toUpperCase(),er=$("#pg-pcf-err"),bad=m=>{er.textContent=m;er.hidden=false};
    er.hidden=true;if(!/^[A-Z0-9-]{3,20}$/.test(c))return bad("Code : 3 à 20 lettres, chiffres ou tirets.");if(e.promos.some(x=>x.code===c))return bad("Ce code existe déjà.");
    if(!(+d.val>0)||(d.type==="%"&&+d.val>100))return bad("Réduction entre 1 et 100 %, ou en DT.");if(d.limite!==""&&!(Number.isInteger(+d.limite)&&+d.limite>=1))return bad("Utilisations : entier ≥ 1.");
    const r=await api(`/evenements/${e.id}/promos/`,{code:c,type:d.type,valeur:d.val,limite:d.limite||""});if(!r)return;if(r.erreurs)return bad(Object.values(r.erreurs).flat().join(" "));
    e.promos.push({code:c,type:d.type,val:+d.val,limite:d.limite?+d.limite:null,util:0});pane();toast(`Code ${c} créé : il est utilisable tout de suite.`)};
}
/* courbe des places vendues jour par jour (cumul) ; les 48 dernières heures en terracotta */
function salesChart(e,conf){
  const past=e.debut<now,end=new Date(past?e.debut:now);end.setHours(23,59,59,999);
  const first=Math.min(...conf.map(i=>+i.date)),n=Math.min(60,Math.max(15,Math.ceil((end-first)/DAY)+1));
  const days=Array.from({length:n},(_,k)=>{const d=new Date(end);d.setDate(end.getDate()-(n-1-k));return d});
  const cum=days.map(d=>conf.filter(i=>i.date<=d).reduce((s,i)=>s+i.q,0)),tot=cum[n-1],w7=cum[Math.max(0,n-8)],gain=tot-w7;
  const W=340,H=150,pl=2,pr=6,pt=12,pb=22,max=Math.max(4,...cum);
  const X=k=>pl+k*(W-pl-pr)/(n-1),Y=v=>pt+(H-pt-pb)*(1-v/max),P=k=>`${X(k).toFixed(1)},${Y(cum[k]).toFixed(1)}`;
  const line=cum.map((_,k)=>(k?"L":"M")+P(k)).join(""),hot=cum.slice(n-3).map((_,k)=>(k?"L":"M")+P(n-3+k)).join("");
  const grid=[1,2,3].map(g=>{const v=Math.round(max*g/3);return `<line class="grid" x1="0" x2="${W}" y1="${Y(v)}" y2="${Y(v)}"/><text class="ax" x="0" y="${Y(v)-3}">${v}</text>`}).join("");
  const chip=gain>0?(w7?`+${Math.round(gain*100/w7)} % sur 7 jours`:"Toutes réservées cette semaine"):"Stable sur 7 jours";
  return `<div class="pg-chart"><div class="pg-chart-h"><div><span class="pg-sub">Places vendues${past?" au total":""}</span><br><b>${tot}</b> <span class="pg-sub">/ ${e.capacite}</span></div><span class="pg-chip-ok${gain>0?"":" is-flat"}">${chip}</span></div>
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Places vendues cumulées sur ${n} jours : ${cum[0]} au départ, ${tot} ${past?"le jour de l'événement":"aujourd'hui"}, dont ${gain} ces 7 derniers jours.">
      <defs><linearGradient id="pg-grad" x1="0" x2="0" y1="0" y2="1"><stop offset="0" style="stop-color:var(--pg-gold);stop-opacity:.32"/><stop offset="1" style="stop-color:var(--pg-gold);stop-opacity:0"/></linearGradient></defs>
      ${grid}<path d="${line}L${X(n-1)},${H-pb}L${X(0)},${H-pb}Z" style="fill:url(#pg-grad)"/>
      <path d="${line}" fill="none" style="stroke:var(--pg-gold)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
      <path d="${hot}" fill="none" style="stroke:var(--pg-bad)" stroke-width="2.4" stroke-linecap="round"/>
      <circle cx="${X(n-1)}" cy="${Y(tot)}" r="4" style="fill:var(--pg-bad);stroke:var(--pg-paper)" stroke-width="2"/>
      <text class="ax" x="0" y="${H-4}">J-${n-1}</text><text class="ax" x="${X(Math.round((n-1)/2))}" y="${H-4}" text-anchor="middle">J-${n-1-Math.round((n-1)/2)}</text><text class="ax" x="${W}" y="${H-4}" text-anchor="end" style="fill:var(--pg-bad)">${past?"Jour J":"Aujourd'hui"}</text>
    </svg><div class="pg-legend2"><span><i style="background:var(--pg-gold)"></i>Ventes cumulées</span><span><i style="background:var(--pg-bad)"></i>48 dernières heures</span></div></div>`}
/* options de vente (cochées à la création), suivis, codes promo */
const ago=d=>{const j=Math.round((now-d)/864e5);return j<=0?"aujourd'hui":j===1?"hier":`il y a ${j} jours`};
const OPT={cadeau:"Billet cadeau",amis:"Venir à plusieurs",sans_compte:"Sans compte",badge:"Badge participant"};
function optsHTML(e){const T=[e.acces==="invitation"?`Sur invitation${e.attente?` · ${nb(e.ins.filter(i=>i.st==="ATTENTE").length,"demande","demandes")}`:""}`:"",e.ventes?`Ventes le ${fr(e.ventes,{day:"numeric",month:"short"})} à ${hh(e.ventes)}${e.file?" · file d'attente":""}`:"",...e.options.map(o=>OPT[o])].filter(Boolean);
  return `<div class="pg-optl">${T.map(t=>`<span>${esc(t)}</span>`).join("")}</div>${e.suivis?`<p class="pg-sub" style="margin:8px 0 0">♡ ${nb(e.suivis,"personne suit","personnes suivent")} cet événement (liste de souhaits)</p>`:""}`}
function promosHTML(e){return `<div class="pg-promos"><div class="pg-k" style="margin:16px 0 8px">Codes promo</div>
  ${e.promos.length?e.promos.map((c,k)=>`<div class="pg-pcr"><b>${esc(c.code)}</b><span class="pg-sub">−${c.type==="%"?c.val+" %":money(c.val)}</span><span class="pg-sub" style="margin-left:auto">${c.util} / ${c.limite||"∞"}</span><button class="pg-icon" data-rmcode="${k}" aria-label="Supprimer le code ${esc(c.code)}" style="width:26px;height:26px">✕</button><div class="pg-m"><i style="width:${c.limite?Math.min(100,c.util*100/c.limite):0}%"></i></div></div>`).join(""):`<p class="pg-sub" style="margin:0">Aucun code pour cet événement.</p>`}
  <form class="pg-pcf" id="pg-pcf" novalidate><input name="code" placeholder="NOUVEAUCODE" maxlength="20" aria-label="Code"><input name="val" type="number" min="1" placeholder="10" aria-label="Réduction"><select name="type" aria-label="Type"><option value="%">%</option><option value="DT">DT</option></select><input name="limite" type="number" min="1" placeholder="∞" aria-label="Utilisations max."><button class="pg-btn is-sm" type="submit">Ajouter</button></form><span class="pg-err" id="pg-pcf-err" hidden></span></div>`}
function bindQuickEdit(e){
  const f=$("#pg-qe");
  const show=err=>{$$("input",f).forEach(i=>{const m=err[i.name];i.setAttribute("aria-invalid",!!m);i.parentElement.querySelector(".pg-err")?.remove();if(m)i.insertAdjacentHTML("afterend",`<span class="pg-err" id="err-${i.name}">${esc(m)}</span>`),i.setAttribute("aria-describedby","err-"+i.name)})};
  f.oninput=()=>show(validate(e,Object.fromEntries(new FormData(f))));
  f.onreset=()=>setTimeout(()=>show({}));
  f.onsubmit=async ev=>{ev.preventDefault();const d=Object.fromEntries(new FormData(f)),err=validate(e,d);show(err);if(Object.keys(err).length)return $("[aria-invalid=true]",f).focus();
    const r=await api(URLS.rapide(e.id),d);if(!r)return;
    if(r.erreurs){show(r.erreurs);return}
    Object.assign(e,{debut:new Date(d.debut),fin:new Date(d.fin),capacite:+d.capacite,prix:+d.prix});
    render();pane();$(`#pg-ev-${e.id}`)?.setAttribute("aria-selected","true");toast("Modifications enregistrées.")};
}
function flip(){const c=$("#pg-card");if(!c)return;S.face=S.face==="front"?"back":"front";c.classList.toggle("is-flipped",S.face==="back");
  setTimeout(()=>(S.face==="back"?$("#pg-card [role=tab][aria-selected=true]"):$("#pg-card .pg-turn"))?.focus(),reduce?0:420)}
function step(d){const ids=$$("[data-evitem]").map(li=>+li.dataset.id);if(!ids.length)return;const i=ids.indexOf(S.sel);select(ids[Math.max(0,Math.min(ids.length-1,i<0?0:i+d))],{focusItem:true})}

/* ---------- serveur ---------- */
async function api(url,body){
  if(DEMO){await wait(220);return {ok:true}}
  try{const fd=new URLSearchParams(body||{});const r=await fetch(url,{method:"POST",headers:{"X-CSRFToken":csrf(),"X-Requested-With":"XMLHttpRequest"},body:fd,credentials:"same-origin"});
    const j=await r.json().catch(()=>({ok:r.ok}));if(r.status===400&&j.erreurs)return j;if(!r.ok||j.ok===false){toast(j.erreur||j.message||"Action refusée par le serveur.","err");return null}return j}
  catch{toast("Connexion impossible. Réessayez.","err");return null}
}
/* publier / annuler : appliqué tout de suite à l'écran, envoyé au serveur après 6 s sauf si on clique « Annuler l'action » */
const pending=new Map();
function deferred(k,list){
  const before=list.map(e=>[e,e.statut]),to=k==="publier"?"PUBLIE":"ANNULE";
  list.forEach(e=>e.statut=to);S.checked.clear();render();if(S.sel)pane();
  const key=Symbol(),send=async()=>{pending.delete(key);for(const[e,old]of before){if(!await api(URLS[k](e.id))){e.statut=old;render();if(S.sel)pane()}}};
  const t=setTimeout(send,6000);pending.set(key,{t,send,before,k});
  const label=list.length>1?`${list.length} événements ${k==="publier"?"publiés":"annulés"}`:`« ${list[0].titre} » ${k==="publier"?"publié":"annulé"}`;
  toast(label+".","",{undo:()=>{clearTimeout(t);pending.delete(key);before.forEach(([e,old])=>e.statut=old);render();if(S.sel)pane();toast("Action annulée.")},ms:6000});
}
function flush(){for(const p of pending.values()){clearTimeout(p.t);if(DEMO)continue;for(const[e]of p.before){const fd=new FormData();fd.append("csrfmiddlewaretoken",csrf());navigator.sendBeacon(URLS[p.k](e.id),fd)}}}
addEventListener("pagehide",flush);
function ask(k,t,p,ok,bad){return new Promise(res=>{const d=$("#pg-dlg");$("#pg-dk").textContent=k;$("#pg-dt").textContent=t;$("#pg-dp").textContent=p;$("#pg-dok").textContent=ok;$("#pg-dok").className="pg-btn "+(bad?"is-bad":"is-dark");d.returnValue="";d.showModal();d.addEventListener("close",()=>res(d.returnValue==="ok"),{once:true})})}
async function act(k,ids){
  const list=ids.map(id=>EV.find(x=>x.id===id)).filter(Boolean);if(!list.length)return;
  if(k==="publier"||k==="annuler"){const ok=list.filter(e=>!RULES[k](e)),ko=list.length-ok.length;
    if(!ok.length)return toast(list.length===1?RULES[k](list[0]):"Aucun événement sélectionné ne le permet.","err");
    if(ko)toast(`${nb(ko,"événement ignoré","événements ignorés")} : statut incompatible.`,"err");
    return deferred(k,ok)}
  const e=list[0],why=RULES[k]?.(e);if(why)return toast(why,"err");
  if(k==="supprimer"){if(!await ask("Suppression définitive",`Supprimer « ${e.titre} » ?`,"Cette action ne peut pas être annulée.","Supprimer",1))return;
    if(!await api(URLS.supprimer(e.id)))return;EV=EV.filter(x=>x!==e);S.sel=null;writeURL(false);
    $("#pg-desk").innerHTML=`<div class="pg-idle"><i>É</i><p>Événement supprimé.</p></div><div class="pg-pocket" aria-hidden="true"></div>`;render();return toast("Événement supprimé.")}
  if(k==="dupliquer"){const r=await api(URLS.dupliquer(e.id));if(!r)return;
    const c={...e,id:r.id||Math.max(...EV.map(x=>x.id))+1,titre:e.titre+" (copie)",statut:"BROUILLON",ins:[],promos:e.promos.map(p=>({...p,util:0})),options:[...e.options],inscrits:0,recettes:0,attente:0};
    EV.push(c);render();select(c.id,{focusItem:true,tab:"modifier"});S.face="back";setTimeout(()=>$("#pg-card")?.classList.add("is-flipped"),700);
    return toast(`Copie créée en brouillon : ajustez ses dates.`)}
}
function exportCSV(list){
  if(!DEMO)return location.href=URLS.export(new URLSearchParams({ids:list.map(e=>e.id).join(",")}));
  const rows=[["Titre","Catégorie","Lieu","Ville","Début","Fin","Organisateur","Statut","Places réservées","Capacité","Recettes (DT)"],...list.map(e=>[e.titre,e.categorie,e.lieu,e.ville,e.debut.toLocaleString("fr-FR"),e.fin.toLocaleString("fr-FR"),e.organisateur,LBL[e.statut],e.inscrits,e.capacite,e.recettes])];
  const a=document.createElement("a");a.href=URL.createObjectURL(new Blob(["﻿"+rows.map(r=>r.map(v=>`"${String(v).replace(/"/g,'""')}"`).join(";")).join("\r\n")],{type:"text/csv;charset=utf-8"}));
  a.download="programme-evenza.csv";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1e3);toast(`${nb(list.length,"événement exporté","événements exportés")}.`)}
function toast(m,kind="",o={}){const t=document.createElement("div");t.className="pg-toast"+(kind?" is-"+kind:"");t.setAttribute("role",kind==="err"?"alert":"status");
  t.innerHTML=`<span>${esc(m)}</span>`;const ms=o.ms||(kind?5000:3000);
  if(o.undo){const b=document.createElement("button");b.textContent="Annuler l'action";b.onclick=()=>{t.remove();o.undo()};t.append(b);t.insertAdjacentHTML("beforeend",`<i class="pg-timer" style="animation-duration:${ms}ms"></i>`)}
  $("#pg-toasts").append(t);setTimeout(()=>t.remove(),ms)}
function go(url){if(DEMO&&window.evzOpen&&evzOpen(url))return;DEMO?toast(`Dans le projet : ouvre ${url}`):location.href=url}

/* ---------- écouteurs ---------- */
function refilter(push=true){S.page=1;render();writeURL(push);if(S.sel&&!$(`#pg-ev-${S.sel}`)&&!narrow()){/* la fiche reste ouverte */}}
document.addEventListener("click",ev=>{
  const t=ev.target;if(!t.closest("#pg,.pg"))return;
  const panel=$("#pg-panel");if(!t.closest(".pg-pop")&&!panel.hidden){panel.hidden=true;$("#pg-fbtn").setAttribute("aria-expanded","false")}
  if(t.closest("#pg-fbtn")){panel.hidden=!panel.hidden;$("#pg-fbtn").setAttribute("aria-expanded",!panel.hidden);return}
  const g=t.closest("[data-go]");if(g){ev.preventDefault();return go(g.getAttribute("href"))}
  if(t.closest("[data-flip]"))return flip();
  const a=t.closest("[data-act]");if(a)return act(a.dataset.act,[S.sel]);
  const tb=t.closest("[data-tab]");if(tb){S.tab=tb.dataset.tab;return pane()}
  const dm=t.closest("[data-dem]");if(dm)return decide(dm.dataset.dem,+dm.dataset.ins);
  const rc=t.closest("[data-rmcode]");if(rc){const e=EV.find(x=>x.id===S.sel),k=+rc.dataset.rmcode,c=e.promos[k];
    return api(`/evenements/${e.id}/promos/supprimer/`,{code:c.code}).then(r=>{if(!r)return;e.promos.splice(e.promos.indexOf(c),1);pane();toast(`Code ${c.code} supprimé.`)})}
  const sp=t.closest("[data-step]");if(sp)return step(+sp.dataset.step);
  if(t.closest("[data-closeinsp]"))return closeInsp();
  const al=t.closest("[data-alert]");if(al){const o=JSON.parse(al.dataset.alert);if(o.ev){if(!$(`#pg-ev-${o.ev}`)){resetAll(false)}return select(o.ev,{focusItem:true,tab:o.tab||"apercu"})}Object.assign(S,{st:o.st||"",when:o.when||"",sort:o.sort||"date"});syncInputs();return refilter()}
  const ck=t.closest("[data-check]");if(ck){const id=+ck.dataset.check;ck.checked?S.checked.add(id):S.checked.delete(id);ck.closest("[data-evitem]")?.classList.toggle("is-checked",ck.checked);return bulk()}
  if(t.closest(".pg-ck"))return;
  const it=t.closest("[data-evitem]");if(it)return select(+it.dataset.id);
  const cn=t.closest("[data-calnav]");if(cn){const v=+cn.dataset.calnav;if(!v)S.cm=ym(now);else{const[y,m]=S.cm.split("-").map(Number);S.cm=ym(new Date(y,m-1+v,1))}render();writeURL(false);return}
  const st=t.closest("[data-st]");if(st){S.st=st.dataset.st;return refilter()}
  const c=t.closest("[data-cat]");if(c){S.cat=S.cat===c.dataset.cat?"":c.dataset.cat;return refilter()}
  const un=t.closest("[data-untag]");if(un){S[un.dataset.untag]="";syncInputs();return refilter()}
  if(t.closest("[data-reset]"))return resetAll();
  const dn=t.closest("[data-density]");if(dn){S.dens=dn.dataset.density;try{localStorage.setItem("pg-vue",S.dens)}catch{}return refilter(false)}
  const ex=t.closest("[data-export]");if(ex)return exportCSV(filtered());
  const bk=t.closest("[data-bulk]");if(bk){const k=bk.dataset.bulk,ids=[...S.checked];if(k==="clear"){S.checked.clear();return render()}if(k==="export")return exportCSV(EV.filter(e=>S.checked.has(e.id)));return act(k,ids)}
});
function resetAll(push=true){Object.assign(S,{q:"",st:"",cat:"",org:"",when:"",date:"",sort:"date"});syncInputs();refilter(push)}
let qt;$("#pg-q").oninput=e=>{clearTimeout(qt);qt=setTimeout(()=>{S.q=e.target.value;refilter(false)},160)};
$("#pg-org").onchange=e=>{S.org=e.target.value;refilter()};$("#pg-when").onchange=e=>{S.when=e.target.value;refilter()};
$("#pg-date").onchange=e=>{S.date=e.target.value;refilter()};$("#pg-sort").onchange=e=>{S.sort=e.target.value;refilter()};
document.addEventListener("keydown",e=>{
  const tag=document.activeElement.tagName;
  if(e.key==="Escape"){if($("#pg-dlg").open)return;if(!$("#pg-panel").hidden){$("#pg-panel").hidden=true;$("#pg-fbtn").focus()}else if(S.face==="back"&&$("#pg-card"))flip();else closeInsp();return}
  if(/INPUT|SELECT|TEXTAREA/.test(tag))return;
  if(e.key==="/"){e.preventDefault();$("#pg-q").focus()}
  if(e.key==="ArrowDown"){if(document.activeElement.closest?.(".pg-pane"))return;e.preventDefault();step(1)}
  if(e.key==="ArrowUp"){if(document.activeElement.closest?.(".pg-pane"))return;e.preventDefault();step(-1)}
  if(e.key==="x"&&document.activeElement.matches("[data-evitem]")){const c=$("[data-check]",document.activeElement);c.click()}
  if(e.key==="Enter"&&document.activeElement.matches("li[data-evitem]")){const id=+document.activeElement.dataset.id;S.sel!==id?select(id):flip()}
  const tb=e.target.closest?.("[role=tab]");if(tb&&(e.key==="ArrowRight"||e.key==="ArrowLeft")){const ts=$$("#pg-card [role=tab]"),i=ts.indexOf(tb);S.tab=ts[(i+(e.key==="ArrowRight"?1:-1)+ts.length)%ts.length].dataset.tab;pane();$("#pg-card [role=tab][aria-selected=true]").focus()}
});

/* ---------- démarrage ---------- */
readURL();syncInputs();render();
/* le titre du mois reste collé juste sous la barre de filtres, quelle que soit sa hauteur */
if(window.ResizeObserver)new ResizeObserver(([e])=>$("#pg").style.setProperty("--pg-barh",Math.round(e.target.offsetHeight)+"px")).observe($(".pg-bar"));
if(S.sel)select(S.sel,{noURL:1});
else if(!narrow()){const f=filtered().find(e=>e.debut>=now&&e.statut!=="ANNULE");if(f)setTimeout(()=>select(f.id,{noURL:1}),350)}
})();
