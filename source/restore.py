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
        self.partial = {}

    def close(self):
        close(self.reader)
        self.scan = None

    def step(self):
        try:
            if self.scan is None:
                import select
                self.reader.connect(clean_session=True, timeout=3)
                poller = select.poll()
                poller.register(self.reader.sock, select.POLLIN)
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
