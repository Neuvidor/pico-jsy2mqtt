"""Depuis la racine après compilation USB."""
import gzip, zipfile, tempfile, time, runpy, struct
from unittest.mock import patch, Mock
from test_http169 import Link, Dashboard, page
import ota_boot, gc
with tempfile.TemporaryDirectory() as d:
    with zipfile.ZipFile("../dist/JSY-1.6.15-USB.zip") as z:
        ota_boot.GZIP_PAGE = z.extract("mpy1615/index.html.gz",d)
    w=Dashboard(0,"","rtc","1.6.15")
    w.server.close()
    w.server=Mock()
    w.now=lambda:now
    now=0
    for i in range(500):
        link=Link(b"/", 128+(i%17)*40, 4)
        enc=[b"gzip, deflate, br",b"gzip;q=0",b"identity",b"GZIP",b"br"][i%5]
        link.input=link.input[:-2]+b"Accept-Encoding: "+enc+b"\r\n\r\n"
        w.server.accept.return_value=(link,None)
        for _ in range(500):
            w.poll({},False,{})
            now+=10
            if not w.stream:
                break
        assert w.last_transfer["result"]=="ok"
        hdr,body=bytes(link.output).split(b"\r\n\r\n",1)
        assert b"Content-Length: "+str(len(body)).encode()+b"\r\n" in hdr
        if i%5 in (0,3):
            assert b"Content-Encoding: gzip" in hdr and gzip.decompress(body)==page
        else:
            assert b"Content-Encoding:" not in hdr and body==page
    link.input=b""
    w.poll({},False,{})
    now+=1050
    w.poll({},False,{})
    assert w.last_transfer["result"]=="idle" and w.stream is None
ota_boot.GZIP_PAGE=None
import sys
with patch.dict(sys.modules,{"machine":Mock(),"network":Mock(),"ustruct":struct}):
    app=runpy.run_path("app.py")
now=0
time.ticks_ms=lambda:now
time.ticks_diff=lambda a,b:a-b
h=app["Health"]()
with patch.object(gc,"mem_free",return_value=30000,create=True) as free:
    now=5000
    h.maintain(now)
    assert h.gc_count==1
    free.return_value=352
    now+=300
    h.maintain(now)
    assert h.gc_count==2 and h.min_free==352
    wlan=Mock()
    wlan.status.return_value=-61
    bus=Mock()
    bus.poll.return_value=None
    svc=app["LocalService"](wlan,bus,(),w,None,h,{})
    svc.connected=True
    svc.begin()
    svc.tick()
    assert h.rssi==-61
    for i in range(12):
        now+=5
        h.mqtt_fault(OSError(110))
    assert len(h.events)==8 and h.events[-1]==(now,"startup",110,-61,352)
    import restore, socket
    a,b=socket.socketpair()
    sock=restore.CoopSocket(a,svc,3)
    def step(ms):
        global now
        now+=ms
    link=Link(b"/",1024,0)
    w.server.accept.side_effect=[(link,None)]+[OSError(11)]*1000
    with patch.object(time,"sleep_ms",step,create=True):
        try:
            sock.read(4)
            assert False
        except OSError as e:
            assert e.args[0]==110
    assert bytes(link.output).endswith(page)
    sock.close()
    b.close()
print("OK - 500 pages, client inactif, GC, RSSI, journal, HTTP pendant timeout MQTT")
