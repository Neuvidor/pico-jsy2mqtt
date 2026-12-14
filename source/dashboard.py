import socket
import json
import channels
import meters
import ota_boot
import os
import time
import binascii


class HttpSocket:
    """Délai total indépendant du nombre de recv/send et écritures partielles."""
    def __init__(self, raw, now, elapsed, budget=2000):
        import select
        self.raw, self.now, self.elapsed = raw, now, elapsed
        self.start, self.budget = now(), budget
        self.sent = 0
        self.poller = select.poll()
        raw.setblocking(False)
        self.poller.register(raw, 0)

    def wait(self, flags):
        import select
        self.poller.modify(self.raw, flags)
        while self.elapsed(self.now(), self.start) < self.budget:
            ready = self.poller.poll(0)
            if ready:
                ev = ready[0][1]
                if ev & flags:
                    return
                if ev & (getattr(select, "POLLERR", 8)|getattr(select, "POLLHUP", 16)|getattr(select, "POLLNVAL", 32)):
                    raise OSError("HTTP socket fermée")
            time.sleep_ms(5)
        raise OSError(110)

    def recv(self, size):
        import select
        from restore import would_block
        while True:
            self.wait(select.POLLIN)
            try:
                data = self.raw.recv(size)
                if data is not None:
                    return data
            except OSError as error:
                if not would_block(error):
                    raise

    def write(self, data):
        import select
        from restore import would_block
        pos = 0
        view = memoryview(data)
        while pos < len(view):
            self.wait(select.POLLOUT)
            try:
                n = self.raw.send(view[pos:])
            except OSError as error:
                if would_block(error):
                    continue
                raise
            if n is None:
                continue
            if n <= 0:
                raise OSError("HTTP socket fermée")
            pos += n
            self.sent += n
        return pos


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
                    trial=ota_boot.TRIAL, version=self.version)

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
        self.bounded = True
        self.ota = DeferredOTA(version) if version else None
        self.storage = storage
        self.server = socket.socket()
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind(("0.0.0.0", port))
        self.server.listen(2)
        self.server.setblocking(False)

    def poll(self, raw, mqtt, cache):
        try:
            client, _ = self.server.accept()
        except OSError:
            return
        health = getattr(self, "health", None)
        started = self.now() if health is not None else 0
        if health is not None:
            health.http_begin()
        stream = client
        try:
            if getattr(self, "bounded", False):
                stream = HttpSocket(client, self.now, self.elapsed)
            else:
                client.settimeout(0.35)
            self.handle(stream, raw, mqtt, cache)
        except (OSError, ValueError, TypeError, KeyError, IndexError, MemoryError) as error:
            if health is not None:
                health.http_fault(error)
            if isinstance(error, MemoryError):
                import gc
                gc.collect()
            try:
                # Ne jamais ajouter une seconde réponse après un début d'envoi.
                if not isinstance(stream, HttpSocket) or not stream.sent:
                    self.reply(stream, "400 Bad Request", b"{}")
            except (OSError, MemoryError):
                pass
        finally:
            try:
                client.close()
            except OSError:
                pass
            if health is not None:
                health.http_end(max(0, self.elapsed(self.now(), started)))

    def write(self, client, data):
        result = client.write(data)
        # Mesurer les écritures partielles sans modifier le protocole à ce stade.
        if type(result) is int and result != len(data):
            health = getattr(self, "health", None)
            if health is not None:
                health.http_write_errors = min(0xffffffff, health.http_write_errors+1)
        return result

    def reply(self, client, status, body):
        health = getattr(self, "health", None)
        if health is not None:
            health.http_last_status = int(status[:3])
        self.write(client, ("HTTP/1.0 "+status+"\r\nCache-Control: no-store\r\nContent-Type: application/json; charset=utf-8\r\nContent-Length: "+str(len(body))+"\r\nConnection: close\r\n\r\n").encode())
        self.write(client, body)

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
            health.http_route = {b"/": "page", b"/state": "state", b"/diagnostics": "diagnostics",
                                 b"/login": "login", b"/logout": "logout", b"/channels": "channels",
                                 b"/meters": "meters", b"/ota": "ota", b"/initialize": "initialize"}.get(path, "other")
        headers = {}
        for line in lines[1:]:
            name, value = line.split(b":", 1)
            headers[name.lower()] = value.strip()
        if method == b"GET" and path == b"/":
            with open("index.html", "rb") as page:
                if health is not None:
                    health.http_last_status = 200
                self.write(client, ("HTTP/1.0 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\nX-Frame-Options: DENY\r\nContent-Length: "+str(os.stat("index.html")[6])+"\r\nConnection: close\r\n\r\n").encode())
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
            if self.journal:
                result["journal"] = self.journal.diagnostics()
            return self.reply(client, "200 OK", json.dumps(result).encode())
        if method == b"GET" and path == b"/state":
            result = dict(rows=self.rows, data=channels.apply(raw, self.rows),
                          mqtt=mqtt, storage=self.storage, version=self.version,
                          authenticated=self.authorized(headers) if hasattr(self, "key") else False,
                          editable=bool(getattr(self, "key", "")),
                          sync_pending=getattr(self, "sync_pending", False))
            meter_rows = getattr(self, "meter_rows", None)
            if meter_rows is not None:
                result["meters"] = meter_rows
                result["data"] = meters.visible(meters.apply(result["data"], meter_rows), meter_rows)
                result["meter_counts"] = [str(raw["pulse/%d/count" % (i+1)])
                    if "pulse/%d/count" % (i+1) in raw else None for i in range(4)]
            manager = getattr(self, "ota", None)
            if manager is not None:
                result["ota"] = manager.status()
            if self.journal:
                result["journal"] = self.journal.diagnostics()
                result["required_mask"] = meters.required_mask(meter_rows)
                result["ota_ready"] = meters.ready_for(mqtt, self.journal, meter_rows)
                result["index_absent"] = getattr(self.journal, "absent", 0)
            if getattr(self, "health", None) is not None:
                result["health"] = self.health.status()
            self.reply(client, "200 OK", json.dumps(result).encode())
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
                result = self.ota.handle(request, mqtt, self.journal, self.meter_rows)
            except (OSError, ValueError, TypeError, KeyError) as error:
                return self.reply(client, "400 Bad Request", json.dumps({"error": str(error)[:160]}).encode())
            return self.reply(client, "200 OK", json.dumps(result).encode())
        if path == b"/meters":
            rows = meters.edit(self.meter_rows, request)
            if rows is None:
                return self.reply(client, "409 Conflict", b"{}")
            i = request["index"]
            if rows != self.meter_rows:
                meters.save(rows)
                self.meter_rows = rows
                cache.clear()
                self.sync_pending = True
            return self.reply(client, "200 OK", b"{}")
        rows = channels.validate(request)
        if rows != self.rows:
            channels.save(rows)
            self.rows = rows
            cache.clear()
            self.sync_pending = True
        self.reply(client, "200 OK", b"{}")
