"""Chromium + Dashboard, hors matériel, exécuter depuis la racine."""
import os, sys, shutil, tempfile, pathlib, json
from unittest.mock import Mock
from playwright.sync_api import sync_playwright
sys.path.insert(0,os.path.abspath("source"))
from dashboard import Dashboard
import meters
html=pathlib.Path('source/index.html').read_bytes()
cwd=os.getcwd()
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM') or shutil.which('chromium'))
    for width in (360,1600):
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            w=Dashboard(0,'test','rtc','1.6.15')
            w.server.close()
            p=browser.new_page(viewport=dict(width=width,height=820))
            p.set_default_timeout(3000)
            errors=[];blocked=False
            p.on('pageerror',lambda e: errors.append(str(e)))
            p.on('dialog',lambda d:d.accept())
            def serve(route):
                req=route.request;path=req.url.split('esp')[-1]
                if path=='/':return route.fulfill(body=html,content_type='text/html')
                if blocked and path=='/meters':return route.fulfill(status=409,body='{}')
                sock=Mock();body=req.post_data_buffer or b''
                sock.recv.return_value=('%s %s HTTP/1.1\r\nX-Session: %s\r\nContent-Length: %d\r\n\r\n'%(req.method,path,req.headers.get('x-session',''),len(body))).encode()+body
                w.handle(sock,{'frequency':50,'pulse/1/count':12345},True,{})
                head,data=b''.join(c.args[0] for c in sock.write.call_args_list).split(b'\r\n\r\n',1)
                route.fulfill(status=int(head.split()[1]),body=data,content_type='application/json')
            p.route('**/*',serve)
            p.goto('http://esp/')
            p.click('#prefs')
            p.wait_for_selector('[name=weight]')
            assert p.is_disabled('[name=weight]') and p.is_disabled('#saveAll')
            p.click('#authNav');p.fill('[name=key]','test');p.click('#loginForm button:last-child')
            p.wait_for_selector('[name=weight]:enabled')
            assert p.locator('#paramList tbody').count()==6
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
            x=p.locator('[name=weight]').first
            assert x.input_value()=='1.000'
            for v in ['10000','0.000','-1','1.0001']:
                x.fill(v);assert p.is_disabled('#saveAll') and 'invalid' in x.get_attribute('class')
            x.fill('0,25');x.blur()
            assert x.input_value()=='0.250' and '3086.250' in p.inner_text('#paramList')
            p.locator('[name=name]').first.fill('EDF')
            p.locator('[name=invert]').first.check()
            p.locator('[name=unit]').first.select_option(label='Autre')
            p.locator('[name=custom]').first.fill('kg')
            p.locator('td[colspan] label:visible input').first.check()
            p.wait_for_timeout(1150)
            assert x.input_value()=='0.250'
            blocked=True
            p.click('#saveAll');p.wait_for_function("feedback.textContent.includes('Confirmé')")
            assert w.rows[0]['name']=='EDF' and w.rows[0]['invert'] and w.meter_rows[0]['weight']=='1'
            blocked=False
            p.click('#saveAll');p.wait_for_function("feedback.textContent.includes('enregistrés')")
            assert meters.load()[0]['weight']=='0.250' and meters.load()[0]['unit']=='kg'
            p.locator('[name=enabled]').nth(2).uncheck();x.fill('0')
            for box in p.locator('td[colspan] label:visible input').all():box.check()
            p.click('#saveAll');p.wait_for_function("feedback.textContent.includes('enregistrés') && !busy")
            assert meters.load()[0]['weight']=='0.000'
            x.fill('9999.999');p.locator('td[colspan] label:visible input').first.check()
            w.meter_rows[0]['name']='Autre écran'
            p.click('#saveAll');p.wait_for_function("feedback.textContent.includes('ailleurs')")
            p.click('#cancelAll')
            assert x.input_value()=='0.000'
            assert not errors,errors
            print(width,'OK')
            p.close();os.chdir(cwd)
    browser.close()
