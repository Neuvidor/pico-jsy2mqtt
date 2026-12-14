"""Rejeu déterministe de la V1.6.11. Lancer chaque script dans son propre processus."""
import time,sys,runpy,struct,os
from unittest.mock import Mock,patch
sys.path.insert(0,"source")
net=Mock(STAT_CONNECTING=1)
net.WLAN.PM_NONE=0
with patch.dict(sys.modules,{"machine":Mock(),"network":net,"ustruct":struct}):
    app=runpy.run_path("source/app.py")
    from modbus_lib import ModbusJSY
now=0
time.ticks_ms=lambda:now
time.ticks_diff=lambda a,b:a-b
def advance(ms):
    global now
    now+=ms
time.sleep_ms=advance
w=Mock()
w.status.return_value=0
w.isconnected.return_value=False
h=app['Health']()
uart=Mock()
uart.write.return_value=8
uart.any.return_value=0
with patch('builtins.open',side_effect=OSError(2)):
    bus=ModbusJSY(uart,remember=True)
j=Mock(requested=False)
s=app['LocalService'](w,bus,(),None,j,h,{})
for now in (0,2000,6000):
    s.wifi()
print("Demandes connect en 6 s",w.connect.call_count)
single=w.connect.call_count==1
w.isconnected.return_value=True
s.wifi()
for error in (110,-203,-203):
    s.timeout(OSError(error))
    advance(16000)
print("Échecs consécutifs",h.radio["timeouts"])
mixed=h.radio['timeouts']==3
s.tick()
advance(15)
j.requested=True
j.service.side_effect=lambda t:advance(230)
s.tick()
j.requested=False
j.service.side_effect=None
print("Décalage émission UART (ms)",now-bus.sent_at)
advance(90)
s.tick()
print("Timeout JSY avant réception attendue",bus.stats["timeouts"])
assert single and mixed and not bus.stats['timeouts'] and now-bus.sent_at==90
# Ressources natives et redémarrage de l'écoute HTTP après une erreur de bind.
import socket,restore
from dashboard import Dashboard
idf=Mock(HEAP_DATA=4)
idf.idf_heap_info.return_value=[(4096,1024,512,512),(8192,4096,3072,1024)]
with patch.dict(sys.modules,{"esp32":idf}):
    h.sample_native(now,True)
    assert h.native["free"]==5120 and h.native["largest"]==3072
bad=Mock()
bad.bind.side_effect=OSError(-203)
with patch.object(socket,'socket',return_value=bad):
    web=Dashboard(0,"","rtc")
    assert web.server is None
    bad.close.assert_called_once()
advance(5100)
web.poll({},False,{})
assert web.server is not None
web.stop_listener()
# Erreurs d'allocation de connect() après création de la socket.
class Broken(restore.CoopSocket):
    def connect(self,*args):
        raise OSError(-203)
restore.time=time
n=lambda:len(os.listdir('/proc/self/fd')) if os.path.isdir('/proc/self/fd') else None
start=n()
with patch.object(restore,'CoopSocket',Broken):
    for _ in range(1000):
        c=restore.CooperativeMQTT(b"test","127.0.0.1",1883,None,None,60,lambda:None)
        try:
            c.connect()
            assert False
        except OSError as error:
            assert error.args==(-203,) and c.sock.raw.fileno()==-1
assert n()==start
# L'ACK est déjà dans le tampon quand le stockage rend la main.
a,b=socket.socketpair()
sock=restore.CoopSocket(a,lambda:advance(850),0.75)
b.sendall(b"ACK")
assert sock.read(3)==b"ACK"
sock.close()
b.close()
print("OK - 1000 échecs -203 injectés, IDF, réouverture HTTP, ACK pendant commit")
