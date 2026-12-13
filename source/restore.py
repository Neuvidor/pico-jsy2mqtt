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


def packet(sock, limit):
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
        raise ValueError("Réponse trop longue")
    return op, read_exact(sock, size) if size else b""


def read_counts(sock, prefix, journal, version):
    # Le callback standard umqtt.simple ne fournit pas le bit RETAIN.
    topics = [(prefix + "/pulse/%d/count" % i).encode() for i in range(1, 5)]
    probe = (prefix + "/version").encode()
    sock.settimeout(2)
    subscribe(sock, 1, topics)
    start = time.ticks_ms()
    values = [None]*4
    seen = set()
    ack = probe_ack = verified = ping = False
    for _ in range(20):
        if time.ticks_diff(time.ticks_ms(), start) >= 5000:
            break
        op, message = packet(sock, len(topics[0])+128)
        if op == 0x90:
            if not ack and message == b"\0\1\0\0\0\0":
                ack = True
                if len(seen) < 4:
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
            elif topic in topics:
                # Toute trace d'un ancien compteur interdit l'initialisation.
                journal.protect()
                i = topics.index(topic)
                if i in seen:
                    values[i] = None
                elif (op == 0x31 and 1 <= len(payload) <= 20
                      and all(48 <= b <= 57 for b in payload)):
                    value = int(payload.decode())
                    if value < 1 << 64:
                        values[i] = value
                seen.add(i)
            else:
                raise ValueError("Topic inattendu")
        elif op == 0xd0 and not message and ping:
            return tuple(values)
        else:
            raise ValueError("Paquet MQTT inattendu")
        if ack and len(seen) == 4:
            return tuple(values)
        if probe_ack and verified and not ping:
            if sock.write(b"\xc0\0") != 2:
                raise OSError("PINGREQ incomplet")
            ping = True
    raise OSError("Contrôle MQTT incomplet")


def recover(reader, prefix, journal, version):
    try:
        reader.connect(clean_session=True, timeout=3)
        counts = read_counts(reader.sock, prefix, journal, version)
        if any(value is not None for value in counts):
            journal.restore(counts)
        elif not journal.protected:
            journal.empty_scan(time.ticks_ms())
        if journal.protected:
            journal.protect()
        print("Index absolus, masque", journal.mask)
    except Exception as error:
        journal.empty_since = None
        print("Restauration différée", error)
    finally:
        sock = getattr(reader, "sock", None)
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
