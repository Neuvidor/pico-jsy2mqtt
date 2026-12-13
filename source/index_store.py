"""Journal de quatre index. Deux emplacements fixes, sans écriture flash."""
import struct
import os

MARKER = "pcnt-commissioned.flag"
FULL = 15

SLOT = 40  # signature, séquence, 4 entiers de 64 bits, CRC16
EMPTY = bytes(SLOT * 2)


class RTCStorage:
    def __init__(self):
        from machine import RTC
        self.rtc = RTC()

    def read(self):
        image = self.rtc.memory()
        # Zone exclusivement réservée aux index. Une copie tronquée est invalide.
        self.truncated = bool(image) and len(image) != len(EMPTY)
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
    if len(record) != SLOT or crc(record[:-2]) != record[-2:]:
        return None
    if record[:2] not in (b"P0", b"P1") and not (record[0] == 80 and 65 <= record[1] <= 78):
        return None
    mask = FULL if record[:2] == b"P1" else (0 if record[:2] == b"P0" else record[1]-64)
    return struct.unpack("<IQQQQ", record[2:-2]) + (mask,)


def marker_exists():
    try:
        os.stat(MARKER)
        return True
    except OSError as error:
        if error.args[0] != 2:
            raise
        return False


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
        self.seq, self.saved, self.mask = last[0], last[1:5], int(last[5])
        self.empty_since = None
        damaged = not (a or b) and image not in (EMPTY, b"\xff"*len(EMPTY))
        self.protected = bool(self.mask or damaged or getattr(backend, "truncated", False))
        self.marked = False
        self.busy = False

    @property
    def ready(self):
        return self.mask == FULL

    def protect(self):
        # Présence seule : même un fichier tronqué interdit le retour à zéro.
        self.protected = True
        self.empty_since = None
        if not self.marked:
            if not marker_exists():
                with open(MARKER, "wb") as stream:
                    stream.write(b"1")
                if hasattr(os, "sync"):
                    os.sync()
            self.marked = True

    def empty_scan(self, now):
        if self.protected or marker_exists():
            self.protected = True
            return
        if self.empty_since is None:
            self.empty_since = now
            return
        import time
        if time.ticks_diff(now, self.empty_since) >= 30000:
            # Sauvegarder la base locale avant toute publication.
            self.restore((0, 0, 0, 0))

    def save(self, counts, mask=FULL):
        if counts == self.saved and self.mask == mask:
            return
        seq = (self.seq + 1) & 0xffffffff
        # P0 : deltas, P1 : quatre index absolus, PA..PN : masque partiel.
        tag = b"P1" if mask == FULL else (b"P0" if not mask else bytes((80, 64+mask)))
        raw = tag + struct.pack("<IQQQQ", seq, *counts)
        self.backend.write_slot(seq & 1, raw + crc(raw))
        self.seq, self.saved, self.mask = seq, counts, mask

    def restore(self, counts):
        if self.ready:
            return
        if len(counts) != 4 or any(v is not None and (type(v) is not int or v < 0) for v in counts):
            raise ValueError("Index bruts attendus")
        mask = self.mask
        offsets = [0]*4
        for i, value in enumerate(counts):
            if value is not None and not mask & (1 << i):
                mask |= 1 << i
                offsets[i] = value
        if mask == self.mask:
            return
        self.busy = True
        try:
            totals = tuple(c.count() + v for c, v in zip(self.counters, offsets))
            if any(v >= 1 << 64 for v in totals):
                raise ValueError("Dépassement d'index")
            self.save(totals, mask)
            for c, value in zip(self.counters, offsets):
                c.offset += value
            self.protected = True
        finally:
            self.busy = False
        self.checkpoint()

    def checkpoint(self, event=None):
        # Les callbacks GPIO et Timer sont différés par MicroPython ESP32.
        if self.busy:
            return
        self.busy = True
        try:
            self.save(tuple(c.count() for c in self.counters), self.mask)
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
    if not fram.mask and not any(fram.saved):
        rtc = Journal(storage("rtc", address))
        if rtc.mask or any(rtc.saved):
            fram.save(rtc.saved, rtc.mask)
    return fram
