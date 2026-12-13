"""Tests hors carte de la supervision Wi-Fi et MQTT."""
import runpy
import struct
import sys
from unittest.mock import Mock, patch

sys.path.insert(0, "source")
machine = Mock()
mqtt = Mock()
modules = {"machine": machine, "network": Mock(), "umqtt.simple": mqtt,
           "ustruct": struct}
with patch.dict(sys.modules, modules):
    app = runpy.run_path("source/main.py")
run = app["supervise"]
clock = Mock()
clock.ticks_ms.return_value = 0
clock.ticks_diff.return_value = 0
run.__globals__.update(time=clock, DEBUG=False)

class Done(Exception):
    pass

sample = {"v%d" % i: i for i in range(13)}

def scenario(events, clients, links=None, counters=()):
    wlan = Mock()
    wlan.isconnected.return_value = True
    wlan.isconnected.side_effect = links
    bus = Mock()
    bus.read_data.side_effect = events
    mqtt.MQTTClient.side_effect = clients
    machine.reset.reset_mock()
    try:
        run(wlan, bus, counters)
    except Done:
        pass
    return wlan

first, second = Mock(), Mock()
wlan = scenario([sample, sample, Done()], [first, second],
                [True, False, False, True, True, True])
wlan.connect.assert_called_once()
for connection in (first, second):
    connection.publish.assert_any_call(b"JSY-MK-194G/version", b"1.2.1", retain=True)
    connection.publish.assert_any_call(b"JSY-MK-194G/main_git_blob", app["MAIN_BLOB"].encode(), retain=True)
first.sock.close.assert_called_once()
assert first.publish.call_count == second.publish.call_count == 15
machine.reset.assert_not_called()

first, second = Mock(), Mock()
first.publish.side_effect = [None, None, None, OSError()]
scenario([sample, sample, Done()], [first, second])
first.sock.close.assert_called_once()
assert second.publish.call_count == 15
machine.reset.assert_not_called()

clock.ticks_diff.return_value = 30000
for reply in (b"", b"bad", OSError("timeout")):
    first, second = Mock(), Mock()
    first.sock.read.side_effect = [reply]
    second.sock.read.return_value = b"\xd0\x00"
    scenario([sample, sample, Done()], [first, second])
    first.ping.assert_called_once()
    first.sock.close.assert_called_once()
    assert second.publish.call_count == 15
    machine.reset.assert_not_called()

clients = [Mock() for _ in range(5)]
for client in clients:
    client.connect.side_effect = OSError()
scenario([], clients)
machine.reset.assert_called_once()
for client in clients:
    client.connect.assert_called_once_with(timeout=5)
    client.sock.close.assert_called_once()

scenario([], [], [False] * 13)
machine.reset.assert_called_once()
print("OK - Wi-Fi, MQTT, PINGRESP, republication, seuils de redémarrage")

# Wi-Fi absent, puis cinq refus MQTT, puis reprise sans JSY.
pulse = Mock()
pulse.snapshot.side_effect = lambda data: data.update({"pulse/1/count": 42})
online = Mock()
online.sock.read.return_value = b"\xd0\x00"
scenario([None, Done()], clients + [online], [False]*13 + [True]*20, [pulse])
machine.reset.assert_not_called()
online.publish.assert_called_with(b"JSY-MK-194G/pulse/1/count", b"42")
print("OK - reprise réseau avec index, même sans JSY")

metadata_error = Mock()
clock.ticks_diff.return_value = 0
metadata_error.publish.side_effect = [OSError(), None, None]
scenario([{"frequency": 50}, Done()], [metadata_error])
metadata_error.publish.assert_called_with(b"JSY-MK-194G/frequency", b"50")
print("OK - reconnexion, version MQTT retenue et échec de publication simulé")
