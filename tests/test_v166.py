"""V1.6.6: faux TCP non bloquant, transport MQTT, service local et HTTP borné."""
import sys, os, time, struct, tempfile, runpy, errno
from unittest.mock import Mock, patch
sys.path.insert(0,"source")
import restore
import select
from dashboard import HttpSocket
sys.modules.setdefault("ustruct",struct)
from modbus_lib import ModbusJSY
from test_restore import boot, Memory
from test_nvs import FakeNVS
import index_store as store
import channels, meters
import socket
restore.time=time

class FakeSocket:
    def __init__(self, incoming=b"", blocked=0):
        self.incoming=bytearray(incoming)
        self.out=bytearray()
        self.blocked=blocked
        self.closed=False
        self.nonblocking=False
        self.part=3
    def setblocking(self, flag):
        assert flag is False
        self.nonblocking=True
    def connect(self, address):
        assert address==("192.168.1.83",1883)
        raise OSError(errno.EINPROGRESS)
    def send(self,data):
        n=min(self.part,len(data))
        self.out.extend(data[:n])
        return n
    def recv(self,n):
        n=min(n,self.part,len(self.incoming))
        if not n:
            raise OSError(errno.EAGAIN)
        value=bytes(self.incoming[:n])
        del self.incoming[:n]
        return value
    def close(self):
        self.closed=True

class Poll:
    def register(self,raw,flags):
        self.raw,self.flags=raw,flags
    def modify(self,raw,flags):
        self.flags=flags
    def unregister(self,raw):
        pass
    def poll(self,ms):
        assert ms==0
        if self.raw.blocked:
            self.raw.blocked-=1
            return []
        if self.flags==select.POLLIN and not self.raw.incoming:
            return []
        return [(self.raw,self.flags)]

clock=[0]
calls=[0]
def pump():
    calls[0]+=1
def sleep(ms):
    clock[0]+=ms

