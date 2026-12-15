"""OTA protocol 2: lanceur stable, non remplaçable par le navigateur."""
import os
import json
import hashlib
import binascii

PROTOCOL = 2
FILES = ("app.py", "channels.py", "dashboard.py", "index.html", "index_store.py",
         "meters.py", "modbus_lib.py", "ota.py", "pulses.py", "restore.py")
PACKAGE = tuple(f[:-3]+".mpy" for f in FILES if f.endswith(".py")) + ("index.html.gz","index.html")
SLOTS = (".ota16-a", ".ota16-b")
STATE = ".ota16-state"
LOG = ".ota16-log"
ACTIVE = ""
HISTORY = []
MAX_TOTAL = 262144
TRIAL = False
START = None


def exists(path):
    try:
        os.stat(path)
        return True
    except OSError as e:
        if e.args[0] != 2:
            raise
        return False


def sync():
    if hasattr(os, "sync"):
        os.sync()


def atomic(path, content):
    with open(path + ".tmp", "wb") as stream:
        if stream.write(content) != len(content):
            raise OSError("Écriture OTA incomplète")
    sync()
    # LittleFS: renommage sur la même partition, remplacement atomique.
    os.rename(path + ".tmp", path)
    sync()


def record(msg):
    global HISTORY
    print("OTA", msg)
    try:
        HISTORY = ([str(msg)[:108]] + HISTORY)[:5]
        atomic(LOG, json.dumps(HISTORY).encode())
    except Exception:
        pass


def pointer():
    if not exists(STATE):
        return ["idle", "", ""]
    with open(STATE) as f:
        mode, active, target = json.load(f)
    if mode not in ("idle","install","trial","ready") or any(x and x not in SLOTS for x in (active,target)):
        raise ValueError("État OTA invalide")
    return [mode,active,target]


def state():
    return pointer()[0]


def mark(mode, active, target=""):
    atomic(STATE, json.dumps([mode,active,target]).encode())


def inactive():
    return SLOTS[1] if ACTIVE == SLOTS[0] else SLOTS[0]


def version_tuple(s):
    if type(s) is not str or len(s) > 24:
        raise ValueError("Version invalide")
    parts = s.split(".")
    if len(parts) != 3 or any(not p or any(c not in "0123456789" for c in p) for p in parts):
        raise ValueError("Version invalide")
    return tuple(int(p) for p in parts)


def validate(manifest):
    if type(manifest) is not dict or set(manifest) != {"protocol", "version", "commit", "files", "blob"}:
        raise ValueError("Manifeste invalide")
    if type(manifest["protocol"]) is not int or manifest["protocol"] != PROTOCOL:
        raise ValueError("Protocole incompatible")
    version_tuple(manifest["version"])
    blob = manifest["blob"]
    if type(blob) is not str or len(blob)!=40 or any(c not in "0123456789abcdef" for c in blob):
        raise ValueError("Empreinte invalide")
    commit = manifest["commit"]
    if type(commit) is not str or len(commit)!=40 or any(c not in "0123456789abcdef" for c in commit):
        raise ValueError("Commit invalide")
    rows = manifest["files"]
    if type(rows) is not list or len(rows) != len(PACKAGE):
        raise ValueError("Liste de fichiers incomplète")
    names = set()
    total = 0
    for row in rows:
        if type(row) is not list or len(row) != 3:
            raise ValueError("Fichier invalide")
        name, size, digest = row
        if type(name) is not str or name not in PACKAGE or name in names:
            raise ValueError("Fichier interdit")
        if type(size) is not int or not 0 < size <= MAX_TOTAL:
            raise ValueError("Taille invalide")
        if type(digest) is not str or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("SHA-256 invalide")
        names.add(name)
        total += size
    if total > MAX_TOTAL:
        raise ValueError("Mise à jour trop grande")
    return total


def digest(path):
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as stream:
        while True:
            block = stream.read(1024)
            if not block:
                break
            h.update(block)
            size += len(block)
    return size, binascii.hexlify(h.digest()).decode()


def manifest_at(folder):
    with open(folder + "/manifest.json", "r") as stream:
        result = json.load(stream)
    validate(result)
    return result


