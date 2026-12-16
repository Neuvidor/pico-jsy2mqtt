// Energy Monitoring - ESPHome 2026.11.3, API native uniquement.
const VERSION="1.0.6";
const css=`:root{color-scheme:dark;font:16px system-ui;background:#101820;color:#eef3f8}*{box-sizing:border-box}body{margin:0}main{width:100%;max-width:1800px;margin:auto;padding:16px;min-width:0}header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}h1{font-size:1.55rem;margin:0}h2{font-size:1.15rem;margin:24px 0 12px}nav{display:flex;gap:8px;margin:18px 0}button,input,select{font:inherit;border:1px solid #405463;border-radius:7px;background:#202e39;color:inherit;padding:8px}button{cursor:pointer}button:disabled,input:disabled,select:disabled{opacity:.5;cursor:default}button.active{background:#176778}button:focus-visible,input:focus-visible,select:focus-visible{outline:2px solid #58cddd}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:12px}.card{background:#1b2732;border:1px solid #344655;border-radius:12px;padding:17px}.card h3{margin:0;font-size:1rem;color:#bed3e2}.big{font-size:2rem;font-weight:650;margin:10px 0;color:#80deca}.metric{display:flex;justify-content:space-between;gap:10px;margin:6px 0;color:#c5d3df}.metric strong{color:#eef3f8;font-weight:500}.section-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin:24px 0 12px}.section-head h2{margin:0}.scroll{border:1px solid #344655;border-radius:10px;min-width:0}table{border-collapse:collapse;width:100%;table-layout:fixed;background:#1b2732;border-radius:10px}th,td{text-align:left;padding:7px 5px;border-bottom:1px solid #344655;white-space:normal;overflow-wrap:anywhere;min-width:0}th{font-size:.77rem;color:#bed3e2;line-height:1.2}td{font-size:.88rem}td input:not([type=checkbox]),td select,td button{width:100%;min-width:0;padding:7px 4px}td input.name{width:100%;min-width:0}td input[type=checkbox]{width:20px;height:20px;accent-color:#58cddd;margin:0}td:has(input[type=checkbox]){text-align:center}.reset{background:#522e35;border-color:#a15a65;color:#ffdce0}.electric th:nth-child(2){width:40%}.pulse th:nth-child(1){width:5%}.pulse th:nth-child(2){width:12%}.pulse th:nth-child(3){width:4%}.pulse th:nth-child(4){width:7%}.pulse th:nth-child(5),.pulse th:nth-child(6){width:7%}.pulse th:nth-child(7){width:7%}.pulse th:nth-child(8){width:8%}.pulse th:nth-child(9){width:10%}.pulse th:nth-child(10){width:11%}.pulse th:nth-child(11){width:10%}.pulse th:nth-child(12),.pulse th:nth-child(13){width:6%}.small{color:#afc2d0;font-size:.86rem}.bad{color:#ffb19b}.ok{color:#80deca}#notice{min-height:1.5em;white-space:normal}footer{margin-top:22px} [hidden]{display:none!important}@media(max-width:1199px){.pulse,.pulse tbody{display:block;width:100%}.pulse thead{display:none}.pulse tr{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;padding:12px;border-bottom:1px solid #344655}.pulse td{display:block;border:0;padding:2px;min-width:0}.pulse td:before{content:attr(data-label);display:block;font-size:.75rem;color:#bed3e2;margin-bottom:5px}.pulse td:first-child{grid-column:1/-1;font-weight:700}.pulse td:nth-child(2){grid-column:span 2}.pulse td:has(input[type=checkbox]){text-align:left}}@media(max-width:600px){main{padding:10px}.pulse tr{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.pulse td:nth-child(2){grid-column:auto}.pulse td:nth-child(11){grid-column:1/-1}.electric,.electric tbody{display:block;width:100%}.electric thead{display:none}.electric tr{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;padding:10px}.electric td{display:block;border:0;padding:2px}.electric td:before{content:attr(data-label);display:block;font-size:.75rem;color:#bed3e2;margin-bottom:5px}.electric td:has(input[type=checkbox]){text-align:left}.big{font-size:1.8rem}}`;
const style=document.createElement('style');style.textContent=css;document.head.append(style);
const meta=document.createElement('meta');meta.name='viewport';meta.content='width=device-width, initial-scale=1';document.head.append(meta);document.title='Energy Monitoring';
const main=document.createElement('main');document.body.replaceChildren(main);
const el=(tag,parent,value='',cls='')=>{const e=document.createElement(tag);e.className=cls;e.textContent=value;parent.append(e);return e};
const head=el('header',main);el('h1',head,'Energy Monitoring');el('span',head,'Le module du Bebert v'+VERSION,'small');const link=el('span',head,'Connexion…','small');
const nav=el('nav',main), homeBtn=el('button',nav,'Accueil'), prefsBtn=el('button',nav,'Paramétrage');
const home=el('section',main), prefs=el('section',main);let editing=false;
const show=which=>{editing=which==='prefs';home.hidden=editing;prefs.hidden=!editing;homeBtn.classList.toggle('active',!editing);prefsBtn.classList.toggle('active',editing)};homeBtn.onclick=()=>show('home');prefsBtn.onclick=()=>{show('prefs');probeMissing()};show('home');
const state=new Map(), listeners=new Map(), controls=[], wire=new Map();let online=false,busy=false,probing=false;
// ESPHome may deliver already garbled UTF-8 names; preserve the observed API route.
const cp1252=new TextDecoder('windows-1252'),utf8=new TextDecoder('utf-8',{fatal:true}),bytes=new TextEncoder();
const back=new Map(Array.from({length:256},(_,i)=>[cp1252.decode(Uint8Array.of(i)),i]));
function repair(s){for(let i=0;i<2&&/[ÃÂâ]/.test(s);i++){try{const a=Array.from(s,c=>{if(!back.has(c))throw Error();return back.get(c)});const t=utf8.decode(Uint8Array.from(a));if(t===s)break;s=t}catch{break}}return s}
const norm=s=>repair(s).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
function mojibake(s){return cp1252.decode(bytes.encode(s))}
function receive(d,fallback){const id=d.name_id||d.id||fallback;if(typeof id!=='string')return;const k=norm(id);if(!listeners.has(k)&&!controls.some(c=>c.k&&norm(c.k)===k))return;wire.set(k,id);state.set(k,d);for(const fn of listeners.get(k)||[])fn(d);lock()}
const get=k=>state.get(norm(k));
const key=(domain,name)=>domain+'/'+name;
function on(k,fn){k=norm(k);if(!listeners.has(k))listeners.set(k,[]);listeners.get(k).push(fn);if(state.has(k))fn(state.get(k))}
const text=d=>repair(String(d?.state??d?.value??'—'));
const val=d=>repair(String(d?.value??d?.state??''));
const bool=d=>d?.value===true||d?.state==='ON';
function connection(up){online=up;link.textContent=up?'En ligne':'Hors ligne · dernières valeurs';link.className=up?'ok':'bad';lock()}
function lock(){for(const c of controls)c.el.disabled=!online||busy||(c.k&&!state.has(norm(c.k)))}
function bind(parent,k,cls=''){const e=el('span',parent,'—',cls);on(k,d=>e.textContent=text(d));return e}
function metric(parent,label,k){const row=el('div',parent,'','metric');el('span',row,label);const v=el('strong',row,'—');on(k,d=>v.textContent=text(d))}
function card(parent,prefix,activeLabel){const c=el('article',parent,'','card');c.hidden=true;const title=el('h3',c,prefix);on(key('text',prefix+' - Nom'),d=>title.textContent=text(d));on(key('switch',prefix+' - '+activeLabel),d=>c.hidden=!bool(d));return c}
el('h2',home,'Électricité');
const freq=el('p',home,'Fréquence réseau : ','small');bind(freq,key('sensor','JSY - Fréquence'));
const voltage=el('p',home,'Tension réseau : ','small'), voltageText=el('span',voltage,'Indisponible');
const voltageKeys=[1,2].map(i=>key('sensor','JSY '+i+' - Tension'));
function numericVoltage(d){
 if(!d)return null;
 const raw=d.value??d.state;
 if(typeof raw!=='number'&&typeof raw!=='string')return null;
 const match=String(raw).trim().match(/^([+-]?(?:\d+(?:[.,]\d+)?|[.,]\d+))\s*(?:V)?$/i);
 if(!match)return null;
 const n=Number(match[1].replace(',','.'));return Number.isFinite(n)&&n>=0?n:null;
}
function showVoltage(){const values=voltageKeys.map((k,i)=>{const a=get(key('switch','JSY '+(i+1)+' - Active'));return a&&!bool(a)?null:numericVoltage(get(k))}).filter(v=>v!==null);voltageText.textContent=values.length?(values.reduce((a,b)=>a+b,0)/values.length).toFixed(1)+' V':'Indisponible'}
for(let i=0;i<voltageKeys.length;i++){on(voltageKeys[i],showVoltage);on(key('switch','JSY '+(i+1)+' - Active'),showVoltage)}

