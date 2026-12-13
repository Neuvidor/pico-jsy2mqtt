# config.py

DEBUG = True

# Connexion WiFi
WIFI_SSID = ""
WIFI_PASSWORD = ""

# MQTT
MQTT_BROKER = ""
MQTT_PORT = 1883
MQTT_USER = ""
MQTT_PASSWORD = ""
MQTT_TOPIC_BASE = "JSY-MK-194G"
MQTT_CLIENT_NAME = "JSY-MK-194G"

# Lecture capteurs
READ_INTERVAL = 350  # période cible entre deux débuts de lecture, en ms
# Multiples de la résolution du pilote. 1 = toute variation visible.
MQTT_MIN_STEPS = {
    "voltage": 1, "current": 1, "power": 1, "power_factor": 1,
    "frequency": 1, "energy_pos": 1, "energy_neg": 1,
}

# ESP32-WROOM-32D HW-394. UART0 reste disponible pour la console.
UART_ID = 2
TX_PIN = 17
RX_PIN = 16
LED_PIN = 2  # Vérifier le routage de D2 sur la carte

# Supervision réseau inspirée de la passerelle Aldes
WIFI_WAIT_S = 10
MQTT_ATTEMPTS = 5
MQTT_RETRY_S = 10
MQTT_TIMEOUT_S = 5
MQTT_PING_S = 30

# PCNT 0 à 3 : (GPIO, front, filtre 80 MHz, poids décimal, unité)
# Le numéro de voie MQTT suit la position dans ce tableau.
PULSE_INPUTS = (
    (25, "falling", 1023, "1", "imp"),
    (26, "falling", 1023, "1", "imp"),
    (27, "falling", 1023, "1", "imp"),
    (32, "falling", 1023, "1", "imp"),
)

# "rtc" par défaut, sans périphérique externe. "fram" après installation.
INDEX_STORAGE = "rtc"
FRAM_ADDRESS = 0x50

# HTTP local. Clé ASCII privée pour autoriser les modifications.
WEB_PORT = 80
WEB_EDIT_KEY = ""  # vide : lecture seule
