import sys
from unittest.mock import Mock, patch
sys.path.insert(0, "source")
from index_store import Journal, storage, EMPTY, SLOT

class RTC:
    image = b""
    writes = 0

    def memory(self, value=None):
        if value is not None:
            self.image = bytes(value)
            self.writes += 1
        return self.image

class Counter:
    def __init__(self):
        self.base = 0
        self.offset = 0
        self.edge = "falling"
        self.pin = Mock()

    def count(self):
        return self.base + self.offset

class Bus:
    def __init__(self):
        self.image = bytearray(EMPTY)

    def readfrom_mem(self, addr, pos, size, addrsize):
        assert (addr, pos, size, addrsize) == (80, 0, len(EMPTY), 16)
        return bytes(self.image)

    def writeto_mem(self, addr, pos, data, addrsize):
        assert addr == 80 and pos in (0, SLOT, 2*SLOT) and addrsize == 16
        self.image[pos:pos+SLOT] = data

rtc = RTC()
machine = Mock()
machine.RTC.return_value = rtc
machine.I2C.return_value = Bus()
with patch.dict(sys.modules, {"machine": machine}):
    def boot():
        j = Journal(storage("rtc", 80))
        j.attach([Counter() for i in range(4)])
        return j

    first = boot()
    assert not first.ready
    first.restore((0, 0, 0, 0))
    assert first.ready
    assert first.saved == (0, 0, 0, 0)
    for i, counter in enumerate(first.counters):
        handler = counter.pin.irq.call_args.kwargs["handler"]
        for _ in range(i+1):
            counter.base += 1
            handler(counter.pin)
            handler(counter.pin)
            first.service(0)
    assert rtc.writes == 12
    second = boot()
    assert tuple(c.count() for c in second.counters) == (1, 2, 3, 4)
    second.counters[0].base += 1
    second.timer.init.call_args.kwargs["callback"](None)
    second.service(250)
    assert boot().saved == (2, 2, 3, 4)
    machine.I2C.assert_not_called()
    # Corruption de la dernière copie puis de la précédente.
    pos = second.slot*SLOT
    rtc.image = rtc.image[:pos] + bytes([rtc.image[pos] ^ 1]) + rtc.image[pos+1:]
    assert boot().saved == (1, 2, 3, 4)
    rtc.image = b"x" * 80
    assert not boot().ready and rtc.image == b"x" * 80
    rtc.image = b"truncated"
    assert not boot().ready
    rtc.image = b""
    assert boot().saved == (0, 0, 0, 0)
    fram = Journal(storage("fram", 80))
    fram.save((2**40, 4, 5, 6))
    assert Journal(storage("fram", 80)).saved == (2**40, 4, 5, 6)
print("OK - RTC, reprise, sauvegarde par front, secours, CRC et FRAM simulée")
