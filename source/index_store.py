"""Journal RTC/FRAM par impulsion, sauvegarde NVS locale alternée."""
import struct
import os

MARKER = "pcnt-commissioned.flag"
FULL = 15

SLOT = 90  # signature, masques, séquence, bases, deltas, identifiant, CRC16
EMPTY = bytes(SLOT * 3)
FLASH_INTERVAL_MS = 300000
FLASH_RETRY_MS = 5000
FLASH_PREFIX = "pulse-index"
NVS_NAMESPACE = "jsy-pulse"
NVS_CHECK_MS = 250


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
    """Deux fichiers alternés: migration V1.6.3 et repli explicite."""
    per_pulse = False
    mode = "flash"

    def __init__(self, prefix=FLASH_PREFIX):
        self.prefix = prefix
        self.load()

    def load(self):
        self.record = None
        self.slot = None
        self.damaged = False
        for i in range(2):
            try:
                record = self._read_slot(i)
            except OSError as error:
                if not self.missing(error):
                    self.damaged = True
                continue
            except ValueError:
                self.damaged = True
                continue
            entry = decode(record)
            if entry is None:
                self.damaged = True
                continue
            if self.record is None or newer_seq(entry[0], decode(self.record)[0]):
                self.record, self.slot = record, i

    @property
    def sequence(self):
        # record est immuable et validé au chargement ou après relecture.
        if self.record is None:
            return None
        if self.record is not getattr(self, "_seq_record", None):
            self._sequence = struct.unpack("<I", self.record[4:8])[0]
            self._seq_record = self.record
        return self._sequence

    def path(self, slot):
        return self.prefix + "-%d.bin" % slot

    @staticmethod
    def missing(error):
        return bool(error.args and error.args[0] == 2)

    def _read_slot(self, slot):
        with open(self.path(slot), "rb") as stream:
            return stream.read(SLOT+1)

    def _write_slot(self, slot, record):
        with open(self.path(slot), "wb") as stream:
            if stream.write(record) != len(record):
                raise OSError("Écriture Flash incomplète")
        if hasattr(os, "sync"):
            os.sync()
        if self._read_slot(slot) != record:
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
                old = self._read_slot(other)
            except (OSError, ValueError):
                old = None
            if old != record:
                self._write_slot(other, record)
                writes += 1
        return writes


