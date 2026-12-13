"""Reprise à froid avec trames MQTT 3.1.1, sans ESP ni broker."""
import io
import struct
import sys
from unittest.mock import Mock, patch
sys.path.insert(0, "source")
import index_store
import tempfile
_marker_dir = tempfile.TemporaryDirectory()
index_store.MARKER = _marker_dir.name + "/test.flag"
import restore
from index_store import Journal, EMPTY, startup_journal
from pulses import PulseInput

restore.time = Mock()
restore.time.ticks_diff.return_value = 0

class Memory:
    image = EMPTY
    def read(self):
        return self.image
    def write_slot(self, n, data):
        start = n * len(data)
        self.image = self.image[:start] + data + self.image[start+len(data):]

def boot(memory):
    j = Journal(memory)
    inputs = []
    for i in range(4):
        c = PulseInput.__new__(PulseInput)
        c.base = c.offset = 0
        c.hw = Mock()
        c.hw.value.return_value = 0
        c.pin = Mock()
        c.edge = "falling"
        c.factor, c.decimals, c.unit = 25, 2, "L"
        c.prefix = "pulse/%d/" % (i+1)
        inputs.append(c)
    with patch.dict(sys.modules, {"machine": Mock()}):
        j.attach(inputs)
    return j

ACK = b"\x90\x0a\0\1" + bytes(8)
def frame(i, value, op=0x31):
    topic = ("JSY-MK-194G/pulse/%d/count" % i).encode()
    body = struct.pack(">H", len(topic)) + topic + str(value).encode()
    return bytes([op, len(body)]) + body

def reader(packet):
    client = Mock()
    client.sock.read.side_effect = io.BytesIO(packet).read
    client.sock.write.side_effect = len
    return client

partial = ACK + frame(4, 0) + frame(1, 21) + frame(2, 45)
def revision(i, count):
    topic = ("JSY-MK-194G/pulse/%d/revision" % i).encode()
    body = struct.pack(">H",len(topic)) + topic + b"7:" + str(count).encode() + b":" + b"a"*32
    return bytes([0x31, len(body)]) + body

complete = partial + frame(3, 1250) + b"".join(revision(i+1,n) for i,n in enumerate([21,45,1250,0]))


def wire(client):
    # Reconstituer les publications QoS 1 reçues côté broker de test.
    client.pid = 0
    def write(packet):
        assert packet[0] == 0x33
        size = int.from_bytes(packet[2:4], "big")
        assert packet[1] == len(packet)-2
        topic = packet[4:4+size]
        pid = packet[4+size:6+size]
        assert int.from_bytes(pid,"big") == client.pid
        client.publish(topic, packet[6+size:], retain=True, qos=1)
        return len(packet)
    client.sock.write.side_effect = write
    client.sock.read.side_effect = lambda n: b"\xd0\0" if n==2 else b"\x40\x02"+struct.pack(">H",client.pid)
    return client

def test_recovery():
    memory = Memory()
    j = boot(memory)
    assert not j.ready
    j.counters[2].hw.value.return_value = 1
    j.checkpoint()
    j = boot(memory)
    assert not j.ready and j.saved == (0, 0, 1, 0)
    j.counters[2].hw.value.return_value = 1
    for bad in [b"", partial, partial + frame(3, 1, 0x30), partial + frame(3, -1),
                partial + frame(3, "1.5"), partial + frame(3, 1 << 64),
                complete.replace(ACK, ACK[:-1]+b"\x80"), partial + frame(4, 3)]:
        client = reader(bad)
        restore.recover(client, "JSY-MK-194G", j, "1.2.5")
        client.sock.close.assert_called_once()
        assert not j.ready and j.counters[2].count() == 2
    client = reader(complete)
    restore.recover(client, "JSY-MK-194G", j, "1.2.5")
    request = client.sock.write.call_args_list[0].args[0]
    assert request.startswith(b"\x82") and request.count(b"/count") == 4 and b"total" not in request
    assert j.ready and j.saved == (21, 45, 1252, 0), j.saved
    j.restore((21, 45, 1250, 0))
    data = {}
    j.counters[2].snapshot(data)
    assert data["pulse/3/count"] == 1252 and data["pulse/3/total"] == "313.00"
    assert boot(memory).saved == j.saved
    zero = boot(Memory())
    zero.restore((0,0,0,0))
    assert boot(zero.backend).ready
    with patch("index_store.storage", side_effect=[Memory(), memory]):
        assert startup_journal("fram", 80).saved == j.saved
    with patch("index_store.storage", return_value=memory) as store:
        assert startup_journal("fram", 80).saved == j.saved
        assert store.call_count == 2
    print("OK - index bruts, trames MQTT retenues, voies manquantes protégées, deltas, FRAM et RTC")

if __name__ == "__main__":
    test_recovery()

