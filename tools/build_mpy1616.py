"""Depuis la racine, python tools/build_mpy1616.py [chemin de mpy-cross 1.27.0]."""
import hashlib
import gzip
import pathlib
import subprocess
import sys
import tempfile
import zipfile

root = pathlib.Path(__file__).resolve().parents[1]
src = root / "source"
sys.path.insert(0,str(src))
import ota_boot


def production(data):
    # Le chemin de test synchrone ne sert pas sur la carte. Garder les numéros de ligne.
    lines = data.splitlines(keepends=True)
    def omit(begin,end):
        first = next(i for i,s in enumerate(lines) if s.startswith(begin))
        last = next(i for i,s in enumerate(lines) if i>first and s.startswith(end))
        lines[first:last] = ["\n"]*(last-first)
    omit("def ensure_wifi(", "def close_client(")
    omit("    if service is None:", "    from restore import CooperativeMQTT")
    omit("            if not ensure_wifi(", "        if service:")
    omit("            if not wlan.isconnected():", "        else:\n")
    text = "".join(lines).replace('cooperative=globals().get("COOPERATIVE_NETWORK", True)', 'cooperative=True')
    assert "umqtt.simple" not in text and "MQTT_RETRY_S" not in text
    compile(text, "app.py", "exec")
    return text


def build():
    cross = sys.argv[1] if len(sys.argv)>1 else "mpy-cross"
    version = subprocess.check_output([cross,"--version"],text=True)
    if "v1.27.0 " not in version:
        raise ValueError(version)
    out = root/"dist"
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        cache = tmp/"mpy1616"
        cache.mkdir()
        entries = []
        for name in ota_boot.FILES:
            if name == "index.html":
                raw = (src/name).read_bytes()
                packed = gzip.compress(raw, mtime=0)
                (cache/"index.html.gz").write_bytes(packed)
                entries.append(hashlib.sha256(raw).hexdigest()+" "+hashlib.sha256(packed).hexdigest())
                continue
            raw = (src/name).read_bytes()
            binary = cache/(name[:-3]+".mpy")
            code = production(raw.decode()).encode() if name=="app.py" else raw
            (tmp/name).write_bytes(code)
            subprocess.run([cross,"-msmall-int-bits=31","-s",name,"-o",str(binary),str(tmp/name)],check=True)
            entries.append(hashlib.sha256(raw).hexdigest()+" "+hashlib.sha256(binary.read_bytes()).hexdigest())
            print(name,len(raw),binary.stat().st_size)
        bundle = out/"ota-1.6.16"
        bundle.mkdir(exist_ok=True)
        for name in ota_boot.PACKAGE:
            (bundle/name).write_bytes(((src if name=="index.html" else cache)/name).read_bytes())
        (cache/"checksums.txt").write_bytes(("\n".join(entries)+"\n").encode())
        with zipfile.ZipFile(out/"JSY-1.6.16-USB.zip","w") as archive:
            for path in [src/n for n in (*ota_boot.FILES,"boot.py","ota_boot.py","main.py")]+sorted(cache.iterdir()):
                name = str(path.relative_to(tmp).as_posix()) if path.parent==cache else path.name
                archive.writestr(zipfile.ZipInfo(name),path.read_bytes(),zipfile.ZIP_DEFLATED)


if __name__=="__main__":
    build()
