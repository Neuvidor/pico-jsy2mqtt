
from machine import UART, Pin, reset
import network
import time
from umqtt.simple import MQTTClient
from modbus_lib import ModbusJSY
from config import *

PROJECT_VERSION = "1.2.1"


def git_blob(path):
    # Même identifiant court que la passerelle Aldes, calculé sur la carte.
    try:
        import os
        import hashlib
        import binascii
        digest = hashlib.sha1()
        digest.update(("blob %d" % os.stat(path)[6]).encode() + bytes(1))
        with open(path, "rb") as stream:
            while True:
                chunk = stream.read(512)
                if not chunk:
                    break
                digest.update(chunk)
        return binascii.hexlify(digest.digest())[:12].decode()
    except Exception as error:
        print("Empreinte main.py indisponible", error)
        return "indisponible"


MAIN_BLOB = git_blob(globals().get("__file__", "main.py"))


def publish_version(client):
    for suffix, value in (("version", PROJECT_VERSION), ("main_git_blob", MAIN_BLOB)):
        try:
            client.publish((MQTT_TOPIC_BASE + "/" + suffix).encode(),
                           value.encode(), retain=True)
        except Exception as error:
            print("Publication impossible", suffix, error)


if DEBUG:
    print("-----------------------------------------------------------")
    print("main.py - Starting...")
    
# --------------- LED ---------------- #
led = Pin(LED_PIN, Pin.OUT)

def led_blink(duration_ms=200, repeat=3, interval_ms=200):
    for _ in range(repeat):
        led.on()
        time.sleep_ms(duration_ms)
        led.off()
        time.sleep_ms(interval_ms)

def led_success_sequence():
    led_blink(duration_ms=100, repeat=3, interval_ms=100)
    led.on()
    time.sleep(1)
    led.off()
    time.sleep(1)

def ensure_wifi(wlan):
    if wlan.isconnected():
        return True
    led.off()
    print("Connexion Wi-Fi...")
    try:
        # L'ESP32 peut déjà être en cours de reconnexion automatique.
        if wlan.status() != network.STAT_CONNECTING:
            wlan.connect(WIFI_SSID, WIFI_PASSWORD)
    except OSError as error:
        print("Wi-Fi :", error)
    for _ in range(WIFI_WAIT_S):
        if wlan.isconnected():
            break
        led_blink(500, 1, 500)
    if not wlan.isconnected():
        return False
    print("Wi-Fi connecté", wlan.ifconfig())
    led_success_sequence()
    return True


def close_client(client):
    led.off()
    if client is not None and getattr(client, "sock", None) is not None:
        try:
            client.sock.close()
        except OSError:
            pass


def connect_mqtt():
    client = MQTTClient(
        MQTT_CLIENT_NAME.encode(), MQTT_BROKER, port=MQTT_PORT,
        user=MQTT_USER.encode() if MQTT_USER else None,
        password=MQTT_PASSWORD.encode() if MQTT_USER else None,
        keepalive=2 * MQTT_PING_S,
    )
    try:
        client.connect(timeout=MQTT_TIMEOUT_S)
    except Exception:
        close_client(client)
        raise
    return client


def check_ping(client):
    # Session propre, publication QoS 0 sans abonnement : seul PINGRESP est attendu.
    client.ping()
    if client.sock.read(2) != b"\xd0\x00":
        raise OSError("PINGRESP absent ou invalide")


def supervise(wlan, modbus, counters=(), web=None):
    import channels
    rows = None if web else channels.load()
    client = None
    failures = 0
    last_values = {}
    while True:
        if not wlan.isconnected():
            close_client(client)
            client = None
            if not ensure_wifi(wlan):
                if counters:
                    print("Wi-Fi indisponible, index conservés")
                    continue
                print("Wi-Fi indisponible, redémarrage")
                return reset()
        if client is None:
            print("Connexion MQTT", failures + 1)
            led_blink(500, 3, 500)
            try:
                client = connect_mqtt()
            except Exception as error:
                print("Connexion MQTT impossible", error)
            if client is not None:
                publish_version(client)
                last_values.clear()
                last_ping = time.ticks_ms()
                led_success_sequence()
                led.on()

        if client is not None:
            data = modbus.read_data() or {}
            for counter in counters:
                counter.snapshot(data)
            if web:
                web.poll(data, True, last_values)
            data = channels.apply(data, web.rows if web else rows)
            try:
                if time.ticks_diff(time.ticks_ms(), last_ping) >= MQTT_PING_S * 1000:
                    check_ping(client)
                    last_ping = time.ticks_ms()
                    failures = 0
                if data:
                    for key, value in data.items():
                        if key in last_values and last_values[key] == value:
                            continue
                        topic = MQTT_TOPIC_BASE + "/" + key
                        client.publish(topic.encode(), str(value).encode())
                        last_values[key] = value
                        if DEBUG:
                            print("Publié MQTT:", topic, "=>", value)
                        if not key.startswith("pulse/"):
                            led.off()
                            time.sleep_ms(50)
                            led.on()
                    failures = 0
            except OSError as error:
                print("Session MQTT interrompue", error)
                close_client(client)
                client = None

        if client is None:
            if not wlan.isconnected():
                continue
            failures += 1
            if failures >= MQTT_ATTEMPTS:
                if not counters:
                    return reset()
                print("MQTT indisponible, index conservés")
                failures = 0
            if web:
                for _ in range(MQTT_RETRY_S * 2):
                    if not wlan.isconnected():
                        break
                    raw = modbus.read_data() or {}
                    for counter in counters:
                        counter.snapshot(raw)
                    web.poll(raw, False, last_values)
                    time.sleep_ms(500)
            else:
                time.sleep(MQTT_RETRY_S)
        else:
            time.sleep_ms(READ_INTERVAL)


def main():
    from pulses import build_inputs
    from index_store import Journal, storage
    journal = Journal(storage(INDEX_STORAGE, FRAM_ADDRESS))
    counters = build_inputs(PULSE_INPUTS, (TX_PIN, RX_PIN, LED_PIN, 21, 22))
    journal.attach(counters)
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    uart = UART(UART_ID, baudrate=9600, bits=8, parity=None, stop=1,
                tx=Pin(TX_PIN), rx=Pin(RX_PIN), timeout=100, timeout_char=15)
    modbus = ModbusJSY(uart, DEBUG)
    web = None
    if WEB_PORT:
        from dashboard import Dashboard
        try:
            web = Dashboard(WEB_PORT, WEB_EDIT_KEY, INDEX_STORAGE, PROJECT_VERSION)
        except OSError as error:
            print("Serveur Web indisponible", error)
    supervise(wlan, modbus, counters, web)


if __name__ == "__main__":
    main()
