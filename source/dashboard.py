import socket
import json
import channels
import meters
import ota


class Dashboard:
    def __init__(self, port, key, storage, version=""):
        self.journal = None
        self.version = version
        self.rows = channels.load()
        self.meter_rows = meters.load()
        self.key = key
        self.ota = ota.Manager(version) if version else None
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
        try:
            client.settimeout(0.35)
            self.handle(client, raw, mqtt, cache)
        except (OSError, ValueError, TypeError, KeyError, IndexError):
            try:
                self.reply(client, "400 Bad Request", b"{}")
            except OSError:
                pass
        finally:
            client.close()

    def reply(self, client, status, body):
        client.write(("HTTP/1.0 "+status+"\r\nCache-Control: no-store\r\nContent-Type: application/json\r\n\r\n").encode())
        client.write(body)

    def handle(self, client, raw, mqtt, cache):
        packet = b""
        for _ in range(8):
            part = client.recv(512)
            if not part:
                return
            packet += part
            if b"\r\n\r\n" in packet:
                break
        head, body = packet.split(b"\r\n\r\n", 1)
        lines = head.split(b"\r\n")
        method, path, _ = lines[0].split()
        if method == b"GET" and path == b"/":
            with open("index.html", "rb") as page:
                client.write(b"HTTP/1.0 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\nX-Frame-Options: DENY\r\n\r\n")
                while True:
                    block = page.read(1024)
                    if not block:
                        break
                    client.write(block)
            return
        if method == b"GET" and path == b"/state":
            result = dict(rows=self.rows, data=channels.apply(raw, self.rows),
                          mqtt=mqtt, storage=self.storage, version=self.version)
            meter_rows = getattr(self, "meter_rows", None)
            if meter_rows is not None:
                result["meters"] = meter_rows
                result["data"] = meters.apply(result["data"], meter_rows)
                result["meter_counts"] = [str(raw["pulse/%d/count" % (i+1)])
                    if "pulse/%d/count" % (i+1) in raw else None for i in range(4)]
            manager = getattr(self, "ota", None)
            if manager is not None:
                result["ota"] = manager.status()
            if self.journal:
                result["journal"] = self.journal.diagnostics()
            self.reply(client, "200 OK", json.dumps(result).encode())
            return
        if method != b"POST" or path not in (b"/channels", b"/meters", b"/ota"):
            return self.reply(client, "404 Not Found", b"{}")
        headers = {}
        for line in lines[1:]:
            name, value = line.split(b":", 1)
            headers[name.lower()] = value.strip()
        if not self.key or headers.get(b"x-edit-key") != self.key.encode():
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
        if path == b"/ota":
            if self.ota is None:
                return self.reply(client, "404 Not Found", b"{}")
            try:
                result = self.ota.handle(request, mqtt, self.journal)
            except (OSError, ValueError, TypeError, KeyError) as error:
                return self.reply(client, "400 Bad Request", json.dumps({"error": str(error)[:160]}).encode())
            return self.reply(client, "200 OK", json.dumps(result).encode())
        if path == b"/meters":
            rows = meters.edit(self.meter_rows, request)
            if rows is None:
                return self.reply(client, "409 Conflict", b"{}")
            i = request["index"]
            old = self.meter_rows[i]
            if rows != self.meter_rows:
                meters.save(rows)
                self.meter_rows = rows
                if old["weight"] != rows[i]["weight"] or old["unit"] != rows[i]["unit"]:
                    prefix = "pulse/%d/" % (i+1)
                    # Le cumul brut et sa révision restent valides.
                    cache.pop(prefix + "total", None)
                    cache.pop(prefix + "unit", None)
            return self.reply(client, "200 OK", b"{}")
        rows = channels.validate(request)
        if rows != self.rows:
            channels.save(rows)
            for i, row in enumerate(rows):
                if row != self.rows[i]:
                    prefix = "ch%d_" % (i + 1)
                    for key in list(cache):
                        if key.startswith(prefix):
                            del cache[key]
            self.rows = rows
        self.reply(client, "200 OK", b"{}")
