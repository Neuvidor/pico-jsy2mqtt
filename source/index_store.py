"""Journal de quatre index. Deux emplacements fixes, sans écriture flash."""
import struct

SLOT = 40  # signature, séquence, 4 entiers de 64 bits, CRC16
EMPTY = bytes(SLOT * 2)


class RTCStorage:
    def __init__(self):
        from machine import RTC
        self.rtc = RTC()

    def read(self):
        return self.rtc.memory() or EMPTY

    def write_slot(self, number, record):
        image = bytearray(self.read())
        start = number * SLOT
        image[start:start + SLOT] = record
        self.rtc.memory(image)


class FRAMStorage:
    """MB85RC256V réservée à cet usage, adressage mémoire sur 16 bits."""
    def __init__(self, bus, address):
        self.bus = bus
        self.address = address

    def read(self):
        return self.bus.readfrom_mem(self.address, 0, len(EMPTY), addrsize=16)

    def write_slot(self, number, record):
        self.bus.writeto_mem(self.address, number * SLOT, record, addrsize=16)


def storage(kind, address):
    if kind == "rtc":
        return RTCStorage()
    if kind == "fram":
        from machine import I2C, Pin
        return FRAMStorage(I2C(0, sda=Pin(21), scl=Pin(22), freq=400000), address)
    raise ValueError("Support d'index inconnu")


def crc(raw):
    value = 0xffff
    for byte in raw:
        value ^= byte
        for _ in range(8):
            value = (value >> 1) ^ (0xa001 if value & 1 else 0)
    return struct.pack("<H", value)


def decode(record):
    if len(record) != SLOT or record[:2] != b"P1" or crc(record[:-2]) != record[-2:]:
        return None
    return struct.unpack("<IQQQQ", record[2:-2])


class Journal:
    def __init__(self, backend):
        self.backend = backend
        image = backend.read()
        if len(image) != len(EMPTY):
            raise ValueError("Mémoire des index incompatible")
        a, b = decode(image[:SLOT]), decode(image[SLOT:])
        if a and b:
            last = b if (b[0] - a[0]) & 0xffffffff == 1 else a
        else:
            last = a or b
        if last is None:
            if image not in (EMPTY, b"\xff" * len(EMPTY)):
                raise ValueError("Index invalides, mémoire préservée")
            print("Aucun index sauvegardé, départ à zéro")
            last = (0, 0, 0, 0, 0)
        else:
            print("Index restaurés", last[1:])
        self.seq, self.saved = last[0], last[1:]
        self.busy = False

    def save(self, counts):
        if counts == self.saved:
            return
        seq = (self.seq + 1) & 0xffffffff
        raw = b"P1" + struct.pack("<IQQQQ", seq, *counts)
        self.backend.write_slot(seq & 1, raw + crc(raw))
        self.seq, self.saved = seq, counts

    def checkpoint(self, event=None):
        # Les callbacks GPIO et Timer sont différés par MicroPython ESP32.
        if self.busy:
            return
        self.busy = True
        try:
            self.save(tuple(c.count() for c in self.counters))
        except OSError as error:
            print("Sauvegarde des index à réessayer", error)
        finally:
            self.busy = False

    def attach(self, counters):
        from machine import Pin, Timer
        self.counters = counters
        for c, restored in zip(counters, self.saved):
            c.base += restored
        for c in counters:
            trigger = Pin.IRQ_FALLING if c.edge == "falling" else Pin.IRQ_RISING
            c.pin.irq(trigger=trigger, handler=self.checkpoint)
        # Rattrapage si le filtre PCNT a validé le front après le callback.
        self.timer = Timer(0)
        self.timer.init(period=250, mode=Timer.PERIODIC, callback=self.checkpoint)
        self.checkpoint()
