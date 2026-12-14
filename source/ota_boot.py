"""OTA protocol 1: lanceur stable, non remplaçable par le navigateur."""
import os
import json
import hashlib
import binascii

PROTOCOL = 1
FILES = ("app.py", "channels.py", "dashboard.py", "index.html", "index_store.py",
         "meters.py", "modbus_lib.py", "ota.py", "pulses.py", "restore.py")
NEW = ".ota-new"
OLD = ".ota-old"
STATE = ".ota-state"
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
        stream.write(content)
    sync()
    # LittleFS: renommage sur la même partition, remplacement atomique.
    os.rename(path + ".tmp", path)
    sync()


def set_state(value):
    atomic(STATE, value.encode())


def state():
    if not exists(STATE):
        return "idle"
    with open(STATE, "rb") as stream:
        value = stream.read(32).decode()
    if value not in ("idle", "install", "trial", "ready", "rollback"):
        raise ValueError("État OTA illisible; récupération USB nécessaire")
    return value


def version_tuple(s):
    if type(s) is not str or len(s) > 24:
        raise ValueError("Version invalide")
    parts = s.split(".")
    if len(parts) != 3 or any(not p or any(c not in "0123456789" for c in p) for p in parts):
        raise ValueError("Version invalide")
    return tuple(int(p) for p in parts)


def validate(manifest):
    if type(manifest) is not dict or set(manifest) != {"protocol", "version", "commit", "files"}:
        raise ValueError("Manifeste invalide")
    if type(manifest["protocol"]) is not int or manifest["protocol"] != PROTOCOL:
        raise ValueError("Protocole incompatible")
    version_tuple(manifest["version"])
    commit = manifest["commit"]
    if type(commit) is not str or (commit and (len(commit) != 40 or any(c not in "0123456789abcdef" for c in commit))):
        raise ValueError("Commit invalide")
    rows = manifest["files"]
    if type(rows) is not list or len(rows) != len(FILES):
        raise ValueError("Liste de fichiers incomplète")
    names = set()
    total = 0
    for row in rows:
        if type(row) is not list or len(row) != 3:
            raise ValueError("Fichier invalide")
        name, size, digest = row
        if type(name) is not str or name not in FILES or name in names:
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
    for name, size, checksum in result["files"]:
        if digest(folder + "/" + name) != (size, checksum):
            raise ValueError("Fichier corrompu : " + name)
    return result


def clear(folder):
    if not exists(folder):
        os.mkdir(folder)
    for name in os.listdir(folder):
        if name not in FILES and name not in ("manifest.json", "manifest.json.tmp"):
            raise ValueError("Contenu OTA inattendu")
        os.remove(folder + "/" + name)


def copy(src, dest):
    with open(src, "rb") as inp, open(dest, "wb") as out:
        while True:
            block = inp.read(1024)
            if not block:
                break
            if out.write(block) != len(block):
                raise OSError("Écriture incomplète")
    sync()


def prepare(current_version):
    """Sauvegarde complète avant toute modification des fichiers actifs."""
    verify(NEW)
    if state() not in ("idle", "ready"):
        raise ValueError("Transaction OTA en cours")
    set_state("idle")
    clear(OLD)
    rows = []
    for name in FILES:
        copy(name, OLD + "/" + name)
        size, checksum = digest(name)
        rows.append([name, size, checksum])
    manifest = dict(protocol=PROTOCOL, version=current_version, commit="", files=rows)
    atomic(OLD + "/manifest.json", json.dumps(manifest).encode())
    verify(OLD)


def replace_from(folder):
    manifest = verify(folder)
    for name, size, checksum in manifest["files"]:
        copy(folder + "/" + name, ".ota-replace")
        if digest(".ota-replace") != (size, checksum):
            raise ValueError("Copie incomplète")
        os.rename(".ota-replace", name)
        sync()


def recover():
    """Exécuté avant import de l'application à chaque démarrage normal."""
    global TRIAL, START
    mode = state()
    if mode == "install":
        try:
            replace_from(NEW)
            set_state("trial")
        except Exception as error:
            print("OTA installation interrompue:", error)
            set_state("rollback")
            replace_from(OLD)
            set_state("idle")
            return
        import time
        TRIAL = True
        START = time.ticks_ms()
    elif mode in ("trial", "rollback"):
        set_state("rollback")
        replace_from(OLD)
        set_state("idle")
        print("OTA: version précédente restaurée")


def healthy():
    global TRIAL
    if TRIAL:
        set_state("ready")
        TRIAL = False
        print("OTA: version validée")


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
    folder = "/mpy1614"
    if sys.implementation.name != "micropython" or sys.implementation.version[:2] != (1, 27):
        return False
    try:
        if verified_cache(folder):
            global GZIP_PAGE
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
    mode = activate_cache()
    gc.collect()
    print("BOOT import app", "mpy" if mode else "py", gc.mem_free())
    try:
        import app
        if TRIAL and app.PROJECT_VERSION != manifest_at(NEW)["version"]:
            raise RuntimeError("OTA: version du programme différente du manifeste")
        app.main()
        if TRIAL:
            raise RuntimeError("OTA: application terminée avant validation")
    except Exception as error:
        if not TRIAL:
            raise
        print("OTA: démarrage non validé:", error)
        import machine
        machine.soft_reset()
