"""Journal RTC/FRAM par impulsion, sauvegarde Flash locale alternée."""
import struct
import os

MARKER = "pcnt-commissioned.flag"
FULL = 15

SLOT = 90  # signature, masques, séquence, bases, deltas, identifiant, CRC16
EMPTY = bytes(SLOT * 3)
FLASH_INTERVAL_MS = 300000
FLASH_RETRY_MS = 5000
FLASH_PREFIX = "pulse-index"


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


def newer_seq(a, b):
    return 0 < ((a-b) & 0xffffffff) < 0x80000000


def latest_record(image):
    best = None
    for i in range(3):
        record = image[i*SLOT:(i+1)*SLOT]
        entry = decode(record)
        if entry and (best is None or newer_seq(entry[0], decode(best)[0])):
            best = record
    return best


class FlashBackup:
    """Deux fichiers alternés. Une écriture interrompue garde l'autre copie."""
    def __init__(self, prefix=FLASH_PREFIX):
        self.prefix = prefix
        self.record = None
        self.slot = None
        self.damaged = False
        for i in range(2):
            try:
                with open(self.path(i), "rb") as stream:
                    record = stream.read(SLOT+1)
            except OSError as error:
                if error.args[0] != 2:
                    self.damaged = True
                continue
            entry = decode(record)
            if entry is None:
                self.damaged = True
                continue
            if self.record is None or newer_seq(entry[0], decode(self.record)[0]):
                self.record, self.slot = record, i

    def path(self, slot):
        return self.prefix + "-%d.bin" % slot

    def _write_slot(self, slot, record):
        with open(self.path(slot), "wb") as stream:
            if stream.write(record) != len(record):
                raise OSError("Écriture Flash incomplète")
        if hasattr(os, "sync"):
            os.sync()
        with open(self.path(slot), "rb") as stream:
            if stream.read(SLOT+1) != record:
                raise OSError("Sauvegarde Flash non confirmée")
        self.record, self.slot = record, slot

    def write(self, record, mirror=False):
        if not decode(record):
            raise ValueError("Sauvegarde Flash invalide")
        writes = 0
        if record != self.record:
            self._write_slot(0 if self.slot is None else 1-self.slot, record)
            writes += 1
        if mirror:
            # Avant la première publication d'une base rapprochée, éliminer
            # aussi l'ancienne copie qui pourrait contenir un delta déjà publié.
            other = 1-self.slot
            try:
                with open(self.path(other), "rb") as stream:
                    old = stream.read(SLOT+1)
            except OSError:
                old = None
            if old != record:
                self._write_slot(other, record)
                writes += 1
        return writes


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
        self.local_enabled = False
        self.flash = None
        self.flash_pending = False
        self.flash_error = ""
        self.flash_at = None
        self.flash_attempt = None
        self.flash_writes = 0
        self.local_source = "local"

    @property
    def publish_mask(self):
        return 0 if self.flash_pending else self.checked

    @property
    def local_mask(self):
        return self.mask

    def enable_local(self, flash=None, source="local"):
        self.local_enabled = True
        self.flash = flash
        self.local_source = source
        if flash is not None:
            self.protected = bool(self.protected or flash.damaged or (flash.record is not None and decode(flash.record)[3]))
            self.flash_pending = bool(self.mask and flash.record is None)
        return self

    def flash_tick(self, now, force=False):
        if self.flash is None:
            return True
        import time
        due = self.flash_at is None or time.ticks_diff(now, self.flash_at) >= FLASH_INTERVAL_MS
        if not (force or self.flash_pending or due):
            return True
        if self.flash_error and self.flash_attempt is not None and time.ticks_diff(now, self.flash_attempt) < FLASH_RETRY_MS:
            return False
        self.flash_attempt = now
        if self.busy:
            return False
        # Appel exclusivement depuis la boucle principale, jamais depuis une IRQ.
        self.checkpoint()
        if self.fault:
            self.flash_error = "Journal local non confirmé"
            return False
        try:
            record = latest_record(self.backend.read())
            if record is None and (self.mask or any(self.saved)):
                # Migration P0/P1 ou ancien masque: même si aucun front
                # nouveau n'est arrivé, matérialiser un J6 avant la Flash.
                self.busy = True
                try:
                    self.save(tuple(c.count() for c in self.counters), self.mask,
                              force=True, checked=self.checked)
                finally:
                    self.busy = False
                record = latest_record(self.backend.read())
                if record is None:
                    raise OSError("Journal local absent")
            if record is not None:
                if decode(record)[0] != self.seq:
                    raise OSError("Séquence locale incohérente")
                self.flash_writes += self.flash.write(record, mirror=self.flash_pending)
            self.flash_at = now
            self.flash_error = ""
            self.flash_pending = False
            return True
        except (OSError, ValueError, MemoryError) as error:
            self.flash_error = type(error).__name__
            return False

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
                             for i in range(4)],
                    local_mask=self.local_mask, publish_mask=self.publish_mask,
                    local_source=self.local_source,
                    flash_valid=self.flash is not None and self.flash.record is not None,
                    flash_pending=self.flash_pending, flash_error=self.flash_error,
                    flash_writes=self.flash_writes, flash_interval_s=FLASH_INTERVAL_MS//1000)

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
            # Avant toute première republication, rendre durable le rapprochement
            # pour ne pas additionner deux fois les deltas après une coupure secteur.
            if self.flash is not None:
                self.flash_pending = True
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

def local_rtc(backend, flash=None):
    if flash is None:
        flash = FlashBackup()
    rtc = latest_record(backend.read())
    record = flash.record
    source = "rtc"
    if record is not None and (rtc is None or newer_seq(decode(record)[0], decode(rtc)[0])):
        # Même format J6 et même séquence: choisir un instantané complet,
        # ne jamais additionner les deux journaux.
        backend.write_slot(0, record)
        if backend.read()[:SLOT] != record:
            raise OSError("Restauration Flash vers RTC non confirmée")
        source = "flash"
    journal = Journal(backend)
    return journal.enable_local(flash, source)


def startup_journal(kind, address):
    if kind == "rtc":
        return local_rtc(storage(kind, address))
    if kind != "fram":
        raise ValueError("Support inconnu")
    try:
        fram = Journal(storage("fram", address))
    except OSError:
        print("FRAM inaccessible, utilisation de la RTC")
        return local_rtc(storage("rtc", address))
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
    return fram.enable_local(source="fram")
