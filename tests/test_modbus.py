"""Trame du manuel JSY-MK-194G V1.0 §4.4.1 et injections de défauts."""
import sys
import struct
from unittest.mock import Mock, patch

sys.path.insert(0, "source")
with patch.dict(sys.modules, {"ustruct": struct}):
    import modbus_lib as lib

raw = bytes.fromhex("""
01 03 38 00 24 1E F9 00 05 FE A3 05 8D 37 68 00 00 4F 38 00 00 03 E8 00 00
3D F1 00 00 00 00 00 00 13 89 00 24 1E F9 00 05 FE B9 05 8B 67 18 00 00 4E CA 00 00 03 E8
00 00 3D A2 C1 9E""")
clock = Mock()
ticks = iter(range(100000))
clock.ticks_ms.side_effect = lambda: next(ticks)
clock.ticks_diff.side_effect = lambda a, b: a-b
lib.time = clock
uart = Mock()
bus = lib.ModbusJSY(uart)
bus.hold_ms = 400  # horloge simulée accélérée
chunks = []
uart.any.side_effect = lambda: len(chunks[0]) if chunks else 0
uart.read.side_effect = lambda n: chunks.pop(0)
assert bus.crc16(raw[:-2]) == raw[-2:]

def attempt(*parts):
    def send(request):
        chunks.extend(parts)
        return len(request)
    uart.write.side_effect = send
    return bus.read_data()

assert len(attempt(b"noise", raw[:2], raw[2:15], raw[15:])) == 13
uart.write.assert_called_with(bytes.fromhex("01 03 00 48 00 0E 44 18"))
def crc(data):
    return data + bus.crc16(data)

bad = raw[:-1] + b"\x00"
for invalid in (bad, raw[:-1], crc(b"\x02"+raw[1:-2]),
                crc(b"\x01\x04"+raw[2:-2]), crc(b"\x01\x03\x36"+raw[3:-2]),
                crc(b"\x01\x83\x02")):
    assert attempt(invalid) is None
    assert attempt(raw) and bus.failures == 0
assert attempt(bad, raw)
chunks.append(raw)
assert attempt() is None  # ancienne réponse purgée
assert attempt() is None
assert attempt() is None and bus.unit_id is None
assert attempt() is None
assert attempt(crc(b"\x02"+raw[1:-2])) and bus.unit_id == 2
uart.write.side_effect = OSError()
assert bus.read_data() is None and bus.unit_id is None
print("OK - exemple constructeur, CRC, bruit, fragments, exceptions et redétection")
