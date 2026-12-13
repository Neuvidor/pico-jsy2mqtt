import os
import sys
import json
import tempfile
from unittest.mock import Mock
sys.path.insert(0, os.path.abspath("source"))
import channels
from dashboard import Dashboard

raw = {"ch1_power": 42, "ch1_energy_neg": 1, "ch1_energy_pos": 12,
       "ch2_power": 3, "frequency": 50, "pulse/1/count": 10}
cwd = os.getcwd()
with tempfile.TemporaryDirectory() as tmp:
    os.chdir(tmp)
    web = Dashboard(0, "test", "rtc")
    try:
        assert channels.apply(raw, web.rows) == raw
        cache = {"ch1_power": 42}
        def login(key):
            sock = Mock()
            packet = json.dumps({"key":key}).encode()
            sock.recv.return_value = b"POST /login HTTP/1.1\r\nContent-Length: "+str(len(packet)).encode()+b"\r\n\r\n"+packet
            web.handle(sock, raw, True, cache)
            return sock.write.call_args_list[0].args[0].split()[1]
        assert login("wrong") == b"403"
        assert login("test") == b"200"
        token = web.session
        def post(rows, key=None):
            key = token if key is None else key
            sock = Mock()
            packet = json.dumps(rows).encode()
            sock.recv.side_effect = [b"POST /channels HTTP/1.1\r\nX-Session: "+key.encode()+
                b"\r\nContent-Length: "+str(len(packet)).encode()+b"\r\n\r\n", packet]
            web.handle(sock, raw, True, cache)
            return sock.write.call_args_list[0].args[0].split()[1]
        rows = channels.defaults()
        rows[0].update(name="Électricité", invert=True)
        rows[1]["enabled"] = False
        assert post(rows, "wrong") == b"403" and cache
        assert post(rows) == b"200" and not cache
        assert channels.load() == rows
        assert channels.apply(raw, rows) == {"ch1_power": -42, "ch1_energy_neg": 12,
             "ch1_energy_pos": 1, "frequency": 50, "pulse/1/count": 10}
        assert raw["ch1_power"] == 42
        assert post(rows) == b"200" and not os.path.exists(channels.PATH+".bak")
        cache.update({"ch1_power": 42, "ch2_power": 3, "pulse/1/count": 10})
        rows[0]["name"] = "Pompe"
        assert post(rows) == b"200"
        assert not cache and web.sync_pending
        with open(channels.PATH,"w") as out:
            out.write("{")
        assert channels.load()[0]["name"] == "Électricité"
        rows[0]["allow_negative"] = False
        assert channels.apply(raw, rows)["ch1_power"] == 0
        rows[0]["name"] = " "
        try:
            channels.validate(rows)
            raise AssertionError()
        except ValueError:
            pass
    finally:
        web.server.close()
        os.chdir(cwd)
print("OK - voies, droits, inversion, topics, sauvegarde et copie de secours")
