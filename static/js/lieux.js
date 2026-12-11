/* ===== Page « Lieux » (dans Django : static/js/lieux.js) ===== */
(() => {
"use strict";
const D=JSON.parse($("#evz-data").textContent),now=new Date();
let L=D.lieux.map(l=>({...l,evs:l.evs.map(e=>({...e,date:rel(e.date)}))}));
const up=l=>l.evs.filter(e=>e.date>=now&&e.statut!=="ANNULE").sort((a,b)=>a.date-b.date);
const past=l=>l.evs.filter(e=>e.date<now).sort((a,b)=>b.date-a.date);
const ini=n=>n.replace(/^(Le|La|Les|L'|Dar|Hôtel)\s+/i,"").split(/[\s–-]+/).filter(w=>w.length>2||/^[A-Z]/.test(w)).map(w=>w[0]).join("").slice(0,2).toUpperCase();
const U0=D.urls,T=k=>id=>U0[k].replace("/0/",`/${id}/`);
const URLS=U0?{creer:U0.lieu_creer,modifier:T("lieu_modifier"),supprimer:T("lieu_supprimer"),evs:id=>`${U0.catalogue}?lieu=${id}`,nouvelEv:id=>`${U0.creer}?lieu=${id}`,ev:T("gestion")}
  :{creer:"/evenements/lieux/nouveau/",modifier:id=>`/evenements/lieux/${id}/modifier/`,supprimer:id=>`/evenements/lieux/${id}/supprimer/`,evs:id=>`/evenements/?lieu=${id}`,nouvelEv:id=>`/evenements/nouveau/?lieu=${id}`,ev:id=>`/evenements/${id}/`};
const GERER=D.peut_gerer!==false; // modifier / supprimer un lieu : administrateur
const used=l=>l.nb_evenements??l.evs.length;
const S={q:"",ville:"",sort:"ville",view:"cartes",tab:"avenir",open:null};
try{S.view=localStorage.getItem("pg-lieux-vue")||"cartes"}catch{}
{const p=new URLSearchParams(location.search);S.q=p.get("q")||"";S.ville=p.get("ville")||"";S.sort=p.get("tri")||"ville";if(p.get("vue"))S.view=p.get("vue")}
function writeURL(){const p=new URLSearchParams();if(S.q)p.set("q",S.q);if(S.ville)p.set("ville",S.ville);if(S.sort!=="ville")p.set("tri",S.sort);if(S.view!=="cartes")p.set("vue",S.view);history.replaceState(null,"",location.pathname+(p.toString()?"?"+p:""))}

/* plan stylisé : arcades, colonnes ou scène selon la taille (pas de fausse photo) */
function plan(l){const c=l.capacite,k=c>2000?"theatre":c>400?"arcades":"maison";
  const S_={theatre:`<path d="M10 120 A140 90 0 0 1 290 120" fill="none" stroke="currentColor"/><path d="M40 120 A110 70 0 0 1 260 120" fill="none" stroke="currentColor"/><path d="M70 120 A80 50 0 0 1 230 120" fill="none" stroke="currentColor"/><path d="M100 120 A50 30 0 0 1 200 120" fill="none" stroke="currentColor"/><path d="M0 128h300" stroke="currentColor"/>`,
    arcades:Array.from({length:7},(_,i)=>`<path d="M${10+i*42} 132 V70 a21 21 0 0 1 42 0 V132" fill="none" stroke="currentColor"/>`).join("")+`<path d="M0 40h300M0 46h300" stroke="currentColor"/>`,
    maison:`<path d="M60 132V60l90-40 90 40v72" fill="none" stroke="currentColor"/><path d="M120 132V90a30 30 0 0 1 60 0v42" fill="none" stroke="currentColor"/><path d="M80 80h20v20H80zM200 80h20v20h-20z" fill="none" stroke="currentColor"/><path d="M0 132h300" stroke="currentColor"/>`}[k];
  return `<div class="pg-plan"><svg viewBox="0 0 300 132" preserveAspectRatio="xMidYMax slice" aria-hidden="true">${S_}</svg><span class="pg-k pg-ville">${esc(l.ville)}</span><span class="pg-capbadge">${l.capacite.toLocaleString("fr-FR")} places</span><b aria-hidden="true">${esc(ini(l.nom))}</b></div>`}

/* ---------- carte (zone F) ----------
   Repères par ville. Dans Django : ajouter latitude/longitude au modèle Lieu (ou une table Ville) ;
   ici, une table de villes tunisiennes suffit à la démo. Le tracé du pays est schématique. */
const GEO={"tunis":[10.17,36.8],"ariana":[10.19,36.86],"carthage":[10.33,36.855],"sidi bou said":[10.35,36.87],"la marsa":[10.32,36.885],"gammarth":[10.29,36.92],"la goulette":[10.31,36.82],"ben arous":[10.22,36.75],
  "sousse":[10.64,35.83],"port el kantaoui":[10.6,35.89],"monastir":[10.83,35.77],"mahdia":[11.06,35.5],"el jem":[10.71,35.3],"sfax":[10.76,34.74],"hammamet":[10.61,36.4],"nabeul":[10.74,36.45],"kelibia":[11.1,36.85],
  "bizerte":[9.87,37.27],"tabarka":[8.76,36.95],"beja":[9.18,36.73],"jendouba":[8.78,36.5],"le kef":[8.71,36.18],"siliana":[9.37,36.08],"zaghouan":[10.14,36.4],"kairouan":[10.1,35.68],"kasserine":[8.84,35.17],
  "gafsa":[8.78,34.42],"tozeur":[8.13,33.92],"gabes":[10.1,33.88],"djerba":[10.86,33.81],"zarzis":[11.11,33.5],"medenine":[10.5,33.35]};
const geo=v=>GEO[norm(v).replace(/[-'’]/g," ").replace(/\s+/g," ").trim()];
const inGT=([x,y])=>x>=10.05&&x<=10.45&&y>=36.74&&y<=36.98; // Grand Tunis : détaillé dans l'encart
const PX=lon=>560+(lon-9.5)*72,PY=lat=>18+(37.45-lat)*86;
const poly=a=>a.map(([x,y])=>`${PX(x).toFixed(1)},${PY(y).toFixed(1)}`).join(" ");
const TN=[[8.62,36.94],[8.76,36.96],[8.9,37.0],[9.22,37.23],[9.6,37.25],[9.85,37.33],[9.87,37.28],[10.05,37.24],[10.27,37.17],[10.19,37.13],[10.25,36.98],[10.29,36.92],[10.35,36.875],[10.33,36.85],[10.31,36.815],[10.28,36.77],[10.4,36.74],[10.5,36.72],[10.85,37.0],[10.98,37.05],[11.05,37.07],[11.1,36.85],[10.95,36.6],[10.74,36.45],[10.6,36.38],[10.52,36.2],[10.55,36.06],[10.64,35.83],[10.83,35.78],[10.93,35.65],[11.06,35.5],[11.12,35.24],[11.05,35.0],[10.77,34.73],[10.4,34.55],[10.07,34.3],[10.05,34.1],[10.1,33.89],[10.45,33.65],[10.9,33.63],[11.11,33.5],[11.22,33.14],[11.56,33.17],[11.5,32.4],[10.3,31.7],[9.5,30.2],[9.05,32.1],[8.3,32.5],[7.8,33.0],[7.52,33.9],[7.75,34.2],[8.05,34.6],[8.25,35.15],[8.35,35.6],[8.28,36.45],[8.42,36.66]];
const DJ=[[10.72,33.8],[10.86,33.92],[11.05,33.84],[11.07,33.7],[10.9,33.64],[10.76,33.7]];
const NEAR=[[[1,36.8],[3.5,36.8],[5,36.7],[6.6,37.1],[7.77,36.95],[8.62,36.94],[8.42,36.66],[8.28,36.45],[8.35,35.6],[8.25,35.15],[8.05,34.6],[7.75,34.2],[7.52,33.9],[7.8,33.0],[8.3,32.5],[9.05,32.1],[9.5,30.2],[1,30.2]],
  [[11.56,33.17],[12.2,32.9],[13.2,32.9],[15,32.6],[15,30],[9.5,30.2],[10.3,31.7],[11.5,32.4]]];
let fresh=null; // ville du lieu qui vient d'être ajouté : son repère clignote
function groups(){const G={};for(const l of L){const c=geo(l.ville);if(!c)continue;const k=norm(l.ville);(G[k]=G[k]||{ville:l.ville,c,lieux:[]}).lieux.push(l)}return Object.values(G)}
function spread(M,R){for(let it=0;it<12;it++)for(const a of M)for(const b of M){if(a===b)continue;const dx=b.x-a.x,dy=b.y-a.y,d=Math.hypot(dx,dy)||.01,min=R(a)+R(b)+3;if(d<min){const k=(min-d)/2/d;a.x-=dx*k;a.y-=dy*k;b.x+=dx*k;b.y+=dy*k}}return M}
const rad=n=>6.5+Math.min(6,Math.sqrt(n)*2.4);
/* étiquettes : à droite, à gauche, au-dessus ou en dessous, la première place libre */
function place(M,W,H,fs){const hit=(a,b)=>a.x<b.x+b.w&&b.x<a.x+a.w&&a.y<b.y+b.h&&b.y<a.y+a.h,boxes=M.map(m=>({x:m.x-m.r,y:m.y-m.r,w:2*m.r,h:2*m.r}));
  for(const m of [...M].sort((a,b)=>a.y-b.y)){const w=m.label.length*fs*.6,h=fs+2,r=m.r;
    const C=[["start",r+5,fs*.36,m.x+r+5,m.y-h/2],["end",-(r+5),fs*.36,m.x-r-5-w,m.y-h/2],["middle",0,-(r+5),m.x-w/2,m.y-r-5-h],["middle",0,r+4+fs*.8,m.x-w/2,m.y+r+3]];
    let k=C.find(c=>{const b={x:c[3],y:c[4],w,h};return b.x>1&&b.x+w<W-1&&b.y>1&&b.y+h<H-1&&!boxes.some(o=>hit(o,b))})||C[0];
    m.la=k[0];m.lx=k[1];m.ly=k[2];boxes.push({x:k[3],y:k[4],w,h})}return M}
function marker(m){const n=m.lieux.length,r=m.r,on=S.ville&&m.ville===S.ville,dim=S.ville&&!on;
  return `<g class="pg-mk${on?" is-on":""}${dim?" is-dim":""}${fresh&&norm(m.ville)===norm(fresh)?" is-new":""}" transform="translate(${m.x.toFixed(1)},${m.y.toFixed(1)})" tabindex="0" role="button" data-mkville="${esc(m.ville)}" aria-pressed="${!!on}" aria-label="${esc(m.ville)} : ${nb(n,"lieu","lieux")}. Filtrer la liste">
    <circle class="halo" r="${r+6}"/><circle class="dot" r="${r}"/><text>${n}</text><text class="lbl" x="${m.lx}" y="${m.ly.toFixed(1)}" style="fill:var(--pg-ink2);text-anchor:${m.la}">${esc(m.label)}</text></g>`}
function map(){
  const G=groups(),gt=G.filter(g=>inGT(g.c)),out=G.filter(g=>!inGT(g.c));
  const gtN=gt.reduce((s,g)=>s+g.lieux.length,0),gx=PX(10.25),gy=PY(36.85);
  const all=out.map(g=>({...g,label:g.ville,r:rad(g.lieux.length),x:PX(g.c[0]),y:PY(g.c[1])}));
  const GTM=gtN?{ville:"",label:"Grand Tunis",lieux:gt.flatMap(g=>g.lieux),r:rad(gtN),x:gx,y:gy,gt:1}:null;if(GTM)all.push(GTM);
  const M=place(spread(all,m=>m.r),1000,400,11);
  const rings=[0,1,2,3,4,5,6].map(i=>`<circle cx="${PX(9.4)}" cy="${PY(35.3)}" r="${150+i*46}"/>`).join("");
  $("#pg-map").innerHTML=`<svg viewBox="0 0 1000 400" preserveAspectRatio="xMidYMid slice" role="img" aria-labelledby="pg-map-t"><title id="pg-map-t">Carte schématique des lieux par ville</title>
    <g class="sea-lines">${rings}</g>${NEAR.map(a=>`<polygon class="near" points="${poly(a)}"/>`).join("")}
    <polygon class="land" points="${poly(TN)}"/><polygon class="land" points="${poly(DJ)}"/>
    <text class="lbl is-sea" x="${PX(11.45)}" y="${PY(35.15)}">Méditerranée</text><text class="lbl is-sea" x="${PX(10.75)}" y="${PY(34.15)}" style="font-size:12px">golfe de Gabès</text>
    <text class="lbl is-sea" x="${PX(6.6)}" y="${PY(34.6)}" style="font-size:13px;letter-spacing:.3em">ALGÉRIE</text><text class="lbl is-sea" x="${PX(12.3)}" y="${PY(32.6)}" style="font-size:13px;letter-spacing:.3em">LIBYE</text>
    ${M.filter(m=>!m.gt).map(m=>marker(m)).join("")}
    ${GTM?`<g class="pg-mk${S.ville&&!gt.some(g=>g.ville===S.ville)?" is-dim":""}${fresh&&gt.some(g=>norm(g.ville)===norm(fresh))?" is-new":""}" transform="translate(${GTM.x.toFixed(1)},${GTM.y.toFixed(1)})" tabindex="0" role="button" data-mkgt aria-label="Grand Tunis : ${nb(gtN,"lieu","lieux")}, détaillés dans l'encart"><circle class="halo" r="${GTM.r+6}"/><circle class="dot" r="${GTM.r}"/><text>${gtN}</text><text class="lbl" x="${GTM.lx}" y="${GTM.ly.toFixed(1)}" style="fill:var(--pg-ink2);text-anchor:${GTM.la}">Grand Tunis</text></g>`:""}
  </svg>`;
  // encart Grand Tunis
  const IX=lon=>(lon-10.05)*550,IY=lat=>(36.985-lat)*687,ip=a=>a.map(([x,y])=>`${IX(x).toFixed(1)},${IY(y).toFixed(1)}`).join(" ");
  const IM=place(spread(gt.map(g=>({...g,label:g.ville,r:rad(g.lieux.length)-1.5,x:IX(g.c[0]),y:IY(g.c[1])})),m=>m.r),220,150,10);
  $("#pg-inset").hidden=!gt.length;
  $("#pg-inset").innerHTML=`<div class="pg-k"><span>Grand Tunis</span><span class="pg-sub" style="letter-spacing:0;text-transform:none;font-weight:600">${nb(gtN,"lieu","lieux")}</span></div>
    <svg viewBox="0 0 220 150" role="img" aria-label="Zoom sur le Grand Tunis"><rect class="water" width="220" height="150" rx="6"/>
      <polygon class="land" points="${ip([[10.05,37],[10.24,37],[10.25,36.98],[10.29,36.92],[10.33,36.89],[10.35,36.875],[10.335,36.855],[10.31,36.815],[10.28,36.77],[10.3,36.74],[10.05,36.74]])}"/>
      <ellipse class="water" cx="${IX(10.245)}" cy="${IY(36.81)}" rx="24" ry="11"/><text class="lbl" x="${IX(10.245)}" y="${IY(36.81)+3}" text-anchor="middle" style="font-style:italic;fill:var(--pg-taupe)">lac</text>
      <text class="lbl" x="208" y="58" text-anchor="end" style="font-style:italic;fill:var(--pg-taupe)">golfe</text>
      ${IM.map(m=>marker(m)).join("")}</svg>`;
  const un=L.filter(l=>!geo(l.ville));$("#pg-unplaced").hidden=!un.length;
  $("#pg-unplaced").textContent=un.length?`${nb(un.length,"lieu sans repère","lieux sans repère")} : ${[...new Set(un.map(l=>l.ville))].join(", ")}`:"";
}
function tip(el){const t=$("#pg-tip");if(!el){t.classList.remove("is-on");return}
  const v=el.dataset.mkville,ls=v?L.filter(l=>l.ville===v):groups().filter(g=>inGT(g.c)).flatMap(g=>g.lieux);
  t.innerHTML=`<b>${esc(v||"Grand Tunis")}</b><span class="pg-sub">${nb(ls.length,"lieu","lieux")} · ${ls.reduce((s,l)=>s+l.capacite,0).toLocaleString("fr-FR")} places</span><ul>${ls.map(l=>`<li>${esc(l.nom)}<span>${nb(up(l).length,"à venir","à venir")}</span></li>`).join("")}</ul>`;
  const d=$(".pg-dash").getBoundingClientRect(),r=el.querySelector(".dot").getBoundingClientRect();
  t.style.left=Math.min(d.width-140,Math.max(140,r.left-d.left+r.width/2))+"px";t.style.top=(r.top-d.top)+"px";t.classList.add("is-on")}
function head(){const villes=new Set(L.map(l=>l.ville)),u=L.reduce((s,l)=>s+up(l).length,0),big=[...L].sort((a,b)=>b.capacite-a.capacite)[0];
  $("#pg-kpis").innerHTML=`<div class="pg-k">Vue d'ensemble</div>`+[["Lieux",L.length],["Villes",villes.size],["Capacité totale",L.reduce((s,l)=>s+l.capacite,0).toLocaleString("fr-FR")],["Événements à venir",u]]
    .map(([k,v])=>`<div><small>${k}</small><b>${esc(v)}</b></div>`).join("")
    +`<div class="is-wide"><small>Le plus grand</small><b>${big?esc(big.nom):"—"}</b>${big?`<span class="pg-sub">${big.capacite.toLocaleString("fr-FR")} places · ${esc(big.ville)}</span>`:""}</div>
    <div class="pg-maplg"><span><i></i> nombre de lieux par ville</span><span class="pg-sub">· cliquez un repère pour filtrer</span></div>`;
  map();
  const counts=L.reduce((m,l)=>(m[l.ville]=(m[l.ville]||0)+1,m),{});
  $("#pg-villes").innerHTML=`<button class="pg-chip" data-ville="" aria-pressed="${!S.ville}">Toutes<em>${L.length}</em></button>`+Object.keys(counts).sort().map(v=>`<button class="pg-chip" data-ville="${esc(v)}" aria-pressed="${S.ville===v}">${esc(v)}<em>${counts[v]}</em></button>`).join("");
  $("#pg-dl").innerHTML=[...villes].map(v=>`<option value="${esc(v)}">`).join("");
  $$("[data-view]").forEach(b=>b.setAttribute("aria-pressed",b.dataset.view===S.view));$("#pg-sort").value=S.sort;$("#pg-q").value=S.q}
function list(){const q=norm(S.q),desc=S.sort.startsWith("-"),k=S.sort.replace("-","");
  const v=l=>k==="avenir"?up(l).length:k==="capacite"?l.capacite:norm(l[k]+" "+l.nom);
  return L.filter(l=>(!S.ville||l.ville===S.ville)&&(!q||norm(l.nom+" "+l.adresse+" "+l.ville).includes(q))).sort((a,b)=>{const x=v(a),y=v(b);return(x>y?1:x<y?-1:0)*(desc?-1:1)})}
function render(){head();const R=list(),box=$("#pg-list"),maxUp=Math.max(1,...L.map(l=>up(l).length));
  if(!R.length){box.innerHTML=`<div class="pg-empty"><b>Aucun lieu trouvé</b>${S.q?`Rien ne correspond à « ${esc(S.q)} ».`:""}<br><br><button class="pg-btn is-sm" data-new>Ajouter « ${esc(S.q||"un lieu")} »</button></div>`;return}
  if(S.view==="cartes")box.innerHTML=`<div class="pg-cards">${R.map((l,i)=>{const n=up(l)[0];return `<article class="pg-card" tabindex="0" data-open="${l.id}" style="animation-delay:${i*45}ms" aria-label="${esc(l.nom)}, ${esc(l.ville)}">
      ${plan(l)}<div class="pg-body"><h3>${esc(l.nom)}</h3><address>${esc(l.adresse)}, ${esc(l.ville)}</address>
      <div class="pg-use"><span><strong>${up(l).length}</strong>à venir</span><span><strong>${past(l).length}</strong>passés</span></div>
      <div class="pg-next">${n?`<span class="pg-sub">Prochain :</span><b>${esc(n.titre)}</b><span class="pg-sub" style="margin-left:auto;white-space:nowrap">${fr(n.date,{day:"numeric",month:"short"})}</span>`:`<span class="pg-sub">Aucun événement prévu.</span>`}</div></div>
      <div class="pg-foot"><a class="pg-btn is-sm" href="${URLS.nouvelEv(l.id)}" data-go>+ Événement ici</a>${GERER?`<button class="pg-btn is-sm" data-edit="${l.id}">Modifier</button>`:""}</div></article>`}).join("")}
      <button class="pg-card is-new" data-new style="animation-delay:${R.length*45}ms"><span style="font-size:28px">+</span><b>Nouveau lieu</b><span class="pg-sub">Nom, adresse, ville, capacité</span></button></div>`;
  else box.innerHTML=`<table class="pg-table"><caption class="pg-sr">Lieux</caption><thead><tr><th>${sb("nom","Lieu")}</th><th>${sb("ville","Ville")}</th><th style="text-align:right">${sb("-capacite","Capacité")}</th><th>${sb("-avenir","À venir")}</th><th>Prochain événement</th><th></th></tr></thead><tbody>
    ${R.map((l,i)=>{const n=up(l)[0],u=up(l).length;return `<tr data-open="${l.id}" tabindex="0" style="animation-delay:${i*35}ms"><td><div class="pg-name"><span class="pg-mono" aria-hidden="true">${esc(ini(l.nom))}</span><div><b>${esc(l.nom)}</b><span class="pg-sub">${esc(l.adresse)}</span></div></div></td>
      <td class="pg-hide-m">${esc(l.ville)}</td><td class="pg-num" style="text-align:right">${l.capacite.toLocaleString("fr-FR")}</td>
      <td class="pg-hide-m"><span class="pg-num">${u}</span> <span class="pg-sub">· ${past(l).length} passés</span><div class="pg-meter"><i style="width:${u*100/maxUp}%"></i></div></td>
      <td class="pg-hide-m">${n?`${esc(n.titre)}<div class="pg-sub">${fr(n.date,{weekday:"short",day:"numeric",month:"long"})}</div>`:'<span class="pg-sub">—</span>'}</td>
      <td style="text-align:right">${GERER?`<button class="pg-btn is-sm" data-edit="${l.id}">Modifier</button>`:""}</td></tr>`}).join("")}</tbody></table>`;
}
const sb=(k,lbl)=>{const base=k.replace("-",""),cur=S.sort.replace("-","");const c=cur===base?(S.sort.startsWith("-")?"desc":"asc"):"";return `<button data-sort="${k}" class="${c}">${lbl}</button>`};

/* ---------- fiche ---------- */
let lastFocus;
function openDrawer(id){lastFocus=document.activeElement;const d=$("#"+id);d.classList.add("is-open");d.setAttribute("aria-hidden","false");setTimeout(()=>$("input,button.pg-x",d)?.focus(),60)}
function closeDrawers(){$$(".pg-drawer.is-open").forEach(d=>{d.classList.remove("is-open");d.setAttribute("aria-hidden","true")});S.open=null;lastFocus?.focus()}
function fiche(id){const l=L.find(x=>x.id===id);if(!l)return;S.open=id;
  const U=up(l),P=past(l),evs=S.tab==="avenir"?U:P,nUsed=used(l);
  $("#pg-fiche-s").innerHTML=`<div class="pg-sheet-h"><div><div class="pg-k">${esc(l.ville)}</div><h2 id="pg-f-t">${esc(l.nom)}</h2><span class="pg-sub">${esc(l.adresse)}</span></div><button type="button" class="pg-x" data-closedrawer aria-label="Fermer">✕</button></div>
    <div class="pg-sheet-b">${plan(l)}
      <div class="pg-facts"><div><small>Capacité</small><b>${l.capacite.toLocaleString("fr-FR")}</b></div><div><small>À venir</small><b>${U.length}</b></div><div><small>Passés</small><b>${P.length}</b></div></div>
      <div class="pg-tabs2" role="tablist"><button role="tab" data-ftab="avenir" aria-selected="${S.tab==="avenir"}">À venir (${U.length})</button><button role="tab" data-ftab="passes" aria-selected="${S.tab==="passes"}">Passés (${P.length})</button></div>
      ${evs.length?`<ul class="pg-evs">${evs.map(e=>`<li><div class="pg-d"><b>${e.date.getDate()}</b><small>${fr(e.date,{month:"short"}).replace(".","")}</small></div><div><a href="${URLS.ev(e.id)}" data-go>${esc(e.titre)}</a><div class="pg-sub">${hh(e.date)} · ${e.inscrits} / ${e.capacite} places</div></div><span class="pg-st ${e.statut}">${LBL[e.statut]}</span></li>`).join("")}</ul>`
        :`<div class="pg-empty" style="padding:28px 0"><b>${S.tab==="avenir"?"Rien de prévu":"Aucun historique"}</b></div>`}
      ${nUsed&&GERER?`<p class="pg-help" style="margin-top:14px">Ce lieu ne peut pas être supprimé : ${nb(nUsed,"événement l'utilise","événements l'utilisent")}.</p>`:""}
    </div>
    <div class="pg-sheet-f"><a class="pg-btn is-dark" href="${URLS.nouvelEv(l.id)}" data-go>+ Créer un événement ici</a>${GERER?`<button class="pg-btn" data-edit="${l.id}">Modifier</button>`:""}
      <a class="pg-btn is-plain" href="${URLS.evs(l.id)}" data-go>Catalogue</a>${nUsed&&GERER?"":`<button class="pg-btn is-bad" data-del="${l.id}" style="margin-left:auto">Supprimer</button>`}</div>`;
  if(!$("#pg-fiche").classList.contains("is-open"))openDrawer("pg-fiche")}

/* ---------- création / modification ---------- */
let editing=null;
function edit(id){closeDrawers();editing=id?L.find(x=>x.id===id):null;const f=$("#pg-edit-f");f.reset();$$(".pg-err",f).forEach(x=>x.remove());$$("input",f).forEach(i=>i.removeAttribute("aria-invalid"));
  $("#pg-e-t").textContent=editing?`Modifier « ${editing.nom} »`:"Nouveau lieu";$("#pg-e-ok").textContent=editing?"Enregistrer":"Ajouter le lieu";
  if(editing)for(const k of["nom","adresse","ville","capacite"])f.elements[k].value=editing[k];else if(S.q)f.elements.nom.value=S.q;
  warn();openDrawer("pg-edit")}
function maxUsed(l){return Math.max(0,...up(l).map(e=>e.capacite))}
function check(d){const e={};for(const k of["nom","adresse","ville"])if(!String(d[k]||"").trim())e[k]="Champ obligatoire.";
  if(!Number.isInteger(+d.capacite)||+d.capacite<1)e.capacite="Nombre entier, au moins 1.";
  else if(editing&&+d.capacite<maxUsed(editing))e.capacite=`Un événement à venir prévoit déjà ${maxUsed(editing)} places ici.`;
  if(L.some(l=>l!==editing&&norm(l.nom)===norm(d.nom||"")&&norm(l.ville)===norm(d.ville||"")))e.nom="Ce lieu existe déjà dans cette ville.";return e}
function warn(){const f=$("#pg-edit-f"),d=Object.fromEntries(new FormData(f)),w=$("#pg-e-warn"),n=norm(d.nom||"").trim();
  // reconnaissance : même nom (ou début de nom) qu'un lieu existant → on propose de l'ouvrir plutôt que de créer un doublon
  const sim=n.length>2?L.filter(l=>l!==editing&&(norm(l.nom)===n||norm(l.nom).includes(n.slice(0,6))||n.includes(norm(l.nom).slice(0,6)))):[];
  const same=sim.find(l=>norm(l.nom)===n);
  w.innerHTML=sim.length?`<div class="pg-warnbox">${same?`<b>${esc(same.nom)}</b> existe déjà (${esc(same.ville)}, ${same.capacite.toLocaleString("fr-FR")} places).`:`Lieu proche déjà enregistré : ${sim.map(l=>`<b>${esc(l.nom)}</b> (${esc(l.ville)})`).join(", ")}. Vérifiez qu'il ne s'agit pas du même.`}<br>${sim.slice(0,2).map(l=>`<button type="button" class="pg-btn is-sm" data-seelieu="${l.id}">Ouvrir « ${esc(l.nom)} »</button>`).join(" ")}</div>`:"";
  const v=(d.ville||"").trim(),g=$("#pg-e-geo");
  g.innerHTML=v?(geo(v)?`<span class="pg-geo">✓ ${esc(v)} est sur la carte : un repère ${L.some(l=>l!==editing&&norm(l.ville)===norm(v))?"existe déjà pour cette ville":"apparaîtra"}.</span>`:`<span class="pg-geo is-off">${esc(v)} n'est pas encore sur la carte : le lieu sera ajouté sans repère.</span>`):""}
$("#pg-edit-f").addEventListener("input",warn);
$("#pg-edit-f").addEventListener("submit",async ev=>{ev.preventDefault();const f=ev.target,d=Object.fromEntries(new FormData(f)),e=check(d);
  $$(".pg-err",f).forEach(x=>x.remove());$$("input",f).forEach(i=>i.removeAttribute("aria-invalid"));
  for(const[k,m]of Object.entries(e)){const i=f.elements[k];i.setAttribute("aria-invalid","true");i.insertAdjacentHTML("afterend",`<span class="pg-err">${esc(m)}</span>`)}
  if(Object.keys(e).length)return $("[aria-invalid=true]",f).focus();
  const r=await api(editing?URLS.modifier(editing.id):URLS.creer,d);if(!r)return;if(r.erreurs){for(const[k,m]of Object.entries(r.erreurs)){const i=f.elements[k];if(i){i.setAttribute("aria-invalid","true");i.insertAdjacentHTML("afterend",`<span class="pg-err">${esc(m)}</span>`)}}return}
  const clean={nom:d.nom.trim(),adresse:d.adresse.trim(),ville:d.ville.trim(),capacite:+d.capacite};
  if(editing){Object.assign(editing,clean);toast("Lieu mis à jour.")}else{const n={id:r.id||Math.max(0,...L.map(x=>x.id))+1,...clean,evs:[],nb_evenements:0};L.push(n);fresh=n.ville;setTimeout(()=>{fresh=null},4500);
    toast(geo(n.ville)?`« ${n.nom} » ajouté : nouveau repère à ${n.ville}.`:`« ${n.nom} » ajouté (ville sans repère sur la carte).`,"",{action:"Créer un événement ici",onAction:()=>go(URLS.nouvelEv(n.id))})}
  closeDrawers();render()});
async function del(id){const l=L.find(x=>x.id===id);if(used(l))return toast("Ce lieu est utilisé par des événements.","err");
  if(!await ask("Suppression",`Supprimer « ${l.nom} » ?`,"Le lieu disparaîtra de la liste de choix des formulaires.","Supprimer",1))return;
  if(!await api(URLS.supprimer(id)))return;L=L.filter(x=>x!==l);closeDrawers();render();toast("Lieu supprimé.")}
function exportCSV(){const R=list(),rows=[["Nom","Adresse","Ville","Capacité","Événements à venir","Événements passés"],...R.map(l=>[l.nom,l.adresse,l.ville,l.capacite,up(l).length,past(l).length])];
  const a=document.createElement("a");a.href=URL.createObjectURL(new Blob(["﻿"+rows.map(r=>r.map(v=>`"${String(v).replace(/"/g,'""')}"`).join(";")).join("\r\n")],{type:"text/csv;charset=utf-8"}));a.download="lieux-evenza.csv";a.click();toast(`${nb(R.length,"lieu exporté","lieux exportés")}.`)}

/* ---------- écouteurs ---------- */
document.addEventListener("click",ev=>{const t=ev.target;
  const g=t.closest("[data-go]");if(g){ev.preventDefault();return go(g.getAttribute("href"))}
  if(t.closest("[data-closedrawer]"))return closeDrawers();
  if(t.closest("[data-new]"))return edit(null);
  const e=t.closest("[data-edit]");if(e){ev.stopPropagation();return edit(+e.dataset.edit)}
  const d=t.closest("[data-del]");if(d)return del(+d.dataset.del);
  const ft=t.closest("[data-ftab]");if(ft){S.tab=ft.dataset.ftab;return fiche(S.open)}
  const sl=t.closest("[data-seelieu]");if(sl){closeDrawers();return fiche(+sl.dataset.seelieu)}
  const o=t.closest("[data-open]");if(o)return fiche(+o.dataset.open);
  const mk=t.closest("[data-mkville]");if(mk){S.ville=S.ville===mk.dataset.mkville?"":mk.dataset.mkville;writeURL();tip(null);return render()}
  if(t.closest("[data-mkgt]"))return tip(t.closest("[data-mkgt]"));
  const v=t.closest("[data-ville]");if(v){S.ville=v.dataset.ville;writeURL();return render()}
  const vw=t.closest("[data-view]");if(vw){S.view=vw.dataset.view;try{localStorage.setItem("pg-lieux-vue",S.view)}catch{}writeURL();return render()}
  const s=t.closest("[data-sort]");if(s){const k=s.dataset.sort,b=k.replace("-","");S.sort=S.sort===k?(k.startsWith("-")?b:"-"+b):k;writeURL();return render()}
  if(t.closest("[data-export]"))return exportCSV();
});
let qt;$("#pg-q").addEventListener("input",e=>{clearTimeout(qt);qt=setTimeout(()=>{S.q=e.target.value;writeURL();render()},140)});
$("#pg-sort").addEventListener("change",e=>{S.sort=e.target.value;writeURL();render()});
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&$(".pg-drawer.is-open")){closeDrawers();return}
  if(/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName))return;
  if(e.key==="/"){e.preventDefault();$("#pg-q").focus()}
  if(e.key==="n"){e.preventDefault();edit(null)}
  if(e.key==="Enter"&&document.activeElement.dataset.open)fiche(+document.activeElement.dataset.open);
  if((e.key==="Enter"||e.key===" ")&&document.activeElement.closest?.(".pg-mk")){e.preventDefault();document.activeElement.dispatchEvent(new MouseEvent("click",{bubbles:true}))}});
$(".pg-dash").addEventListener("mouseover",e=>tip(e.target.closest(".pg-mk")));
$(".pg-dash").addEventListener("mouseleave",()=>tip(null));
$(".pg-dash").addEventListener("focusin",e=>tip(e.target.closest(".pg-mk")));
$(".pg-dash").addEventListener("focusout",()=>tip(null));
render();
})();
