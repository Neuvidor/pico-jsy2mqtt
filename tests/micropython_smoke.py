# Exécuter avec MicroPython v1.27.0 (port unix), pas CPython.
import sys
sys.path.insert(0,"source")
import channels, meters
import ota
import index_store
import restore
import gc
import json

rows = [{"enabled": i==0} for i in range(4)]
assert ota.required_mask(rows)==1
class Journal:
    checked=1
    fault=False
assert ota.ready_for(True, Journal(), rows)
assert not ota.ready_for(False, Journal(), rows)
m = meters.defaults([None if False else (0,0,0,"1","imp") for _ in range(4)])
m[1]["enabled"]=False
data={"pulse/1/count":199,"pulse/2/count":0}
assert meters.visible(meters.apply(data,m),m)=={"pulse/1/count":199,"pulse/1/total":"199","pulse/1/unit":"imp"}
e=channels.defaults()
e[0]["invert"]=True
e[0]["allow_negative"]=False
assert channels.apply({"ch1_power":123},e)["ch1_power"]==0
for i in range(1000):
    m[2]["enabled"]=not m[2]["enabled"]
    meters.visible(meters.apply(data,m),m)
    gc.collect()
assert json.loads(json.dumps({"count":199}))["count"]==199
print("OK - MicroPython unix: masques, filtrage, valeurs et 1000 cycles")

import os
import struct
from index_store import FlashBackup, crc, decode, SLOT, EMPTY, local_rtc

class Memory:
    def __init__(self):
        self.image=EMPTY
    def read(self):
        return self.image
    def write_slot(self,n,data):
        self.image=self.image[:n*SLOT]+data+self.image[(n+1)*SLOT:]

prefix="/tmp/jsy-mpy-flash"
for i in range(2):
    try: os.remove(prefix+"-%d.bin"%i)
    except OSError: pass
try:
    raw=b"J6"+bytes((1,1))+struct.pack("<IQQQQQQQQ",8,199,0,0,0,0,0,0,0)+bytes(16)
    record=raw+crc(raw)
    assert decode(record)[1][0]==199
    flash=FlashBackup(prefix)
    assert flash.write(record)
    assert not flash.write(record)
    j=local_rtc(Memory(), FlashBackup(prefix))
    assert j.local_mask==1 and j.checked==0 and j.saved[0]==199 and j.local_source=="flash"
finally:
    for i in range(2):
        try: os.remove(prefix+"-%d.bin"%i)
        except OSError: pass
print("OK - MicroPython unix: sauvegarde Flash CRC et reprise locale")

# TCP réel sur le port Unix: mêmes appels socket/poll/memoryview que sur ESP32.
import socket
import time
import select

listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
listener.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
listener.bind(socket.getaddrinfo("127.0.0.1",38183,socket.AF_INET,socket.SOCK_STREAM)[0][-1])
listener.listen(1)
listener.setblocking(False)
poll=select.poll()
poll.register(listener,select.POLLIN)
peer=None
incoming=bytearray()
sent=False
pump_calls=0
def service():
    global peer,sent,pump_calls
    pump_calls+=1
    if peer is None:
        if poll.poll(0):
            peer,_=listener.accept()
            peer.setblocking(False)
        return
    try:
        part=peer.recv(256)
    except OSError as error:
        if not restore.would_block(error):
            raise
        return
    if part:
        incoming.extend(part)
    if not sent and len(incoming)>=2 and len(incoming)>=2+incoming[1]:
        assert incoming[0]==0x10 and b"MQTT" in incoming
        assert peer.send(b"\x20\x02\0\0")==4
        sent=True

client=restore.CooperativeMQTT(b"smoke","127.0.0.1",38183,None,None,60,service)
try:
    client.connect(timeout=3)
    assert sent and pump_calls>0
    client.publish(b"test/pulse",b"199",retain=True)
    for _ in range(100):
        service()
        if b"test/pulse199" in incoming:
            break
        time.sleep_ms(5)
    assert b"test/pulse199" in incoming
finally:
    if client.sock is not None: client.sock.close()
    if peer is not None: peer.close()
    listener.close()
print("OK - MicroPython unix: véritable TCP non bloquant, CONNECT/CONNACK, PUBLISH et poll")
