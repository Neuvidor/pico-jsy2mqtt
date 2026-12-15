import socket
import gc
import json
import channels
import meters
import ota_boot
import os
import time
import binascii


class HttpStream:
    """Un seul client, transferts bornés, aucun sommeil dans la boucle."""
    def __init__(self, client, start):
        self.client = client
        self.start = self.progress = start
        self.sent = 0
        self.data = bytearray()
        self.total = None
        self.queue = []
        self.page = None
        self.offset = 0
        self.sending = False
        client.setblocking(False)

    def receive(self):
        chunk = self.client.recv(512)
        if chunk is None:
            return False
        if not chunk:
            raise OSError("HTTP fermé")
        self.data.extend(chunk)
        if self.total is None:
            split = self.data.find(b"\r\n\r\n")
            if split < 0:
                if len(self.data) >= 4096:
                    raise ValueError("En-tête trop long")
                return False
            if split+4 > 4096:
                raise ValueError("En-tête trop long")
            length = 0
            for line in bytes(self.data[:split]).split(b"\r\n")[1:]:
                key,value = line.split(b":",1)
                if bytes(key).lower() == b"content-length":
                    length = int(value.strip())
            if not 0 <= length <= 1536:
                raise ValueError("Corps trop long")
            self.total = split+4+length
        return len(self.data) >= self.total

    def recv(self, n):
        block, self.data = self.data[:n], self.data[n:]
        return block

    def write(self, data):
        self.queue.append(data)
        return len(data)

    def send(self):
        if not self.queue and self.page is not None:
            block = self.page.read(1024)
            if not block:
                return True
            self.queue.append(block)
        if not self.queue:
            return True
        buf = self.queue[0]
        n = self.client.send(memoryview(buf)[self.offset:self.offset+1024])
        if n is None:
            return False
        if n <= 0:
            raise OSError("HTTP écriture")
        self.sent += n
        self.offset += n
        if self.offset == len(buf):
            self.queue.pop(0)
            self.offset = 0
        return not self.queue and self.page is None


class DeferredOTA:
    """Le code de transfert est chargé lors de la première action authentifiée."""
    def __init__(self, version):
        self.version = version
        self.manager = None

    @property
    def action(self):
        return self.manager.action if self.manager else None

    def status(self):
        if self.manager:
            return self.manager.status()
        return dict(protocol=ota_boot.PROTOCOL, phase="idle", received=0,
                    total=0, error="", rollback=ota_boot.state()=="ready",
                    trial=ota_boot.TRIAL, version=self.version, history=ota_boot.HISTORY)

    def handle(self, *args):
        if self.manager is None:
            import gc
            gc.collect()
            import ota
            self.manager = ota.Manager(self.version)
        return self.manager.handle(*args)

    def abort_pending(self, reason):
        if self.manager:
            self.manager.abort_pending(reason)

    def perform(self, flush):
        return self.manager.perform(flush)


