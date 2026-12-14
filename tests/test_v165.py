"""Diagnostic borné: phases distinctes, erreurs, mémoire et HTTP."""
import os, sys, tempfile, time, runpy, struct, json, gc
from unittest.mock import Mock, patch
sys.path.insert(0,"source")
from test_restore import Memory, boot
from test_nvs import FakeNVS
import index_store as store
from dashboard import Dashboard

machine=Mock()
with patch.dict(sys.modules, {"machine":machine, "network":Mock(),
                              "umqtt.simple":Mock(), "ustruct":struct}):
    app=runpy.run_path("source/app.py")
Health=app["Health"]
clock=[0]
with tempfile.TemporaryDirectory() as tmp, patch.object(time,"ticks_ms",side_effect=lambda:clock[0],create=True), patch.object(time,"ticks_diff",side_effect=lambda a,b:a-b,create=True):
    cwd=os.getcwd()
    os.chdir(tmp)
    try:
        h=Health(Mock(),1)
        h.progress()
        h.step("mqtt_connect")
        clock[0]+=5000
        h.step("mqtt_values")
        clock[0]+=54000
        h.mqtt_fault(OSError(110))
        h.step("mqtt_close")
        h.progress()
        s=h.details()
        assert s["stages"]["mqtt_connect"]==[1,5000,5000,1]
        assert s["stages"]["mqtt_values"]==[1,54000,54000,1]
        assert s["health"]["max_loop_ms"]==59000
        assert s["health"]["error_stage"]=="mqtt_values" and s["health"]["error_errno"]==110
        assert s["last_slow"]["stage"]=="mqtt_values"
        with open("last-slow.json") as f: record=json.load(f)
        assert record["stage"]=="mqtt_values" and record["ms"]==54000
        # No diagnostic flash write per operation; 100k transitions bounded.
        before=os.stat("last-slow.json").st_mtime_ns
        for i in range(100000):
            h.step("modbus")
            clock[0]+=1
            h.step("http")
            clock[0]+=1
        h.progress()
        assert len(h.stage_count)==len(h.STAGES)==24
        assert h.details()["stages"]["modbus"][0]==100000
        assert h.details()["stages"]["modbus"][2]==1
        assert os.stat("last-slow.json").st_mtime_ns==before
        h.step("http")
        clock[0]+=1500
        h.step("loop")
        h.progress()
        assert os.stat("last-slow.json").st_mtime_ns==before
        clock[0]+=300000
        h.progress()
        assert Health(None,5).previous_slow["stage"]=="http"
        # Test réel du serveur HTTP avec socket simulée, sans exposer de secrets.
        web=Dashboard.__new__(Dashboard)
        web.health=h
        web.journal=None
        web.server=Mock()
        client=Mock()
        client.recv.return_value=b"GET /diagnostics HTTP/1.0\r\n\r\n"
        client.write.side_effect=len
        web.server.accept.return_value=(client,None)
        web.poll({},True,{})
        body=json.loads(client.write.call_args_list[-1].args[0])
        assert body["version"]=="1.6.6" and "stages" in body
        assert h.http_requests==1 and h.http_last_status==200 and h.http_route=="diagnostics"
        client.recv.return_value=b""
        web.poll({},True,{})
        assert h.http_empty==1
        client.recv.side_effect=OSError(110)
        web.poll({},True,{})
        assert h.http_errors==1 and h.http_errno==110
        assert h.http_last_status==400
        client.recv.side_effect=None
        client.recv.return_value=b"GET /diagnostics HTTP/1.0\r\n\r\n"
        client.write.side_effect=lambda data:len(data)-1
        web.poll({},True,{})
        assert h.http_write_errors==2
        # NVS timing also captures writes initiated by the callback.
        store.MARKER="marker"
        j=store.nvs_rtc(Memory(),store.FlashBackup("legacy"),FakeNVS())
        with patch.dict(sys.modules,{"machine":Mock()}):
            j.attach(boot(Memory()).counters)
        j.restore((199,0,0,0))
        j.flash.nvs.on_commit=lambda:clock.__setitem__(0,clock[0]+12)
        assert j.flash_tick(clock[0])
        assert j.persist_calls==1 and j.persist_max_ms==24
        j.flash.nvs.fail_commit=True
        j.counters[0].hw.value.return_value=1
        j.checkpoint(object())
        assert j.persist_calls==2 and j.persist_errors==1 and j.persist_last_ms==12
        assert j.diagnostics()["persist_max_ms"]==24
        # GC and heap sampling under a simulated allocator.
        with patch.object(gc,"mem_free",return_value=65000,create=True), patch.object(gc,"mem_alloc",return_value=42000,create=True), patch.object(gc,"collect",side_effect=lambda:clock.__setitem__(0,clock[0]+9)):
            h.collect()
        assert h.gc_last==9 and h.gc_free==65000 and h.gc_alloc==42000
    finally:
        os.chdir(cwd)
print("OK - 100000 phases bornées, durées MQTT/GC/NVS, erreurs HTTP et traces limitées")
