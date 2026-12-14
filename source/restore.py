"""Lecture ponctuelle MQTT 3.1.1 en session propre, hors session de publication."""
import time
import struct


def encode_length(n):
    result = bytearray()
    while n >= 128:
        result.append((n & 127) | 128)
        n >>= 7
    result.append(n)
    return bytes(result)


# Le port ESP32 1.27 utilise fcntl(O_NONBLOCK) pour connect/read/write.
# Le transport est borné par ticks_ms, indépendamment de umqtt.simple.
def ipv4(host):
    parts = host.split(".")
    if len(parts) != 4 or any(not p or not p.isdigit() or len(p) > 3 or int(p) > 255 for p in parts):
        raise ValueError("MQTT_BROKER: adresse IPv4 requise (DNS bloquant exclu)")
    return ".".join(str(int(p)) for p in parts)


def would_block(error):
    import errno
    code = error.args[0] if error.args else None
    return code in (getattr(errno, "EAGAIN", 11), getattr(errno, "EWOULDBLOCK", 11),
                    getattr(errno, "EINPROGRESS", 115), getattr(errno, "EALREADY", 114))


class CoopSocket:
    """Socket non bloquante, attente coopérative et délai absolu par opération."""
    def __init__(self, raw, service, timeout=1):
        import select
        self.raw, self.service = raw, service
        self.poller = select.poll()
        self.timeout_ms = int(timeout*1000)
        self.raw.setblocking(False)
        self.poller.register(raw, 0)
        self.closed = False

    def settimeout(self, seconds):
        self.timeout_ms = max(1, min(3000, int(seconds*1000)))

    def close(self):
        if not self.closed:
            self.closed = True
            try:
                self.poller.unregister(self.raw)
            except (OSError, KeyError):
                pass
            finally:
                self.raw.close()

    def _service(self, start, budget):
        if time.ticks_diff(time.ticks_ms(), start) >= budget:
            raise OSError(110)
        self.service()
        if time.ticks_diff(time.ticks_ms(), start) >= budget:
            raise OSError(110)

    def _wait(self, flags, start, budget):
        import select
        self.poller.modify(self.raw, flags)
        while True:
            if time.ticks_diff(time.ticks_ms(), start) >= budget:
                raise OSError(110)
            self.service()
            # Un ACK a pu arriver pendant le commit NVS ou pendant HTTP.
            # Le lire immédiatement, sans prolonger l'attente si rien n'est prêt.
            ready = self.poller.poll(0)
            if ready:
                ev = ready[0][1]
                if ev & (getattr(select, "POLLERR", 8)|getattr(select, "POLLHUP", 16)|getattr(select, "POLLNVAL", 32)):
                    raise OSError("Socket interrompue")
                if ev & flags:
                    return
            # Si le service local a consommé le budget, ne pas attendre davantage.
            if time.ticks_diff(time.ticks_ms(), start) >= budget:
                raise OSError(110)
            time.sleep_ms(5)

    def connect(self, address, budget=3000):
        import select
        start = time.ticks_ms()
        self._service(start, budget)
        try:
            self.raw.connect(address)
        except OSError as error:
            if not would_block(error):
                raise
            self._wait(select.POLLOUT, start, budget)
        # Sur ESP32 getsockopt n'est pas exposé. L'écriture CONNECT puis
        # CONNACK valide réellement la session, pas le seul signal POLLOUT.

    def write(self, data):
        import select
        start = time.ticks_ms()
        view = memoryview(data)
        pos = 0
        while pos < len(view):
            self._wait(select.POLLOUT, start, self.timeout_ms)
            try:
                n = self.raw.send(view[pos:])
            except OSError as error:
                if would_block(error):
                    continue
                raise
            if n is None:
                continue
            if n <= 0:
                raise OSError("Socket fermée en écriture")
            pos += n
        return pos

    def read(self, size):
        import select
        start = time.ticks_ms()
        out = bytearray()
        while len(out) < size:
            self._wait(select.POLLIN, start, self.timeout_ms)
            try:
                part = self.raw.recv(size-len(out))
            except OSError as error:
                if would_block(error):
                    continue
                raise
            if part is None:
                continue
            if not part:
                raise OSError("Socket fermée en lecture")
            out.extend(part)
        return bytes(out)


