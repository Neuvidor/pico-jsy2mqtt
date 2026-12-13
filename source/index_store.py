"""Journal de quatre index. Trois emplacements fixes, sans écriture flash."""
import struct
import os

MARKER = "pcnt-commissioned.flag"
FULL = 15

SLOT = 90  # signature, masques, séquence, bases, deltas, identifiant, CRC16
EMPTY = bytes(SLOT * 3)


class RTCStorage:
    def __init__(self):
        from machine import RTC
        self.rtc = RTC()

    def read(self):
        image = self.rtc.memory()
        # Zone exclusivement réservée aux index. Une copie tronquée est invalide.
        if len(image) == 80:  # V1.2.5
            return bytes(image) + EMPTY[80:]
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


def legacy(record):
    if len(record) != 40 or crc(record[:-2]) != record[-2:]:
        return None
    if record[:2] not in (b"P0", b"P1") and not (record[0] == 80 and 65 <= record[1] <= 78):
        return None
    mask = FULL if record[:2] == b"P1" else (0 if record[:2] == b"P0" else record[1]-64)
    return struct.unpack("<IQQQQ", record[2:-2]) + (mask,)


def decode(record):
    if (len(record) != SLOT or record[:2] != b"J6" or record[2] > FULL
            or record[3] & ~record[2] or crc(record[:-2]) != record[-2:]):
        return None
    data = struct.unpack("<IQQQQQQQQ", record[4:72])
    return data[0], data[1:5], data[5:], record[2], record[3], record[72:88]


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
        last = None
        self.slot = 0
        self.damaged = False
        for i in range(3):
            block = image[i*SLOT:(i+1)*SLOT]
            entry = decode(block)
            if entry:
                if last is None or 0 < ((entry[0]-last[0]) & 0xffffffff) < 0x80000000:
                    last, self.slot = entry, i
            elif block not in (bytes(SLOT), b"\xff"*SLOT):
                self.damaged = True
        zero = (0,)*4
        if last is None:
            # La première écriture utilise le deuxième emplacement et conserve les 80 octets historiques.
            a, b = legacy(image[:40]), legacy(image[40:80])
            old = b if b and (not a or (b[0]-a[0]) & 0xffffffff == 1) else a
            if old:
                mask = old[5]
                self.damaged = any(not v and block not in (bytes(40), b"\xff"*40)
                                   for v,block in ((a,image[:40]),(b,image[40:80])))
                bases = tuple(old[i+1] if mask & (1<<i) else 0 for i in range(4))
                pending = tuple(0 if self.damaged else old[i+1]-bases[i] for i in range(4))
                last = (old[0], bases, pending, mask, 0, bytes(16))
            else:
                last = (0, zero, zero, 0, 0, bytes(16))
        self.seq, self.start, pending, self.mask, self.previous_checked, self.token = last
        self.saved = tuple(x+y for x,y in zip(self.start,pending))
        self.skip = set()
        self.notes = ["Attente MQTT"]*4
        self.fault = False
        self.checked = 0
        self.operations = [None]*4
        self.revisions = [(0, None)]*4
        self.empty_since = None
        self.absent = 0
        self.protected = bool(self.mask or self.damaged or getattr(backend, "truncated", False))
        self.marked = False
        self.busy = False

    @property
    def ready(self):
        return self.mask == FULL

    @property
    def needs_check(self):
        return self.checked != FULL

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

    def save(self, counts, mask=FULL, force=False, checked=None, token=None):
        if not force and not self.fault and counts == self.saved and self.mask == mask:
            return
        if checked is None:
            checked = mask
        if token is None:
            token = self.token
        bases = tuple(n if checked & (1<<i) else self.start[i] for i,n in enumerate(counts))
        deltas = tuple(n-b for n,b in zip(counts,bases))
        seq = (self.seq + 1) & 0xffffffff
        raw = bytes((74,54,mask,checked)) + struct.pack("<IQQQQQQQQ", seq, *(bases+deltas)) + token
        slot = (self.slot+1)%3
        record = raw + crc(raw)
        self.backend.write_slot(slot, record)
        if self.backend.read()[slot*SLOT:(slot+1)*SLOT] != record:
            self.fault = True
            raise OSError("Journal non confirmé")
        self.slot, self.seq, self.saved, self.mask = slot, seq, counts, mask
        self.token = token
        self.fault = False

    def diagnostics(self):
        return dict(states=self.notes, damaged=self.damaged, fault=self.fault,
                    seq=self.seq, checked=self.checked, previous=self.previous_checked,
                    pending=[0 if self.checked & (1<<i) else self.saved[i]-self.start[i]
                             for i in range(4)])

    def revision(self, i, count):
        # La même valeur est rejouée avec le même numéro après perte du PUBACK.
        number, previous = self.revisions[i]
        if previous != count:
            if previous is not None and count < previous:
                raise OSError("Recul de compteur interdit")
            number += 1
            self.revisions[i] = (number, count)
        return number

    def restore(self, counts, only=FULL):
        """Comparer les bases au démarrage avant d'ajouter les fronts locaux."""
        if not self.needs_check:
            return
        if len(counts) != 4 or any(v is not None and v is not False and (type(v) is not int or v < 0) for v in counts):
            raise ValueError("Index bruts attendus")
        mask, checked = self.mask, self.checked
        offsets = [0]*4
        for i, value in enumerate(counts):
            bit = 1 << i
            if checked & bit or not only & bit:
                continue
            if value is False:
                self.notes[i] = "Index MQTT invalide"
                continue
            if value is None:
                # Aucune donnée distante : ne pas publier une copie de secours suspecte.
                if not mask & bit or self.damaged:
                    continue
                value = self.start[i]
            offsets[i] = max(0, value - self.start[i]) if mask & bit else value
            checked |= bit
            mask |= bit
        if checked == self.checked:
            return
        operation = self.token if self.token != bytes(16) and not self.checked else os.urandom(16)
        old_mask, old_saved = self.mask, self.saved
        self.busy = True
        try:
            totals = tuple(c.count() + v for c, v in zip(self.counters, offsets))
            if any(v >= 1 << 64 for v in totals):
                raise ValueError("Dépassement d'index")
            # Une écriture incomplète laisse la dernière copie intacte.
            # Vérifier aussi la seconde copie avant toute publication.
            for _ in range(2):
                self.save(totals, mask, force=True, checked=checked, token=operation)
            for i, c in enumerate(self.counters):
                c.offset += offsets[i]
                if (checked ^ self.checked) & (1 << i):
                    self.operations[i] = operation
                    self.notes[i] = "Base locale" if counts[i] is None else "Index vérifié"
            self.checked = checked
            self.protected = True
        except Exception:
            self.fault = True
            self.mask, self.saved = old_mask, old_saved
            raise
        finally:
            self.busy = False
        self.checkpoint()

    def initialize_missing(self, i, baseline):
        # Base au démarrage avant les impulsions locales en attente.
        if type(i) is not int or not 0 <= i < 4:
            raise ValueError("Voie invalide")
        bit = 1 << i
        if self.checked & bit or self.mask & bit or not self.absent & bit:
            raise ValueError("Absence non confirmée ou base déjà connue")
        if type(baseline) is not int or not 0 <= baseline < 1 << 64:
            raise ValueError("Index brut invalide")
        self.restore(tuple(baseline if n == i else None for n in range(4)), only=bit)
        if not self.checked & bit:
            raise OSError("Initialisation non confirmée")
        self.protect()
        self.absent &= ~bit

    def checkpoint(self, event=None):
        # Les callbacks GPIO et Timer sont différés par MicroPython ESP32.
        if self.busy:
            return
        self.busy = True
        try:
            self.save(tuple(c.count() for c in self.counters), self.mask, checked=self.checked)
        except OSError as error:
            self.fault = True
            print("Sauvegarde des index à réessayer", error)
        finally:
            self.busy = False

    def attach(self, counters):
        from machine import Pin, Timer
        self.counters = counters
        if self.token == bytes(16) or self.previous_checked:
            self.token = os.urandom(16)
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
    rtc = Journal(storage("rtc", address))
    # Les index absolus sont monotones. Deux deltas ne doivent pas être sommés.
    if rtc.mask or any(rtc.saved):
        bases = tuple(max(x,y) for x,y in zip(fram.start,rtc.start))
        merged = []
        for i,base in enumerate(bases):
            # Ne jamais ajouter deux copies du même delta.
            merged.append(base + max(j.saved[i]-j.start[i] for j in (fram,rtc)
                                     if j.start[i] == base))
        fram.start = bases
        fram.save(tuple(merged), fram.mask | rtc.mask, force=True, checked=0)
        fram.protected = fram.protected or rtc.protected
    return fram
