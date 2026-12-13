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
