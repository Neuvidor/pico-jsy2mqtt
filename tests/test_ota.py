"""OTA hors carte : réception, vérification, coupures simulées et retour arrière."""
import base64
import hashlib
import os
import sys
import tempfile
import time
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.abspath("source"))
import ota_boot as boot
from ota import Manager, CHUNK

old = {name: ("ancienne version " + name).encode() for name in boot.FILES}
new = {name: ("nouvelle version " + name).encode() * 100 for name in boot.FILES}
manifest = dict(protocol=1, version="1.4.1", commit="a"*40, files=[
    [name, len(data), hashlib.sha256(data).hexdigest()] for name, data in new.items()])
journal = Mock(checked=15, fault=False)


class Reset(BaseException):
    pass


class Cut(BaseException):
    pass


def reject(fn):
    try:
        fn()
    except (ValueError, OSError):
        return
    raise AssertionError("Requête acceptée à tort")


def reboot():
    boot.TRIAL, boot.START = False, None
    with patch.object(time, "ticks_ms", return_value=100, create=True):
        boot.recover()


def active(expected):
    for name, data in expected.items():
        with open(name, "rb") as stream:
            assert stream.read() == data
    with open("config.py", "rb") as stream:
        assert stream.read() == b"private config"
    with open("meters.json", "rb") as stream:
        assert stream.read() == b"private meters"
    with open("pcnt-commissioned.flag", "rb") as stream:
        assert stream.read() == b"1"


def setup():
    boot.TRIAL, boot.START = False, None
    for name, data in old.items():
        with open(name, "wb") as stream:
            stream.write(data)
    for name, data in (("config.py", b"private config"), ("meters.json", b"private meters"),
                       ("pcnt-commissioned.flag", b"1")):
        with open(name, "wb") as stream:
            stream.write(data)


def upload(manager, pack=manifest):
    token = manager.handle({"op":"begin", "manifest":pack}, True, journal)["token"]
    for name, data in new.items():
        for offset in range(0, len(data), CHUNK):
            manager.handle(dict(op="chunk", token=token, name=name, offset=offset,
                                data=base64.b64encode(data[offset:offset+CHUNK]).decode()), True, journal)
    manager.handle(dict(op="finish", token=token), True, journal)
    return token


def arm(manager, op, token=None):
    manager.handle(dict(op=op, token=token), True, journal)
    with patch.dict(sys.modules, {"machine": Mock(soft_reset=Mock(side_effect=Reset))}):
        try:
            manager.perform(lambda: None)
        except Reset:
            return
    raise AssertionError("Redémarrage non demandé")


cwd = os.getcwd()
try:
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        setup()
        m = Manager("1.4.0")
        invalid = dict(manifest, files=[["config.py", 1, "a"*64]] + manifest["files"][1:])
        reject(lambda: m.handle(dict(op="begin", manifest=invalid), True, journal))
        reject(lambda: m.handle(dict(op="begin", manifest=dict(manifest, version="1.3.0")), True, journal))
        token = m.handle(dict(op="begin", manifest=manifest), True, journal)["token"]
        first = manifest["files"][0][0]
        chunk = dict(op="chunk", token=token, name=first, offset=1, data="YQ==")
        reject(lambda: m.handle(chunk, True, journal))
        reject(lambda: m.handle(dict(chunk, offset=0, token="bad"), True, journal))
        reject(lambda: m.handle(dict(op="finish", token=token), True, journal))
        m.handle(dict(op="cancel"), True, journal)
        token = upload(m)
        active(old)
        reject(lambda: m.handle(dict(op="install", token=token), False, journal))
        reject(lambda: m.handle(dict(op="install", token=token), True, Mock(checked=7, fault=False)))
        m.handle(dict(op="install", token=token), True, journal)
        m.abort_pending("MQTT interrompu")
        m.perform(lambda: (_ for _ in ()).throw(AssertionError("Redémarrage différé")))
        assert boot.state() == "idle" and m.action is None and m.phase == "error"
        active(old)
        m.handle(dict(op="cancel"), True, journal)
        token = upload(m)
        arm(m, "install", token)
        assert boot.state() == "install"
        reboot()
        active(new)
        assert boot.TRIAL and boot.state() == "trial"
        with patch.object(time, "ticks_ms", return_value=180100, create=True), patch.object(time, "ticks_diff", side_effect=lambda a,b:a-b, create=True):
            try:
                boot.deadline()
            except RuntimeError:
                pass
            else:
                raise AssertionError("Délai non détecté")
        boot.healthy()
        assert boot.state() == "ready"
        reboot()
        active(new)
        arm(Manager("1.4.1"), "rollback")
        reboot()
        active(old)
        assert boot.state() == "idle"

    # Coupure à chacun des renommages d'un fichier actif pendant installation.
    for cut in range(1, len(boot.FILES)+1):
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            setup()
            m = Manager("1.4.0")
            arm(m, "install", upload(m))
            rename = os.rename
            n = [0]
            def interrupted(src, dest):
                rename(src, dest)
                if src == ".ota-replace":
                    n[0] += 1
                    if n[0] == cut:
                        raise Cut()
            with patch.object(os, "rename", side_effect=interrupted):
                try:
                    reboot()
                except Cut:
                    pass
                else:
                    raise AssertionError("Coupure non simulée")
            reboot()
            active(new)
            # Une seconde mise sous tension sans validation restaure l'ancien code.
            reboot()
            active(old)

    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        setup()
        m = Manager("1.4.0")
        token = upload(m)
        arm(m, "install", token)
        with open(boot.NEW+"/"+boot.FILES[0], "ab") as stream:
            stream.write(b"corruption")
        reboot()
        active(old)
        assert boot.state() == "idle"

    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        setup()
        m = Manager("1.4.0")
        token = upload(m)
        m.handle(dict(op="install", token=token), True, journal)
        def fail():
            raise OSError("journal non confirmé")
        m.perform(fail)
        active(old)
        assert boot.state() == "idle" and m.phase == "error"

    # Un seul octet altéré : SHA-256 invalide, aucun fichier actif modifié.
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        setup()
        m = Manager("1.4.0")
        token = m.handle(dict(op="begin", manifest=manifest), True, journal)["token"]
        name = boot.FILES[0]
        data = bytearray(new[name])
        data[0] ^= 1
        for offset in range(0, len(data), CHUNK):
            request = dict(op="chunk", token=token, name=name, offset=offset,
                           data=base64.b64encode(data[offset:offset+CHUNK]).decode())
            if offset+CHUNK >= len(data):
                reject(lambda: m.handle(request, True, journal))
            else:
                m.handle(request, True, journal)
        assert m.phase == "error"
        active(old)
finally:
    os.chdir(cwd)
print("OK - OTA : transfert, SHA-256, 10 coupures, validation, rollback, protection configuration")
