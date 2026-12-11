/* ===== Page « Nouvel événement » (dans Django : static/js/evenement-form.js) ===== */
(() => {
"use strict";
const D=JSON.parse($("#evz-data").textContent);
const F=$("#pg-form"),KEY=D.cle||"evz-nouvel-evenement";
let LIEUX=D.lieux.slice(),dirty=false,fileURL=D.affiche_actuelle||null;

/* ---------- rendu des choix ---------- */
$("#pg-cats").innerHTML=D.categories.map(c=>`<label class="pg-cat"><input type="radio" name="categorie" value="${c.id}" required ${D.valeurs&&String(D.valeurs.categorie)===String(c.id)?"checked":""}><img src="${esc(c.image)}" alt="" loading="lazy"><span>${esc(c.nom)}</span></label>`).join("");
function venues(){const q=norm($("#pg-vq").value),cur=F.elements.lieu?.value||(D.valeurs&&D.valeurs.lieu)||"";
  const L=LIEUX.filter(l=>!q||norm(l.nom+" "+l.ville+" "+l.adresse).includes(q));
  $("#pg-venues").innerHTML=L.map(l=>`<label class="pg-venue"><input type="radio" name="lieu" value="${l.id}" ${String(cur)===String(l.id)?"checked":""} required><b>${esc(l.nom)}</b><small>${esc(l.adresse)}, ${esc(l.ville)}</small><em>${l.capacite.toLocaleString("fr-FR")} places</em></label>`).join("")
    +`<button type="button" class="pg-venue is-new" data-newlieu>+ Nouveau lieu</button>`;
  $("#pg-villes").innerHTML=[...new Set(LIEUX.map(l=>l.ville))].map(v=>`<option value="${esc(v)}">`).join("")}
venues();
const val=n=>{const el=F.elements[n];return el?(el.value??""):""};
const lieu=()=>LIEUX.find(l=>String(l.id)===val("lieu"));
const cat=()=>D.categories.find(c=>String(c.id)===val("categorie"));
/* types de billets saisis (ou déjà enregistrés) : l'early-bird ne s'applique qu'au prix de base */
const MSG_EB_TYPES="Avec des types de billets, chaque type garde son prix : l'early-bird ne s'applique qu'au prix de base.";
const aDesTypes=()=>$$("[data-tk=nom]").some(i=>i.value.trim())||!!D.types_existants;

/* ---------- validation : mêmes règles qu'EvenementForm + Evenement.clean ---------- */
function errors(){
  const e={},t=val("titre").trim(),d=val("description").trim(),db=val("date_debut"),df=val("date_fin"),cap=val("capacite"),px=val("prix"),l=lieu();
  if(!t)e.titre="Donnez un titre à l'événement.";
  if(!val("categorie"))e.categorie="Choisissez une catégorie.";
  if(!d)e.description="La description est obligatoire.";
  if(!db)e.date_debut="Indiquez la date de début.";else if(db!==F.elements.date_debut.defaultValue&&new Date(db)<new Date())e.date_debut="La date de début ne peut pas être dans le passé.";
  if(!df)e.date_fin="Indiquez la date de fin.";else if(db&&new Date(df)<=new Date(db))e.date_fin="La date de fin doit être après la date de début.";
  if(!l)e.lieu="Choisissez un lieu.";
  if(cap===""||!Number.isInteger(+cap)||+cap<1)e.capacite="Indiquez un nombre de places (au moins 1).";
  else if(l&&+cap>l.capacite)e.capacite=`Le lieu accepte au maximum ${l.capacite.toLocaleString("fr-FR")} personnes.`;
  if(px===""||isNaN(+px)||+px<0)e.prix="Indiquez un prix (0 pour une entrée gratuite).";
  if($("#pg-eb").checked){const pe=val("prix_early"),dj=val("early_jusqu_au");
    if(pe===""||isNaN(+pe)||+pe<0)e.prix_early="Indiquez le prix early-bird.";else if(px!==""&&+pe>=+px)e.prix_early="Il doit être inférieur au prix de base.";else if(aDesTypes())e.prix_early=MSG_EB_TYPES;
    if(!dj)e.early_jusqu_au="Indiquez jusqu'à quand.";else if(new Date(dj+"T23:59")<new Date())e.early_jusqu_au="Cette date est déjà passée.";else if(db&&new Date(dj+"T23:59")>=new Date(db))e.early_jusqu_au="Il doit finir avant le début de l'événement."}
  const f=$("#affiche").files[0];if(f){if(!/^image\/(jpeg|png|webp)$/.test(f.type))e.affiche="Format accepté : JPG, PNG ou WebP.";else if(f.size>5*1024*1024)e.affiche="L'image dépasse 5 Mo.";}
  if(val("ouverture")==="date"){const v=val("ventes_debut");if(!v)e.ventes_debut="Indiquez la date d'ouverture.";else if(new Date(v)<new Date())e.ventes_debut="Cette date est déjà passée.";else if(db&&new Date(v)>=new Date(db))e.ventes_debut="Les ventes doivent ouvrir avant le début de l'événement."}
  const seen=new Set();$$(".pg-pc").forEach((r,i)=>{const c=$("[data-pc=code]",r).value.trim().toUpperCase(),v=$("[data-pc=val]",r).value,t=$("[data-pc=type]",r).value,l=$("[data-pc=limite]",r).value;
    if(!/^[A-Z0-9-]{3,20}$/.test(c))e["pc"+i+"code"]="3 à 20 lettres, chiffres ou tirets.";else if(seen.has(c))e["pc"+i+"code"]="Code déjà utilisé plus haut.";seen.add(c);
    if(v===""||+v<=0)e["pc"+i+"val"]="Réduction > 0.";else if(t==="%"&&+v>100)e["pc"+i+"val"]="100 % au plus.";else if(t==="DT"&&px!==""&&+v>=+px&&+px>0)e["pc"+i+"val"]="Inférieure au prix.";
    if(l!==""&&(+l<1||!Number.isInteger(+l)))e["pc"+i+"limite"]="Entier ≥ 1.";});
  $$(".pg-tk:not(.pg-pc)").forEach((r,i)=>{const n=$("[data-tk=nom]",r).value.trim(),p=$("[data-tk=prix]",r).value,q=$("[data-tk=quota]",r).value;
    if(!n)e["tk"+i+"nom"]="Nom requis.";if(p===""||+p<0)e["tk"+i+"prix"]="Prix ≥ 0.";if(q!==""&&(+q<1||!Number.isInteger(+q)))e["tk"+i+"quota"]="Entier ≥ 1.";});
  return e;
}
const FIELD_STEP={titre:"s1",categorie:"s1",description:"s1",date_debut:"s2",date_fin:"s2",lieu:"s3",capacite:"s4",prix:"s4",prix_early:"s4",early_jusqu_au:"s4",ventes_debut:"s6",affiche:"s7"};
let touched=new Set(),submitted=!!document.querySelector(".pg-err[data-server]");
function showErrors(all){
  const e=errors();
  $$(".pg-err[data-for]").forEach(x=>x.remove());$$("[aria-invalid]",F).forEach(x=>x.removeAttribute("aria-invalid"));
  for(const[k,m]of Object.entries(e)){if(!all&&!touched.has(k.replace(/^(tk|pc)\d+\w*$/,"$1")))continue;
    let anchor;if(k.startsWith("tk")){const[,i,f]=k.match(/^tk(\d+)(\w+)$/);anchor=$$(".pg-tk:not(.pg-pc)")[i]?.querySelector(`[data-tk=${f}]`)}else if(/^pc\d/.test(k)){const[,i,f]=k.match(/^pc(\d+)(\w+)$/);anchor=$$(".pg-pc")[i]?.querySelector(`[data-pc=${f}]`);if(f==="val")anchor=anchor?.closest(".pg-pcv")}else if(k==="categorie")anchor=$("#pg-cats");else if(k==="lieu")anchor=$("#pg-venues");else if(k==="affiche")anchor=$("#pg-drop");else anchor=F.elements[k];
    if(!anchor)continue;const host=anchor.parentElement&&anchor.parentElement.matches('.pg-cap,.pg-money')?anchor.closest('.pg-cap,.pg-money'):null;if(anchor.setAttribute&&anchor.tagName!=="DIV"&&anchor.tagName!=="LABEL")anchor.setAttribute("aria-invalid","true");
    const id="err-"+k;(host||anchor).insertAdjacentHTML("afterend",`<span class="pg-err" data-for="${k}" id="${id}">${esc(m)}</span>`);if(anchor.setAttribute)anchor.setAttribute("aria-describedby",id)}
  return e;
}

/* ---------- aperçu, durée, progression ---------- */
function preview(){
  const t=val("titre").trim(),c=cat(),l=lieu(),db=val("date_debut"),df=val("date_fin"),f=$("#affiche").files[0];
  $("#pv-titre").textContent=t||"Titre de l'événement";$("#pv-titre").classList.toggle("is-empty",!t);
  $("#pv-cat").textContent=c?c.nom:"Catégorie";
  $("#pv-when").textContent=db?`${fr(new Date(db),{weekday:"long",day:"numeric",month:"long"})} · ${hh(new Date(db))}`:"Date à choisir";
  $("#pv-where").textContent=l?`${l.nom}, ${l.ville}`:"Lieu à choisir";
  const src=fileURL||(c?c.image:D.categories[3].image);if($("#pv-img").src!==src){$("#pv-img").src=src;$("#pv-vimg").src=src}$("#pv-imgnote").hidden=!!fileURL;
  // couleur d'accent, accès, prix : la vignette et l'invitation suivent la saisie
  const acc=val("couleur")==="autre"?$("#pg-col").value:(val("couleur")||"#B8996F");$(".pg-aside").style.setProperty("--acc",acc);
  const hex=acc.replace("#",""),lum=[0,2,4].map(i=>parseInt(hex.substr(i,2),16)/255).map(v=>v<=.03928?v/12.92:((v+.055)/1.055)**2.4).reduce((s,v,i)=>s+v*[.2126,.7152,.0722][i],0);
  $("#pg-col-help").textContent=lum>.4?"Couleur claire : sur fond blanc, le texte de cette couleur sera peu lisible.":"Titres, filets et bandeau de la vignette prennent cette couleur.";
  const inv=val("acces")==="invitation",age=val("age_min");
  $("#pg-age-help").textContent=age?`La date de naissance sera demandée et contrôlée à la réservation (${age} ans minimum).`:"Aucune vérification d'âge.";
  const vd=val("ventes_debut"),tags=[inv?"Sur invitation":"",age?`${age} ans et +`:"",val("ouverture")==="date"&&vd?`Ventes le ${fr(new Date(vd),{day:"numeric",month:"short"})}`:"",$("[name=sans_compte]").checked?"Sans compte":""].filter(Boolean);
  $("#pv-meta").innerHTML=tags.map(x=>`<span class="pg-pvtag">${esc(x)}</span>`).join("");
  $("#pv-vtags").innerHTML=`<span class="is-new">Nouveau</span>`+tags.map(x=>`<span class="is-glass">${esc(x)}</span>`).join("");
  const base=val("prix"),tkp=$$("[data-tk=prix]").map(i=>i.value).filter(v=>v!=="").map(Number),cand=[...(base!==""?[+base]:[]),...tkp],dt=money=>`${(+money).toLocaleString("fr-FR")} DT`;
  const eb=$("#pg-eb").checked&&val("prix_early")!==""&&base!==""&&+val("prix_early")<+base,dj=val("early_jusqu_au");
  const price=!cand.length?"Prix à définir":cand.every(v=>v===0)?"<b>Entrée gratuite</b>":eb?`dès <b>${dt(val("prix_early"))}</b><s>${dt(base)}</s>${dj?` · jusqu'au ${fr(new Date(dj+"T12:00"),{day:"numeric",month:"short"})}`:""}`:`dès <b>${dt(Math.min(...cand.filter(v=>v>0)))}</b>`;
  $("#pv-price").innerHTML=price;$("#pv-vprice").innerHTML=price;
  $("#pv-vtitre").textContent=t||"Titre de l'événement";$("#pv-vtitre").classList.toggle("is-empty",!t);
  $("#pv-vdate").textContent=db?`${fr(new Date(db),{weekday:"short",day:"numeric",month:"short"}).replace(/\./g,"")} · ${hh(new Date(db))}`:"Date à choisir";
  $("#pv-vwhere").textContent=l?`${l.nom}, ${l.ville}`:"Lieu à choisir";$("#pv-vcat").textContent=c?c.nom:"Catégorie";
  $("#c-titre").textContent=`${t.length} / 150`;const dl=val("description").trim().length;$("#c-desc").textContent=nb(dl,"caractère","caractères");
  // durée
  if(db&&df&&new Date(df)>new Date(db)){const m=Math.round((new Date(df)-new Date(db))/6e4),h=Math.floor(m/60),mm=m%60,days=Math.floor(h/24);
    $("#pg-dur").textContent=`Durée : ${days?nb(days,"jour","jours")+" ":""}${h%24?h%24+" h":""}${mm?" "+String(mm).padStart(2,"0")+" min":""}`.replace(/\s+$/,"")}else $("#pg-dur").textContent="";
  // capacité liée au lieu
  const max=l?l.capacite:1000;$("#pg-caprange").max=max;$("#pg-gmax").textContent=l?max.toLocaleString("fr-FR"):"—";
  $("#pg-capmax").textContent=l?`max. ${max.toLocaleString("fr-FR")} (${l.nom})`:"";
  // types de billets : quotas comparés à la capacité
  // ventes : ouverture, codes, options
  const ouv=val("ouverture")==="date";$("#pg-ouv-f").hidden=!ouv;$("#pg-ouv-help").hidden=!ouv||!$("#file_attente").checked;$("#pg-pc-h").hidden=!$$(".pg-pc").length;
  const paid=+val("prix")>0||$$("[data-tk=prix]").some(i=>+i.value>0),sc=$("#sans_compte");sc.disabled=paid;if(paid)sc.checked=false;
  $("#pg-sc-help").textContent=paid?"Réservé aux événements gratuits : un paiement demande un compte.":"Réserver sans créer de compte. Pour les événements gratuits.";
  const q=$$("[data-tk=quota]").map(i=>+i.value||0).reduce((a,b)=>a+b,0),cap=+val("capacite")||0,note=$("#pg-tk-note");
  $("#pg-tk-h").hidden=!$$(".pg-tk:not(.pg-pc)").length;
  $("#pg-eb-types").hidden=!aDesTypes();
  if(q&&cap&&q>cap){note.hidden=false;note.className="pg-note is-warn";note.textContent=`Les quotas additionnés (${q}) dépassent la capacité (${cap}) : la capacité restera la limite.`}
  else if(q&&cap){note.hidden=false;note.className="pg-note";note.textContent=`${q} places réparties entre les types de billets sur ${cap}.`}else note.hidden=true;
  // progression et liste à compléter
  const e=errors(),items=[["Titre","titre","s1"],["Catégorie","categorie","s1"],["Description","description","s1"],["Dates","date_debut|date_fin","s2"],["Lieu","lieu","s3"],["Capacité","capacite","s4"],["Prix","prix|prix_early|early_jusqu_au","s4"],["Affiche","affiche","s7",1]];
  const ok=it=>it[3]?!!fileURL:!it[1].split("|").some(k=>e[k]);
  const req=items.filter(i=>!i[3]),done=req.filter(ok).length,p=Math.round(done*100/req.length);
  $("#pg-check").innerHTML=items.map(it=>`<li class="${ok(it)?"is-ok":""} ${it[3]?"is-opt":""}" data-jump="${it[2]}">${it[0]}</li>`).join("");
  $("#pg-ring").style.setProperty("--p",p);$("#pg-ringv").textContent=p+" %";
  const left=req.length-done;$("#pg-left").textContent=left?`${nb(left,"élément manque","éléments manquent")} avant de pouvoir créer le brouillon.`:"Tout est prêt.";
  for(const s of ["s1","s2","s3","s4","s5","s6","s7"]){const a=$(`[data-step=${s}]`),keys=Object.entries(FIELD_STEP).filter(([,v])=>v===s).map(([k])=>k);
    const bad=keys.some(k=>e[k]),filled=s==="s7"?!!fileURL:s==="s6"?!bad&&(touched.has("ouverture")||touched.has("pc")||touched.has("opts")):s==="s5"?touched.has("acces")||touched.has("age_min")||!!val("age_min")||val("acces")==="invitation":!bad;a.classList.toggle("is-done",filled);a.classList.toggle("is-error",submitted&&bad)}
}

/* ---------- sauvegarde locale (le fichier image n'est pas gardé) ---------- */
const FIELDS=["titre","description","categorie","lieu","date_debut","date_fin","capacite","prix","prix_early","early_jusqu_au","acces","age_min","couleur","couleur_perso","ouverture","ventes_debut","groupe_max"];
function snapshot(){return {at:Date.now(),v:Object.fromEntries(FIELDS.map(k=>[k,val(k)])),pc:$$(".pg-pc").map(r=>({code:$("[data-pc=code]",r).value,val:$("[data-pc=val]",r).value,type:$("[data-pc=type]",r).value,limite:$("[data-pc=limite]",r).value})),tk:$$(".pg-tk:not(.pg-pc)").map(r=>({nom:$("[data-tk=nom]",r).value,prix:$("[data-tk=prix]",r).value,quota:$("[data-tk=quota]",r).value}))}}
let st;function autosave(){dirty=true;clearTimeout(st);st=setTimeout(()=>{try{localStorage.setItem(KEY,JSON.stringify(snapshot()));$("#pg-saved").hidden=false;$("#pg-saved").textContent=`Saisie gardée sur cet appareil à ${hh(new Date())}`}catch{}},600)}
function restore(s){for(const[k,v]of Object.entries(s.v)){const el=F.elements[k];if(!el)continue;if(el instanceof RadioNodeList||el.length&&el[0]?.type==="radio"){[...el].forEach(r=>r.checked=String(r.value)===String(v))}else el.value=v}
  $("#pg-tickets").innerHTML="";(s.tk||[]).forEach(t=>addTicket(t));$("#pg-promos").innerHTML="";(s.pc||[]).forEach(p=>addPromo(p));$("#pg-free").checked=val("prix")==="0";$("#pg-eb").checked=!!val("prix_early");ebSync();syncCap();preview()}
try{const s=D.pas_de_reprise?null:JSON.parse(localStorage.getItem(KEY)||"null");if(s&&Object.values(s.v).some(Boolean)){$("#pg-restore").hidden=false;$("#pg-restore-t").textContent=`Une saisie non terminée du ${fr(new Date(s.at),{day:"numeric",month:"long"})} à ${hh(new Date(s.at))} a été retrouvée.`;
  $("[data-restore]").onclick=()=>{restore(s);$("#pg-restore").hidden=true;toast("Saisie reprise.")};$("[data-discard]").onclick=()=>{localStorage.removeItem(KEY);$("#pg-restore").hidden=true}}}catch{}
addEventListener("beforeunload",e=>{if(dirty&&!sent){e.preventDefault();e.returnValue=""}});

/* ---------- types de billets ---------- */
function addTicket(t={}){const r=document.createElement("div");r.className="pg-tk";
  r.innerHTML=`<input data-tk="nom" name="tk_nom" placeholder="Standard, VIP…" maxlength="60" value="${esc(t.nom||"")}" aria-label="Nom du billet"><input data-tk="prix" name="tk_prix" type="number" min="0" step="0.5" value="${esc(t.prix??"")}" aria-label="Prix"><input data-tk="quota" name="tk_quota" type="number" min="1" placeholder="illimité" value="${esc(t.quota||"")}" aria-label="Quota"><button type="button" class="pg-rm" data-rmticket aria-label="Retirer ce type de billet">✕</button>`;
  $("#pg-tickets").append(r);return r}

/* ---------- early-bird : pas de tarif réduit sur une entrée gratuite ---------- */
function ebSync(){const free=val("prix")==="0",b=$("#pg-eb");b.disabled=free;if(free)b.checked=false;$("#pg-eb-f").hidden=!b.checked;
  $("#pg-eb-help").textContent=free?"Sans objet pour une entrée gratuite.":"L'ancien prix reste affiché, barré, pour montrer l'économie. Le prix passe tout seul au tarif normal le lendemain."}
/* ---------- codes promo (dans Django : modèle CodePromo lié à l'événement) ---------- */
function addPromo(p={}){const r=document.createElement("div");r.className="pg-tk pg-pc";
  r.innerHTML=`<div class="pg-cell"><input data-pc="code" name="pc_code" placeholder="EVENZA10" maxlength="20" value="${esc(p.code||"")}" aria-label="Code promo"></div><div class="pg-cell"><div class="pg-pcv"><input data-pc="val" name="pc_val" type="number" min="1" step="1" value="${esc(p.val||"")}" placeholder="10" aria-label="Réduction"><select data-pc="type" name="pc_type" aria-label="Type de réduction"><option value="%" ${p.type==="DT"?"":"selected"}>%</option><option value="DT" ${p.type==="DT"?"selected":""}>DT</option></select></div></div><div class="pg-cell"><input data-pc="limite" name="pc_limite" type="number" min="1" placeholder="illimité" value="${esc(p.limite||"")}" aria-label="Utilisations maximum"></div><button type="button" class="pg-rm" data-rmpromo aria-label="Retirer ce code">✕</button>`;
  $("#pg-promos").append(r);return r}
/* ---------- capacité : champ + curseur liés ---------- */
function syncCap(fromRange){const n=$("#capacite"),r=$("#pg-caprange");if(fromRange)n.value=r.value;else r.value=n.value||1}

/* ---------- affiche ---------- */
function setFile(f){
  if(fileURL)URL.revokeObjectURL(fileURL);fileURL=null;const drop=$("#pg-drop");drop.classList.remove("has-img");$("#pg-drop-img")?.remove();$(".pg-drop-acts",drop)?.remove();$("#pg-drop-empty").hidden=false;
  if(f&&/^image\/(jpeg|png|webp)$/.test(f.type)&&f.size<=5*1024*1024){fileURL=URL.createObjectURL(f);drop.classList.add("has-img");$("#pg-drop-empty").hidden=true;
    drop.insertAdjacentHTML("beforeend",`<img id="pg-drop-img" src="${fileURL}" alt="Aperçu de l'affiche"><div class="pg-drop-acts"><span class="pg-btn is-sm" style="pointer-events:none">Changer</span><button type="button" class="pg-btn is-sm" data-rmfile>Retirer</button></div>`)}
  touched.add("affiche");showErrors(submitted);preview()}

/* ---------- événements ---------- */
F.addEventListener("input",e=>{const n=e.target.dataset.pc?"pc":(e.target.name||(e.target.dataset.tk?"tk":""));if(n)touched.add(n);if(["billet_cadeau","amis","sans_compte","badge","groupe_max","file_attente"].includes(e.target.name))touched.add("opts");
  if(e.target.dataset.pc==="code"){const p=e.target.selectionStart;e.target.value=e.target.value.toUpperCase().replace(/\s/g,"");e.target.setSelectionRange(p,p)}
  if(e.target.id==="capacite")syncCap();if(e.target.id==="prix"){$("#pg-free").checked=e.target.value==="0";ebSync()}
  if(e.target.id==="pg-eb"){ebSync();if(e.target.checked)setTimeout(()=>$("#prix_early").focus(),30)}
  if(e.target.id==="pg-col")F.querySelector('input[name=couleur][value=autre]').checked=true;
  if(e.target.name==="lieu"){const l=lieu();if(l&&+val("capacite")>l.capacite){$("#capacite").value=l.capacite;syncCap();toast(`Capacité ramenée à ${l.capacite} (maximum du lieu).`)}if(!val("capacite")&&l){$("#capacite").value=l.capacite;syncCap()}}
  if(e.target.name==="date_debut"&&!val("date_fin")&&val("date_debut")){const d=new Date(val("date_debut"));d.setHours(d.getHours()+4);F.elements.date_fin.value=new Date(d-d.getTimezoneOffset()*6e4).toISOString().slice(0,16);}
  showErrors(submitted);preview();autosave()});
F.addEventListener("change",e=>{if(e.target.id==="affiche")setFile(e.target.files[0]);if(e.target.type==="radio"){touched.add(e.target.name);showErrors(submitted);preview();autosave()}});
F.addEventListener("focusout",e=>{const n=e.target.name;if(n){touched.add(n);showErrors(submitted)}});
$("#pg-caprange").addEventListener("input",()=>{syncCap(true);touched.add("capacite");showErrors(submitted);preview();autosave()});
$("#pg-free").addEventListener("change",e=>{$("#prix").value=e.target.checked?"0":"";$("#prix").readOnly=e.target.checked;touched.add("prix");ebSync();showErrors(submitted);preview();autosave()});
$("#pg-vq").addEventListener("input",venues);
const drop=$("#pg-drop");["dragenter","dragover"].forEach(t=>drop.addEventListener(t,e=>{e.preventDefault();drop.classList.add("is-over")}));
["dragleave","drop"].forEach(t=>drop.addEventListener(t,e=>{e.preventDefault();drop.classList.remove("is-over")}));
drop.addEventListener("drop",e=>{const f=e.dataTransfer.files[0];if(!f)return;const dt=new DataTransfer();dt.items.add(f);$("#affiche").files=dt.files;setFile(f)});
document.addEventListener("click",ev=>{const t=ev.target;
  const g=t.closest("[data-go]");if(g){ev.preventDefault();return go(g.getAttribute("href"))}
  const p=t.closest("[data-preset]");if(p){const[a,b]=p.dataset.preset.split(",").map(Number),base=val("date_debut")?new Date(val("date_debut")):(()=>{const d=new Date();d.setDate(d.getDate()+14);return d})();
    const s=new Date(base);s.setHours(a,0,0,0);const e=new Date(base);e.setHours(b,0,0,0);const iso=d=>new Date(d-d.getTimezoneOffset()*6e4).toISOString().slice(0,16);
    F.elements.date_debut.value=iso(s);F.elements.date_fin.value=iso(e);touched.add("date_debut");touched.add("date_fin");showErrors(submitted);preview();autosave();return}
  if(t.closest("[data-addpromo]")){const r=addPromo();$("input",r).focus();touched.add("opts");preview();autosave();return}
  const rp=t.closest("[data-rmpromo]");if(rp){rp.closest(".pg-pc").remove();showErrors(submitted);preview();autosave();return}
  if(t.closest("[data-addticket]")){const r=addTicket();$("input",r).focus();preview();autosave();return}
  const rm=t.closest("[data-rmticket]");if(rm){rm.closest(".pg-tk").remove();showErrors(submitted);preview();autosave();return}
  if(t.closest("[data-rmfile]")){ev.preventDefault();$("#affiche").value="";const c=F.elements["affiche-clear"];if(c)c.checked=true;setFile(null);return}
  const j=t.closest("[data-jump]");if(j){const s=$("#"+j.dataset.jump);s.scrollIntoView({behavior:reduce?"auto":"smooth"});setTimeout(()=>$("input:not([type=hidden]),textarea",s)?.focus({preventScroll:true}),reduce?0:450);return}
  if(t.closest("[data-newlieu]")){openLieu();return}
  const pv=t.closest("[data-pv]");if(pv){const v=pv.dataset.pv==="vit";$$("[data-pv]").forEach(b=>b.setAttribute("aria-pressed",b===pv));$("#pv-vit").hidden=!v;$("#pv-inv").hidden=v;try{localStorage.setItem("evz-apercu",pv.dataset.pv)}catch{}return}
  const ul=t.closest("[data-uselieu]");if(ul){const r=$(`input[name=lieu][value="${CSS.escape(ul.dataset.uselieu)}"]`);if(!r){$("#pg-vq").value="";venues()}
    const r2=$(`input[name=lieu][value="${CSS.escape(ul.dataset.uselieu)}"]`);r2.checked=true;touched.add("lieu");const l=lieu();if(l&&(!val("capacite")||+val("capacite")>l.capacite)){$("#capacite").value=l.capacite;syncCap()}
    $("#pg-lieu-form").reset();$("#pg-lieu-match").innerHTML="";closeLieu();r2.closest(".pg-venue").scrollIntoView({block:"nearest",behavior:reduce?"auto":"smooth"});showErrors(submitted);preview();autosave();
    toast(`Lieu existant réutilisé : « ${l.nom} ». Aucun doublon créé.`);return}
  if(t.closest("[data-closedrawer]")){closeLieu();return}
});
/* étape courante dans la barre des étapes */
const io=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting)$$(".pg-steps a").forEach(a=>a.classList.toggle("is-here",a.dataset.step===e.target.id))}),{rootMargin:"-40% 0px -55% 0px"});
$$(".pg-sec").forEach(s=>io.observe(s));

