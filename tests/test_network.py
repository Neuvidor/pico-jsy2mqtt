"""Tests hors carte de la supervision Wi-Fi et MQTT."""
import runpy
import struct
import sys
from unittest.mock import Mock, patch

sys.path.insert(0, "source")
import index_store
import tempfile
_marker_dir = tempfile.TemporaryDirectory()
index_store.MARKER = _marker_dir.name + "/test.flag"
machine = Mock()
mqtt = Mock()
modules = {"machine": machine, "network": Mock(), "umqtt.simple": mqtt,
           "ustruct": struct}
with patch.dict(sys.modules, modules):
    app = runpy.run_path("source/app.py")
run = app["supervise"]
clock = Mock()
clock.ticks_ms.return_value = 0
clock.ticks_diff.return_value = 0
run.__globals__.update(time=clock, DEBUG=False, MQTTClient=mqtt.MQTTClient)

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
    connection.publish.assert_any_call(b"JSY-MK-194G/system/version", b"1.6.18", retain=True)
    connection.publish.assert_any_call(b"JSY-MK-194G/system/git_blob", app["MAIN_BLOB"].encode(), retain=True)
first.sock.close.assert_called_once()
assert first.publish.call_count == second.publish.call_count == 19
machine.reset.assert_not_called()

first, second = Mock(), Mock()
first.publish.side_effect = [None, None, None, OSError()]
scenario([sample, sample, Done()], [first, second])
first.sock.close.assert_called_once()
assert second.publish.call_count == 19
machine.reset.assert_not_called()

clock.ticks_diff.return_value = 30000
for reply in (b"", b"bad", OSError("timeout")):
    first, second = Mock(), Mock()
    first.sock.read.side_effect = [reply]
    second.sock.read.return_value = b"\xd0\x00"
    scenario([sample, sample, Done()], [first, second])
    first.ping.assert_called_once()
    first.sock.close.assert_called_once()
    assert second.publish.call_count == 19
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
from test_restore import wire
online = wire(Mock())
online.sock.read.return_value = b"\xd0\x00"
scenario([None, Done()], clients + [online], [False]*13 + [True]*20, [pulse])
machine.reset.assert_not_called()
online.publish.assert_any_call(b"JSY-MK-194G/pulse/1/raw_count", b"42", retain=True, qos=1)
print("OK - reprise réseau avec index, même sans JSY")

metadata_error = Mock()
clock.ticks_diff.return_value = 0
metadata_error.publish.side_effect = [OSError(), None, None, None, None, None, None]
reconnected = Mock()
scenario([{"frequency": 50}, Done()], [metadata_error, reconnected])
assert metadata_error.publish.call_count == 1
reconnected.publish.assert_any_call(b"JSY-MK-194G/electricity/frequency", b"50", retain=True)
print("OK - reconnexion, version MQTT retenue et échec de publication simulé")

client = wire(Mock())
stable = {"ch1_power": 42, "ch2_power": -4, "frequency": 50}
scenario([stable, stable, None, stable, None, None, None, None, stable, Done()], [client], counters=[pulse])
client.set_last_will.assert_called_once_with(b"JSY-MK-194G/system/status", b"offline", retain=True)
assert client.method_calls[0][0] == "set_last_will"
def payloads(key):
    return [c.args[1] for c in client.publish.call_args_list
            if c.args[0] == ("JSY-MK-194G/"+key).encode()]
assert payloads("system/status") == [b"online"]
assert payloads("electricity/status") == [b"online", b"offline", b"online"]
assert payloads("pulse/1/raw_count") == [b"42"]
assert payloads("electricity/1/power") == [b"42", b"42"]
assert payloads("electricity/frequency") == [b"50", b"50"]
assert all(c.kwargs.get("retain") for c in client.publish.call_args_list)
assert not any(c.args == (50,) for c in clock.sleep_ms.call_args_list)
import channels
rows = channels.defaults()
rows[0]["enabled"] = False
client = Mock()
cache = {}
for _ in range(2):
    app["publish_batch"](client, {"ch2_power": 2}, rows, cache)
assert payloads("electricity/1/power") == [b""]
assert payloads("electricity/2/power") == [b"2"]
assert client.publish.call_count == 7
app["MQTT_MIN_STEPS"]["voltage"] = 3
assert not app["changed"]("ch1_voltage", 229.2, 229.0)
assert app["changed"]("ch1_voltage", 229.3, 229.0)
assert app["changed"]("pulse/1/count", 11, 10)
print("OK - Last Will, états distincts, reprise JSY, seuils et retrait retained")

# Première session sans index, nouvelle tentative après 30 s, reconnexion à chaud.
from test_restore import boot, Memory, reader, partial, complete
journal = boot(Memory())
first, second = wire(Mock()), wire(Mock())
first.sock.read.return_value = b"\xd0\x00"
second.sock.read.return_value = b"\xd0\x00"
mqtt.MQTTClient.side_effect = [first, reader(partial), reader(complete), second]
clock.ticks_diff.return_value = 30000
wlan = Mock()
wlan.isconnected.side_effect = [True, True, False, True, True]
bus = Mock()
def sample_cold():
    if bus.read_data.call_count == 1:
        journal.counters[2].hw.value.return_value = 2
    if bus.read_data.call_count == 2:
        assert journal.ready
        assert all(not c.args[0].endswith(b"/raw_count") for c in first.publish.call_args_list)
    if bus.read_data.call_count > 3:
        raise Done()
    return {"frequency": 50}
bus.read_data.side_effect = sample_cold
try:
    run(wlan, bus, journal.counters, None, journal)
except Done:
    pass