class Dashboard:
    def __init__(self, port, key, storage, version=""):
        self.journal = None
        self.version = version
        self.rows = channels.load()
        self.meter_rows = meters.load()
        self.key = key
        self.session = None
        self.session_at = 0
        self.login_failures = 0
        self.login_at = 0
        self.sync_pending = False
        self.health = None
        self.last_transfer = self.last_fault = None
        self.ota_min = self.ota_op = None
        self.stream = None
        self.counters = ()
        self.modbus = None
        self.ota = DeferredOTA(version) if version else None
        self.storage = storage
        self.port = port
        self.server = self.retry_at = None
        self.listen()

    def listen(self):
        now = self.now()
        if self.retry_at is not None and self.elapsed(now, self.retry_at) < 5000:
            return False
        listener = None
        try:
            listener = socket.socket()
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(("0.0.0.0", self.port))
            listener.listen(2)
            listener.setblocking(False)
            self.server = listener
            self.retry_at = None
            return True
        except (OSError,MemoryError) as error:
            self.retry_at = now
            if listener is not None:
                try:
                    listener.close()
                except OSError:
                    pass
            print("HTTP listen", error)
            return False

    def stop_listener(self):
        self.close_stream("wifi_down")
        if self.server is not None:
            try:
                self.server.close()
            except OSError:
                pass
            self.server = None

    def close_stream(self, result="closed"):
        stream = self.stream
        if stream is None:
            return
        self.last_transfer = dict(result=result, sent=stream.sent,
                                  ms=self.elapsed(self.now(),stream.start),
                                  route=self.health.http_route if self.health else "")
        self.stream = None
        for obj in (stream.page, stream.client):
            if obj is not None:
                try:
                    obj.close()
                except OSError:
                    pass
        if self.health:
            self.health.http_end(max(0, self.elapsed(self.now(), stream.start)))

    def poll(self, raw, mqtt, cache):
        if getattr(self,"ota",None) and self.ota.manager:
            self.ota.manager.expire()
        from restore import would_block
        if self.server is None and not self.listen():
            return
        if self.stream is None:
            try:
                client, _ = self.server.accept()
            except (OSError,MemoryError) as error:
                if isinstance(error,OSError) and would_block(error):
                    return
                if self.health:
                    self.health.http_fault(error, "accept")
                self.stop_listener()
                self.retry_at = self.now()
                return
            try:
                self.stream = HttpStream(client, self.now())
            except (OSError, MemoryError):
                client.close()
                return
            if self.health:
                self.health.http_begin()
        s = self.stream
        try:
            start = self.now()
            reason = "socket"
            if self.elapsed(start, s.start) >= 20000:
                reason = "total_timeout"
                raise OSError(110)
            if not s.sending:
                if self.elapsed(start, s.progress) >= 4000:
                    reason = "request_timeout"
                    raise OSError(110)
                # Drain buffered fragments without waiting for the next scheduler pass.
                for _ in range(6):
                    old = len(s.data)
                    if s.receive():
                        break
                    if len(s.data) > old:
                        s.progress = self.now()
                    if not s.data and self.elapsed(start,s.start) >= 1000:
                        self.close_stream("idle")
                        return
                    if len(s.data) == old or self.elapsed(self.now(),start) >= 8:
                        return
                else:
                    return
                s.sending = True
                self.handle(s, raw, mqtt, cache)
                s.data = b""
                s.progress = self.now()
            elif self.elapsed(start, s.progress) >= 5000:
                reason = "no_progress"
                raise OSError(110)
            # Rendre la main au PCNT, au JSY et à MQTT entre les rafales.
            for _ in range(4):
                if self.elapsed(self.now(),start) >= 12:
                    return
                previous = s.sent
                if s.send():
                    self.close_stream("ok")
                    return
                if s.sent == previous:
                    return
                s.progress = self.now()
        except (OSError, ValueError, TypeError, KeyError, IndexError, MemoryError) as error:
            if isinstance(error,OSError) and would_block(error):
                if not s.sending and not s.data and self.elapsed(start,s.start) >= 1000:
                    self.close_stream("idle")
                return
            if isinstance(error,MemoryError):
                s.data = b""
                gc.collect()
                reason = "memory"
            if not isinstance(error,(OSError,MemoryError)):
                reason = "invalid"
            self.last_fault = (reason, self.health.http_route if self.health else "",
                               type(error).__name__, s.sent, self.elapsed(self.now(),s.start))
            if self.health:
                self.health.http_fault(error, reason)
                if s.sending:
                    self.health.http_write_errors += 1
            if not s.queue and not s.offset and s.page is None and isinstance(error, (ValueError,TypeError,KeyError,IndexError)):
                s.sending = True
                self.reply(s, "400 Bad Request", b"{}")
                return
            if self.ota and self.ota.action:
                self.ota.abort_pending("Réponse HTTP interrompue")
            if isinstance(error,MemoryError) and not s.sent and s.page is None:
                s.queue = []
                s.sending = True
                s.progress = self.now()
                try:
                    self.reply(s,"503 Service Unavailable",b'{"error":"memory"}')
                    return
                except MemoryError:
                    pass
            self.close_stream(reason)

    def write(self, client, data):
        result = client.write(data)
        # Mesurer les écritures partielles sans modifier le protocole à ce stade.
        if type(result) is int and result != len(data):
            health = getattr(self, "health", None)
            if health is not None:
                health.http_write_errors = min(0xffffffff, health.http_write_errors+1)
        return result

    def json_reply(self, client, result):
        # Bound contiguous allocations. Keep Content-Length for existing clients.
        if not isinstance(client,HttpStream):
            return self.reply(client,"200 OK",json.dumps(result).encode())
        parts = []
        size = 1
        for key in result:
            part = ((("," if parts else "{")+json.dumps(key)+":")+json.dumps(result[key])).encode()
            if parts and len(parts[-1])+len(part)<=512:
                parts[-1] += part
            else:
                parts.append(part)
            size += len(part)
        self.header(client,"200 OK",size)
        client.queue.extend(parts)
        client.queue.append(b"}")

    def reply(self, client, status, body):
        self.header(client,status,len(body))
        self.write(client, body)

    def header(self, client, status, size):
        health = getattr(self, "health", None)
        if health is not None:
            health.http_last_status = int(status[:3])
        self.write(client, ("HTTP/1.0 "+status+"\r\nCache-Control: no-store\r\nContent-Type: application/json; charset=utf-8\r\nContent-Length: "+str(size)+"\r\nConnection: close\r\n\r\n").encode())

    @staticmethod
    def now():
        return time.ticks_ms() if hasattr(time, "ticks_ms") else int(time.monotonic()*1000)

    @staticmethod
    def elapsed(now, old):
        return time.ticks_diff(now, old) if hasattr(time, "ticks_diff") else now-old

    @staticmethod
    def equal(a, b):
        if len(a) != len(b):
            return False
        diff = 0
        for x,y in zip(a,b):
            diff |= x ^ y
        return diff == 0

    def authorized(self, headers, touch=False):
        token = getattr(self, "session", None)
        if not self.key or not token:
            return False
        now = self.now()
        if self.elapsed(now, self.session_at) >= 1800000:
            self.session = None
            return False
        if not self.equal(headers.get(b"x-session", b""), token.encode()):
            return False
        if touch:
            self.session_at = now
        return True

    def handle(self, client, raw, mqtt, cache):
        if isinstance(client, HttpStream):
            # receive() a déjà assemblé la requête et borné sa taille.
            packet, client.data = bytes(client.data), b""
        else:
            packet = b""
            for _ in range(8):
                part = client.recv(512)
                if not part:
                    health = getattr(self, "health", None)
                    if health is not None:
                        health.http_empty = min(0xffffffff, health.http_empty+1)
                    return
                packet += part
                if b"\r\n\r\n" in packet:
                    break
        head, body = packet.split(b"\r\n\r\n", 1)
        lines = head.split(b"\r\n")
        method, path, _ = lines[0].split()
        health = getattr(self, "health", None)
        if health is not None:
            # Pas de chemin arbitraire, mot de passe ou jeton dans le diagnostic.
            health.http_seen = self.now()
            health.http_route = {b"/health":"health", b"/": "page", b"/state": "state", b"/live": "live", b"/diagnostics": "diagnostics",
                                 b"/login": "login", b"/logout": "logout", b"/channels": "channels",
                                 b"/meters": "meters", b"/ota": "ota", b"/initialize": "initialize"}.get(path, "other")
        headers = {}
        for line in lines[1:]:
            name, value = line.split(b":", 1)
            headers[name.lower()] = value.strip()
        manager = getattr(getattr(self,"ota",None),"manager",None)
        if method == b"GET" and path == b"/health":
            brief = dict(version=self.version, mqtt=mqtt, ram=getattr(gc,"mem_free",lambda:None)(),
                phase=manager.phase if manager else "idle", received=manager.received if manager else 0,
                total=manager.total if manager else 0, op=self.ota_op, ota_min=self.ota_min,
                fault=self.last_fault, errors=health.http_errors if health else 0,
                uptime_s=health.uptime//1000 if health else None, trial=ota_boot.TRIAL)
            return self.reply(client,"200 OK",json.dumps(brief).encode())
        if manager and manager.token and manager.phase=="receiving" and method==b"GET" and path in (b"/live",b"/state",b"/diagnostics",b"/"):
            if self.elapsed(self.now(),manager.stamp)<3000:
                return self.reply(client,"503 Service Unavailable",b'{"busy":"ota"}')
        if path in (b"/diagnostics", b"/state", b"/ota", b"/health"):
            gc.collect()
        if method == b"GET" and path == b"/":
            if health is not None:
                health.http_last_status = 200
            filename = ota_boot.ACTIVE + "/index.html" if ota_boot.ACTIVE else "index.html"
            encoding = ""
            cached = getattr(ota_boot, "GZIP_PAGE", None)
            if cached:
                for item in headers.get(b"accept-encoding", b"").lower().split(b","):
                    if item.strip() == b"gzip":
                        filename = cached
                        encoding = "Content-Encoding: gzip\r\n"
                        break
            if isinstance(client, HttpStream):
                client.page = open(filename, "rb")
            self.write(client, ("HTTP/1.0 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\nX-Frame-Options: DENY\r\nVary: Accept-Encoding\r\n"+encoding+"Content-Length: "+str(os.stat(filename)[6])+"\r\nConnection: close\r\n\r\n").encode())
            if not isinstance(client, HttpStream):
                with open(filename, "rb") as page:
                    while True:
                        block = page.read(1024)
                        if not block:
                            break
                        self.write(client, block)
            return
        if method == b"GET" and path == b"/diagnostics":
            if health is None:
                return self.reply(client, "503 Service Unavailable", b"{}")
            result = health.details()
            if getattr(self,"ota",None):
                result["ota"] = self.ota.status()
            result["http_fault"] = self.last_fault
            result["ota_ram_min"] = self.ota_min
            result["http_previous"] = getattr(self,"last_transfer",None)
            if getattr(self,"modbus",None):
                result["uart"] = self.modbus.diagnostics()
            if self.journal:
                result["journal"] = self.journal.diagnostics()
            return self.json_reply(client,result)
        if method == b"GET" and path in (b"/state", b"/live"):
            if getattr(self, "counters", ()):
                raw = raw.copy()
                for i,c in enumerate(self.counters):
                    if self.journal.local_mask & (1<<i):
                        c.snapshot(raw)
            result = dict(rows=self.rows, data=channels.apply(raw, self.rows),
                          mqtt=mqtt, storage=self.storage, version=self.version,
                          authenticated=self.authorized(headers) if hasattr(self, "key") else False,
                          editable=bool(getattr(self, "key", "")),
                          sync_pending=getattr(self, "sync_pending", False))
            meter_rows = getattr(self, "meter_rows", None)
            if meter_rows is not None:
                from config import PULSE_INPUTS
                result["gpios"] = [p[0] for p in PULSE_INPUTS]
                result["meters"] = meter_rows
                result["data"] = meters.visible(meters.apply(result["data"], meter_rows), meter_rows)
                result["meter_counts"] = [str(raw["pulse/%d/count" % (i+1)])
                    if "pulse/%d/count" % (i+1) in raw else None for i in range(4)]
            manager = getattr(self, "ota", None)
            if manager is not None:
                result["ota"] = manager.status()
            if self.journal:
                if path == b"/live":
                    j = self.journal
                    result["journal"] = dict(checked=j.checked,local_mask=j.local_mask,
                        nonvolatile_mode=j.flash.mode if j.flash else "fram" if j.local_enabled else "none",
                        flash_error=j.flash_error,storage_warning=j.storage_warning,
                        pending=[j.saved[i]-j.start[i] if not j.checked & (1<<i) else 0
                                 for i in range(4)])
                else:
                    result["journal"] = self.journal.diagnostics()
                result["required_mask"] = meters.required_mask(meter_rows)
                result["ota_ready"] = meters.ready_for(mqtt, self.journal, meter_rows)
                result["index_absent"] = getattr(self.journal, "absent", 0)
            if path == b"/state" and getattr(self, "health", None) is not None:
                result["health"] = self.health.status()
            self.json_reply(client,result)
            return
        if method != b"POST" or path not in (b"/login", b"/logout", b"/channels", b"/meters", b"/ota", b"/initialize"):
            return self.reply(client, "404 Not Found", b"{}")
        if path != b"/login" and not self.authorized(headers, touch=True):
            return self.reply(client, "403 Forbidden", b"{}")
        size = int(headers.get(b"content-length", b"0"))
        if not 0 < size <= 1536:
            raise ValueError()
        for _ in range(5):
            if len(body) >= size:
                break
            body += client.recv(size-len(body))
        if len(body) != size:
            raise ValueError()
        request = json.loads(body.decode())
        if path == b"/login":
            now = self.now()
            if self.login_failures >= 5:
                if self.elapsed(now, self.login_at) < 30000:
                    return self.reply(client, "429 Too Many Requests", b"{}")
                self.login_failures = 0
            key = request.get("key") if type(request) is dict else None
            if not self.key or type(key) is not str or not self.equal(key.encode(), self.key.encode()):
                self.login_failures += 1
                self.login_at = now
                return self.reply(client, "403 Forbidden", b"{}")
            self.login_failures = 0
            self.session = binascii.hexlify(os.urandom(24)).decode()
            self.session_at = now
            return self.reply(client, "200 OK", json.dumps({"token":self.session}).encode())
        if path == b"/logout":
            self.session = None
            return self.reply(client, "200 OK", b"{}")
        if path == b"/initialize":
            if not mqtt or self.journal is None or self.journal.fault:
                return self.reply(client, "409 Conflict", b"{}")
            try:
                i = request["index"]
                base = request["base"]
                if type(i) is not int or not 0 <= i < 4 or not self.meter_rows[i]["enabled"]:
                    raise ValueError("Activer la voie avant initialisation")
                if type(base) is not str or not 1 <= len(base) <= 20 or not all("0" <= c <= "9" for c in base):
                    raise ValueError("Index brut entier requis")
                self.journal.initialize_missing(i, int(base))
                cache.clear()
                self.sync_pending = True
            except (OSError, ValueError, TypeError, KeyError) as error:
                return self.reply(client, "409 Conflict", json.dumps({"error":str(error)[:160]}).encode())
            return self.reply(client, "200 OK", b"{}")
        if path == b"/ota":
            if self.ota is None:
                return self.reply(client, "404 Not Found", b"{}")
            try:
                op = request.get("op") if type(request) is dict else None
                self.ota_op = op if op in ("begin","chunk","finish","install","cancel","rollback","restart") else "invalid"
                if op=="begin":
                    self.ota_min = None
                packet = head = lines = headers = body = None
                try:
                    result = self.ota.handle(request, mqtt, self.journal, self.meter_rows)
                finally:
                    if hasattr(gc,"mem_free"):
                        free = gc.mem_free()
                        if self.ota_min is None or free < self.ota_min:
                            self.ota_min = free
            except (OSError, ValueError, TypeError, KeyError) as error:
                return self.reply(client, "400 Bad Request", json.dumps({"error": str(error)[:160]}).encode())
            return self.reply(client, "200 OK", json.dumps(result).encode())
        if path == b"/meters":
            try:
                rows = meters.edit(self.meter_rows, request)
                if rows is None:
                    return self.reply(client, "409 Conflict", b"{}")
                i = request["index"]
                target = request.get("target")
                known = self.journal and not self.journal.fault and self.journal.local_mask & (1<<i)
                if target is not None and (not known or not self.journal.checked & (1<<i)):
                    raise ValueError("Attendre la vérification de l’index")
                # Point de référence unique, lu sur le PCNT au traitement du POST.
                count = self.counters[i].count() if known and i<len(self.counters) else None
                meters.correct(rows[i],count,target)
                if rows != self.meter_rows:
                    meters.save(rows)
                    self.meter_rows = rows
                    cache.clear()
                    self.sync_pending = True
                response=dict(row=rows[i],reference=str(count) if count is not None else None)
            except (ValueError,TypeError,KeyError,OSError) as err:
                return self.reply(client,"400 Bad Request",json.dumps(dict(error=str(err)[:120])).encode())
            return self.reply(client, "200 OK", json.dumps(response).encode())
        if type(request) is dict:
            if channels.validate(request.get("before")) != self.rows:
                return self.reply(client, "409 Conflict", b"{}")
            request = request.get("rows")
        rows = channels.validate(request)
        if rows != self.rows:
            channels.save(rows)
            self.rows = rows
            cache.clear()
            self.sync_pending = True
        self.reply(client, "200 OK", b"{}")
