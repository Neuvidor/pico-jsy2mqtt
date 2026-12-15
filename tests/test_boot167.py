"""Lancer après la construction de dist/JSY-1.6.18-USB.zip."""
from pathlib import Path
import tempfile, os, sys, zipfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"source"))
import ota_boot
import dashboard

assert "ota" not in sys.modules
lazy = dashboard.DeferredOTA("1.6.18")
assert lazy.status()["phase"] == "idle" and "ota" not in sys.modules
assert lazy.action is None
lazy.abort_pending("test")
try:
    lazy.handle({}, False, None)
except ValueError:
    pass
assert "ota" in sys.modules and lazy.manager
with tempfile.TemporaryDirectory() as d:
    with zipfile.ZipFile(root/"dist/JSY-1.6.18-USB.zip") as package:
        assert package.testzip() is None
        package.extractall(d)
    old = os.getcwd()
    try:
        os.chdir(d)
        folder = "mpy1618"
        assert set(os.listdir(".")) == set(ota_boot.FILES) | {"main.py","boot.py","ota_boot.py",folder}
        assert ota_boot.verified_cache(folder)
        for f in ota_boot.FILES:
            assert Path(f).read_bytes() == (root/"source"/f).read_bytes()
            if f.endswith(".py") or f == "index.html":
                for path in (Path(f), Path(folder)/(Path(f).with_suffix(".mpy") if f.endswith(".py") else "index.html.gz")):
                    raw = path.read_bytes()
                    path.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
                    assert not ota_boot.verified_cache(folder)
                    path.write_bytes(raw)
        Path(folder,"app.mpy").unlink()
        assert not ota_boot.verified_cache(folder)
    finally:
        os.chdir(old)
print("OK - OTA différée, archive USB, 20 altérations et cache incomplet")
