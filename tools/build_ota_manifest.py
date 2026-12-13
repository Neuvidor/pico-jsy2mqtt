"""Générer le manifeste OTA depuis un commit Git immuable (Python 3)."""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

FILES = ("app.py", "channels.py", "dashboard.py", "index.html", "index_store.py",
         "meters.py", "modbus_lib.py", "ota.py", "pulses.py", "restore.py")
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("ref", help="commit ou ref Git contenant les sources")
parser.add_argument("--output", default="ota-manifest.json")
args = parser.parse_args()
commit = subprocess.check_output(["git", "rev-parse", "--verify", args.ref + "^{commit}"], text=True).strip()
if not re.fullmatch(r"[a-f0-9]{40}", commit):
    raise SystemExit("SHA Git invalide")
files = []
version = None
for name in FILES:
    data = subprocess.check_output(["git", "show", commit + ":source/" + name])
    if not data:
        raise SystemExit("Fichier vide: " + name)
    if name.endswith(".py"):
        compile(data, name, "exec")
    if name == "app.py":
        version = re.search(r'^PROJECT_VERSION = "(\d+\.\d+\.\d+)"$', data.decode(), re.M).group(1)
    files.append([name, len(data), hashlib.sha256(data).hexdigest()])
if sum(row[1] for row in files) > 262144:
    raise SystemExit("Paquet trop grand")
manifest = dict(protocol=1, version=version, commit=commit, files=files)
Path(args.output).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
print("OTA:", version, commit, sum(row[1] for row in files), "octets")
