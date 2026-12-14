from machine import Pin
from config import DEBUG, LED_PIN

if DEBUG:
    print("boot.py - Starting...")
led = Pin(LED_PIN, Pin.OUT)
led.off()
if DEBUG:
    print("boot.py - END")
