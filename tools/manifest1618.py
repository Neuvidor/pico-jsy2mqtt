"""Generate OTA 2 manifest after committing the exact package."""
from pathlib import Path
import hashlib, json, sys, subprocess
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'source'))
import ota_boot as boot
version="1.6.18"
folder=root/'dist'/('ota-'+version)
files=[]
for name in boot.PACKAGE:
    data=(folder/name).read_bytes()
    files.append([name,len(data),hashlib.sha256(data).hexdigest()])
m=dict(protocol=2,version=version,commit=sys.argv[1],files=files,
       blob=subprocess.check_output(['git','hash-object',str(root/'source/app.py')],text=True).strip())
print(boot.validate(m),len(json.dumps(dict(op='begin',manifest=m)).encode()))
assert len(json.dumps(dict(op='begin',manifest=m)).encode())<=1536
(root/'ota-v2.json').write_text(json.dumps(m,indent=2)+'\n')
