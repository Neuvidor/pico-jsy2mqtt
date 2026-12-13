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


def read_counts(sock, prefix):
    # Le callback standard umqtt.simple ne fournit pas le bit RETAIN.
    topics = [(prefix + "/pulse/%d/count" % i).encode() for i in range(1, 5)]
    body = b"\x00\x01" + b"".join([struct.pack(">H", len(t)) + t + b"\0" for t in topics])
    packet = b"\x82" + encode_length(len(body)) + body
    sock.settimeout(1)
    if sock.write(packet) != len(packet):
        raise OSError("Souscription MQTT incomplète")
    start = time.ticks_ms()
    values = {}
    ack = False
    # Le broker peut envoyer des PUBLISH avant le SUBACK.
    for _ in range(12):
        if time.ticks_diff(time.ticks_ms(), start) >= 3000:
            break
        op = read_exact(sock, 1)[0]
        size = 0
        for shift in (0, 7, 14, 21):
            byte = read_exact(sock, 1)[0]
            size |= (byte & 127) << shift
            if byte < 128:
                break
        else:
            raise ValueError("Longueur MQTT invalide")
        if not 2 <= size <= max(len(topics[0])+22, 6):
            raise ValueError("Taille de réponse invalide")
        message = read_exact(sock, size)
        if op == 0x90:
            if message != b"\x00\x01\x00\x00\x00\x00":
                raise ValueError("Souscription refusée")
            ack = True
        elif op == 0x31:  # QoS 0 et RETAIN obligatoire
            n = struct.unpack(">H", message[:2])[0]
            topic = message[2:2+n]
            number = message[2+n:]
            if topic not in topics or not 1 <= len(number) <= 20 or not all(48 <= b <= 57 for b in number):
                raise ValueError("Index MQTT invalide")
            value = int(number.decode())
            if value >= 1 << 64 or topic in values:
                raise ValueError("Index hors plage ou dupliqué")
            values[topic] = value
        elif op != 0x30:
            raise ValueError("Paquet MQTT inattendu")
        if ack and len(values) == 4:
            return tuple(values[t] for t in topics)
    raise OSError("Index MQTT incomplets")


def recover(reader, prefix, journal):
    try:
        reader.connect(clean_session=True, timeout=3)
        counts = read_counts(reader.sock, prefix)
        journal.restore(counts)
        print("Index restaurés depuis MQTT", journal.saved)
    except Exception as error:
        print("Restauration différée", error)
    finally:
        sock = getattr(reader, "sock", None)
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
