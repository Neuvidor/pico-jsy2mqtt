
from machine import UART, Pin, reset, Timer
import network
import time
import gc
from config import *

PROJECT_VERSION = "1.6.18"
# Compatibilité avec un config.py V1.2.1 conservé sur la carte.
MQTT_MIN_STEPS = globals().get("MQTT_MIN_STEPS", {})
DEBUG_MQTT = globals().get("DEBUG_MQTT", False)
DEBUG_STAGE = globals().get("DEBUG_STAGE", False)


def git_blob(path):
    # Même identifiant court que la passerelle Aldes, calculé sur la carte.
    try:
        import os
        import hashlib
        import binascii
        digest = hashlib.sha1()
        digest.update(("blob %d" % os.stat(path)[6]).encode() + bytes(1))
        with open(path, "rb") as stream:
            while True:
                chunk = stream.read(512)
                if not chunk:
                    break
                digest.update(chunk)
        return binascii.hexlify(digest.digest())[:12].decode()
    except Exception as error:
        print("Empreinte main.py indisponible", error)
        return "indisponible"


_path = globals().get("__file__", "app.py")
MAIN_BLOB = git_blob("app.py" if _path.endswith(".mpy") else _path)
import ota_boot
if ota_boot.ACTIVE:
    MAIN_BLOB = ota_boot.manifest_at(ota_boot.ACTIVE)["blob"][:12]


def boot_step(stage, health=None):
    if health is not None:
        health.stage = stage
    gc.collect()
    if hasattr(gc, "mem_free"):
        print("BOOT", stage, "free", gc.mem_free(), "allocated", gc.mem_alloc())
        try:
            import esp32
            heaps = esp32.idf_heap_info(esp32.HEAP_DATA)
            print("IDF largest", max(h[2] for h in heaps))
        except (ImportError, AttributeError, OSError, MemoryError, ValueError):
            pass
        gc.collect()
        if stage in ("app", "wifi_start", "supervise"):
            try:
                import micropython
                micropython.mem_info()
            except (ImportError, AttributeError, MemoryError):
                pass


boot_step("app")


def mqtt_suffix(key):
    """Traduction unique des clés internes en chemins publics MQTT V1.5."""
    if key == "status":
        return "system/status"
    if key == "version":
        return "system/version"
    if key == "main_git_blob":
        return "system/git_blob"
    if key == "modbus/status":
        return "electricity/status"
    if key == "frequency":
        return "electricity/frequency"
    if key.startswith("ch1_") or key.startswith("ch2_"):
        return "electricity/" + key[2] + "/" + key[4:]
    if key.startswith("pulse/"):
        if key.endswith("/count"):
            return key[:-5] + "raw_count"
        if key.endswith("/total"):
            return key[:-5] + "value"
    return key


def mqtt_topic(key):
    return (MQTT_TOPIC_BASE + "/" + mqtt_suffix(key)).encode()


def publish_version(client, strict=False):
    for suffix, value in (("version", PROJECT_VERSION), ("main_git_blob", MAIN_BLOB)):
        try:
            client.publish(mqtt_topic(suffix),
                           value.encode(), retain=True)
        except Exception as error:
            print("Publication impossible", suffix, error)
            if strict:
                if isinstance(error,OSError):
                    raise
                raise OSError("Publication version impossible")


if DEBUG:
    print("-----------------------------------------------------------")
    print("main.py - Starting...")
    
# --------------- LED ---------------- #
led = Pin(LED_PIN, Pin.OUT)

# Timer 0 est réservé au journal RTC. Une seule impulsion LED par lot.
led_timer = Timer(1)


def led_ready(timer):
    led.on()


def indicate_batch():
    led.off()
    led_timer.init(mode=Timer.ONE_SHOT, period=50, callback=led_ready)


def delivered(client):
    service = getattr(client, "service", None)
    if isinstance(service, LocalService):
        service.delivered()


def confirmed(client, key, payload, literal=False):
    """Un seul PUBLISH QoS 1 en vol, délai de socket conservé pendant PUBACK."""
    import struct
    from restore import encode_length, read_exact
    topic = (MQTT_TOPIC_BASE + "/" + key).encode() if literal else mqtt_topic(key)
    client.pid = client.pid % 65535 + 1
    pid = struct.pack(">H", client.pid)
    body = struct.pack(">H", len(topic)) + topic + pid + payload
    frame = b"\x33" + encode_length(len(body)) + body
    if client.sock.write(frame) != len(frame):
        raise OSError("Publication MQTT incomplète")
    if read_exact(client.sock, 4) != b"\x40\x02" + pid:
        raise OSError("Acquittement MQTT invalide")
    delivered(client)


def retained(client, key, payload):
    client.publish(mqtt_topic(key), payload, retain=True)
    delivered(client)


def publish_metadata(client, wlan, rows, meter_rows, cache, network_refresh=False, limit=None):
    """Métadonnées retained, distinctes du cache des mesures et des index."""
    values = {}
    if network_refresh:
        # Ces informations ne doivent jamais bloquer les mesures si le pilote
        # Wi-Fi ne sait pas les retourner.
        try:
            ip = wlan.ifconfig()[0]
            if isinstance(ip, str) and ip:
                values["system/ip"] = ip
        except Exception:
            pass
        try:
            mac = wlan.config("mac")
            if isinstance(mac, (bytes, bytearray)) and len(mac) == 6:
                values["system/mac"] = ":".join("%02x" % b for b in mac)
        except Exception:
            pass
        try:
            rssi = wlan.status("rssi")
            if type(rssi) is int:
                values["system/wifi_rssi"] = rssi
        except Exception:
            pass
    for i, row in enumerate(rows):
        key = "electricity/%d/name" % (i+1)
        values[key] = row["name"] if row["enabled"] else ""
    for i, row in enumerate(meter_rows or ()):
        if row["enabled"]:
            prefix = "pulse/%d/" % (i+1)
            values[prefix + "name"] = row["name"]
            values[prefix + "factor"] = row["weight"]
            values[prefix + "input_unit"] = row["input_unit"]
            values[prefix + "offset"] = row["offset"]
    for key, value in values.items():
        if key not in cache or cache[key] != value:
            retained(client, key, str(value).encode())
            cache[key] = value
            if limit is not None:
                limit -= 1
                if not limit:
                    return


