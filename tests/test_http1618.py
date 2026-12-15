"""HTTP fragmented, real bundles, simulated ESP time and transport."""
import os,sys,json,time,base64,gc,tempfile
from pathlib import Path
from unittest.mock import Mock
root=Path.cwd()
sys.path.insert(0,str(root/'source'))
import dashboard,ota_boot
now=0
time.ticks_ms=lambda:now
time.ticks_diff=lambda a,b:a-b
gc.mem_free=lambda:41234
class Link:
    def __init__(self,req):
        self.req=req
        self.out=bytearray()
        self.calls=0
    def setblocking(self,b): assert not b
    def close(self): pass
    def recv(self,n):
        self.calls+=1
        if self.calls%4==0 or not self.req:raise OSError(11)
        n=min(n,7+self.calls%32)
        part,self.req=self.req[:n],self.req[n:]
        return part
    def send(self,b):
        self.calls+=1
        if self.calls%5==0:raise OSError(11)
        self.out.extend(b[:23])
        return min(len(b),23)

def http(path='/ota',obj=None,status=200,drop=False):
    global now
    body=json.dumps(obj).encode() if obj else b''
    req=(('POST' if obj else 'GET')+' '+path+' HTTP/1.1\r\nX-Session: test\r\nContent-Length: '+str(len(body))+'\r\n\r\n').encode()+body
    link=Link(req)
    if drop:link.req=req[:-12]
    w.server.accept.return_value=(link,None)
    for _ in range(500):
        w.poll({},True,{})
        now+=15
        if not w.stream:break
    assert not w.stream
    if drop:
        assert w.last_transfer['result']=='request_timeout'
        return
    hdr,data=bytes(link.out).split(b'\r\n\r\n',1)
    assert int(hdr.split()[1])==status,(hdr,data)
    assert b'Content-Length: '+str(len(data)).encode()+b'\r\n' in hdr
    return json.loads(data)
for path in ['tests/ota1617.json','ota-v2.json']:
    m=json.loads((root/path).read_text())
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        w=dashboard.Dashboard(0,'key','rtc','1.6.16')
        w.session='test'; w.session_at=now
        w.server.close(); w.server=Mock()
        w.health=Mock(http_errors=0,http_write_errors=0,uptime=10000)
        w.health.details.return_value={'version':w.version,'data':['long'*100]*8}
        w.health.status.return_value={'version':w.version}
        begin=dict(op='begin',manifest=m)
        start=http(obj=begin)
        assert start['received']==0
        count=0
        hits=[]
        for name,size,_ in m['files']:
            data=(root/'dist'/('ota-'+m['version'])/name).read_bytes()
            for offset in range(0,size,768):
                block=data[offset:offset+768]
                msg=dict(op='chunk',token=start['token'],offset=offset,name=name,data=base64.b64encode(block).decode())
                if offset==0:
                    http(obj=msg,drop=True)
                    assert http('/health')['received']==count
                count+=len(block)
                assert http(obj=msg)['received']==count
                assert http(obj=msg)['received']==count
                assert http('/health')['received']==count
                assert http('/live',status=503)['busy']=='ota'
                assert http('/state',status=503)['busy']=='ota'
                if count in (20038,20806):
                    hits.append(count)
                    now+=120001
                    assert http('/health')['phase']=='paused'
                    assert http('/diagnostics')['ota']['received']==count
                    assert http('/state')['ota']['received']==count
                    start=http(obj=begin)
                    assert start['received']==count
        if path.startswith('tests'):assert hits==[20038,20806]
        assert http(obj=dict(op='finish',token=start['token']))=={}
        assert http('/health')['phase']=='verified'
        assert http('/diagnostics')['ota_ram_min']==41234
        w.health.details.side_effect=MemoryError()
        assert http("/diagnostics",status=503)["error"]=="memory"
        assert http("/health")["fault"][0]=="memory"
        assert ota_boot.verify(w.ota.manager.folder)==m
        print(m['version'],hits,count,'OK')
        os.chdir(root)