client = first
assert payloads("pulse/status") == [b"offline", b"online"]
assert payloads("pulse/3/status") == [b"offline", b"online"]
assert payloads("electricity/frequency") == [b"50"]
for client in (first, second):
    assert payloads("pulse/3/raw_count") == [b"1252"]
    assert payloads("pulse/3/value") == [b"313.00"]
print("OK - aucun zéro provisoire, reprise après 30 s, aucune double addition")

# Mise en service complète avec un broker vide, sans initialisation manuelle.
from test_commission import empty
import os
import restore
os.remove(index_store.MARKER)
journal = boot(Memory())
client = wire(Mock())
client.sock.read.return_value = b"\xd0\x00"
mqtt.MQTTClient.side_effect = [client, reader(empty), reader(empty)]
bus = Mock()
bus.read_data.side_effect = [None, None, Done()]
wlan = Mock()
wlan.isconnected.return_value = True
restore.time.ticks_ms.side_effect = [0,0,0,0,0,0,30001,30001,30001,30001,30001,30001]
with patch("time.ticks_diff", lambda a,b: a-b, create=True):
    try:
        run(wlan, bus, journal.counters, None, journal)
    except Done:
        pass
assert payloads("pulse/status") == [b"offline", b"online"]
assert payloads("pulse/3/status") == [b"offline", b"online"]
for i in range(1,5):
    assert payloads("pulse/%d/raw_count" % i) == [b"0"]
assert os.path.exists(index_store.MARKER)
print("OK - quatre topics count créés une seule fois en retained")


# Acquittement absent, tronqué ou de mauvais identifiant : pas de mise en cache.
for ack in (b"", b"\x40", b"\x40\x02\x00\x02", OSError("timeout")):
    client = Mock()
    client.pid = 65535
    client.sock.write.side_effect = len
    client.sock.read.side_effect = [ack]
    cache = {}
    try:
        app["publish_batch"](client, {"pulse/3/count": 99}, channels.defaults(), cache)
        raise AssertionError("Acquittement accepté à tort")
    except OSError:
        assert not cache and client.pid == 1
        assert client.sock.write.call_args.args[0].startswith(b"\x33")

# Une voie en attente ne bloque pas ses voisines.
clock.ticks_diff.return_value = 0
from test_commission import probe, pong
restore.time.ticks_ms.side_effect = None
restore.time.ticks_ms.return_value = 0
journal = boot(Memory())
client = wire(Mock())
mqtt.MQTTClient.side_effect = [client, reader(partial + probe + pong)]
bus = Mock()
bus.read_data.side_effect = [None, Done()]
try:
    run(wlan, bus, journal.counters, None, journal)
except Done:
    pass
assert payloads("pulse/1/status") == [b"online"]
assert payloads("pulse/3/status") == [b"offline"]
assert not payloads("pulse/3/raw_count") and payloads("pulse/1/raw_count") == [b"21"]
assert payloads("pulse/1/revision")[0].startswith(b"1:21:")
print("OK - QoS 1, PUBACK invalides, révisions et disponibilités indépendantes")

# Les métadonnées ont leur propre cache ; une seule publication au changement.
import meters
client = Mock()
wlan = Mock()
wlan.ifconfig.return_value = ("192.168.1.50", "", "", "")
wlan.config.return_value = bytes.fromhex("001122334455")
wlan.status.return_value = -62
rows = channels.defaults()
meter_rows = meters.defaults()
cache = {}
app["publish_metadata"](client, wlan, rows, meter_rows, cache, True)
assert client.publish.call_count == 21
assert payloads("system/ip") == [b"192.168.1.50"]
assert payloads("system/mac") == [b"00:11:22:33:44:55"]
assert payloads("system/wifi_rssi") == [b"-62"]
assert payloads("pulse/1/factor") == [meter_rows[0]["weight"].encode()]
app["publish_metadata"](client, wlan, rows, meter_rows, cache, True)
assert client.publish.call_count == 21
meter_rows[2]["name"] = "Eau jardin"
meter_rows[2]["weight"] = "0.25"
app["publish_metadata"](client, wlan, rows, meter_rows, cache)
assert client.publish.call_count == 23
assert payloads("pulse/3/name")[-1] == b"Eau jardin"
assert payloads("pulse/3/factor")[-1] == b"0.25"
wlan.status.return_value = -63
app["publish_metadata"](client, wlan, rows, meter_rows, cache, True)
assert client.publish.call_count == 24
assert payloads("system/wifi_rssi") == [b"-62", b"-63"]
assert all(c.kwargs.get("retain") for c in client.publish.call_args_list)
assert app["mqtt_suffix"]("pulse/3/revision") == "pulse/3/revision"
assert app["mqtt_suffix"]("pulse/3/count") == "pulse/3/raw_count"
print("OK - métadonnées distinctes, déduplication et arborescence V1.5")

assert app["mqtt_suffix"]("pulse/3/total") == "pulse/3/value"

client=wire(Mock())
meter_rows[0].update(weight="0.250",unit="m³",input_unit="L",offset="12.350")
app["publish_metadata"](client,wlan,rows,meter_rows,{})
saved={}
for n in [3,3,4]:
    data=meters.apply({"pulse/1/count":n},meter_rows)
    app["publish_batch"](client,data,rows,saved)
assert payloads("pulse/1/input_unit")==[b"L"]
assert payloads("pulse/1/offset")==[b"12.350"]
assert payloads("pulse/1/raw_count")==[b"3",b"4"]
assert payloads("pulse/1/raw_total")==[b"0.00075",b"0.001"]
assert payloads("pulse/1/value")==[b"12.35075",b"12.351"]
print("OK MQTT 0.250 L/imp et conversion exacte vers m³")
