"""Tester ensemble le service coopératif, le transport MQTT, le PCNT et HTTP."""
import os, sys, struct, socket, runpy, time, tempfile
from unittest.mock import Mock, patch
sys.path.insert(0,"source")
import index_store as store
from test_nvs import FakeNVS
from test_restore import boot, Memory, restore
from dashboard import Dashboard
with patch.dict(sys.modules,{"machine":Mock(),"network":Mock(),"ustruct":struct}):
    from modbus_lib import ModbusJSY
    app = runpy.run_path("source/app.py")

now = 0
time.ticks_ms = lambda: now
time.ticks_diff = lambda a,b: a-b
def advance(ms):
    global now
    now += ms
time.sleep_ms = advance
restore.time = time
j = boot(Memory()).enable_local(store.NVSBackup(FakeNVS()))
j.restore((0,0,1250,0))
assert j.service(0)
with patch.object(store,"crc",wraps=store.crc) as checksum:
    for n in range(10000):
        j.request_checkpoint()
        j.service(n*250)
    assert checksum.call_count == 0
commits = j.flash.nvs.commits
j.counters[2].hw.value.return_value=1
j.request_checkpoint()
assert j.flash.nvs.commits == commits
uart = Mock()
uart.any.return_value = 0
uart.write.return_value = 8
with patch("builtins.open",side_effect=OSError(2)):
    bus=ModbusJSY(uart,remember=True)
assert bus.unit_id==1 and bus.baudrate==4800
wlan=Mock()
wlan.isconnected.return_value=True
web=Dashboard(0,"","rtc","1.6.9")
web.journal=j
web.counters=j.counters
web.modbus=bus
web.health=app["Health"]()
svc=app["LocalService"](wlan,bus,j.counters,web,j,None,{})
svc.connected=svc.mqtt=True
svc.begin()
http=socket.create_connection(("127.0.0.1",web.server.getsockname()[1]))
http.sendall(b"GET /diagnos")
a,b=socket.socketpair()
client=Mock(pid=0)
client.sock=restore.CoopSocket(a,svc,0.75)
# Le serveur local n'envoie sa réponse qu'après la fenêtre du premier échange UART.
for i in range(1000):
    if i%100==0:svc.begin()
    if i==50:http.sendall(b"tics HTTP/1.0\r\n\r\n")
    b.sendall(bytes((64,2))+struct.pack(">H",i+1))
    app["confirmed"](client,"pulse/3/count",b"1251")
    assert b.recv(512)[0]==51
    advance(10)
assert j.saved[2]==1251 and j.flash.nvs.commits==commits+1
assert all(x.args[0][0]==1 for x in uart.write.call_args_list)
assert bus.stats["timeouts"]>20 and bus.unit_id==1
http.settimeout(1)
answer=http.recv(8192)
assert b"200 OK" in answer and b'"uart"' in answer
http.close()
client.sock.close()
b.close()
for i in range(2500):
    svc.tick()
    advance(10)
assert any(x.args[0][0]==2 for x in uart.write.call_args_list)
# Servir toute la page par fragments pendant les recherches UART.
http=socket.create_connection(("127.0.0.1",web.server.getsockname()[1]))
http.sendall(b"GET / HTTP/1.0\r\n\r\n")
with patch("builtins.open",wraps=open):
    cwd=os.getcwd()
    try:
        os.chdir("source")
        for i in range(90):
            svc.tick()
            advance(10)
        http.settimeout(1)
        data=http.makefile("rb").read()
        assert data.split(b"\r\n\r\n",1)[1]==open("index.html","rb").read()
    finally:
        os.chdir(cwd)
http.close()
web.server.close()
print("OK - 10000 contrôles sans CRC, 1000 PUBACK, UART muet, diagnostic fragmenté et page intégrale")
