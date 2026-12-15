"""Intégration Chromium + Manager réel. Carte et réseau simulés."""
import os,sys,json,shutil,tempfile,time,zipfile,gzip
from pathlib import Path
from unittest.mock import Mock
from playwright.sync_api import sync_playwright
root=Path.cwd()
sys.path.insert(0,str(root/'source'))
import ota_boot as boot
from ota import Manager
manifest=json.loads(Path('ota-v2.json').read_text())
folder=root/'dist'/('ota-'+manifest['version'])
html=gzip.decompress((folder/'index.html.gz').read_bytes())
assert html==(folder/'index.html').read_bytes()
if not os.getenv('NEW_UI'):html=gzip.decompress((root/'dist/ota-1.6.16/index.html.gz').read_bytes())
class Reset(BaseException):pass
time.ticks_ms=lambda:int(time.monotonic()*1000)
time.ticks_diff=lambda a,b:a-b
sys.modules['machine']=Mock(soft_reset=Mock(side_effect=Reset))
j=Mock(checked=15,fault=False)
with sync_playwright() as pw,tempfile.TemporaryDirectory() as tmp:
    os.chdir(tmp)
    browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM') or shutil.which('chromium'))
    p=browser.new_page(viewport=dict(width=360,height=800))
    errors=[];sent=[];lost=set();boot_reads=0
    p.on('pageerror',lambda e: errors.append(str(e)))
    p.on('dialog',lambda d:d.accept())
    m=Manager('1.6.16')
    def serve(r):
        global m,boot_reads
        q=r.request
        if q.url.startswith('https://raw.githubusercontent.com/'):
            headers={'Access-Control-Allow-Origin':'*'}
            if 'ota-v2.json?' in q.url:return r.fulfill(json=manifest,headers=headers)
            assert manifest['commit']+'/dist/ota-1.6.18/' in q.url
            return r.fulfill(body=(folder/q.url.split('/')[-1]).read_bytes(),headers=headers)
        path=q.url.split('esp')[-1]
        if path=='/':return r.fulfill(body=html,content_type='text/html')
        if path=='/login':return r.fulfill(json={'token':'test'})
        if path=='/ota':
            assert q.headers['x-session']=='test' and len(q.post_data_buffer)<=1536
            body=json.loads(q.post_data);op=body['op']
            response=m.handle(body,True,j)
            if op=='chunk':sent.append(response['received'])
            if op=='install':
                try:m.perform(lambda:None)
                except Reset:boot.recover()
                assert boot.TRIAL and boot.verify(boot.ACTIVE)==manifest
                m=Manager('1.6.18')
            if op not in lost:
                lost.add(op);return r.abort()
            return r.fulfill(json=response)
        if boot.TRIAL:
            boot_reads+=1
            if boot_reads==2:boot.healthy()
        r.fulfill(json=dict(version=m.version,storage='rtc',ota=m.status(),data=dict(frequency=50),
            rows=[],mqtt=True,ota_ready=True,editable=True,authenticated=q.headers.get('x-session')=='test'))
    p.route('**/*',serve)
    p.goto('http://esp/')
    p.click('#authNav');p.fill('[name=key]','test');p.click('#loginForm button:last-child')
    p.wait_for_function('!!session && !busy')
    p.click('#maintenanceNav');p.click('#otaUpdate',timeout=4000)
    p.wait_for_function('otaProgress.value===98',timeout=30000)
    assert boot.TRIAL and p.inner_text('#otaPercent')=='98 %'
    p.wait_for_function('otaProgress.value===100',timeout=6000)
    assert not boot.TRIAL and not errors and sent[0]==sent[1]==768
    assert lost=={'begin','chunk','finish','install'} and sent[-1]==boot.validate(manifest)
    print('OK',lost,len(sent),p.inner_text('#otaMessage'))
    browser.close();os.chdir(root)
