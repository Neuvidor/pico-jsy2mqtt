"""Exécuter depuis la racine avec python3 tests/test_port.py (sans carte)."""
import runpy
import struct
import sys
from unittest.mock import Mock, patch

sys.path.insert(0, "source")
import index_store
import tempfile
_marker_dir = tempfile.TemporaryDirectory()
index_store.MARKER = _marker_dir.name + "/test.flag"
import config

config.DEBUG = False
config.WEB_PORT = 0
uart = Mock()
pin = Mock(side_effect=lambda n, *args: n if not args else Mock())
pin.OUT = 1
machine = Mock(Pin=pin)
machine.UART.return_value = uart
from index_store import crc, SLOT
raw = b"P1" + struct.pack("<IQQQQ", 1, 0, 0, 0, 0)
rtc = [bytes(40) + raw + crc(raw)]
def rtc_memory(value=None):
    if value is not None:
        rtc[0] = bytes(value)
    return rtc[0]
machine.RTC.return_value.memory.side_effect = rtc_memory
wifi = Mock()
wifi.WLAN.return_value.ifconfig.return_value = ("192.168.1.50", "", "", "")
wifi.WLAN.return_value.config.return_value = bytes.fromhex("001122334455")
wifi.WLAN.return_value.status.return_value = -62
wifi.WLAN.return_value.isconnected.side_effect = iter([False, False] + [True] * 30)
mqtt = Mock()
from test_restore import reader, wire
from test_commission import empty
client = wire(mqtt.MQTTClient.return_value)
mqtt.MQTTClient.side_effect = [client, reader(empty)]
pcnt = Mock()
hardware = [Mock() for i in range(4)]
for counter in hardware:
    counter.value.return_value = 0
pcnt.side_effect = hardware
from test_nvs import FakeNVS
nvs = FakeNVS()
modules = {"esp32": Mock(PCNT=pcnt, NVS=Mock(return_value=nvs)), "machine": machine, "network": wifi, "umqtt.simple": mqtt,
           "ustruct": struct}

class StopTest(Exception):
    pass

def frame(power):
    values = [2300000, 10000, power, 10000, 950, 0, 1 << 24, 5000,
              2300000, 20000, 4600000, 20000, 1000, 0]
    raw = b"\x01\x03\x38" + struct.pack(">14I", *values)
    from modbus_lib import ModbusJSY
    return raw + ModbusJSY(uart).crc16(raw)

replies = iter([None, 2300000, 2300000, 2200000])
pending = bytearray()

def write(request):
    power = next(replies, "stop")
    if power == "stop":
        raise StopTest()
    if power:
        pending.extend(frame(power))
    return len(request)

def read(count):
    result = pending[:count]
    del pending[:count]
    return result

uart.write.side_effect = write
uart.any.side_effect = lambda: len(pending)
uart.read.side_effect = read
ticks = iter(range(0, 100000, 10))
poller = Mock()
poller.poll.return_value = [(1, 1)]
flash_class = index_store.FlashBackup
with patch("select.poll", return_value=poller), patch("index_store.FlashBackup", side_effect=lambda: flash_class(_marker_dir.name+"/flash")), \
        patch.dict(sys.modules, modules), patch("time.sleep"), patch("time.sleep_ms", create=True), \
        patch("time.ticks_ms", side_effect=lambda: next(ticks), create=True), \
        patch("time.ticks_diff", side_effect=lambda a,b: a-b, create=True):
    # Isoler le cache UART de la machine exécutant les tests.
    import os
    real_open = open
    def isolated_open(path, *args, **kwargs):
        if path == "jsy-link.json":
            path = os.path.join(_marker_dir.name, path)
        return real_open(path, *args, **kwargs)
    runpy.run_path("source/boot.py")
    try:
        app = runpy.run_path("source/app.py")
        app["main"].__globals__.update(MQTTClient=mqtt.MQTTClient, COOPERATIVE_NETWORK=False)
        with patch("builtins.open", isolated_open), patch("ota_boot.atomic"):
            app["main"]()
    except StopTest:
        pass

machine.UART.assert_called_once_with(2, baudrate=9600, bits=8, parity=None,
                                     stop=1, tx=17, rx=16, timeout=0, timeout_char=0)
uart.init.assert_called_with(baudrate=4800)
assert uart.write.call_args.args[0][:6] == b"\x01\x03\x00\x48\x00\x0e"
wifi.WLAN.return_value.connect.assert_called_once()
client.connect.assert_called_once()
assert mqtt.MQTTClient.call_count == 2
messages = [call.args for call in client.publish.call_args_list]
assert len(dict(messages)) == 63
expected_topics = {"system/"+k for k in ("status", "version", "git_blob", "ip", "mac", "wifi_rssi")}
expected_topics |= {"electricity/status", "electricity/frequency", "pulse/status"}
expected_topics |= {"electricity/%d/%s" % (i,k) for i in (1,2) for k in ("voltage","current","power","power_factor","energy_pos","energy_neg","name")}
expected_topics |= {"pulse/%d/%s" % (i,k) for i in range(1,5) for k in ("status","raw_count","value","unit","revision","name","factor","offset","input_unit","raw_total")}
assert set(dict(messages)) == {("JSY-MK-194G/"+k).encode() for k in expected_topics}
import hashlib
with open("source/app.py", "rb") as source:
    main_bytes = source.read()
expected = hashlib.sha1(b"blob %d\0" % len(main_bytes) + main_bytes).hexdigest()[:12]
assert messages[:2] == [(b"JSY-MK-194G/system/version", b"1.6.17"),
                        (b"JSY-MK-194G/system/git_blob", expected.encode())]
assert all(call.kwargs.get("retain") for call in client.publish.call_args_list)
messages = [item for item in messages[2:] if not item[0].endswith(b"/status")]
assert dict(messages)[b"JSY-MK-194G/pulse/4/raw_count"] == b"0"
messages = [item for item in messages if b"/pulse/" not in item[0] and b"/system/" not in item[0] and not item[0].endswith(b"/name")]
assert len(messages) == 14 and len(dict(messages[:13])) == 13
assert dict(messages[:13])[b"JSY-MK-194G/electricity/1/power"] == b"-230"
assert dict(messages)[b"JSY-MK-194G/electricity/2/power"] == b"460"
assert messages[-1] == (b"JSY-MK-194G/electricity/1/power", b"-220")
print("OK - UART2, scan, Wi-Fi, MQTT, 13 mesures, signe et déduplication")
