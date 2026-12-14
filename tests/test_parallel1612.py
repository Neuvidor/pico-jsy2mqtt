"""Sockets TCP loopback, courtier minimal, PCNT et UART simulés, horloge accélérée."""
import sys, os, socket, struct, time, runpy, json
from unittest.mock import patch, Mock
sys.path.insert(0,"source")
from test_nvs import FakeNVS
from test_restore import boot,Memory,restore,index_store
from dashboard import Dashboard
with patch.dict(sys.modules,{"machine":Mock(),"network":Mock(),"ustruct":struct}):
    from modbus_lib import ModbusJSY
    app=runpy.run_path("source/app.py")
now=0
def advance(ms):
    global now
    now+=ms
time.ticks_ms=lambda:now
time.ticks_diff=lambda a,b:a-b
time.sleep_ms=advance
restore.time=time
frame=bytes.fromhex("""
01 03 38 00 24 1E F9 00 05 FE A3 05 8D 37 68 00 00 4F 38 00 00 03 E8 00 00
3D F1 00 00 00 00 00 00 13 89 00 24 1E F9 00 05 FE B9 05 8B 67 18 00 00 4E CA 00 00 03 E8
00 00 3D A2 C1 9E""")
class UART:
    due=None
    def init(self,**kw): pass
    def write(self,data):
        self.due=now+150
        return len(data)
    def any(self):return len(frame) if self.due and now>=self.due else 0
    def read(self,n):
        self.due=None
        return frame
def fds():
    return len(os.listdir('/proc/self/fd')) if os.path.isdir('/proc/self/fd') else None
baseline=fds()
with patch("builtins.open",side_effect=OSError(2)):
    bus=ModbusJSY(UART(),remember=True)
bus.hint=(4800,1)
nv=FakeNVS()
j=boot(Memory()).enable_local(index_store.NVSBackup(nv))
j.restore((0,0,0,0))
w=Dashboard(0,"","rtc","1.6.15")
w.journal,w.counters,w.modbus=j,j.counters,bus
w.health=app['Health']()
wifi=Mock()
wifi.isconnected.return_value=True
wifi.status.return_value=-32
svc=app['LocalService'](wifi,bus,j.counters,w,j,w.health,{})
svc.connected=True
listener=socket.socket()
listener.bind(('127.0.0.1',0))
listener.listen(2)
listener.setblocking(False)
peer=None
def drive():
    global peer
    svc()
    if not peer:
        try:peer,_=listener.accept()
        except BlockingIOError:return
        peer.setblocking(False)
    try: data=peer.recv(2048)
    except BlockingIOError:return
    if data.startswith(b'\x10'):
        peer.sendall(b'\x20\2\0\0')
    elif data==b'\xc0\0':
        if not silent:peer.sendall(b'\xd0\0')
    elif data.startswith(b'\x33'):
        off=4+int.from_bytes(data[2:4],"big")
        peer.sendall(b'\x40\2'+data[off:off+2])
sizes={}
for i in range(400):
    silent=i%4==0
    svc.begin()
    client=restore.CooperativeMQTT(b"test","127.0.0.1",listener.getsockname()[1],None,None,60,drive)
    client.connect()
    svc.mqtt=True
    k=i%4
    j.counters[k].hw.value.return_value+=1
    j.request_checkpoint()
    path=["/state","/live","/diagnostics","/live"][i%4]
    with socket.create_connection(w.server.getsockname(),timeout=1) as http:
        http.sendall(("GET "+path+" HTTP/1.0\r\n\r\n").encode())
        app['confirmed'](client,'pulse/%d/count'%(k+1),str(i//4+1).encode())
        try:
            app['check_ping'](client)
            assert not silent
        except OSError as e:
            assert silent and e.args==(110,)
        for _ in range(20):
            advance(10)
            svc.tick()
        with http.makefile("rb") as f: header,body=f.read().split(b'\r\n\r\n',1)
        assert b'200 OK' in header and json.loads(body)['version']=='1.6.15'
        sizes[path]=len(body)
    client.sock.close()
    peer.close()
    peer=None
    if i%20==19:
        wifi.isconnected.return_value=False
        assert not svc.wifi() and w.server is None
        wifi.isconnected.return_value=True
        assert svc.wifi()
        advance(100)
        svc.tick()
        assert w.server is not None
assert j.saved==(100,100,100,100) and not j.persist_errors
assert index_store.NVSBackup(nv).sequence==j.seq
assert bus.stats['valid']>300 and bus.stats['timeouts']==0
w.stop_listener()
listener.close()
print("Simulated ms",now,"valid JSY",bus.stats["valid"],"PCNT",j.saved,"HTTP",sizes,"fds",baseline,fds())
assert fds()==baseline