def clear_disabled_pulses(client, rows, cache, journal):
    for i, row in enumerate(rows or ()):
        prefix = "pulse/%d/" % (i+1)
        marker = prefix + "disabled"
        if row["enabled"]:
            cache.pop(marker, None)
        elif marker not in cache and (journal is None or journal.checked & (1<<i)):
            # Avant effacement, sauvegarder l’index local dans un support durable.
            if journal is not None and getattr(journal, "local_enabled", False) is True:
                if not journal.flash_tick(time.ticks_ms(), force=True):
                    continue
            # Ne jamais détruire la seule source d'un index non encore restauré.
            # Effacer aussi les alias historiques que restore pourrait relire.
            for field in ("status", "name", "factor", "unit", "offset", "input_unit", "raw_total"):
                retained(client, prefix+field, b"")
            # Supprimer les anciennes copies avant les nouvelles pour éviter
            # qu'une coupure au milieu du nettoyage ressuscite un ancien index.
            for field in ("count", "total"):
                confirmed(client, prefix+field, b"", literal=True)
            for field in ("value", "raw_count", "revision"):
                confirmed(client, prefix+field, b"")
            cache[marker] = True


SCALES = {"voltage": 10, "current": 100, "power": 1, "energy_pos": 1000,
          "energy_neg": 1000, "power_factor": 100, "frequency": 100}


def changed(key, value, previous):
    if value == previous:
        return False
    if key.startswith("pulse/"):
        return True
    metric = key[4:] if (key.startswith("ch1_") or key.startswith("ch2_")) else key
    step = MQTT_MIN_STEPS.get(metric, 1)
    if step <= 1:
        return True
    scale = SCALES.get(metric)
    if not scale:
        return True
    if metric == "power" and (value == 0 or previous == 0 or (value < 0) != (previous < 0)):
        return True
    return abs(round(value * scale) - round(previous * scale)) >= step


def publish_batch(client, data, rows, cache, journal=None):
    sent = False
    for i, row in enumerate(rows):
        prefix = "ch%d_" % (i + 1)
        if not row["enabled"] and prefix not in cache:
            # Un message retained vide efface la dernière valeur du broker.
            for field in ("power", "voltage", "current", "power_factor", "energy_pos", "energy_neg"):
                retained(client, prefix + field, b"")
            cache[prefix] = None
    for key, value in data.items():
        if key in cache and not changed(key, value, cache[key]):
            continue
        payload = str(value).encode()
        if key.startswith("pulse/") and (key.endswith("/count") or key.endswith("/total")):
            if key.endswith("/count") and journal is not None:
                import binascii
                i = int(key.split("/")[1]) - 1
                token = binascii.hexlify(journal.operations[i])
                # Un même cumul représente la même révision, même après reconnexion.
                revision = str(journal.revision(i, value)).encode()
                confirmed(client, key[:-5] + "revision", revision + b":" + payload + b":" + token)
            confirmed(client, key, payload)
        else:
            retained(client, key, payload)
        cache[key] = value
        sent = True
        if DEBUG_MQTT:
            print("Publié MQTT:", key, "=>", value)
    if sent:
        indicate_batch()


def ensure_wifi(wlan):
    if wlan.isconnected():
        return True
    led.off()
    print("Connexion Wi-Fi...")
    try:
        # L'ESP32 peut déjà être en cours de reconnexion automatique.
        if wlan.status() != network.STAT_CONNECTING:
            wlan.connect(WIFI_SSID, WIFI_PASSWORD)
    except OSError as error:
        print("Wi-Fi :", error)
    for _ in range(WIFI_WAIT_S):
        if wlan.isconnected():
            break
        time.sleep_ms(1000)
    if not wlan.isconnected():
        return False
    print("Wi-Fi connecté", wlan.ifconfig())
    return True


def close_client(client):
    led_timer.deinit()
    led.off()
    if client is not None and getattr(client, "sock", None) is not None:
        try:
            client.sock.close()
        except OSError:
            pass


def mqtt_client(suffix="", service=None):
    if service is None:
        # Adaptateur historique pour les tests du protocole hors carte.
        factory = globals().get("MQTTClient")
        if factory is None:
            from umqtt.simple import MQTTClient as factory
        return factory(
            (MQTT_CLIENT_NAME + suffix).encode(), MQTT_BROKER, port=MQTT_PORT,
            user=MQTT_USER.encode() if MQTT_USER else None,
            password=MQTT_PASSWORD.encode() if MQTT_USER else None,
            keepalive=2 * MQTT_PING_S)
    from restore import CooperativeMQTT
    return CooperativeMQTT((MQTT_CLIENT_NAME + suffix).encode(), MQTT_BROKER, MQTT_PORT,
                           MQTT_USER.encode() if MQTT_USER else None,
                           MQTT_PASSWORD.encode() if MQTT_USER else None,
                           2 * MQTT_PING_S, service)


def connect_mqtt(service=None):
    client = mqtt_client(service=service)
    try:
        client.set_last_will(mqtt_topic("status"), b"offline", retain=True)
        client.connect(timeout=3 if service is not None else MQTT_TIMEOUT_S)
        client.sock.settimeout(0.75 if service is not None else MQTT_TIMEOUT_S)
    except Exception:
        close_client(client)
        raise
    return client


def check_ping(client):
    # Session sans abonnement ni PUBACK en attente : seul PINGRESP est attendu.
    client.ping()
    if client.sock.read(2) != b"\xd0\x00":
        raise OSError("PINGRESP absent ou invalide")