/* ---------- nouveau lieu dans un tiroir ---------- */
/* reconnaissance : le nom saisi ressemble à un lieu déjà enregistré → on propose de le réutiliser */
$("#pg-lieu-form").addEventListener("input",()=>{const f=$("#pg-lieu-form"),n=norm(f.elements.nom.value).trim(),v=norm(f.elements.ville.value).trim();
  const M=n.length<3?[]:LIEUX.filter(l=>{const ln=norm(l.nom);return ln===n||ln.startsWith(n)||n.startsWith(ln)||(n.length>5&&ln.includes(n))}).sort((a,b)=>(norm(b.ville)===v)-(norm(a.ville)===v)).slice(0,3);
  $("#pg-lieu-match").innerHTML=M.length?`<span>${M.some(l=>norm(l.nom)===n&&(!v||norm(l.ville)===v))?"Ce lieu existe déjà :":"Lieu déjà enregistré qui pourrait correspondre :"}</span><div>${M.map(l=>`<button type="button" class="pg-btn is-sm" data-uselieu="${l.id}">Utiliser « ${esc(l.nom)} » (${esc(l.ville)})</button>`).join("")}</div>`:""});
let lastFocus;function openLieu(){lastFocus=document.activeElement;$("#pg-lieu").classList.add("is-open");$("#pg-lieu").setAttribute("aria-hidden","false");setTimeout(()=>$("#l-nom").focus(),60)}
function closeLieu(){$("#pg-lieu").classList.remove("is-open");$("#pg-lieu").setAttribute("aria-hidden","true");lastFocus?.focus()}
$("#pg-lieu-form").addEventListener("submit",async ev=>{ev.preventDefault();const f=ev.target,d=Object.fromEntries(new FormData(f)),err={};
  for(const k of["nom","adresse","ville"])if(!String(d[k]).trim())err[k]="Champ obligatoire.";if(!(+d.capacite>=1)||!Number.isInteger(+d.capacite))err.capacite="Entier ≥ 1.";
  if(LIEUX.some(l=>norm(l.nom)===norm(d.nom)&&norm(l.ville)===norm(d.ville)))err.nom="Ce lieu existe déjà dans cette ville.";
  $$(".pg-err",f).forEach(x=>x.remove());$$("input",f).forEach(i=>i.removeAttribute("aria-invalid"));
  for(const[k,m]of Object.entries(err)){const i=f.elements[k];i.setAttribute("aria-invalid","true");i.insertAdjacentHTML("afterend",`<span class="pg-err">${esc(m)}</span>`)}
  if(Object.keys(err).length)return $("[aria-invalid=true]",f).focus();
  const r=await api((D.urls&&D.urls.lieu_creer)||"/evenements/lieux/nouveau/",d);if(!r)return;if(r.erreurs){for(const[k,m]of Object.entries(r.erreurs)){const i=f.elements[k];if(i){i.setAttribute("aria-invalid","true");i.insertAdjacentHTML("afterend",`<span class="pg-err">${esc(m)}</span>`)}}return}
  const l={id:r.id,nom:d.nom.trim(),adresse:d.adresse.trim(),ville:d.ville.trim(),capacite:+d.capacite};LIEUX.push(l);venues();
  $(`input[name=lieu][value="${l.id}"]`).checked=true;touched.add("lieu");f.reset();closeLieu();showErrors(submitted);preview();autosave();toast(`Lieu « ${l.nom} » ajouté et sélectionné.`)});