const electricity=el('div',home,'','grid');
for(let i=1;i<=2;i++){const p='JSY '+i,c=card(electricity,p,'Active');bind(el('div',c,'','big'),key('sensor',p+' - Puissance'));for(const n of ['Courant','Facteur de puissance','Énergie +','Énergie -'])metric(c,n,key('sensor',p+' - '+n))}
el('h2',home,'Compteurs à impulsions');const pulses=el('div',home,'','grid');
for(let i=1;i<=4;i++){const p='Compteur '+i,c=card(pulses,p,'Actif');bind(el('div',c,'','big'),key('text_sensor',p+' - Index corrigé'));metric(c,'Index brut',key('text_sensor',p+' - Index brut'));metric(c,'État',key('text_sensor',p+' - État du compteur'))}
const footer=el('footer',home,'','small');for(const [domain,n] of [['text_sensor','Adresse IP'],['sensor','Wi-Fi RSSI']]){el('span',footer,n+' : ');bind(footer,key(domain,n));el('span',footer,'  ·  ')}
const notice=el('p',prefs,'Les modifications sont envoyées à la validation du champ.','small');notice.id='notice';
function table(title,labels,kind){const heading=el('div',prefs,'','section-head');el('h2',heading,title);if(kind==='pulse'){const b=el('button',heading,'Reset tous les compteurs','reset'),k=key('button','Reset tous les compteurs');controls.push({el:b,k});b.onclick=()=>{if(confirm('Remettre à zéro les 4 index bruts ? Les offsets seront conservés. Arrêter les écoulements.'))write(()=>post(k,'press'),false)}}const box=el('div',prefs,'','scroll'),t=el('table',box,'',kind),tr=el('tr',el('thead',t));for(const l of labels)el('th',tr,l);const body=el('tbody',t);body.labels=labels;return body}
function labelRows(body){for(const row of body.rows)for(let i=0;i<row.cells.length;i++)row.cells[i].dataset.label=body.labels[i]}
function endpoint(k,action,value){const [domain,...name]=k.split('/');return '/'+domain+'/'+name.map(encodeURIComponent).join('/')+(action?'/'+action:'')+(value===undefined?'':'?value='+encodeURIComponent(value))}
function candidates(k){return [...new Set([wire.get(norm(k)),k,mojibake(k)].filter(Boolean))]}
async function request(k,action,value){for(const id of candidates(k)){const r=await fetch(endpoint(id,action,value),{method:action?'POST':'GET',cache:'no-store',signal:AbortSignal.timeout(6000)});if(r.status===404)continue;if(!r.ok)throw Error('HTTP '+r.status);wire.set(norm(k),id);return r}throw Error('Entité introuvable : '+k)}
async function post(k,action,value){await request(k,action,value)}
// One-time lookup for fields missing from the initial event snapshot; no polling.
async function probeMissing(){if(probing||!online||busy||!editing)return;probing=true;try{for(const c of controls){if(!online||!editing||busy)break;if(!c.k||get(c.k)||!c.k.startsWith('text/'))continue;try{const r=await request(c.k);receive(await r.json(),c.k)}catch(e){console.warn(e.message)}}}finally{probing=false;lock()}}

