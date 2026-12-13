"""Journal de quatre index. Deux emplacements fixes, sans écriture flash."""
import struct

SLOT = 40  # signature, séquence, 4 entiers de 64 bits, CRC16
EMPTY = bytes(SLOT * 2)


class RTCStorage:
    def __init__(self):
        from machine import RTC
        self.rtc = RTC()

    def read(self):
        image = self.rtc.memory()
        # Zone exclusivement réservée aux index. Une copie tronquée est invalide.
        return image if len(image) == len(EMPTY) else EMPTY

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
    if len(record) != SLOT or record[:2] not in (b"P0", b"P1") or crc(record[:-2]) != record[-2:]:
        return None
    return struct.unpack("<IQQQQ", record[2:-2]) + (record[:2] == b"P1",)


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
            print("Aucun index local valide, attente MQTT")
            last = (0, 0, 0, 0, 0, False)
        self.seq, self.saved, self.ready = last[0], last[1:5], last[5]
        self.busy = False

    def save(self, counts, ready=True):
        if counts == self.saved and self.ready == ready:
            return
        seq = (self.seq + 1) & 0xffffffff
        # P0 : impulsions depuis démarrage, jamais un index absolu.
        raw = (b"P1" if ready else b"P0") + struct.pack("<IQQQQ", seq, *counts)
        self.backend.write_slot(seq & 1, raw + crc(raw))
        self.seq, self.saved, self.ready = seq, counts, ready

    def restore(self, counts):
        if self.ready:
            return
        if len(counts) != 4 or any(type(v) is not int or v < 0 for v in counts):
            raise ValueError("Quatre index bruts requis")
        self.busy = True
        try:
            totals = tuple(c.count() + v for c, v in zip(self.counters, counts))
            if any(v >= 1 << 64 for v in totals):
                raise ValueError("Dépassement d'index")
            self.save(totals)
            # offset est indépendant de base, que l'IRQ de débordement modifie.
            for c, value in zip(self.counters, counts):
                c.offset = value
        finally:
            self.busy = False
        self.checkpoint()

    def checkpoint(self, event=None):
        # Les callbacks GPIO et Timer sont différés par MicroPython ESP32.
        if self.busy:
            return
        self.busy = True
        try:
            self.save(tuple(c.count() for c in self.counters), self.ready)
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

def startup_journal(kind, address):
    if kind == "rtc":
        return Journal(storage(kind, address))
    if kind != "fram":
        raise ValueError("Support inconnu")
    try:
        fram = Journal(storage("fram", address))
    except OSError:
        print("FRAM inaccessible, utilisation de la RTC")
        return Journal(storage("rtc", address))
    if not fram.ready and not any(fram.saved):
        rtc = Journal(storage("rtc", address))
        if rtc.ready or any(rtc.saved):
            fram.save(rtc.saved, rtc.ready)
    return fram
