"""Chromium + Dashboard, hors matériel, exécuter depuis la racine."""
import os, sys, shutil, tempfile, pathlib, json
from unittest.mock import Mock
from playwright.sync_api import sync_playwright
sys.path.insert(0,os.path.abspath("source"))
from dashboard import Dashboard
import meters
from pulses import PulseInput
original=meters.save
html=pathlib.Path('source/index.html').read_bytes()
cwd=os.getcwd()
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM') or shutil.which('chromium'))
    for width in (360,1600):
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            clock=0
            legacy=meters.defaults()
            for row in legacy:
                del row["input_unit"],row["offset"]
            legacy[0].update(weight='0.001',unit='m³')
            pathlib.Path('meters.json').write_text(json.dumps(legacy))
            w=Dashboard(0,'test','rtc','1.6.18')
            w.server.close()
            w.now=lambda:clock
            c=PulseInput.__new__(PulseInput)
            c.hw=Mock();c.hw.value.return_value=226
            c.base=c.offset=0;c.factor=1;c.unit='L';c.decimals=0;c.prefix='pulse/1/'
            w.counters=[c]
            w.journal=Mock(local_mask=1,checked=1,absent=14,fault=False,saved=[0]*4,start=[0]*4,flash=None,local_enabled=False,flash_error="",storage_warning="")
            w.journal.diagnostics.return_value=dict(local_mask=1,checked=1,pending=[0]*4)
            def save(rows):
                # An impulse during Flash must be added after the reference.
                c.hw.value.return_value+=1
                original(rows)
            meters.save=save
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
                if path=='/meters':
                    assert json.loads(body)['target']=='1245.678'
                    # Last pulse after the browser snapshot, before the POST is handled.
                    c.hw.value.return_value=2190
                w.handle(sock,{'frequency':50},True,{})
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

            p.locator('button.sync').first.click()
            assert '226 imp' in p.inner_text('#syncInfo')
            p.fill('#reading','1245,678')
            clock=1800001
            c.hw.value.return_value+=1963 if width==360 else 1964
            p.wait_for_selector('#syncLogin')
            assert ('2189 imp' if width==360 else '2190 imp') in p.inner_text('#syncInfo')
            p.click('#syncLogin');p.fill('[name=key]','test');p.click('#loginForm button:last-child')
            p.wait_for_selector('#syncLogin',state='hidden')
            assert p.input_value('#reading')=='1245,678'
            p.check('#syncOK');p.click('#syncApply')
            assert not pathlib.Path(meters.PATH).exists()
            p.click('#saveAll')
            p.wait_for_function("!busy && feedback.textContent.includes('2190 imp')")
            assert '1243.488' in p.inner_text('#feedback')
            assert c.count()==2191
            assert meters.load()[0]['offset']=='1243.488'
            assert '1245.679' in p.inner_text('#paramList')
            p.click('#homeNav')
            assert '1245,679' in p.inner_text('#pulses')
            assert not errors,errors
            print(width, 'OK 226 + 1964 = 2190, expired session, 2191 during write')
            p.close();os.chdir(cwd)
    browser.close()