def verify(folder):
    result = manifest_at(folder)
    if set(os.listdir(folder)) != set(PACKAGE + ("manifest.json",)):
        raise ValueError("Contenu du lot inattendu")
    for name, size, checksum in result["files"]:
        if digest(folder + "/" + name) != (size, checksum):
            raise ValueError("Fichier corrompu : " + name)
    return result


def clear(folder):
    if not exists(folder):
        os.mkdir(folder)
    # Invalider le manifeste avant toute suppression du lot inactif.
    if exists(folder+"/manifest.json"):
        os.remove(folder+"/manifest.json")
    for name in os.listdir(folder):
        if name not in PACKAGE and name not in ("manifest.json", "manifest.json.tmp"):
            raise ValueError("Contenu OTA inattendu")
        os.remove(folder + "/" + name)


def recover():
    global ACTIVE, TRIAL, START, HISTORY
    import time
    TRIAL = False
    if exists(LOG):
        try:
            with open(LOG) as f:
                HISTORY = json.load(f)[:5]
        except Exception:
            HISTORY = []
    mode, active, target = pointer()
    if mode == "trial":
        mark("idle",active)
        record("Retour automatique · démarrage non validé")
    elif mode == "install":
        # Une coupure après ce point ramène au lot précédent.
        mark("trial",active,target)
        TRIAL = True
        START = time.ticks_ms()
        active = target
    ACTIVE = active


def healthy():
    global TRIAL
    if TRIAL:
        mode,old,target = pointer()
        if mode!="trial" or target!=ACTIVE:
            raise ValueError("Essai OTA incohérent")
        mark("ready",ACTIVE,old)
        TRIAL = False
        record("Démarrage validé · " + (ACTIVE or "USB"))


def deadline():
    if TRIAL:
        import time
        if time.ticks_diff(time.ticks_ms(), START) >= 180000:
            raise RuntimeError("OTA: délai de validation dépassé")


GZIP_PAGE = None

def verified_cache(folder):
    # La liste est fixe. Un lot partiel ou périmé est ignoré en entier.
    import gc
    names = os.listdir(folder)
    if len(names) != len(FILES)+1 or "checksums.txt" not in names:
        return False
    with open(folder + "/checksums.txt") as f:
        for name in FILES:
            gc.collect()
            binary = name[:-3] + ".mpy" if name.endswith(".py") else "index.html.gz"
            if binary not in names:
                return False
            if f.readline().strip() != digest(name)[1] + " " + digest(folder+"/"+binary)[1]:
                return False
    return True


def activate_cache():
    import sys
    global GZIP_PAGE, ACTIVE
    GZIP_PAGE = None
    if ACTIVE:
        try:
            if sys.implementation.name=="micropython" and sys.implementation.version[:2]!=(1,27):
                raise ValueError("MicroPython 1.27 requis")
            verify(ACTIVE)
        except (ValueError,OSError,TypeError) as err:
            if TRIAL:
                raise
            record("Lot illisible, secours USB · "+str(err))
            mark("idle","")
            ACTIVE = ""
    if ACTIVE:
        GZIP_PAGE = ACTIVE + "/index.html.gz"
        sys.path.insert(0, "/" + ACTIVE)
        return True
    folder = "/mpy1618"
    if sys.implementation.name != "micropython" or sys.implementation.version[:2] != (1, 27):
        return False
    try:
        if verified_cache(folder):
            GZIP_PAGE = folder + "/index.html.gz"
            sys.path.insert(0, folder)
            return True
    except (OSError, ValueError, MemoryError):
        pass
    return False


def launch():
    # Ne pas exécuter des fichiers partiellement restaurés si le support est en défaut.
    import gc
    gc.collect()
    print("BOOT OTA recover")
    recover()
    gc.collect()
    try:
        mode = activate_cache()
        gc.collect()
        print("BOOT import app", "mpy" if mode else "py", gc.mem_free())
        import app
        if ACTIVE and app.PROJECT_VERSION != manifest_at(ACTIVE)["version"]:
            raise RuntimeError("Version du lot incorrecte")
        app.main()
        if TRIAL:
            raise RuntimeError("Application arrêtée avant validation")
    except Exception as error:
        if not TRIAL:
            raise
        gc.collect()
        record("Échec essai " + type(error).__name__ + " " + str(error)[:72])
        import machine
        machine.soft_reset()
