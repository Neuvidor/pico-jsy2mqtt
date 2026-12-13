"""Tests de la personnalisation Web des compteurs, sans matériel."""
import json
import os
import sys
import tempfile
from unittest.mock import Mock

sys.path.insert(0, os.path.abspath("source"))
import meters
from dashboard import Dashboard

cwd = os.getcwd()
with tempfile.TemporaryDirectory() as tmp:
    os.chdir(tmp)
    web = Dashboard(0, "test", "rtc", "1.3.0")
    try:
        # Un index très grand ne doit pas passer par un flottant.
        raw = {"pulse/1/count": 1250, "pulse/1/total": "1250",
               "pulse/1/unit": "imp", "pulse/2/count": 18446744073709551615,
               "pulse/3/count": 12, "pulse/4/count": 0}
        cache = {"pulse/1/count": 1250, "pulse/1/total": "1250",
                 "pulse/1/unit": "imp", "pulse/2/count": raw["pulse/2/count"]}

        def request(path, data=None, key=None):
            key = web.session or "" if key is None else key
            sock = Mock()
            if data is None:
                sock.recv.return_value = b"GET /state HTTP/1.1\r\n\r\n"
            else:
                packet = json.dumps(data).encode()
                sock.recv.side_effect = [
                    ("POST %s HTTP/1.1\r\nX-Session: %s\r\nContent-Length: %d\r\n\r\n"
                     % (path, key, len(packet))).encode(), packet]
            web.handle(sock, raw, True, cache)
            return sock.write.call_args_list[0].args[0].split()[1], sock.write.call_args_list[1].args[0]

        assert request("/login", {"key":"test"})[0] == b"200"
        before = web.meter_rows[0].copy()
        row = dict(before, name="Eau générale", weight="0.001", unit="m³", enabled=False)
        edit = dict(index=0, before=before, row=row)
        assert request("/meters", edit, "wrong")[0] == b"403"
        assert not os.path.exists(meters.PATH)
        web.key = ""
        assert request("/meters", edit)[0] == b"403"
        web.key = "test"
        assert request("/meters", edit)[0] == b"200"
        assert not cache and web.sync_pending
        assert request("/meters", edit)[0] == b"409"
        assert meters.load()[0] == row
        result = json.loads(request("/state")[1])
        assert "pulse/1/total" not in result["data"]
        assert "pulse/1/count" not in result["data"]
        assert result["meter_counts"][0] == "1250"
        assert result["meter_counts"][1] == "18446744073709551615"
        assert raw["pulse/1/total"] == "1250"
        rows = web.meter_rows
        for bad in ("0", "-1", "1e-3", "0.0000000001", "NaN", "1,5", "1000000001", "١"):
            try:
                meters.edit(rows, dict(index=0, before=row, row=dict(row, weight=bad)))
                raise AssertionError("Coefficient invalide accepté")
            except ValueError:
                pass
        for i in range(1, 4):
            old = web.meter_rows[i]
            assert request("/meters", dict(index=i, before=old,
                row=dict(old, weight="0.25", unit="L")))[0] == b"200"
        calculated = meters.apply(raw, web.meter_rows)
        assert calculated["pulse/2/total"] == "4611686018427387903.75"
        assert calculated["pulse/3/total"] == "3.00"
        assert calculated["pulse/4/total"] == "0.00"
        assert calculated["pulse/1/count"] == 1250
        assert meters.load() == web.meter_rows
        old = web.meter_rows[0]
        unchanged = dict(index=0, before=old, row=old)
        with open(meters.PATH, "rb") as f:
            saved = f.read()
        assert request("/meters", unchanged)[0] == b"200"
        with open(meters.PATH, "rb") as f:
            assert f.read() == saved
        with open(meters.PATH, "w") as f:
            f.write("{")
        assert meters.load()[0] == row
        assert meters.apply({}, web.meter_rows) == {}
    finally:
        web.server.close()
        os.chdir(cwd)
print("OK - quatre compteurs, droits, conflit, décimales exactes, MQTT et secours")
