from machine import Pin
import time
from config import DEBUG, LED_PIN

if DEBUG:
    print("boot.py - Starting...")
led = Pin(LED_PIN, Pin.OUT)
led.on()
time.sleep(2)
led.off()
if DEBUG:
    print("boot.py - END")