async function write(fn,silent=false){if(!online||busy)return;busy=true;lock();try{await fn();notice.textContent=silent?'':'Commande transmise.';notice.className='ok'}catch(e){notice.textContent='Échec ou résultat non confirmé : '+e.message;notice.className='bad'}finally{busy=false;lock()}}
const commissionStatus=el('p',prefs,'Mise en service : ','small');bind(commissionStatus,key('text_sensor','Mise en service'));
const commissionBox=el('div',prefs,'','card');commissionBox.hidden=true;
el('p',commissionBox,'Première mise en service : initialisation à zéro des compteurs sans index connu. Les impulsions déjà reçues sont conservées.','small');
const commissionButton=el('button',commissionBox,'Mettre en service');
const commissionKey=key('button','Mise en service initiale');
controls.push({el:commissionButton,k:commissionKey});
on(key('text_sensor','Mise en service'),d=>{commissionBox.hidden=text(d)!=='Première mise en service disponible'});
commissionButton.onclick=()=>{if(confirm('Première mise en service uniquement. Les compteurs sans index connu partent de zéro. Continuer ?'))write(()=>post(commissionKey,'press'))};
const units=['imp' ,'L','m³','Wh','kWh'];
function field(row,p,n,domain='text',opts={}){
 const td=el('td',row),k=key(domain,p+' - '+n),input=el(opts.options?'select':'input',td);input.setAttribute('aria-label',p+' - '+n);
 if(opts.options){for(const u of opts.options){const o=el('option',input,u);o.value=u}input.selectedIndex=-1}else{input.type=domain==='switch'?'checkbox':'text';if(opts.max)input.maxLength=opts.max}
 if(opts.cls)input.className=opts.cls;if(opts.numeric)input.inputMode=opts.numeric;
 controls.push({el:input,k});const fill=d=>{if(document.activeElement===input)return;if(domain==='switch')input.checked=bool(d);else{const v=val(d);if(opts.options){for(const o of Array.from(input.options))if(o.dataset.legacy) o.remove();if(!opts.options.includes(v)){const o=el('option',input,v?v+' (actuel)':'—');o.value=v;o.dataset.legacy='1'} }input.value=v}};
 on(k,fill);input.onchange=()=>{if(!online||busy)return;const v=domain==='switch'?input.checked:input.value.trim();if(opts.risk&&!confirm('Modifier '+p+' : '+n+' ? Cela peut modifier la valeur publiée.')){input.blur();fill(get(k));return}write(async()=>{try{await post(k,domain==='switch'?(v?'turn_on':'turn_off'):'set',domain==='switch'?undefined:v)}catch(e){input.blur();fill(get(k));throw e}},true)};return input}
