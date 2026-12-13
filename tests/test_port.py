"""Exécuter depuis la racine avec python3 tests/test_port.py (sans carte)."""
import runpy
import struct
import sys
from unittest.mock import Mock, patch

sys.path.insert(0, "source")
import config

config.DEBUG = False
uart = Mock()
pin = Mock(side_effect=lambda n, *args: n if not args else Mock())
pin.OUT = 1
machine = Mock(Pin=pin)
machine.UART.return_value = uart
wifi = Mock()
wifi.WLAN.return_value.isconnected.side_effect = iter([False] + [True] * 30)
mqtt = Mock()
client = mqtt.MQTTClient.return_value
modules = {"machine": machine, "network": wifi, "umqtt.simple": mqtt,
           "ustruct": struct}

class StopTest(Exception):
    pass

def frame(power):
    values = [2300000, 10000, power, 10000, 950, 0, 1 << 24, 5000,
              2300000, 20000, 4600000, 20000, 1000, 0]
    return b"\x02\x03\x38" + struct.pack(">14I", *values) + b"\x00\x00"

# Simulation de la détection à 9600 bauds, adresse 2, puis de trois cycles.
uart.any.side_effect = [False] * 21 + [True] * 4 + [StopTest()]
uart.read.side_effect = [b"\x02\x03", frame(2300000), frame(2300000), frame(2200000)]
with patch.dict(sys.modules, modules), patch("time.sleep"), patch("time.sleep_ms", create=True), \
        patch("time.ticks_ms", return_value=0, create=True), \
        patch("time.ticks_diff", return_value=0, create=True):
    runpy.run_path("source/boot.py")
    try:
        runpy.run_path("source/main.py", run_name="__main__")
    except StopTest:
        pass

machine.UART.assert_called_once_with(2, baudrate=9600, bits=8, parity=None,
                                     stop=1, tx=17, rx=16, timeout=100, timeout_char=15)
uart.init.assert_called_with(baudrate=9600)
assert uart.write.call_args.args[0][:6] == b"\x02\x03\x00\x48\x00\x0e"
wifi.WLAN.return_value.connect.assert_called_once()
client.connect.assert_called_once()
messages = [call.args for call in client.publish.call_args_list]
assert len(messages) == 14 and len(dict(messages[:13])) == 13
assert dict(messages[:13])[b"JSY-MK-194G/ch1_power"] == b"-230"
assert dict(messages)[b"JSY-MK-194G/ch2_power"] == b"460"
assert messages[-1] == (b"JSY-MK-194G/ch1_power", b"-220")
print("OK - UART2, scan, Wi-Fi, MQTT, 13 mesures, signe et déduplication")