/* ---------- envoi ---------- */
let sent=false;
F.addEventListener("submit",async ev=>{ev.preventDefault();submitted=true;const e=showErrors(true);preview();
  const first=Object.keys(e)[0];
  if(first){const s=$("#"+(FIELD_STEP[first]||"s4"));s.scrollIntoView({behavior:reduce?"auto":"smooth",block:"start"});
    setTimeout(()=>{const el=F.elements[first];(el&&el.focus?el:$("input,textarea",s))?.focus({preventScroll:true})},reduce?0:450);
    return toast(`${nb(Object.keys(e).length,"point à corriger","points à corriger")}.`,"err")}
  const btn=ev.submitter||$("#pg-go"),label=btn.innerHTML;btn.disabled=true;btn.textContent="Création…";
  if(!DEMO){sent=true;try{localStorage.removeItem(KEY)}catch{}if(btn.value==="autre")F.insertAdjacentHTML("beforeend",'<input type="hidden" name="_ensuite" value="autre">');return F.submit()} // envoi normal : Django renvoie le formulaire avec ses erreurs si besoin
  await wait(500);sent=true;dirty=false;try{localStorage.removeItem(KEY)}catch{}btn.disabled=false;btn.innerHTML=label;
  if(btn.value==="autre"){F.reset();ebSync();$("#pg-tickets").innerHTML="";$("#pg-promos").innerHTML="";setFile(null);touched.clear();submitted=false;preview();window.scrollTo({top:0,behavior:reduce?"auto":"smooth"});toast("Brouillon créé. Formulaire vidé pour le suivant.")}
  else toast("Brouillon créé : ouverture de Mes événements.","",{ms:4000});
});
document.addEventListener("keydown",e=>{if((e.ctrlKey||e.metaKey)&&e.key==="Enter"){e.preventDefault();F.requestSubmit($("#pg-go"))}if(e.key==="Escape"&&$("#pg-lieu").classList.contains("is-open"))closeLieu()});

