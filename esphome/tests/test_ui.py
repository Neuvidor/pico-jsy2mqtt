from pathlib import Path
from playwright.sync_api import sync_playwright
js=(Path(__file__).resolve().parents[1] / 'jsy-web.js').read_text()
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox']);page=b.new_page(viewport={'width':1600,'height':900}); errs=[];page.on('pageerror',lambda e:errs.append(str(e)))
 page.set_content('<html><head></head><body></body></html>')
 page.evaluate('''() => {window.posts=[]; window.confirms=[];window.confirm=s=>{confirms.push(s);return true};window.fetch=async (url,opts)=>{if(opts.method==='POST')posts.push(url);return {ok:true,status:200,json:async()=>({})}};window.EventSource=class{addEventListener(){} };}''')
 page.add_script_tag(content=js)
 page.evaluate('''() => {connection(true); for(const c of controls){if(!c.k)continue;let v=c.k.startsWith('switch/')?true:c.k.includes('Unité')?'m³':c.k.includes('Nom')?'Compteur eau principal': '1.000';receive({id:c.k,value:v})} for(let i=1;i<=4;i++)for(const [label,value] of [['Index brut','18446744073709551615'],['Index corrigé','999999999.999 m³'],['État du compteur','Paramètres invalides']])receive({id:'text_sensor/Compteur '+i+' - '+label,state:value});}''')
 assert page.title()=='Energy Monitoring'
 assert page.locator('header').inner_text().find('Le module du Bebert v1.0.6')>=0
 assert page.locator('.card .metric').filter(has_text='Tension').count()==0
 assert page.evaluate("Array.from(home.children).slice(0,4).map(e=>e.tagName)")==['H2','P','P','DIV']
 assert page.evaluate("home.children[0].textContent")== 'Électricité'
 assert page.evaluate("home.children[1]===freq && home.children[2]===voltage && home.children[3]===electricity")
 print('UI: ordre Electricite, frequence, tension, cartes OK')
 assert page.evaluate('voltageText.textContent')=='Indisponible'
 for a,v2,expected in [(227,229,'228.0 V'),(None,229,'229.0 V'),(None,None,'Indisponible'),('227,4 V','228.6 V','228.0 V'),(0,0,'0.0 V')]:
  page.evaluate("([a,b])=>{receive({id:voltageKeys[0],value:a});receive({id:voltageKeys[1],value:b})}",[a,v2])
  assert page.evaluate('voltageText.textContent')==expected,(a,v2,expected,page.evaluate('voltageText.textContent'))
 page.evaluate("()=>{receive({id:voltageKeys[0],value:227});receive({id:voltageKeys[1],value:229});receive({id:'switch/JSY 2 - Active',value:false})}")
 assert page.evaluate('voltageText.textContent')=='227.0 V'
 page.evaluate("()=>receive({id:'switch/JSY 2 - Active',value:true})")
 assert page.evaluate('voltageText.textContent')=='228.0 V'
 print('UI: titres, tension moyenne, mesures invalides, voie inactive OK')
 page.get_by_role('button',name='Paramétrage').click()
 for w in [1600,1366,1200,1199,1024,768,600,412,360]:
  page.set_viewport_size({'width':w,'height':900}); page.wait_for_timeout(40)
  dims=page.evaluate('''()=>({page:document.documentElement.scrollWidth, viewport:innerWidth, boxes:[...document.querySelectorAll('.scroll')].map(e=>[e.scrollWidth,e.clientWidth]), rows:[...document.querySelectorAll('.pulse tbody tr')].map(e=>[e.scrollWidth,e.clientWidth])})''')
  assert dims['page']<=w,(w,dims)
  assert all(a<=c+1 for a,c in dims['boxes']+dims['rows']),(w,dims)
  print('layout',w,'OK')
 for name,value in [('Coefficient','0.250'),('Unité par impulsion','L'),('Unité index','L'),('Offset','5.000')]:
  inp=page.get_by_label('Compteur 1 - '+name,exact=True)
  if name.startswith('Unité'):inp.select_option(value)
  else:inp.fill(value);inp.dispatch_event('change')
  page.wait_for_timeout(40)
 assert page.evaluate('confirms.length')==0
 assert page.evaluate('posts.length')==4
 assert page.locator('#notice').inner_text()==''
 page.get_by_role('button',name='Reset',exact=True).first.click();page.wait_for_timeout(40)
 page.get_by_role('button',name='Reset tous les compteurs',exact=True).click();page.wait_for_timeout(40)
 assert page.evaluate('confirms.length')==2
 assert page.evaluate('posts.length')==6
 assert all('/press' in x for x in page.evaluate('posts.slice(-2)'))
 assert not errs,errs
 print('UI: 4 silent writes, individual/global reset, confirmations OK')
 b.close()