with patch.object(time,"ticks_ms",side_effect=lambda:clock[0],create=True), patch.object(time,"ticks_diff",side_effect=lambda a,b:a-b,create=True), patch.object(time,"sleep_ms",side_effect=sleep,create=True), patch("select.poll",side_effect=Poll):
    sock=FakeSocket(b"\x20\x02\0\0", blocked=20)
    with patch("socket.socket",return_value=sock):
        c=restore.CooperativeMQTT(b"test","192.168.1.83",1883,b"u",b"p",60,pump)
        c.set_last_will(b"status",b"offline",True)
        c.connect(timeout=3)
    assert sock.nonblocking and sock.out.startswith(b"\x10")
    assert b"MQTT\x04\xe6" in sock.out and b"offline" in sock.out
    assert calls[0]>=20 and clock[0]>=100
    c.publish(b"test/value",b"123",retain=True)
    assert sock.out.endswith(b"\x31\x0f\0\x0atest/value123")
    sock.incoming.extend(b"\xd0\0")
    c.ping()
    assert c.sock.read(2)==b"\xd0\0"
    c.sock.close()
    assert sock.closed
    # Broker muet, connexion secondaire n'immobilise pas le service.
    for i in range(100):
        sock=FakeSocket()
        start=clock[0]
        before=calls[0]
        with patch("socket.socket",return_value=sock):
            c=restore.CooperativeMQTT(b"restore","192.168.1.83",1883,None,None,60,pump)
            try: c.connect(timeout=3)
            except OSError: pass
            else: raise AssertionError("CONNACK absent accepté")
        assert 3000<=clock[0]-start<=3005 and calls[0]-before>=500
        assert sock.closed
    for host in ("broker.local","256.1.1.1","1.2.3","1.2.x.4"):
        try: restore.ipv4(host)
        except ValueError: pass
        else: raise AssertionError("DNS bloquant autorisé")
    # HTTP: tous les octets malgré des écritures courtes et borne globale.
    sock=FakeSocket(b"abc",blocked=3)
    hs=HttpSocket(sock,lambda:clock[0],lambda a,b:a-b,budget=100)
    assert hs.recv(3)==b"abc"
    assert hs.write(b"abcdefgh")==8 and sock.out==b"abcdefgh"
    start=clock[0]
    try: hs.recv(1)
    except OSError: pass
    else: raise AssertionError("Attente HTTP non bornée")
    assert clock[0]-hs.start<=105

    # Service réel entre les attentes: Modbus, NVS, HTTP continuent.
    with patch.dict(sys.modules,{"machine":Mock(),"network":Mock(STAT_CONNECTING=1001),"ustruct":struct}):
        app=runpy.run_path("source/app.py")
    wlan=Mock()
    wlan.isconnected.return_value=True
    wlan.ifconfig.return_value=("192.168.1.228","","","")
    wlan.status.return_value=-62
    web=Mock(rows=channels.defaults(),meter_rows=meters.defaults())
    bus=Mock()
    bus.read_data.return_value={"frequency":50}
    with tempfile.TemporaryDirectory() as tmp:
        store.MARKER=os.path.join(tmp,"marker")
        j=store.nvs_rtc(Memory(),store.FlashBackup(os.path.join(tmp,"old")),FakeNVS())
        with patch.dict(sys.modules,{"machine":Mock()}):
            j.attach(boot(Memory()).counters)
        j.restore((199,None,None,None))
        svc=app["LocalService"](wlan,bus,j.counters,web,j,None,{})
        svc.wifi()
        svc.begin()
        sock=FakeSocket()
        before=web.poll.call_count
        with patch("socket.socket",return_value=sock):
            c=restore.CooperativeMQTT(b"restore","192.168.1.83",1883,None,None,60,svc)
            try: c.connect(timeout=3)
            except OSError: pass
            else: raise AssertionError("CONNACK absent")
        assert web.poll.call_count-before>=20 and bus.read_data.call_count>=5
        assert j.flash.record is not None and not j.flash_pending
        assert web.poll.call_args.args[0]["pulse/1/count"]==199
        assert web.poll.call_args.args[1] is False
        # Wi-Fi down: aucun sleep de plusieurs secondes ni boucle d'attente.
        wlan.isconnected.return_value=False
        start=clock[0]
        for _ in range(100):
            assert not svc.wifi()
            svc.tick()
            sleep(25)
        assert clock[0]-start==2500 and wlan.connect.call_count<=2
        # Pas de hard=False sur le vrai contrat d'API (mock strict).
        for c in j.counters:
            assert "hard" not in c.pin.irq.call_args.kwargs
        # Reprise de la configuration JSY déjà identifiée.
        cwd=os.getcwd()
        os.chdir(tmp)
        try:
            u=Mock()
            m=ModbusJSY(u,remember=True)
            m.remember_link(4800,1)
            assert not os.path.exists("jsy-link.json")
            m.remember_link(4800,1)
            assert os.path.exists("jsy-link.json")
            m=ModbusJSY(u,remember=True)
            assert m.baudrate==4800 and m.unit_id==1
            u.init.assert_called_with(baudrate=4800)
            m._exchange=lambda a,b:None
            for _ in range(3): m.read_data()
            assert m.unit_id is None and m.cursor==0
        finally:
            os.chdir(cwd)
print("OK - 100 CONNACK muets, TCP non bloquant, HTTP partiel, service local, Wi-Fi et cache JSY")

# Intégration du chemin de production (pas l'adaptateur umqtt historique).
def frame(op, body):
    return bytes((op,))+restore.encode_length(len(body))+body

class Broker:
    def __init__(self):
        self.retained={}
        self.sessions=[]
        self.published=[]
        self.main_silent=1
        self.restore_silent=1
    def open(self,*args):
        sock=BrokerSocket(self)
        self.sessions.append(sock)
        return sock