/* ---------- données renvoyées par le serveur : billets saisis, affiche actuelle ---------- */
(D.tk||[]).forEach(t=>addTicket({nom:t[0],prix:t[1],quota:t[2]}));
/* accès, ventes, early-bird, couleur : valeurs enregistrées (modification) ou renvoyées après une erreur */
(()=>{const V=D.valeurs||{},set=(n,x)=>{if(x==null||x==="")return;const els=F.querySelectorAll(`[name="${n}"]`);
    els.forEach(el=>{if(el.type==="radio")el.checked=el.value===String(x);else el.value=String(x)})};
  ["acces","age_min","ouverture","ventes_debut","prix_early","early_jusqu_au"].forEach(n=>set(n,V[n]));
  if(V.groupe_max){const g=F.elements.groupe_max;if(g&&![...g.options].some(o=>o.value===String(V.groupe_max)))g.add(new Option(V.groupe_max,V.groupe_max));set("groupe_max",V.groupe_max)}
  if(V.couleur){const sw=F.querySelector(`input[name=couleur][value="${V.couleur.toUpperCase()}"]`);if(sw)sw.checked=true;else{F.querySelector('input[name=couleur][value=autre]').checked=true;$("#pg-col").value=V.couleur}}
  if(V.prix_early!==""&&V.prix_early!=null)$("#pg-eb").checked=true;ebSync();
  (D.pc||[]).forEach(r=>addPromo({code:r[0],val:r[1],type:r[2],limite:r[3]}));})();