function action(row,p,n,label){const td=el('td',row),b=el('button',td,label);controls.push({el:b,k:key('button',p+' - '+n)});b.onclick=()=>{if(confirm(p+' : '+n+' ? Vérifier la valeur saisie et arrêter les écoulements.'))write(()=>post(key('button',p+' - '+n),'press'))}}
let t=table('Voies électriques',['Voie','Nom','Active','Inversion','Négatif autorisé'],'electric');for(let i=1;i<=2;i++){const p='JSY '+i,r=el('tr',t);el('td',r,p);field(r,p,'Nom','text',{max:32,cls:'name'});field(r,p,'Active','switch');field(r,p,'Inversion','switch',{risk:true});field(r,p,'Négatif autorisé','switch')}
labelRows(t);t=table('Compteurs à impulsions',['Voie / GPIO','Nom','Actif','Coefficient','Unité / imp.','Unité index','Offset','Index brut','Index corrigé','État','Cible physique','Aligner','Reset'],'pulse');
for(let i=1;i<=4;i++){const p='Compteur '+i,r=el('tr',t);el('td',r,i+' / '+[25,26,27,32][i-1]);field(r,p,'Nom','text',{max:32,cls:'name'});field(r,p,'Actif','switch');field(r,p,'Coefficient','text',{max:20,numeric:'decimal'});field(r,p,'Unité par impulsion','text',{options:units});field(r,p,'Unité index','text',{options:units});field(r,p,'Offset','text',{max:24,numeric:'decimal'});for(const n of ['Index brut','Index corrigé','État du compteur'])bind(el('td',r),key('text_sensor',p+' - '+n));field(r,p,'Index physique cible','text',{max:24,cls:'index',numeric:'decimal'});action(r,p,'Aligner index physique','Aligner');const b=el('button',el('td',r),'Reset','reset'),k=key('button',p+' - Reset');controls.push({el:b,k});b.onclick=()=>{if(confirm(p+' : remettre l’index brut à zéro ? Offset conservé. Arrêter les écoulements.'))write(()=>post(k,'press'))}}
labelRows(t);const resetStatus=el('p',prefs,'Dernier reset : ','small');bind(resetStatus,key('text_sensor','Résultat reset compteurs'));
el('p',prefs,'Exemple : 1 L par impulsion et index en m³ → coefficient 1.000, unité par impulsion L, unité index m³. Conversions disponibles : L ↔ m³, Wh ↔ kWh, ou unité identique.','small');
lock();const events=new EventSource('/events');events.onopen=()=>{connection(true);if(editing)setTimeout(probeMissing,1000)};events.onerror=()=>connection(false);events.addEventListener('state',ev=>{try{receive(JSON.parse(ev.data))}catch(e){console.warn('État ESPHome invalide',e)}});events.addEventListener('ping',()=>connection(true));