def snapshot_counters(data, counters, journal, local=False):
    if journal is None:
        mask = 15
    elif getattr(journal, "local_enabled", False) is True:
        mask = journal.local_mask if local else journal.publish_mask
    else:
        mask = journal.checked
    for i, counter in enumerate(counters):
        if mask & (1 << i):
            counter.snapshot(data)


class Health:
    """Chronométrage borné; aucun historique croissant ni feed depuis les IRQ."""
    STAGES = ("startup", "loop", "wifi", "nvs", "mqtt_connect", "mqtt_version",
              "restore", "modbus", "http", "filter", "mqtt_publish", "mqtt_ping",
              "mqtt_cleanup", "mqtt_values", "mqtt_metadata", "mqtt_status",
              "ota_validate", "ota_install", "mqtt_close", "sleep", "gc",
              "mqtt_offline_http", "diagnostic_save", "other")
    SLOW_MS = 1000
    SLOW_SAVE_MS = 300000
    def __init__(self, watchdog=None, cause=None):
        from array import array
        self.events = []
        self.native = dict(free=None, largest=None, min_free=None, min_largest=None)
        self.native_at = None
        self.http_seen = None
        self.radio = dict(pm_off=False, resets=0, timeouts=0, armed=True)
        self.rssi = None
        self.gc_check = self.rssi_at = None
        self.wdt = watchdog
        self.cause = cause
        self.stage = "startup"
        self.last = time.ticks_ms()
        self.stage_at = self.last
        self.uptime = self.max_loop = self.cycles = self.connections = 0
        self.free = self.min_free = None
        self.gc_at = self.last
        self.gc_free = self.gc_min = self.gc_alloc = None
        self.gc_max = self.gc_last = self.gc_count = 0
        self.error = ""
        self.error_stage = ""
        self.error_errno = None
        self.mqtt_errors = 0
        self.mqtt_message = ""
        self.http_requests = self.http_errors = self.http_empty = 0
        self.http_route = ""
        self.http_last_error = ""
        self.http_errno = None
        self.http_last_status = 0
        self.http_write_errors = 0
        self.http_last = self.http_max = 0
        self.slow_stage = ""
        self.slow_ms = 0
        self.slow_count = 0
        self.slow_dirty = False
        self.slow_saved_at = None
        # Quatre nombres 32 bits par phase, espace constant (~384 octets utiles).
        n = len(self.STAGES)
        self.stage_count = array("I", [0]*n)
        self.stage_last = array("I", [0]*n)
        self.stage_max = array("I", [0]*n)
        self.stage_slow = array("I", [0]*n)
        self.previous = self.read_trace("last-error.json")
        self.previous_slow = self.read_trace("last-slow.json")

    @staticmethod
    def read_trace(path):
        try:
            import json
            with open(path) as f:
                # Ne pas charger un fichier de diagnostic arbitrairement gros.
                record = json.loads(f.read(513))
            if isinstance(record, dict):
                return record
        except (OSError, ValueError, MemoryError):
            pass
        return None

    @staticmethod
    def errno(error):
        args = getattr(error, "args", ())
        return args[0] if args and type(args[0]) is int else None

    def _finish(self, now):
        elapsed = max(0, time.ticks_diff(now, self.stage_at))
        try:
            i = self.STAGES.index(self.stage)
        except ValueError:
            i = len(self.STAGES)-1
        self.stage_count[i] = min(0xffffffff, self.stage_count[i]+1)
        self.stage_last[i] = elapsed
        if elapsed > self.stage_max[i]:
            self.stage_max[i] = elapsed
        # Le sommeil volontaire et le démarrage ne sont pas des blocages.
        if elapsed >= self.SLOW_MS and self.stage not in ("sleep", "startup", "loop", "diagnostic_save"):
            self.stage_slow[i] = min(0xffffffff, self.stage_slow[i]+1)
            self.slow_count = min(0xffffffff, self.slow_count+1)
            self.slow_stage, self.slow_ms = self.stage, elapsed
            self.slow_dirty = True
        self.stage_at = now

    def step(self, stage):
        now = time.ticks_ms()
        self._finish(now)
        self.stage = stage
        if DEBUG_STAGE:
            # Option console USB uniquement; aucune écriture non volatile par étape.
            print("DIAG enter", stage, now)

    def event(self, stage, code):
        try:
            if len(self.events) >= 8:
                self.events.pop(0)
            ms = self.uptime + max(0, time.ticks_diff(time.ticks_ms(), self.last))
            self.events.append((ms, stage, code, self.rssi, gc.mem_free()))
        except (MemoryError, AttributeError):
            pass

    def sample_native(self, now, force=False):
        if not force and self.native_at is not None and time.ticks_diff(now,self.native_at)<5000:
            return
        self.native_at = now
        try:
            import esp32
            total = largest = 0
            for heap in esp32.idf_heap_info(esp32.HEAP_DATA):
                total += heap[1]
                largest = max(largest,heap[2])
            n = self.native
            n["free"], n["largest"] = total, largest
            for key, value in (("min_free",total),("min_largest",largest)):
                if n[key] is None or value < n[key]:
                    n[key] = value
        except (ImportError, AttributeError, OSError, MemoryError, TypeError):
            self.native["free"] = self.native["largest"] = None

    def maintain(self, now):
        # Aussi pendant les attentes réseau. Ne jamais nourrir le watchdog ici.
        if self.gc_check is not None and time.ticks_diff(now, self.gc_check) < 100:
            return
        self.gc_check = now
        self.sample_native(now)
        self.sample()
        age = time.ticks_diff(now, self.gc_at)
        if age >= 5000 or (age >= 250 and self.free is not None and self.free < 20480):
            previous = self.stage
            self.collect()
            self.step(previous)

    def mqtt_fault(self, error):
        self.mqtt_message = str(error)[:128] or type(error).__name__
        self.sample_native(time.ticks_ms(), True)
        self.event(self.stage, self.errno(error))
        print("MQTT fault", self.stage, self.errno(error), "idf", self.native["free"], "largest", self.native["largest"])
        self.error = "MQTT " + type(error).__name__
        self.error_stage = self.stage
        self.error_errno = self.errno(error)
        self.mqtt_errors = min(0xffffffff, self.mqtt_errors+1)

    def http_begin(self):
        self.http_requests = min(0xffffffff, self.http_requests+1)
        self.http_route = "unknown"
        self.http_last_status = 0

    def http_fault(self, error, reason="http"):
        self.event(reason, self.errno(error))
        self.http_errors = min(0xffffffff, self.http_errors+1)
        self.http_last_error = type(error).__name__
        self.http_errno = self.errno(error)

    def http_end(self, elapsed):
        self.http_last = elapsed
        self.http_max = max(self.http_max, elapsed)

    def sample(self):
        import gc
        if hasattr(gc, "mem_free"):
            self.free = gc.mem_free()
            self.min_free = self.free if self.min_free is None else min(self.min_free, self.free)

    def collect(self):
        import gc
        self.step("gc")
        gc.collect()
        now = time.ticks_ms()
        elapsed = max(0, time.ticks_diff(now, self.stage_at))
        self.gc_last = elapsed
        self.gc_max = max(self.gc_max, elapsed)
        self.gc_count = min(0xffffffff, self.gc_count+1)
        self.gc_at = now
        self.sample()
        self.gc_free = self.free
        if self.gc_free is not None:
            self.gc_min = self.gc_free if self.gc_min is None else min(self.gc_min, self.gc_free)
        if hasattr(gc, "mem_alloc"):
            self.gc_alloc = gc.mem_alloc()
        self.step("loop")

    def progress(self):
        now = time.ticks_ms()
        self._finish(now)
        self.stage = "loop"
        elapsed = max(0, time.ticks_diff(now, self.last))
        self.uptime += elapsed
        self.max_loop = max(self.max_loop, elapsed)
        self.last = now
        self.cycles += 1
        self.sample()
        if self.cycles == 1:
            self.collect()
        else:
            self.maintain(now)
        # Ne jamais ajouter une écriture Flash à chaque phase ou impulsion.
        if self.slow_dirty and (self.slow_saved_at is None or time.ticks_diff(now, self.slow_saved_at) >= self.SLOW_SAVE_MS):
            self.slow_saved_at = now
            self.step("diagnostic_save")
            try:
                import json
                import ota_boot
                record = dict(version=PROJECT_VERSION, stage=self.slow_stage,
                              ms=self.slow_ms, uptime_s=self.uptime//1000)
                ota_boot.atomic("last-slow.json", json.dumps(record).encode())
                self.slow_dirty = False
            except (OSError, ValueError, MemoryError):
                pass
            finally:
                self.step("loop")
        if self.wdt is not None:
            self.wdt.feed()

    def status(self):
        # Format compact: le détail n'est généré que sur /diagnostics.
        return dict(uptime_s=self.uptime//1000, max_loop_ms=self.max_loop,
                    ram_free=self.free, ram_min=self.min_free, mqtt_connections=self.connections,
                    cycles=self.cycles, stage=self.stage, watchdog=self.wdt is not None,
                    reset_cause=self.cause, last_error=self.error, previous_error=self.previous,
                    ram_after_gc=self.gc_free, gc_max_ms=self.gc_max,
                    slow_stage=self.slow_stage, slow_ms=self.slow_ms,
                    error_stage=self.error_stage, error_errno=self.error_errno,
                    http_errors=self.http_errors)

    def details(self):
        return dict(version=PROJECT_VERSION, health=self.status(), rssi_dbm=self.rssi, wifi=self.radio, idf=self.native,
                    event_columns=("uptime_ms","stage","errno","rssi_dbm","free"),
                    events=self.events,
                    stage_columns=("calls", "last_ms", "max_ms", "over_1s"),
                    stages={name: [self.stage_count[i], self.stage_last[i],
                                   self.stage_max[i], self.stage_slow[i]]
                            for i, name in enumerate(self.STAGES) if self.stage_count[i]},
                    gc=dict(count=self.gc_count, last_ms=self.gc_last, max_ms=self.gc_max,
                            ram_after=self.gc_free, ram_after_min=self.gc_min, allocated=self.gc_alloc),
                    mqtt=dict(errors=self.mqtt_errors, stage=self.error_stage, errno=self.error_errno, message=self.mqtt_message),
                    http=dict(requests=self.http_requests, errors=self.http_errors, empty=self.http_empty,
                              write_errors=self.http_write_errors, route=self.http_route,
                              last_status=self.http_last_status, error=self.http_last_error,
                              errno=self.http_errno, last_ms=self.http_last, max_ms=self.http_max),
                    last_slow=dict(stage=self.slow_stage, ms=self.slow_ms, count=self.slow_count),
                    previous_slow=self.previous_slow)

    def fatal(self, error):
        self.error = type(error).__name__
        try:
            import gc
            gc.collect()
            import json
            import ota_boot
            record = dict(version=PROJECT_VERSION, stage=self.stage, error=self.error)
            if record != self.previous:
                ota_boot.atomic("last-error.json", json.dumps(record).encode())
        except Exception:
            pass


def radio_on(wlan, health):
    wlan.active(True)
    try:
        # Un seul propriétaire des tentatives de connexion.
        wlan.config(reconnects=0)
    except (AttributeError, OSError, TypeError, ValueError):
        print("Wi-Fi reconnects indisponible")
    try:
        wlan.config(pm=network.WLAN.PM_NONE)
        health.radio["pm_off"] = wlan.config("pm") == network.WLAN.PM_NONE
    except (AttributeError, OSError, TypeError, ValueError):
        health.radio["pm_off"] = False
    print("Wi-Fi PM_NONE", health.radio["pm_off"])


class LocalService:
    """Service des fonctions locales entre les opérations réseau.

    Aucun appel MQTT ici, aucun thread, aucun feed watchdog depuis le callback.
    PCNT matériel, sauvegardes traitées ici hors callbacks GPIO.
    """
    def __init__(self, wlan, modbus, counters, web, journal, health, cache):
        self.wlan, self.modbus, self.counters = wlan, modbus, counters
        self.web, self.journal, self.health, self.cache = web, journal, health, cache
        self.raw = {}
        self.bus_poll = modbus.poll
        self.sent_in_slice = 0
        self.read_at = self.web_at = self.wifi_at = self.persist_at = self.wifi_started = None
        self.connected = False
        self.mqtt = False
        self.suspended = False
        self.rows = self.meter_rows = None
        self.off_at = self.failed_at = self.down_at = self.log_at = None
        self.cool_at = None
        self.phase = "idle"

    def begin(self):
        self.sent_in_slice = 0
        self.rows = self.web.rows if self.web else None
        self.meter_rows = self.web.meter_rows if self.web else None

    def delivered(self):
        # Appelé uniquement après envoi complet (après PUBACK pour QoS 1).
        if self.suspended:
            return
        self.sent_in_slice += 1
        if self.sent_in_slice >= 3:
            self.sent_in_slice = 0
            time.sleep_ms(1)
            self()
            if self.health:
                stage = self.health.stage
                self.health.progress()
                self.health.step(stage)

    def timeout(self, error):
        if not self.health:
            return
        r = self.health.radio
        # Délai TCP, échec de réservation lwIP, manque de mémoire ou de buffers.
        if self.health.errno(error) in (110, -203, 12, 105) or isinstance(error,MemoryError):
            if not r["timeouts"]:
                self.failed_at = time.ticks_ms()
            r["timeouts"] = min(255, r["timeouts"]+1)
        else:
            r["timeouts"] = 0

    def wifi(self):
        now = time.ticks_ms()
        h = self.health
        if self.off_at is not None:
            if time.ticks_diff(now, self.off_at) < 500:
                return False
            try:
                radio_on(self.wlan, h)
            except OSError as error:
                self.off_at = now
                print("Wi-Fi activation", error)
                return False
            self.off_at = None
            self.phase = "idle"
            self.wifi_at = self.wifi_started = None
        online = self.wlan.isconnected()
        if h:
            r = h.radio
            r["phase"] = self.phase
            if self.log_at is None or time.ticks_diff(now, self.log_at) >= 30000:
                self.log_at = now
                h.sample_native(now, True)
                print("NET", h.uptime//1000, "wifi", online, "rssi", h.rssi,
                      "mqtt", self.mqtt, "timeouts", r["timeouts"],
                      "resets", r["resets"], "free", h.free,
                      "idf", h.native["free"], "largest", h.native["largest"],
                      "phase", self.phase, "last_err", h.error_errno)
                stats = getattr(self.modbus, "stats", None)
                if isinstance(stats, dict):
                    print("LOCAL JSY", stats.get("valid"), "timeouts", stats.get("timeouts"),
                          "HTTP", h.http_requests, "errors", h.http_errors,
                          "journal_seq", getattr(self.journal, "seq", None),
                          "persist_errors", getattr(self.journal, "persist_errors", None))
            if online:
                self.down_at = None
            elif self.down_at is None:
                self.down_at = now
            if self.cool_at is not None and time.ticks_diff(now,self.cool_at) >= 300000:
                self.cool_at = None
            if h.http_seen is not None and time.ticks_diff(now,h.http_seen) >= 45000:
                h.http_seen = None
            # Une panne du broker seul ne doit pas provoquer une boucle radio.
            stalled = (online and r["armed"] and not self.mqtt and r["timeouts"] >= 3
                       and time.ticks_diff(now,self.failed_at) >= 45000
                       and h.http_seen is None)
            lost = not online and time.ticks_diff(now,self.down_at) >= 120000
            if self.cool_at is None and (lost or stalled) and not self.suspended:
                self.cool_at = now
                reason = "wifi_lost" if lost else "wifi_stalled"
                h.event(reason, None)
                print("NET recovery", reason)
                if self.web:
                    self.web.stop_listener()
                try:
                    try:
                        self.wlan.disconnect()
                    except OSError:
                        pass
                    self.wlan.active(False)
                except OSError as error:
                    print("Wi-Fi arrêt", error)
                else:
                    self.connected = False
                    self.phase = "off"
                    self.off_at = time.ticks_ms()
                    r["pm_off"] = r["armed"] = False
                    r["resets"] += 1
                    r["timeouts"] = 0
                    self.down_at = None
                    return False
        if online:
            if not self.connected:
                print("Wi-Fi connecté", self.wlan.ifconfig())
            self.phase = "online"
            self.connected = True
            return True
        if self.connected or self.phase == "online":
            if h:
                h.event("wifi_down", None)
            self.connected = False
            if self.web:
                self.web.stop_listener()
            self.phase = "idle"
        # status() peut retourner IDLE pendant une tentative réelle.
        # Aucune reconfiguration avant expiration et déconnexion explicite.
        if self.phase == "joining":
            if time.ticks_diff(now,self.wifi_started) < 30000:
                return False
            try:
                self.wlan.disconnect()
            except OSError:
                pass
            self.phase = "pause"
            self.wifi_at = now
            return False
        if self.phase == "pause" and time.ticks_diff(now,self.wifi_at) < 2000:
            return False
        self.phase = "joining"
        self.wifi_started = now
        try:
            self.wlan.connect(WIFI_SSID, WIFI_PASSWORD)
        except OSError as error:
            print("Wi-Fi association", error)
        return False

    def tick(self, force=False):
        now = time.ticks_ms()
        prev = self.health.stage if self.health else None
        try:
            if self.health:
                h = self.health
                h.maintain(now)
                if not self.connected:
                    h.rssi = h.rssi_at = None
                elif h.rssi_at is None or time.ticks_diff(now, h.rssi_at) >= 5000:
                    h.rssi_at = now
                    try:
                        value = self.wlan.status("rssi")
                        h.rssi = value if type(value) is int else None
                    except (AttributeError, OSError, ValueError, TypeError):
                        h.rssi = None
            if self.journal is not None and (self.journal.requested or self.persist_at is None or time.ticks_diff(now, self.persist_at) >= 250):
                if self.health:
                    self.health.step("nvs")
                self.persist_at = now
                self.journal.service(now)
            # Le commit Flash peut durer plus longtemps qu'une trame JSY.
            now = time.ticks_ms()
            if self.read_at is None or time.ticks_diff(now, self.read_at) >= 5:
                if self.health:
                    self.health.step("modbus")
                self.read_at = now
                result = self.bus_poll(now, READ_INTERVAL)
                if result is not None:
                    self.raw = result or {}
            if self.web and not self.suspended and self.connected and (force or self.web_at is None or time.ticks_diff(now, self.web_at) >= (5 if self.web.stream else 50)):
                if self.health:
                    self.health.step("http")
                self.web_at = now
                self.web.poll(self.raw, self.mqtt, self.cache)
        finally:
            if self.health and prev is not None and self.health.stage != prev:
                self.health.step(prev)

    def __call__(self):
        # CoopSocket borne chaque opération. Le coût des messages déjà livrés
        # ne réduit pas le délai du message suivant.
        if not self.wlan.isconnected():
            self.connected = False
            if self.web:
                self.web.stop_listener()
            raise OSError("Wi-Fi interrompu")
        if not self.suspended:
            self.tick()
            # Un changement de configuration pendant un envoi invalide le lot.
            # Fermer la session et refaire le lot avec les nouvelles lignes.
            if self.web and (self.rows is not self.web.rows or self.meter_rows is not self.web.meter_rows):
                raise OSError("Configuration modifiée pendant la publication")


def supervise(wlan, modbus, counters=(), web=None, journal=None, health=None, cooperative=False):
    import channels
    import meters
    import ota_boot
    from meters import required_mask, ready_for
    rows = None if web else channels.load()
    meter_rows = meters.load(False) if counters and not web else None
    # Sans meters.json, les PCNT utilisent PULSE_INPUTS ; publier aussi ces
    # noms et coefficients par défaut, sans modifier les calculs des PCNT.
    meter_metadata_rows = meters.defaults() if counters and not web and meter_rows is None else None
    manager = getattr(web, "ota", None) if web else None
    client = None
    failures = 0
    last_values = {}
    metadata_cache = {}
    local = journal is not None and getattr(journal, "local_enabled", False) is True
    recovery = None
    service = LocalService(wlan, modbus, counters, web, journal, health, last_values) if cooperative else None
    retry_at = None
    retry_ms = 1000
    deferred_at = None
    while True:
        if health:
            health.progress()
            health.step("ota_validate")
        ota_boot.deadline()
        if local and not service:
            if health:
                health.step("nvs")
            journal.flash_tick(time.ticks_ms())
        if health:
            health.step("wifi")
        if not (service.wifi() if service else wlan.isconnected()):
            if recovery is not None:
                recovery.close()
                recovery = None
            if manager is not None:
                manager.abort_pending("Wi-Fi interrompu : action OTA annulée")
            close_client(client)
            client = None
            if journal is not None:
                journal.absent = 0
            if service:
                service.mqtt = False
                retry_at = None
                retry_ms = 1000
                if not service.connected and web:
                    web.close_stream()
                service.tick()
                time.sleep_ms(10)
                continue
            if not ensure_wifi(wlan):
                if counters:
                    print("Wi-Fi indisponible, index conservés")
                    continue
                print("Wi-Fi indisponible, redémarrage")
                return reset()
        if service:
            service.begin()
            service.mqtt = client is not None
            service.tick(force=True)
            service.begin()
        if client is None and (not service or retry_at is None or time.ticks_diff(time.ticks_ms(), retry_at) >= retry_ms):
            if health:
                health.step("mqtt_connect")
            # Reporter la tentative, jamais les autres services. Limite anti-famine.
            if service and web and web.stream and web.stream.sending:
                now = time.ticks_ms()
                if deferred_at is None:
                    deferred_at = now
                if time.ticks_diff(now, deferred_at) < 250:
                    time.sleep_ms(5)
                    continue
            deferred_at = None
            print("Connexion MQTT", failures + 1)
            try:
                client = connect_mqtt(service)
            except Exception as error:
                if health:
                    health.mqtt_fault(error)
                if service:
                    service.timeout(error)
                    if isinstance(error,MemoryError) or Health.errno(error) == -203:
                        gc.collect()
                print("Connexion MQTT impossible", type(error).__name__, error)
                if service:
                    retry_at = time.ticks_ms()
                    retry_ms = min(30000, retry_ms*2)
            if client is not None:
                if service:
                    service.mqtt = True
                    retry_at = None
                if health:
                    health.connections += 1
                    health.radio["timeouts"] = 0
                if journal is not None:
                    journal.absent = 0
                    journal.empty_since = None
                if health:
                    health.step("mqtt_version")
                try:
                    publish_version(client, strict=True)
                except (OSError, MemoryError) as error:
                    if health:
                        health.mqtt_fault(error)
                    close_client(client)
                    client = None
                    if service:
                        service.mqtt = False
                        retry_at = time.ticks_ms()
                        retry_ms = min(30000, retry_ms*2)
                    continue
                last_values.clear()
                metadata_cache.clear()
                last_ping = time.ticks_ms()
                js_online = None
                misses = 0
                announce = True
                last_attempt = None
                pulse_status = None
                led.on()

        if client is not None:
            started = time.ticks_ms()
            current_rows = getattr(web, "meter_rows", None) if web else (meter_rows or meter_metadata_rows)
            needed = required_mask(current_rows)
            if recovery is not None:
                if health:
                    health.step("restore")
                if recovery.step():
                    recovery = None
                    last_attempt = time.ticks_ms()
            elif journal is not None and journal.needs_check and (last_attempt is None or journal.checked & needed != needed):
                if last_attempt is None or time.ticks_diff(started, last_attempt) >= 30000:
                    if health:
                        health.step("restore")
                    last_attempt = started
                    if local:
                        from restore import Recovery
                        # La socket secondaire est lue par étapes, entre deux
                        # acquisitions. Pas de thread ni d'attente de tous les retained.
                        recovery = Recovery(mqtt_client("-restore", service), MQTT_TOPIC_BASE, journal, PROJECT_VERSION)
                        if recovery.step():
                            recovery = None
                            last_attempt = time.ticks_ms()
                    else:
                        from restore import recover
                        recover(mqtt_client("-restore", service), MQTT_TOPIC_BASE, journal, PROJECT_VERSION)
            if service and recovery is not None and announce:
                # Laisser avancer la lecture retained avant le premier lot.
                # Le scan est borné dans restore.py. UART, PCNT et HTTP restent servis.
                service.tick()
                time.sleep_ms(10)
                continue
            if local:
                if health:
                    health.step("nvs")
                journal.service(time.ticks_ms())
            if health:
                health.step("modbus")
            data = service.raw.copy() if service else (modbus.read_data() or {})
            valid = bool(data)
            if web and local and not service:
                if health:
                    health.step("http")
                view = data.copy()
                snapshot_counters(view, counters, journal, local=True)
                web.poll(view, True, last_values)
                del view
                if health:
                    health.step("nvs")
                journal.flash_tick(time.ticks_ms())
            snapshot_counters(data, counters, journal)
            if web and not local and not service:
                if health:
                    health.step("http")
                web.poll(data, True, last_values)
            if health:
                health.step("filter")
            active = web.rows if web else rows
            data = channels.apply(data, active)
            active_meters = getattr(web, "meter_rows", None) if web else meter_rows
            if active_meters is not None:
                data = meters.apply(data, active_meters)
            elif meter_metadata_rows:
                for i in range(len(meter_metadata_rows)):
                    prefix = "pulse/%d/" % (i+1)
                    if prefix+"total" in data:
                        data[prefix+"raw_total"] = data[prefix+"total"]
            pulse_rows = active_meters or meter_metadata_rows
            data = meters.visible(data, pulse_rows)
            try:
                if health:
                    health.step("mqtt_publish")
                if web and getattr(web, "sync_pending", False):
                    last_values.clear()
                    metadata_cache.clear()
                    if health:
                        health.step("mqtt_version")
                    publish_version(client, strict=True)
                    js_online = None
                    pulse_status = None
                    announce = True
                    if journal is not None and journal.checked & required_mask(pulse_rows) != required_mask(pulse_rows):
                        last_attempt = None
                refresh_network = announce
                if time.ticks_diff(time.ticks_ms(), last_ping) >= MQTT_PING_S * 1000:
                    if health:
                        health.step("mqtt_ping")
                    check_ping(client)
                    last_ping = time.ticks_ms()
                    if health:
                        health.radio["armed"] = True
                    refresh_network = True
                    failures = 0
                if health:
                    health.step("mqtt_status")
                misses = 0 if valid else min(3, misses + 1)
                if not valid and (js_online is None or (js_online and misses == 3)):
                    retained(client, "modbus/status", b"offline")
                    js_online = False
                if valid and not js_online:
                    for key in list(last_values):
                        if key == "frequency" or (key.startswith("ch") and len(key) > 4):
                            del last_values[key]
                if journal is not None and journal.protected and not journal.marked:
                    journal.protect()
                if health:
                    health.step("mqtt_cleanup")
                clear_disabled_pulses(client, pulse_rows, metadata_cache, journal)
                if health:
                    health.step("mqtt_values")
                publish_batch(client, data, active, last_values, journal)
                if health:
                    health.step("mqtt_status")
                if valid and not js_online:
                    retained(client, "modbus/status", b"online")
                    js_online = True
                if journal is not None:
                    enabled_mask = sum(1<<i for i,row in enumerate(pulse_rows) if row["enabled"]) if pulse_rows else 15
                    publish_mask = journal.publish_mask if local else journal.checked
                    current_status = (publish_mask & enabled_mask, enabled_mask)
                    if pulse_status != current_status:
                        for i in range(4):
                            bit = 1 << i
                            if enabled_mask & bit and (pulse_status is None or (pulse_status[0] ^ current_status[0]) & bit):
                                retained(client, "pulse/%d/status" % (i+1),
                                         b"online" if publish_mask & bit else b"offline")
                        aggregate = current_status[0] == enabled_mask
                        if pulse_status is None or (pulse_status[0] == pulse_status[1]) != aggregate:
                            retained(client, "pulse/status", b"online" if aggregate else b"offline")
                        pulse_status = current_status
                if announce:
                    retained(client, "status", b"online")
                    announce = False
                # Les métadonnées ne retardent ni les index ni les statuts.
                # Une nouvelle passe n'envoie que les clés restantes ou modifiées.
                if health:
                    health.step("mqtt_metadata")
                publish_metadata(client, wlan, active, pulse_rows,
                                 metadata_cache, refresh_network, 3 if service else None)
                if web and getattr(web, "sync_pending", False):
                    web.sync_pending = False
                failures = 0
                if service:
                    retry_ms = 1000
                if health:
                    health.step("ota_validate")
                ready = ready_for(True, journal, pulse_rows)
                if ready:
                    ota_boot.healthy()
                if manager is not None and manager.action and not getattr(web, "stream", None):
                    if not ready:
                        manager.abort_pending("Index non confirmés : action OTA annulée")
                    else:
                        def flush():
                            journal.checkpoint()
                            if local and not journal.flash_tick(time.ticks_ms(), force=True, compatibility=True):
                                raise OSError("Sauvegarde Flash non confirmée")
                            if journal.fault or journal.busy:
                                raise OSError("Journal non confirmé")
                            final = {}
                            snapshot_counters(final, counters, journal)
                            final = meters.visible(meters.apply(final, web.meter_rows), web.meter_rows)
                            publish_batch(client, final, active, last_values, journal)
                            if tuple(c.count() for c in counters) != journal.saved:
                                raise OSError("Impulsions pendant la préparation; réessayer au repos")
                            check_ping(client)
                        if health:
                            health.step("ota_install")
                        if service:
                            service.suspended = True
                            service.begin()
                        try:
                            manager.perform(flush)
                        finally:
                            if service:
                                service.suspended = False
            except (OSError, MemoryError) as error:
                if isinstance(error,MemoryError):
                    gc.collect()
                if health:
                    health.mqtt_fault(error)
                    health.step("mqtt_close")
                if manager is not None:
                    manager.abort_pending("MQTT interrompu : action OTA annulée")
                if journal is not None:
                    journal.absent = 0
                if recovery is not None:
                    recovery.close()
                    recovery = None
                print("Session MQTT interrompue", error)
                close_client(client)
                client = None
                if service:
                    service.mqtt = False
                    retry_at = time.ticks_ms()
                    retry_ms = min(30000, retry_ms*2)

        if client is None:
            if service:
                service.mqtt = False
                if not service.connected and web:
                    web.close_stream()
                service.tick()
                time.sleep_ms(10)
                continue
            if not wlan.isconnected():
                continue
            failures += 1
            if failures >= MQTT_ATTEMPTS:
                if not counters:
                    return reset()
                print("MQTT indisponible, index conservés")
                failures = 0
            if web:
                for _ in range(MQTT_RETRY_S * 2):
                    if health:
                        health.progress()
                        health.step("ota_validate")
                    ota_boot.deadline()
                    if not wlan.isconnected():
                        break
                    if health:
                        health.step("modbus")
                    raw = modbus.read_data() or {}
                    if local:
                        if health:
                            health.step("nvs")
                        journal.flash_tick(time.ticks_ms())
                    snapshot_counters(raw, counters, journal, local=local)
                    if health:
                        health.step("http")
                    web.poll(raw, False, last_values)
                    if health:
                        health.step("sleep")
                    time.sleep_ms(500)
            else:
                if health:
                    health.step("sleep")
                time.sleep(MQTT_RETRY_S)
        else:
            if health:
                health.step("sleep")
            elapsed = time.ticks_diff(time.ticks_ms(), started)
            if service:
                # Ne pas dormir 350 ms d'affilée: servir les requêtes locales.
                while elapsed < READ_INTERVAL:
                    service.tick()
                    time.sleep_ms(min(10, READ_INTERVAL-elapsed))
                    elapsed = time.ticks_diff(time.ticks_ms(), started)
            else:
                time.sleep_ms(max(0, READ_INTERVAL - elapsed))


def main():
    import machine
    import ota_boot
    watchdog = None
    try:
        watchdog = machine.WDT(timeout=60000)
    except (AttributeError, OSError, ValueError) as error:
        print("Watchdog indisponible", type(error).__name__)
    boot_step("health")
    health = Health(watchdog, machine.reset_cause())
    health.progress()
    try:
        run_device(health)
    except Exception as error:
        health.fatal(error)
        if ota_boot.TRIAL:
            raise
        try:
            import sys
            sys.print_exception(error)
        except Exception:
            pass
        time.sleep_ms(1000)
        machine.reset()


def run_device(health):
    boot_step("pulses", health)
    from pulses import build_inputs
    boot_step("pcnt", health)
    counters = build_inputs(PULSE_INPUTS, (TX_PIN, RX_PIN, LED_PIN, 21, 22))
    boot_step("index_store", health)
    from index_store import startup_journal, RTCStorage
    boot_step("storage", health)
    journal = startup_journal(INDEX_STORAGE, FRAM_ADDRESS)
    boot_step("irq", health)
    journal.attach(counters)
    boot_step("nvs", health)
    journal.flash_tick(time.ticks_ms(), force=True)
    if journal.protected:
        try:
            journal.protect()
        except OSError as error:
            print("Marqueur Flash à réessayer", error)
    # Compiler les imports volumineux avant de réserver les buffers Wi-Fi.
    boot_step("modbus_import", health)
    from modbus_lib import ModbusJSY
    boot_step("channels", health)
    import channels
    boot_step("meters", health)
    import meters
    if WEB_PORT:
        boot_step("dashboard", health)
        from dashboard import Dashboard
    boot_step("restore", health)
    import restore
    boot_step("uart", health)
    print("UART", UART_ID, "TX", TX_PIN, "RX", RX_PIN, "LED", LED_PIN)
    uart = UART(UART_ID, baudrate=9600, bits=8, parity=None, stop=1,
                tx=Pin(TX_PIN), rx=Pin(RX_PIN), timeout=0, timeout_char=0)
    modbus = ModbusJSY(uart, DEBUG, remember=True)
    # gc.mem_free inclut la croissance possible du tas sur ce port.
    # Collecter les objets temporaires avant d'emprunter davantage à IDF.
    if hasattr(gc, "threshold"):
        gc.threshold(8192)
    boot_step("wifi_start", health)
    wlan = network.WLAN(network.STA_IF)
    radio_on(wlan, health)
    boot_step("wifi_ready", health)
    web = None
    if WEB_PORT:
        boot_step("http_start", health)
        try:
            web = Dashboard(WEB_PORT, WEB_EDIT_KEY, "rtc" if isinstance(journal.backend, RTCStorage) else "fram", PROJECT_VERSION)
            web.journal = journal
            web.health = health
            web.modbus = modbus
            web.counters = counters
        except OSError as error:
            print("Serveur Web indisponible", error)
    boot_step("supervise", health)
    supervise(wlan, modbus, counters, web, journal, health, cooperative=globals().get("COOPERATIVE_NETWORK", True))


if __name__ == "__main__":
    main()
