"""V1.6 : sessions, migration et republication complète après réglage."""
import json
import os
import runpy
import struct
import sys
import tempfile
from unittest.mock import Mock, patch
sys.path.insert(0, "source")
import channels
import meters
from dashboard import Dashboard

def request(web, path, data=None, token=None, raw=None, cache=None):
    sock = Mock()
    headers = ("X-Session: "+token+"\r\n") if token else ""
    if data is None:
        packet = ("GET "+path+" HTTP/1.1\r\n"+headers+"\r\n").encode()
    else:
        body = json.dumps(data).encode()
        packet = ("POST "+path+" HTTP/1.1\r\n"+headers+"Content-Length: "+str(len(body))+"\r\n\r\n").encode()+body
    sock.recv.return_value = packet
    web.handle(sock, raw or {}, True, cache if cache is not None else {})
    return sock.write.call_args_list[0].args[0].split()[1], json.loads(sock.write.call_args_list[1].args[0])

cwd = os.getcwd()
with tempfile.TemporaryDirectory() as tmp:
    os.chdir(tmp)
    legacy = [{k:v for k,v in r.items() if k!="allow_negative"} for r in channels.defaults()]
    legacy[0].update(name="PAC",positive="Entrée",negative="Sortie",invert=True)
    legacy[1].update(enabled=False,color="#abcdef")
    with open(channels.LEGACY_PATH,"w") as f:
        json.dump(legacy,f)
    web = Dashboard(0, "secret", "rtc", "1.6.1")
    try:
        assert web.rows[0]["name"]=="PAC" and web.rows[0]["allow_negative"]
        assert "positive" not in web.rows[0] and web.rows[1]["color"]=="#abcdef"
        assert request(web,"/channels",web.rows)[0]==b"403"
        assert request(web,"/ota",{"op":"restart"})[0]==b"403"
        web.now = lambda: 1000
        status,result=request(web,"/login",{"key":"secret"})
        assert status==b"200" and len(result["token"])==48
        token=result["token"]
        assert request(web,"/state",token=token)[1]["authenticated"]
        assert not request(web,"/state")[1]["authenticated"]
        cache={"pulse/2/count":42,"ch1_power":-5}
        draft=[dict(r) for r in web.rows]
        draft[0]["allow_negative"]=False
        assert request(web,"/channels",draft,token,cache=cache)[0]==b"200"
        assert not cache and web.sync_pending
        assert channels.apply({"ch1_power":5,"ch1_energy_pos":7,"ch1_energy_neg":2},web.rows)=={"ch1_power":0,"ch1_energy_pos":2,"ch1_energy_neg":7}
        assert channels.load()==draft
        with open(channels.LEGACY_PATH) as f:
            assert json.load(f)==legacy
        web.sync_pending=False
        assert request(web,"/channels",draft,token)[0]==b"200" and not web.sync_pending
        web.now=lambda:1801000
        assert not request(web,"/state",token=token)[1]["authenticated"]
        assert request(web,"/channels",draft,token)[0]==b"403"
        token=request(web,"/login",{"key":"secret"})[1]["token"]
        assert request(web,"/logout",{},token)[0]==b"200"
        assert request(web,"/channels",draft,token)[0]==b"403"
        for _ in range(5): assert request(web,"/login",{"key":"wrong"})[0]==b"403"
        assert request(web,"/login",{"key":"secret"})[0]==b"429"
        web.now=lambda:1831000
        token=request(web,"/login",{"key":"secret"})[1]["token"]
        before=web.meter_rows[0].copy()
        edit=dict(index=0,before=before,row=dict(before,enabled=False))
        web.journal=Mock(checked=0)
        assert request(web,"/meters",edit,token)[0]==b"409"
        web.journal=None
        assert request(web,"/meters",edit,token)[0]==b"200" and web.sync_pending
        assert meters.visible({"pulse/1/count":10,"pulse/2/count":20},web.meter_rows)=={"pulse/2/count":20}
    finally:
        web.server.close()
        os.chdir(cwd)
print("OK - login/logout, expiration, limitation de tentatives, migration et filtrage")

machine=Mock()
mqtt=Mock()
with patch.dict(sys.modules,{"machine":machine,"network":Mock(),"umqtt.simple":mqtt,"ustruct":struct}):
    app=runpy.run_path("source/app.py")
run=app["supervise"]
clock=Mock()
clock.ticks_ms.return_value=0
clock.ticks_diff.return_value=0
run.__globals__.update(time=clock,DEBUG=False)
from test_restore import wire
client=wire(Mock())
mqtt.MQTTClient.return_value=client
wlan=Mock()
wlan.isconnected.return_value=True
wlan.ifconfig.return_value=("192.168.1.50","","","")
wlan.config.return_value=bytes.fromhex("001122334455")
wlan.status.return_value=-62
web=Mock()
web.rows=channels.defaults()
web.meter_rows=meters.defaults()
web.ota=None
web.sync_pending=False
sample={"ch1_power":50,"ch2_power":60,"frequency":50}
counters=[]
for i in range(1,5):
    c=Mock()
    def snapshot(data,i=i):
        data.update({"pulse/%d/count"%i:10*i,"pulse/%d/total"%i:str(10*i),"pulse/%d/unit"%i:"imp"})
    c.snapshot.side_effect=snapshot
    counters.append(c)
journal=Mock(checked=15,needs_check=False,protected=False,fault=False)
journal.operations=[b"a"*16]*4
journal.revision.return_value=1
class Done(Exception): pass
bus=Mock()
bus.read_data.side_effect=[sample,sample,sample,sample,Done()]
def poll(data,mqtt,cache):
    if bus.read_data.call_count==2:
        web.rows[0]["name"]="PAC"
        web.sync_pending=True
    if bus.read_data.call_count==3:
        web.meter_rows[0]["enabled"]=False
        web.rows[1]["enabled"]=False
        web.sync_pending=True
web.poll.side_effect=poll
try: run(wlan,bus,counters,web,journal)
except Done: pass
def payloads(suffix):
    return [c.args[1] for c in client.publish.call_args_list if c.args[0]==("JSY-MK-194G/"+suffix).encode()]
assert payloads("system/version")==[b"1.6.1"]*3
assert payloads("system/status")==[b"online"]*3
assert payloads("electricity/1/power")==[b"50"]*3
assert payloads("electricity/2/power")==[b"60",b"60",b""]
assert payloads("electricity/2/name")[-1]==b""
assert payloads("pulse/1/raw_count")==[b"10",b"10",b""]
assert payloads("pulse/1/revision")[-1]==b""
assert payloads("pulse/1/count")==[b""]
assert payloads("pulse/2/raw_count")==[b"20"]*3
assert payloads("pulse/2/status")==[b"online"]*3
assert payloads("pulse/1/status")==[b"online",b"online",b""]
assert not web.sync_pending
assert all(c.snapshot.call_count==4 for c in counters)
print("OK - republication complète, nettoyage retained et comptage des voies désactivées")