def mqtt_string(value):
    return struct.pack(">H", len(value)) + value


class CooperativeMQTT:
    """MQTT 3.1.1 minimal: CONNECT, QoS0, ping; QoS1 via confirmed()."""
    def __init__(self, client_id, host, port, user, password, keepalive, service):
        self.client_id, self.host, self.port = client_id, host, port
        self.user, self.password, self.keepalive = user, password, keepalive
        self.service = service
        self.sock = None
        self.pid = 0
        self.will = None

    def set_last_will(self, topic, payload, retain=True):
        self.will = (topic, payload, retain)

    def connect(self, clean_session=True, timeout=3):
        import socket
        host = ipv4(self.host)
        if self.sock is not None:
            self.sock.close()
        raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self.sock = CoopSocket(raw, self.service, timeout)
        except Exception:
            raw.close()
            raise
        start = time.ticks_ms()
        try:
            # ESP32 connect() appelle déjà lwip_getaddrinfo. Ne pas le doubler.
            address = (host, self.port)
            self.sock.connect(address, min(3000, int(timeout*1000)))
            flags = 2 if clean_session else 0
            payload = mqtt_string(self.client_id)
            if self.will is not None:
                topic, message, retain = self.will
                flags |= 4 | (32 if retain else 0)
                payload += mqtt_string(topic) + mqtt_string(message)
            if self.user is not None:
                flags |= 128
                payload += mqtt_string(self.user)
                if self.password is not None:
                    flags |= 64
                    payload += mqtt_string(self.password)
            body = b"\0\x04MQTT\x04" + bytes((flags,)) + struct.pack(">H", self.keepalive) + payload
            # Un seul budget de connexion, comprenant CONNECT et CONNACK.
            budget = min(3000, int(timeout*1000))
            remaining = budget-time.ticks_diff(time.ticks_ms(), start)
            if remaining <= 0:
                raise OSError(110)
            self.sock.timeout_ms = remaining
            self.sock.write(b"\x10"+encode_length(len(body))+body)
            remaining = budget-time.ticks_diff(time.ticks_ms(), start)
            if remaining <= 0:
                raise OSError(110)
            self.sock.timeout_ms = remaining
            if self.sock.read(4) != b"\x20\x02\0\0":
                raise OSError("CONNACK refusé ou invalide")
            self.sock.settimeout(0.75)
        except Exception:
            self.sock.close()
            raise

    def publish(self, topic, payload, retain=False):
        body = mqtt_string(topic) + payload
        self.sock.write(bytes((0x31 if retain else 0x30,))+encode_length(len(body))+body)

    def ping(self):
        self.sock.write(b"\xc0\0")


def read_exact(sock, size):
    part = sock.read(size)
    if not part or len(part) != size:
        raise OSError("Trame MQTT incomplète")
    return part


def subscribe(sock, pid, topics):
    filters = [struct.pack(">H", len(t)) + t + b"\0" for t in topics]
    body = struct.pack(">H", pid) + b"".join(filters)
    packet = b"\x82" + encode_length(len(body)) + body
    if sock.write(packet) != len(packet):
        raise OSError("Souscription MQTT incomplète")


def packet(sock, limit, start, journal, filters, cooperative=False):
    op = read_exact(sock, 1)[0]
    size = 0
    for shift in (0, 7, 14, 21):
        byte = read_exact(sock, 1)[0]
        size |= (byte & 127) << shift
        if byte < 128:
            break
    else:
        raise ValueError("Longueur MQTT invalide")
    if size > limit:
        # Garder le topic et vider le contenu sans allouer la taille du message.
        if op not in (0x30, 0x31):
            raise ValueError("Réponse hors limite")
        header = read_exact(sock, 2)
        n = struct.unpack(">H", header)[0]
        if n > min(limit, size-2):
            raise ValueError("Topic hors limite")
        topic = read_exact(sock, n)
        # Une trame excessive ne doit pas immobiliser la boucle principale.
        # Fermer cette session et écarter ce topic au prochain contrôle.
        if topic in filters:
            journal.protect()
            journal.skip.add(topic)
        if size > 65536 or cooperative:
            raise ValueError("Message MQTT trop long")
        remaining = size - 2 - n
        while remaining:
            if time.ticks_diff(time.ticks_ms(), start) >= 5000:
                raise OSError("Délai de lecture dépassé")
            chunk = min(256, remaining)
            read_exact(sock, chunk)
            remaining -= chunk
        journal.skip.discard(topic)
        return op, header + topic
    return op, read_exact(sock, size) if size else b""


