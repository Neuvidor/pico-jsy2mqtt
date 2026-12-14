"""Rejeu paramétré sur la vraie boucle supervise. Les temps hors traces sont simulés."""
import os,sys,runpy,struct,socket,time,contextlib,tempfile
from unittest.mock import patch,Mock
from collections import Counter
sys.path.insert(0,os.path.abspath("source"))
from test_restore import boot,Memory,ACK,frame,revision,restore
import channels,meters,ota_boot
with patch.dict(sys.modules,{"machine":Mock(),"network":Mock(),"ustruct":struct}):
    app=runpy.run_path("source/app.py")
run=app["supervise"]
g=run.__globals__
now=0
def advance(ms):
    global now
    now+=ms
time.ticks_ms=lambda:now
time.ticks_diff=lambda a,b:a-b
time.sleep_ms=advance
restore.time=time
baseline=app['PROJECT_VERSION']=='1.6.12'
forced=os.getenv("FORCE414")=="1"
cost=int(os.getenv("WORK_MS","180"))
class Done(BaseException):pass
class Wifi:
    def isconnected(self):return True
    def ifconfig(self):return ("192.168.1.228",)
    def config(self,k):return b"123456"
    def status(self,*args):return -66
class Bus:
    def poll(self,*args):return raw
raw={"frequency":50}
for i in [1,2]:
    for k in ("power","voltage","current","power_factor","energy_pos","energy_neg"):
        raw["ch%d_%s"%(i,k)]=1
class Web:
    rows=channels.defaults()
    meter_rows=meters.defaults()
    stream=ota=None
    sync_pending=False
    def poll(self,*a):pass
for row in Web.meter_rows[1:]:row['enabled']=False
class Reader:
    def connect(self,**kw):
        self.sock,self.peer=socket.socketpair()
        v=g['PROJECT_VERSION'].encode()
        topic=(g["MQTT_TOPIC_BASE"]+"/system/version").encode()
        body=struct.pack(">H",len(topic))+topic+v
        self.peer.sendall(ACK+frame(1,1000)+revision(1,1000)+b"\x90\3\0\2\0"+bytes([49,len(body)])+body+b"\xd0\0")
        self.sock=restore.CoopSocket(self.sock,self.service,3)
readers=[]
class Client:
    pid=0
    def __init__(self):self.sock=self
    def set_last_will(self,*a,**kw):pass
    def settimeout(self,*a):pass
    def close(self):pass
    def connect(self,**kw):
        for r in readers:r.peer.close()
        readers.clear()
        advance(190)
    def publish(self,topic,payload,**kw):
        # Deux passages locaux par envoi, durée paramétrée, sans injecter de panne.
        for _ in range(2):
            self.service()
            advance(40)
        topics[topic]=payload
        if topic.endswith(b"/raw_count"):
            assert payload==b"1061"
        if topic==b"JSY-MK-194G/system/status" and payload==b"online":
            online.append(now)
        if forced and topic.endswith(b"/system/ip") and len(errors)<414:
            raise OSError("Coupure injectée")
    def write(self,data):
        n=int.from_bytes(data[2:4],"big")
        self.ack=b"\x40\2"+data[n+4:n+6]
        self.publish(data[4:n+4],data[n+6:])
        return len(data)
    def read(self,n):return self.ack
    def ping(self): self.ack=b"\xd0\0"
def factory(suffix="",service=None):
    if suffix:
        c=Reader()
        readers.append(c)
    else:c=Client()
    c.service=service
    return c
g["mqtt_client"]=factory
g['MQTT_TOPIC_BASE']="JSY-MK-194G"
topics={}
online=[]
errors=[]
class Health(app['Health']):
    def mqtt_fault(self,e):
        errors.append((now,self.stage,str(e)))
        super().mqtt_fault(e)
    def progress(self):
        if forced:
            if len(online)>=415 and b"JSY-MK-194G/pulse/1/name" in topics:raise Done
        elif (baseline and len(errors)>=414) or (not baseline and now>=horizon):raise Done
        if now>30000000:raise AssertionError((now,len(online),h.connections,len(errors),list(topics)))
        super().progress()
import gc
# Horloge synthétique. Le GC CPython ne modélise pas celui de l’ESP.
gc.collect=lambda:0
h=Health()
memory=Memory()
j=boot(memory)
j.save((1000,0,0,0),mask=1,checked=1,force=True)
j=boot(memory).enable_local()
for i,c in enumerate(j.counters):
    c.hw.value=lambda i=i:61 if i==0 else 0
j.checkpoint()
assert j.checked==0 and j.saved[0]==1061
original=app["LocalService"].tick
def timed_tick(self,force=False):
    # Le coût est du travail local, imputé par le code de production.
    advance(cost)
    original(self,force)
app["LocalService"].tick=timed_tick
horizon=int(os.getenv("HORIZON","17450000"))
with tempfile.TemporaryDirectory() as d,contextlib.chdir(d),open(os.devnull,"w") as out,contextlib.redirect_stdout(out):
    try: run(Wifi(),Bus(),j.counters,Web(),j,h,True)
    except Done:pass
for r in readers:r.peer.close()
print(g['PROJECT_VERSION'],cost,now,h.connections,len(errors),Counter(e[1:] for e in errors),j.checked,j.saved,topics.get(b'JSY-MK-194G/pulse/1/raw_count'),errors[-1][0]-errors[-2][0] if len(errors)>1 else None)
if forced:
    assert h.connections==415 and len(errors)==414 and j.checked & 1
    assert h.mqtt_message=="Coupure injectée"
    assert j.saved[0]==1061
elif baseline:
    assert h.connections==len(errors)==414 and not j.checked
    assert all("Limite globale" in e[2] for e in errors)
else:
    assert now>=horizon and h.connections==1 and not errors and j.checked & 1
    assert topics[b'JSY-MK-194G/pulse/1/raw_count']==b'1061'
    assert topics[b'JSY-MK-194G/system/status']==b'online'