if(D.affiche_actuelle){const drop=$("#pg-drop");drop.classList.add("has-img");$("#pg-drop-empty").hidden=true;
  drop.insertAdjacentHTML("beforeend",`<img id="pg-drop-img" src="${esc(D.affiche_actuelle)}" alt="Affiche actuelle"><div class="pg-drop-acts"><span class="pg-btn is-sm" style="pointer-events:none">Changer</span><button type="button" class="pg-btn is-sm" data-rmfile>Retirer</button></div>`)}
/* ---------- préremplissage depuis l'adresse (?lieu=3 depuis la page Lieux, ?categorie=2) ---------- */
function prefill(P){for(const k of["lieu","categorie"]){const v=P.get(k);if(v){const r=$(`input[name=${k}][value="${CSS.escape(v)}"]`);if(r){r.checked=true;if(k==="lieu"){$("#capacite").value=lieu().capacite;syncCap();r.closest(".pg-venue").scrollIntoView({block:"nearest"})}}}}preview()}
prefill(new URLSearchParams(location.search));
ebSync();try{if(localStorage.getItem("evz-apercu")==="vit")$('[data-pv="vit"]').click()}catch{}
addEventListener("message",e=>{if(e.data&&e.data.evzPrefill!=null)prefill(new URLSearchParams(e.data.evzPrefill))});
})();
