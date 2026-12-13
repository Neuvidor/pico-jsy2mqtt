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
READ_INTERVAL = 200  # en ms

# ESP32-WROOM-32D HW-394. UART0 reste disponible pour la console.
UART_ID = 2
TX_PIN = 17
RX_PIN = 16
LED_PIN = 2  # Vérifier le routage de D2 sur la carte