class NVSBackup(FlashBackup):
    """Deux clés indépendantes dans NVS; commit et relecture obligatoires."""
    per_pulse = True
    mode = "nvs"

    def __init__(self, nvs=None, legacy=None):
        if nvs is None:
            from esp32 import NVS
            nvs = NVS(NVS_NAMESPACE)
        self.nvs = nvs
        self.legacy = legacy
        self.load()

    @staticmethod
    def missing(error):
        # MicroPython peut remonter ENOENT ou le code ESP-IDF NVS_NOT_FOUND.
        return bool(error.args and error.args[0] in (2, 0x1102, "ESP_ERR_NVS_NOT_FOUND"))

    def _read_slot(self, slot):
        buf = bytearray(SLOT)
        n = self.nvs.get_blob("idx%d" % slot, buf)
        if n != SLOT:
            raise ValueError("Taille NVS invalide")
        return bytes(buf)

    def _write_slot(self, slot, record):
        self.nvs.set_blob("idx%d" % slot, record)
        self.nvs.commit()
        if self._read_slot(slot) != record:
            raise OSError("Sauvegarde NVS non confirmée")
        self.record, self.slot = record, slot

    def write(self, record, mirror=False):
        writes = super().write(record, mirror)
        # Compatibilité rollback: les fichiers V1.6.3 ne doivent pas garder
        # un delta antérieur au rapprochement publié sur MQTT.
        if mirror and self.legacy is not None:
            self.legacy.write(record, mirror=True)
        return writes

    def compatibility(self, record):
        if self.legacy is not None and record is not None:
            self.legacy.write(record, mirror=True)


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
        self.notes = ["Base non rapprochée"]*4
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
        self.persist_busy = False
        self.requested = False
        self.persist_calls = self.persist_errors = 0
        self.persist_last_ms = self.persist_max_ms = 0
        self.storage_warning = ""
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

    def flash_tick(self, now, force=False, compatibility=False):
        if self.flash is None:
            return True
        import time
        if self.busy or self.persist_busy:
            return False
        immediate = self.flash.per_pulse
        record = self.flash.record
        dirty = (record is None and (self.seq != 0 or self.mask or any(self.saved))) or (record is not None and self.flash.sequence != self.seq)
        due = dirty if immediate else self.flash_at is None or time.ticks_diff(now, self.flash_at) >= FLASH_INTERVAL_MS
        if not (force or self.flash_pending or due):
            return True
        retry = NVS_CHECK_MS if immediate else FLASH_RETRY_MS
        if self.flash_error and self.flash_attempt is not None and time.ticks_diff(now, self.flash_attempt) < retry:
            return False
        self.flash_attempt = now
        self.persist_busy = True
        self.persist_calls = min(0xffffffff, self.persist_calls+1)
        start = time.ticks_ms() if hasattr(time, "ticks_ms") else int(time.monotonic()*1000)
        ok = False
        try:
            # La boucle et les callbacks soft partagent le même verrou.
            # Pendant commit, le PCNT matériel reste indépendant.
            self.checkpoint()
            if self.fault:
                self.flash_error = "Journal local non confirmé"
                return False
            self.busy = True
            ok = self._persist(now, compatibility)
            return ok
        except (OSError, ValueError, MemoryError) as error:
            self.flash_error = type(error).__name__
            return False
        finally:
            end = time.ticks_ms() if hasattr(time, "ticks_ms") else int(time.monotonic()*1000)
            self.persist_last_ms = max(0, time.ticks_diff(end, start))
            self.persist_max_ms = max(self.persist_max_ms, self.persist_last_ms)
            if not ok:
                self.persist_errors = min(0xffffffff, self.persist_errors+1)
            self.busy = False
            self.persist_busy = False

    def _persist(self, now, compatibility):
        try:
            record = latest_record(self.backend.read())
            if record is None and (self.mask or any(self.saved)):
                # Migration P0/P1 ou ancien masque: même si aucun front
                # nouveau n'est arrivé, matérialiser un J6 avant la Flash.
                self.save(tuple(c.count() for c in self.counters), self.mask,
                          force=True, checked=self.checked)
                record = latest_record(self.backend.read())
                if record is None:
                    raise OSError("Journal local absent")
            if record is not None:
                if decode(record)[0] != self.seq:
                    raise OSError("Séquence locale incohérente")
                self.flash_writes += self.flash.write(record, mirror=self.flash_pending)
                if compatibility and self.flash.per_pulse:
                    self.flash.compatibility(record)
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
                    flash_writes=self.flash_writes,
                    flash_interval_s=0.25 if self.flash is not None and self.flash.per_pulse else FLASH_INTERVAL_MS//1000,
                    nonvolatile_mode=self.flash.mode if self.flash is not None else "fram" if self.local_enabled else "none",
                    nonvolatile_seq=self.flash.sequence if self.flash is not None and self.flash.record is not None else self.seq if self.flash is None and self.local_enabled else None,
                    nonvolatile_pending=bool(self.flash_pending or (self.flash is not None and (self.flash.record is None and (self.mask or any(self.saved)) or self.flash.record is not None and self.flash.sequence != self.seq))),
                    storage_warning=self.storage_warning,
                    persist_calls=self.persist_calls, persist_errors=self.persist_errors,
                    persist_last_ms=self.persist_last_ms, persist_max_ms=self.persist_max_ms)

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
        except (OSError, MemoryError) as error:
            self.fault = True
            print("Sauvegarde des index à réessayer", type(error).__name__)
        finally:
            self.busy = False

    def request_checkpoint(self, event=None):
        # Le PCNT continue de compter pendant les commits. Aucun accès Flash ici.
        self.requested = True

    def service(self, now):
        if self.requested:
            self.requested = False
            self.checkpoint()
        return self.flash_tick(now)

    def attach(self, counters):
        from machine import Pin, Timer
        self.counters = counters
        if self.token == bytes(16) or self.previous_checked:
            self.token = os.urandom(16)
        for c, restored in zip(counters, self.saved):
            c.base += restored
        for c in counters:
            trigger = Pin.IRQ_FALLING if c.edge == "falling" else Pin.IRQ_RISING
            print("BOOT IRQ GPIO", c.pin)
            c.pin.irq(trigger=trigger, handler=self.request_checkpoint)
        # Rattrapage si le filtre PCNT a validé le front après le callback.
        print("BOOT timer 0")
        self.timer = Timer(0)
        self.timer.init(period=NVS_CHECK_MS, mode=Timer.PERIODIC, callback=self.request_checkpoint)
        self.checkpoint()


def local_rtc(backend, flash=None, legacy=None):
    if flash is None:
        flash = FlashBackup()
    rtc = latest_record(backend.read())
    record = flash.record
    source = "rtc"
    origin = flash.mode
    if legacy is not None and legacy.record is not None and (record is None or newer_seq(decode(legacy.record)[0], decode(record)[0])):
        record = legacy.record
        origin = "flash"
    if record is not None and (rtc is None or newer_seq(decode(record)[0], decode(rtc)[0])):
        # Même format J6 et même séquence: choisir un instantané complet,
        # ne jamais additionner les deux journaux.
        backend.write_slot(0, record)
        if backend.read()[:SLOT] != record:
            raise OSError("Restauration Flash vers RTC non confirmée")
        source = origin
    journal = Journal(backend).enable_local(flash, source)
    if legacy is not None and legacy.damaged:
        journal.protected = True
    return journal


def nvs_rtc(backend, legacy=None, nvs=None):
    if legacy is None:
        legacy = FlashBackup()
    try:
        backup = NVSBackup(nvs, legacy)
    except (ImportError, AttributeError, OSError, ValueError, MemoryError) as error:
        # Pas d'effacement automatique de partition ni de réinitialisation.
        journal = local_rtc(backend, legacy)
        journal.storage_warning = "NVS indisponible : repli Flash 5 min (" + type(error).__name__ + ")"
        journal.protected = True
        return journal
    journal = local_rtc(backend, backup, legacy)
    if backup.damaged:
        journal.storage_warning = "Une copie NVS invalide ou inaccessible"
        journal.protected = True
    return journal


def startup_journal(kind, address):
    if kind == "rtc":
        return nvs_rtc(storage(kind, address))
    if kind != "fram":
        raise ValueError("Support inconnu")
    try:
        fram = Journal(storage("fram", address))
    except OSError:
        print("FRAM inaccessible, utilisation de la RTC")
        return nvs_rtc(storage("rtc", address))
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
