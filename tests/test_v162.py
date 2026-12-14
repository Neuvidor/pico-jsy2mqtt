"""Masques actifs, démarrages à froid, initialisation explicite et watchdog."""
import os, sys, tempfile, runpy, struct
from unittest.mock import Mock, patch
sys.path.insert(0,"source")
import ota, meters, index_store
from test_restore import Memory, boot

with tempfile.TemporaryDirectory() as tmp:
    index_store.MARKER = os.path.join(tmp,"marker")
    for mask in range(16):
        rows=meters.defaults()
        for i,row in enumerate(rows): row["enabled"]=bool(mask & (1<<i))
        for checked in range(16):
            j=Mock(checked=checked,fault=False)
            assert ota.required_mask(rows)==mask
            assert ota.ready_for(True,j,rows)==(checked & mask==mask)
            assert not ota.ready_for(False,j,rows)
            j.fault=True
            assert not ota.ready_for(True,j,rows)
    rows=meters.defaults()
    for row in rows[1:]: row["enabled"]=False
    for _ in range(100):
        j=boot(Memory())
        j.restore((199,None,None,None))
        assert j.checked==1 and j.saved==(199,0,0,0)
        assert ota.ready_for(True,j,rows)
        assert not ota.ready_for(True,j)
        j.absent=14
        j.counters[1].hw.value.return_value=3
        j.checkpoint()
        j.initialize_missing(1,125)
        assert j.checked==3 and j.saved==(199,128,0,0)
        try: j.initialize_missing(1,0)
        except ValueError: pass
        else: raise AssertionError("Écrasement d'index")
    j=boot(Memory())
    j.restore((199,None,None,None))
    try: j.initialize_missing(1,0)
    except ValueError: pass
    else: raise AssertionError("Zéro non vérifié")
    m=ota.Manager("1.6.6")
    m.handle({"op":"restart"},True,j,rows)
    assert m.action=="restart"
    rows[1]["enabled"]=True
    m.action=None
    try: m.handle({"op":"restart"},True,j,rows)
    except ValueError: pass
    else: raise AssertionError("OTA avec index actif inconnu")
print("OK - 256 masques et 100 démarrages à froid, aucune remise à zéro implicite")

machine=Mock()
mqtt=Mock()
with patch.dict(sys.modules,{"machine":machine,"network":Mock(),"umqtt.simple":mqtt,"ustruct":struct}):
    app=runpy.run_path("source/app.py")
run=app["supervise"]
clock=Mock()
clock.ticks_ms.return_value=0
clock.ticks_diff.side_effect=lambda a,b:a-b
run.__globals__.update(time=clock,DEBUG=False, MQTTClient=mqtt.MQTTClient)
health=app["Health"](Mock(),5)
health.progress()
clock.ticks_ms.return_value=3000
health.progress()
assert health.wdt.feed.call_count==2 and health.status()["max_loop_ms"]==3000
assert health.status()["reset_cause"]==5
health.step("http")
assert health.status()["stage"]=="http"
client=Mock()
mqtt.MQTTClient.return_value=client
app["connect_mqtt"]()
client.sock.settimeout.assert_called_once_with(5)
print("OK - watchdog alimenté par progression, télémétrie et timeout MQTT")

class Done(Exception): pass
wlan=Mock()
wlan.isconnected.return_value=True
wlan.ifconfig.return_value=("192.168.1.50","","","")
wlan.config.return_value=bytes.fromhex("001122334455")
wlan.status.return_value=-60
for _ in range(100):
    first,second=Mock(),Mock()
    first.publish.side_effect=[None,None,OSError("transport")]
    mqtt.MQTTClient.side_effect=[first,second]
    bus=Mock()
    bus.read_data.side_effect=[{"frequency":50},{"frequency":50},Done()]
    try: run(wlan,bus)
    except Done: pass
    first.sock.close.assert_called_once()
    second.publish.assert_any_call(b"JSY-MK-194G/electricity/frequency",b"50",retain=True)
print("OK - 100 ruptures MQTT suivies de reconnexion")

# 100 cycles de disparition Wi-Fi, retour et resynchronisation.
for _ in range(100):
    wlan=Mock()
    wlan.isconnected.side_effect=[True,False,False,True,True,True]
    first,second=Mock(),Mock()
    mqtt.MQTTClient.side_effect=[first,second]
    bus=Mock()
    bus.read_data.side_effect=[{"frequency":50},{"frequency":50},Done()]
    try: run(wlan,bus)
    except Done: pass
    wlan.connect.assert_called_once()
    first.sock.close.assert_called_once()
    second.publish.assert_any_call(b"JSY-MK-194G/electricity/frequency",b"50",retain=True)
print("OK - 100 ruptures Wi-Fi suivies de reconnexion")

# 10 000 modifications en mémoire, sans usure Flash.
rows=meters.defaults()
raw={"pulse/%d/count"%i:123456789 for i in range(1,5)}
for n in range(10000):
    i=n%4
    before=rows[i].copy()
    row=dict(before, enabled=not before["enabled"], weight="0.001" if n%2 else "1", name="Voie "+str(n))
    rows=meters.edit(rows,dict(index=i,before=before,row=row))
    data=meters.visible(meters.apply(raw,rows),rows)
    assert ("pulse/%d/count"%(i+1) in data)==row["enabled"]
    assert raw["pulse/%d/count"%(i+1)]==123456789
print("OK - 10000 changements de paramètres en mémoire")

# Exception fatale, persistance limitée et aucune donnée sensible enregistrée.
cwd=os.getcwd()
with tempfile.TemporaryDirectory() as tmp:
    os.chdir(tmp)
    try:
        health=app["Health"](Mock(),5)
        health.step("mqtt_publish")
        health.fatal(MemoryError("SECRET"))
        import json
        with open("last-error.json") as f: record=json.load(f)
        assert record=={"version":"1.6.6","stage":"mqtt_publish","error":"MemoryError"}
        assert app["Health"](None,5).previous==record
    finally:
        os.chdir(cwd)
print("OK - trace fatale bornée, sans donnée sensible")
