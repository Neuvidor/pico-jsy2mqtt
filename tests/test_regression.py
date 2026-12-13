"""Reproduction des deux anomalies V1.2.4 sur les vrais octets du journal."""
from test_restore import boot, Memory
from index_store import SLOT


def corrupt_latest(mem, journal):
    image = bytearray(mem.image)
    image[(journal.seq % 2 + 1)*SLOT - 1] ^= 1
    mem.image = bytes(image)


def reboot(mem, retained):
    j = boot(mem)
    if not j.ready or getattr(j, "needs_check", False):
        j.restore((0, 0, retained, 0))
    return j.saved[2]


def test_double():
    mem = Memory()
    j = boot(mem)
    j.counters[2].hw.value.return_value = 2
    j.checkpoint()
    j.restore((0,0,1250,0))
    assert j.saved[2] == 1252
    corrupt_latest(mem, j)
    got = reboot(mem, 1252)
    assert got == 1252, got


def test_rewind():
    mem = Memory()
    j = boot(mem)
    j.restore((0,0,1250,0))
    j.counters[2].hw.value.return_value = 1
    j.checkpoint()
    corrupt_latest(mem, j)
    got = reboot(mem, 1251)
    assert got == 1251, got


if __name__ == "__main__":
    test_double()
    test_rewind()
    print("OK - ni double comptage ni recul après corruption")


def test_reconcile():
    from test_restore import ACK, frame, revision, reader
    from test_commission import probe, pong
    import restore
    from unittest.mock import patch
    from index_store import startup_journal
    a, b = Memory(), Memory()
    boot(a).restore((42, 0, 1000, 9))
    boot(b).restore((41, 5, 1100, 9))
    with patch("index_store.storage", side_effect=[a,b]):
        local = startup_journal("fram", 80)
    assert local.saved == (42, 5, 1100, 9)
    j = boot(a)
    j.counters[2].hw.value.return_value = 2
    # Une révision a été acquittée juste avant la perte de la session.
    responses = ACK+frame(1, 38)+frame(2, "err")+frame(3, 1250)+revision(3, 1251)+probe+pong
    restore.recover(reader(responses), "JSY-MK-194G", j, "1.2.5")
    assert j.checked == 13 and j.saved == (42,5,1253,9)
    assert j.revision(2, 1253) == 8
    assert j.revision(2, 1253) == 8
    assert j.revision(2, 1254) == 9
    try:
        j.revision(2, 1253)
        raise AssertionError("Recul non détecté")
    except OSError:
        pass
    token = j.operations[2]
    j.restore((42, 6, 1251, 9))
    assert j.checked == 15 and j.saved == (42,6,1253,9)
    assert j.operations[2] == token and j.operations[1] != token
    print("OK - comparaison par voie des bases FRAM, RTC et MQTT, puis ajout des fronts locaux")


if __name__ == "__main__":
    test_reconcile()