class BrokerSocket(FakeSocket):
    def __init__(self,broker):
        super().__init__()
        self.broker=broker
        self.tx=bytearray()
        self.part=37
    def send(self,data):
        n=super().send(data)
        self.tx.extend(data[:n])
        while len(self.tx)>=2:
            size=0
            offset=1
            shift=0
            while offset<len(self.tx):
                b=self.tx[offset]
                offset+=1
                size|=(b&127)<<shift
                if b<128: break
                shift+=7
            else: break
            if len(self.tx)<offset+size: break
            op=self.tx[0]
            body=bytes(self.tx[offset:offset+size])
            del self.tx[:offset+size]
            self.packet(op,body)
        return n
    def packet(self,op,body):
        b=self.broker
        if op==0x10:
            restore_session=b"-restore" in body
            if restore_session and b.restore_silent:
                b.restore_silent-=1
                return
            if not restore_session and b.main_silent:
                b.main_silent-=1
                return
            self.incoming.extend(b"\x20\x02\0\0")
        elif op==0x82:
            pid=body[:2]
            at=2
            topics=[]
            while at<len(body):
                n=int.from_bytes(body[at:at+2],"big")
                topics.append(body[at+2:at+2+n])
                at+=n+3
            self.incoming.extend(frame(0x90,pid+bytes(len(topics))))
            for topic in topics:
                if topic in b.retained:
                    self.incoming.extend(frame(0x31,restore.mqtt_string(topic)+b.retained[topic]))
        elif op==0xc0:
            self.incoming.extend(b"\xd0\0")
        elif op in (0x30,0x31,0x33):
            n=int.from_bytes(body[:2],"big")
            topic=body[2:2+n]
            start=2+n
            if op==0x33:
                self.incoming.extend(frame(0x40,body[start:start+2]))
                start+=2
            value=body[start:]
            b.published.append((topic,value))
            if value:
                b.retained[topic]=value
            else:
                b.retained.pop(topic,None)
        else:
            raise AssertionError("Trame inattendue "+str(op))

with tempfile.TemporaryDirectory() as tmp, patch.object(time,"ticks_ms",side_effect=lambda:clock[0],create=True), patch.object(time,"ticks_diff",side_effect=lambda a,b:a-b,create=True), patch.object(time,"sleep_ms",side_effect=sleep,create=True), patch("select.poll",side_effect=Poll):
    cwd=os.getcwd()
    os.chdir(tmp)
    try:
        store.MARKER="marker"
        nvs=FakeNVS()
        j=store.nvs_rtc(Memory(),store.FlashBackup("old"),nvs)
        with patch.dict(sys.modules,{"machine":Mock()}):
            j.attach(boot(Memory()).counters)
        j.restore((199,10,20,30))
        assert j.flash_tick(clock[0])
        j=store.nvs_rtc(Memory(),store.FlashBackup("old"),FakeNVS(nvs.durable))
        with patch.dict(sys.modules,{"machine":Mock()}):
            j.attach(boot(Memory()).counters)
        broker=Broker()
        prefix=b"JSY-MK-194G/"
        for i,count in enumerate(j.saved,1):
            base=prefix+("pulse/%d/"%i).encode()
            broker.retained[base+b"raw_count"]=str(count).encode()
            broker.retained[base+b"revision"]=b"7:"+str(count).encode()+b":"+b"a"*32
        app["supervise"].__globals__.update(MQTT_BROKER="192.168.1.83",DEBUG=False)
        wlan=Mock()
        wlan.isconnected.return_value=True
        wlan.ifconfig.return_value=("192.168.1.228","","","")
        wlan.config.return_value=bytes.fromhex("001122334455")
        wlan.status.return_value=-62
        web=Mock(rows=channels.defaults(),meter_rows=meters.defaults(),ota=None,sync_pending=False)
        measurements={"frequency":50}
        for i in (1,2):
            for field in ("voltage","current","power","power_factor","energy_pos","energy_neg"):
                measurements["ch%d_%s"%(i,field)]=i*10
        class StopTest(BaseException): pass
        bus=Mock()
        def measure():
            n=bus.read_data.call_count
            if n==30:
                j.counters[0].hw.value.return_value=1
                j.checkpoint(object())
            if n>165:
                raise StopTest()
            return measurements.copy()
        bus.read_data.side_effect=measure
        with patch("socket.socket",side_effect=broker.open):
            try:
                app["supervise"](wlan,bus,j.counters,web,j,cooperative=True)
            except StopTest:
                pass
        assert broker.main_silent==broker.restore_silent==0
        assert j.checked==15 and j.saved[0]==200
        assert broker.retained[prefix+b"pulse/1/raw_count"]==b"200"
        assert broker.retained[prefix+b"system/status"]==b"online"
        assert broker.retained[prefix+b"pulse/status"]==b"online"
        assert broker.retained[prefix+b"system/version"]==b"1.6.6"
        assert len(broker.retained)==51, len(broker.retained)
        assert any(not row.args[1] for row in web.poll.call_args_list)
        assert any(row.args[1] for row in web.poll.call_args_list)
        assert web.poll.call_count>=165
        assert len(broker.sessions)>=4
    finally:
        os.chdir(cwd)
print("OK - supervise production: reprise de deux brokers muets, index 200, HTTP maintenu et 51 topics")