def scan_counts(sock, prefix, journal, version, poller=None, partial=None):
    # Le callback standard umqtt.simple ne fournit pas le bit RETAIN.
    topics = [(prefix + "/pulse/%d/raw_count" % i).encode() for i in range(1, 5)]
    legacy = [(prefix + "/pulse/%d/count" % i).encode() for i in range(1, 5)]
    revisions = [(prefix + "/pulse/%d/revision" % i).encode() for i in range(1, 5)]
    probe = (prefix + "/system/version").encode()
    sock.settimeout(2 if poller is None else 0.35)
    filters = topics + revisions + legacy
    requested = [t for t in filters if t not in journal.skip]
    if not requested:
        journal.skip.clear()
        yield (False,)*4
        return
    subscribe(sock, 1, requested)
    start = time.ticks_ms()
    values = [None]*12
    seen = set(i for i,t in enumerate(filters) if t in journal.skip)
    numbers = [None]*4
    ack = probe_ack = verified = ping = False
    processed = 0
    while processed < 28:
        if time.ticks_diff(time.ticks_ms(), start) >= (5000 if poller is None else 20000):
            break
        if poller is not None and not poller.poll(0):
            yield None
            continue
        processed += 1
        op, message = packet(sock, len(topics[0])+128, start, journal, filters, poller is not None)
        if op == 0x90:
            if not ack and message == b"\0\1" + bytes(len(requested)):
                ack = True
                if len(seen) < 12:
                    subscribe(sock, 2, [probe])
            elif ack and not probe_ack and message == b"\0\2\0":
                probe_ack = True
            else:
                raise ValueError("Souscription refusée ou inattendue")
        elif op in (0x30, 0x31):
            if len(message) < 2:
                raise ValueError("Publication tronquée")
            n = struct.unpack(">H", message[:2])[0]
            topic, payload = message[2:2+n], message[2+n:]
            if topic == probe and ack:
                verified = op == 0x31 and payload == version.encode()
                if not verified:
                    raise ValueError("Version retenue non confirmée")
            elif topic in filters:
                journal.protect()
                i = filters.index(topic)
                if i in seen or op != 0x31:
                    payload = b""
                if 4 <= i < 8:
                    parts = payload.split(b":", 2)
                    if (len(parts) != 3 or len(parts[2]) != 32
                            or not all(c in b"0123456789abcdef" for c in parts[2])
                            or not 1 <= len(parts[0]) <= 20
                            or not all(48 <= c <= 57 for c in parts[0])):
                        payload = b""
                    else:
                        numbers[i-4] = int(parts[0].decode())
                        payload = parts[1]
                values[i] = None
                if 1 <= len(payload) <= 20 and all(48 <= b <= 57 for b in payload):
                    value = int(payload.decode())
                    if value < 1 << 64:
                        values[i] = value
                seen.add(i)
                if partial is not None and i < 8:
                    # Une paire raw_count + revision complète ne dépend pas
                    # des réponses des trois autres voies ni du topic version.
                    channel = i % 4
                    if values[channel] is None or values[channel+4] is None:
                        partial.pop(channel, None)
            else:
                raise ValueError("Topic inattendu")
        elif op == 0xd0 and not message and ping:
            yield reconcile(values, seen, numbers, journal)
            return
        else:
            raise ValueError("Paquet MQTT inattendu")
        if partial is not None and ack:
            for i in range(4):
                if values[i] is not None and values[i+4] is not None and numbers[i] is not None:
                    partial[i] = (max(values[i], values[i+4]), numbers[i], values[i+4])
        if ack and len(seen) == 12:
            yield reconcile(values, seen, numbers, journal)
            return
        if probe_ack and verified and not ping:
            if sock.write(b"\xc0\0") != 2:
                raise OSError("PINGREQ incomplet")
            ping = True
        if poller is not None:
            yield None
    raise OSError("Contrôle MQTT incomplet")


