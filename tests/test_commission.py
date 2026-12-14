"""Scénarios de mise en service avec les octets reçus du broker."""
import os
from unittest.mock import patch
from test_restore import ACK, boot, Memory, reader, partial, complete, frame
import restore
import index_store

version = "1.6.12"
topic = b"JSY-MK-194G/system/version"
body = bytes([0, len(topic)]) + topic + version.encode()
probe = b"\x90\x03\x00\x02\x00" + bytes([0x31, len(body)]) + body
pong = b"\xd0\0"
empty = ACK + probe + pong


def scan(j, payload, now):
    restore.time.ticks_ms.return_value = now
    with patch("time.ticks_diff", lambda a,b: a-b, create=True):
        restore.recover(reader(payload), "JSY-MK-194G", j, version)


def test_commission():
    memory = Memory()
    j = boot(memory)
    for invalid in [b"", ACK, ACK+probe, ACK[:-1]+b"\x80"+probe+pong,
                    empty.replace(b"1.6.12", b"1.2.3"), ACK+pong]:
        scan(j, empty, 1)
        scan(j, invalid, 31000)
        assert j.empty_since is None and not j.ready
    scan(j, empty, 32000)
    j.counters[2].hw.value.return_value = 2
    j.checkpoint()
    scan(j, empty, 61999)
    assert not j.ready and not os.path.exists(index_store.MARKER)
    scan(j, empty, 62000)
    assert j.ready and j.saved == (0,0,2,0)
    assert os.path.exists(index_store.MARKER)
    assert boot(memory).ready
    j = boot(Memory())
    scan(j, empty, 0)
    scan(j, empty, 31000)
    assert not j.ready
    scan(j, complete, 62000)
    assert j.saved == (21,45,1250,0)
    os.remove(index_store.MARKER)
    memory = Memory()
    j = boot(memory)
    scan(j, partial+probe+pong, 0)
    assert j.mask == 11 and os.path.exists(index_store.MARKER)
    j.counters[2].hw.value.return_value = 5
    j.checkpoint()
    j = boot(memory)
    assert j.mask == 11 and j.saved == (21,45,5,0)
    scan(j, empty, 31000)
    scan(j, empty, 62000)
    assert j.mask == 11
    scan(j, complete, 93000)
    assert j.saved == (21,45,1255,0)
    os.remove(index_store.MARKER)
    j = boot(Memory())
    scan(j, ACK+frame(3,"bad")+probe+pong, 0)
    scan(j, empty, 31000)
    scan(j, empty, 62000)
    assert j.mask == 0 and j.protected
    print("OK - première mise en service, reprises partielles, protection Flash, refus et silence")


if __name__ == "__main__":
    test_commission()
