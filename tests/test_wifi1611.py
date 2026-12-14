"""Simulation de perte de liaison, MQTT muet et retour de la radio."""
import sys, time, runpy, struct
from unittest.mock import Mock, patch
sys.path.insert(0,"source")
net = Mock(STAT_CONNECTING=1)
net.WLAN.PM_NONE = 0
with patch.dict(sys.modules, {"network":net, "machine":Mock(), "ustruct":struct}):
    app=runpy.run_path("source/app.py")
now=0
time.ticks_ms=lambda: now % (1<<30)
time.ticks_diff=lambda a,b: ((a-b+(1<<29))%(1<<30))-(1<<29)

def setup():
    w=Mock()
    w.isconnected.return_value=True
    w.config.return_value=0
    w.status.return_value=-51
    j=Mock(requested=True)
    h=app["Health"]()
    svc=app["LocalService"](w,Mock(),(),None,j,h,{})
    app["radio_on"](w,h)
    assert h.radio["pm_off"] and svc.wifi()
    return w,h,svc

now=(1<<30)-30000
w,h,s=setup()
for n in range(3):
    s.timeout(OSError(110))
    now+=14000
    assert s.wifi()
now+=3000
assert not s.wifi()
w.active.assert_called_with(False)
w.isconnected.return_value=False
for i in range(49):
    now+=10
    assert not s.wifi()
    s.tick()
assert s.journal.service.call_count==49 and s.bus_poll.call_count==49
now+=10
assert not s.wifi()
w.active.assert_called_with(True)
w.connect.assert_called_once()
assert h.radio["resets"]==1 and h.radio["pm_off"]
w.isconnected.return_value=True
for i in range(120):
    now+=30000
    s.timeout(OSError(110))
    assert s.wifi()
assert h.radio["resets"]==1
w,h,s=setup()
for i in range(100):
    now+=20000
    h.http_seen=time.ticks_ms()
    s.timeout(OSError(110))
    assert s.wifi()
assert h.radio["resets"]==0
s.timeout(OSError(111))
now+=60000
assert s.wifi() and h.radio["timeouts"]==0
w.isconnected.return_value=False
assert not s.wifi()
now+=120000
assert not s.wifi() and h.radio["resets"]==1
now+=500
w.active.side_effect=[OSError(5),None]
assert not s.wifi()
now+=500
assert not s.wifi() and s.off_at is None
w.active.side_effect=None
w.config.side_effect=ValueError()
app["radio_on"](w,h)
assert not h.radio["pm_off"]
print("OK - reprise, passage de ticks, services locaux, temporisation, HTTP actif, panne broker et PM indisponible")