def read_counts(sock, prefix, journal, version):
    for result in scan_counts(sock, prefix, journal, version):
        if result is not None:
            return result
    raise OSError("Contrôle MQTT incomplet")


def reconcile(values, seen, numbers, journal):
    journal.skip.clear()
    result = []
    for i in range(4):
        if not journal.checked & (1 << i) and numbers[i] is not None and values[i+4] is not None:
            journal.revisions[i] = (numbers[i], values[i+4])
        # Un raw_count présent (même invalide) prime sur le count historique.
        # En son absence, reprendre count pour migrer sans réinitialisation.
        raw = i if i in seen else i+8
        pair = [values[k] for k in (raw, i+4) if k in seen]
        # False est distinct d'un zéro entier et d'un topic absent (None).
        result.append(False if None in pair else (max(pair) if pair else None))
    return tuple(result)


def apply_counts(journal, counts):
    journal.absent = sum(1 << i for i, value in enumerate(counts) if value is None)
    if journal.mask or any(value is not None for value in counts):
        journal.restore(counts)
    elif not journal.protected:
        journal.empty_scan(time.ticks_ms())
    if journal.protected:
        journal.protect()
    print("Index absolus, masque", journal.mask)


def failed(journal, error):
    journal.absent = 0
    journal.empty_since = None
    for i in range(4):
        if not journal.checked & (1<<i):
            journal.notes[i] = "Reprise différée"
    print("Restauration différée", error)


def close(reader):
    sock = getattr(reader, "sock", None)
    if sock is not None:
        try:
            sock.close()
        except OSError:
            pass


class Recovery:
    """Session secondaire coopérative: au plus une trame par passage."""
    def __init__(self, reader, prefix, journal, version):
        self.reader, self.prefix, self.journal, self.version = reader, prefix, journal, version
        self.scan = None
        self.poller = self.watched = None
        self.partial = {}

    def close(self):
        if self.poller is not None:
            try:
                self.poller.unregister(self.watched)
            except (OSError, KeyError, ValueError):
                pass
            self.poller = self.watched = None
        self.scan = None
        close(self.reader)

    def step(self):
        try:
            if self.scan is None:
                import select
                self.reader.connect(clean_session=True, timeout=3)
                poller = select.poll()
                self.watched = self.reader.sock.raw if isinstance(self.reader.sock, CoopSocket) else self.reader.sock
                poller.register(self.watched, select.POLLIN)
                self.poller = poller
                self.scan = scan_counts(self.reader.sock, self.prefix, self.journal, self.version, poller, self.partial)
            result = next(self.scan)
            if result is None:
                return False
            apply_counts(self.journal, result)
        except Exception as error:
            failed(self.journal, error)
            # Une réponse incomplète ne confirme aucune absence. Mais une
            # paire retained valide déjà reçue peut restaurer sa propre voie.
            if isinstance(error, OSError) or str(error) == "Version retenue non confirmée":
                try:
                    mask = 0
                    counts = [None]*4
                    for i, (count, rev, value) in self.partial.items():
                        bit = 1 << i
                        if not self.journal.checked & bit and not any(
                            t in self.journal.skip for t in (
                                (self.prefix+"/pulse/%d/raw_count"%(i+1)).encode(),
                                (self.prefix+"/pulse/%d/revision"%(i+1)).encode())):
                            counts[i] = count
                            self.journal.revisions[i] = (rev, value)
                            mask |= bit
                    if mask:
                        self.journal.restore(tuple(counts), only=mask)
                        self.journal.protect()
                except Exception as partial_error:
                    failed(self.journal, partial_error)
        self.close()
        return True


def recover(reader, prefix, journal, version):
    try:
        reader.connect(clean_session=True, timeout=3)
        apply_counts(journal, read_counts(reader.sock, prefix, journal, version))
    except Exception as error:
        failed(journal, error)
    finally:
        close(reader)
