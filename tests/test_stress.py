"""Depuis la racine, python3 tests/test_stress.py. Aucun accès au réseau."""
import os
import random
import struct
import runpy
import tempfile
from test_restore import Memory, ACK, frame, revision, index_store, legacy_frame
from test_commission import scan
from index_store import Journal, SLOT, EMPTY, crc
from pulses import PulseInput
from restore import encode_length


class PCNT:
    v = 0

    def value(self):
        return self.v


def start(memory):
    j = Journal(memory)
    j.counters = []
    for value in j.saved:
        c = PulseInput.__new__(PulseInput)
        c.base, c.offset, c.hw = value, 0, PCNT()
        j.counters.append(c)
    return j


old = (10, 20, 1250, 40)
broker = (10, 20, 1251, 40)


def nominal():
    rng = random.Random(125)
    m = Memory()
    j = start(m)
    expected = [0]*4
    j.restore(expected)
    remote = j.saved
    resets = 0
    for _ in range(100000):
        i = rng.randrange(4)
        expected[i] += 1
        j.counters[i].hw.v += 1
        j.checkpoint()
        if rng.randrange(10) == 0:
            remote = j.saved
        if rng.randrange(50) == 0:
            j = start(m)
            j.restore(remote)
            resets += 1
        assert j.saved == tuple(expected)
    print("100000 impulsions,", resets, "redémarrages")


def flips():
    m = Memory()
    j = start(m)
    j.restore(old)
    j.counters[2].hw.v = 1
    j.checkpoint()
    original = m.image
    for repeat in (False, True):
        for bit in range(len(original)*8):
            z = bytearray(original)
            z[bit//8] ^= 1 << (bit%8)
            m.image = bytes(z)
            j = start(m)
            j.counters[2].hw.v = 2
            j.checkpoint()
            if repeat:
                j = start(m)
            assert j.diagnostics()["pending"][2] == 2
            j.restore(broker)
            assert j.saved == (10,20,1253,40), (bit,repeat,j.saved)
    print(len(original)*16, "scénarios de corruption")


class Cut(BaseException):
    pass


class Torn(Memory):
    step = -10

    def write_slot(self, n, data):
        self.step += 1
        if self.step == self.target:
            pos = n*SLOT
            super().write_slot(n, data[:self.size]+self.image[pos+self.size:pos+SLOT])
            raise Cut()
        super().write_slot(n,data)


def cuts():
    for target in (1,2):
        for size in range(SLOT+1):
            m = Torn()
            m.target, m.size = target, size
            j = start(m)
            j.counters[2].hw.v = 2
            j.checkpoint()
            m.step = 0
            try:
                j.restore(old)
                raise AssertionError("Coupure non injectée")
            except Cut:
                pass
            m.step = -10
            j = start(m)
            j.restore(old)
            assert j.saved == (10,20,1252,40), (target,size,j.saved)
    print(2*(SLOT+1), "interruptions d’écriture")


def isolation():
    for size in (3,120,128,200,4096,64000):
        for field in ("raw_count","revision"):
            topic = ("JSY-MK-194G/pulse/3/"+field).encode()
            body = struct.pack(">H",len(topic))+topic+b"x"*size
            bad = b"1"+encode_length(len(body))+body
            data = ACK
            for i,n in enumerate(broker,1):
                data += bad if i==3 and field=="raw_count" else frame(i,n)
                data += bad if i==3 and field=="revision" else revision(i,n)
                data += legacy_frame(i,0)
            j = start(Memory())
            scan(j,data,0)
            assert j.checked == 11 and j.saved == (10,20,0,40)
            assert "invalide" in j.diagnostics()["states"][2]
            j.restore(broker)
            assert j.checked == 15 and j.saved == broker
    print("12 messages invalides isolés")


def oversized():
    import json
    from unittest.mock import Mock
    from dashboard import Dashboard
    j = start(Memory())
    topic = b"JSY-MK-194G/pulse/3/raw_count"
    scan(j,ACK+b"1"+encode_length(70000)+struct.pack(">H",len(topic))+topic,0)
    assert j.skip == {topic}
    packet = bytes((144,13,0,1))+bytes(11)
    for i,n in enumerate(broker,1):
        if i != 3:
            packet += frame(i,n)
        packet += revision(i,n)
        packet += legacy_frame(i,0)
    scan(j,packet,30000)
    assert j.checked == 11 and not j.skip
    page = Dashboard.__new__(Dashboard)
    page.journal, page.rows, page.storage, page.version = j, [], "rtc", "1.6.5"
    client = Mock()
    client.recv.return_value = b"GET /state HTTP/1.0\r\n\r\n"
    page.handle(client,{},True,{})
    result = json.loads(client.write.call_args.args[0])
    assert result["journal"]["states"][2] == "Index MQTT invalide"
    scan(j,ACK+b"".join(frame(i,n)+revision(i,n)+legacy_frame(i,0) for i,n in enumerate(broker,1)),60000)
    assert j.saved == broker and j.checked == 15


def migration():
    m = Memory()
    for tag,count in ((b"P1",1252),(b"P0",2)):
        raw = tag + struct.pack("<IQQQQ",17,0,0,count,0)
        m.image = bytes(40)+raw+crc(raw)+EMPTY[80:]
        j = start(m)
        j.restore(old)
        assert start(m).saved[2] == 1252


class Socket:
    pid = 0
    stop = 0
    i = 0

    def write(self,p):
        self.i += 1
        if self.i == self.stop and not self.delivered:
            raise OSError()
        n = int.from_bytes(p[2:4],"big")
        self.data[p[4:4+n].decode().split("/")[-1]] = p[6+n:]
        self.ack = bytes((64,2))+p[4+n:6+n]
        return len(p)

    def read(self,n):
        if self.i == self.stop:
            raise OSError()
        return self.ack


def mqtt():
    app = runpy.run_path("tests/test_network.py")["app"]
    s = Socket()
    s.sock, s.data = s, {}
    for k in range(70000):
        app["confirmed"](s,"pulse/3/count",str(k).encode())
    assert s.pid == 4465
    for stop in (1,2,3):
        for delivered in (False,True):
            s.i, s.stop, s.delivered = 0, stop, delivered
            s.data = {"raw_count":b"1250","revision":b"1:1250:"+b"a"*32}
            j = start(Memory())
            j.restore(old)
            try:
                app["publish_batch"](s,{"pulse/3/count":1252,"pulse/3/total":"1252"},[],{},j)
                raise AssertionError("Coupure non injectée")
            except OSError:
                pass
            payload = ACK
            for i,n in enumerate(old,1):
                payload += frame(i,int(s.data["raw_count"]) if i==3 else n)
                payload += revision(i,int(s.data["revision"].split(b":")[1]) if i==3 else n)
                payload += legacy_frame(i,0)
            j = start(Memory())
            scan(j,payload,0)
            assert j.saved[2] == (1250 if stop==1 and not delivered else 1252)
    print("70000 PUBACK et 6 interruptions MQTT")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        index_store.MARKER = os.path.join(tmp,"flag")
        migration()
        oversized()
        isolation()
        cuts()
        flips()
        nominal()
        mqtt()
        print("OK - stress V1.6.5")
