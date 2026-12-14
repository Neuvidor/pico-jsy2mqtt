"""Depuis la racine avec Playwright et Chromium. Réseau simulé."""
import os, json, gzip, zipfile, shutil
from playwright.sync_api import sync_playwright
with zipfile.ZipFile('dist/JSY-1.6.15-USB.zip') as z:
    html=gzip.decompress(z.read('mpy1615/index.html.gz'))
    assert html==z.read('index.html')==open('source/index.html','rb').read()
manifest=json.load(open('ota-manifest.json'))
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM') or shutil.which('chromium'),args=['--no-sandbox'])
    for width in (360,1280):
        p=browser.new_page(viewport=dict(width=width,height=820),has_touch=width==360)
        errors=[]; calls=[]; posts=[]; held=[]
        p.on('pageerror',lambda e: errors.append(str(e)))
        version='1.6.11'
        def serve(r):
            req=r.request
            if req.method!='GET':
                posts.append(req.url);return r.abort()
            if 'ota-manifest.json?t=' in req.url:
                calls.append(req.url)
                assert 'x-session' not in req.headers
                if version=='wait': held.append(r);return
                if version=='offline':return r.abort()
                return r.fulfill(json=dict(manifest,version=version),headers={'Access-Control-Allow-Origin':'*'})
            if req.url=='http://esp/':return r.fulfill(body=html,content_type='text/html')
            r.fulfill(json=dict(version='1.6.15',storage='rtc',ota=dict(protocol=1),data=dict(frequency=50),rows=[],mqtt=True,ota_ready=True,editable=True))
        p.route('**/*',serve)
        p.goto('http://esp/')
        p.wait_for_function('!!state',timeout=3000)
        p.click('#maintenanceNav',timeout=3000)
        p.set_default_timeout(3000)
        button=p.locator('#otaRefresh')
        def done():p.wait_for_function('!checking')
        done()
        assert 'plus récente' in p.inner_text('#otaMessage')
        assert button.bounding_box()['x']>p.locator('#otaAvailable').bounding_box()['x']
        assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
        for i in range(50):
            version='1.6.15' if i%2==0 else '1.6.16'
            button.click();done()
            assert ('à jour.' if i%2==0 else 'Se connecter') in p.inner_text('#otaMessage')
            assert p.is_disabled('#otaUpdate')
        assert len(calls)==51
        stamp=p.inner_text('#otaChecked')
        for version,msg in [('offline','impossible'),('bad','invalide')]:
            button.click();done()
            assert msg in p.inner_text('#otaMessage') and p.inner_text('#otaChecked')==stamp
            assert p.inner_text('#otaAvailable')=='v1.6.16' and p.is_hidden('#otaUpdate')
        version='wait'
        p.evaluate('()=>{otaRefresh.click();otaRefresh.click()}')
        p.wait_for_timeout(100)
        assert len(held)==1 and button.is_disabled()
        if width==360:
            p.wait_for_function('!checking',timeout=12000)
            assert 'dépassé' in p.inner_text('#otaMessage')
            held[0].abort()
        else:
            held[0].abort();done()
        assert not errors and not posts,(errors,posts)
        print(width,len(calls),'OK')
        p.wait_for_timeout(150)
        p.close()
    browser.close()
