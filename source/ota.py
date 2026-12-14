"""Réception OTA par navigateur: blocs bornés, SHA-256 et préparation hors boot."""
import os
import json
import binascii
import ota_boot as boot

CHUNK = 768


def required_mask(rows=None):
    if rows is None:
        return 15
    return sum(1 << i for i, row in enumerate(rows) if row["enabled"])


def ready_for(mqtt, journal, rows=None):
    mask = required_mask(rows)
    if not mqtt or journal is None or journal.fault:
        return False
    known = journal.checked
    if getattr(journal, "local_enabled", False) is True:
        if journal.flash_pending or journal.flash_error:
            return False
        if not journal.damaged:
            known = journal.local_mask
    return bool(known & mask == mask)


class Manager:
    def __init__(self, version):
        self.version = version
        self.manifest = None
        self.token = None
        self.index = 0
        self.offset = 0
        self.received = 0
        self.total = 0
        self.phase = "idle"
        self.error = ""
        self.action = None

    def status(self):
        mode = boot.state()
        return dict(protocol=boot.PROTOCOL, phase=self.phase, received=self.received,
                    total=self.total, error=self.error, rollback=mode == "ready",
                    trial=boot.TRIAL, version=self.version)

    def require_token(self, request):
        if not self.token or request.get("token") != self.token:
            raise ValueError("Session OTA invalide")

    def handle(self, request, mqtt, journal, rows=None):
        if type(request) is not dict:
            raise ValueError("Requête OTA invalide")
        op = request.get("op")
        if boot.TRIAL or self.action:
            raise ValueError("Validation ou redémarrage en cours")
        if op == "begin":
            if self.phase in ("receiving", "verified"):
                raise ValueError("Annuler la session précédente")
            manifest = request.get("manifest")
            total = boot.validate(manifest)
            if not manifest["commit"] or boot.version_tuple(manifest["version"]) < boot.version_tuple(self.version):
                raise ValueError("Version antérieure ou commit absent")
            if boot.state() not in ("idle", "ready"):
                raise ValueError("Transaction OTA en cours")
            stat = os.statvfs("/")
            if stat[0] * stat[3] < 2 * total + 65536:
                raise OSError("Espace Flash insuffisant")
            boot.clear(boot.NEW)
            boot.atomic(boot.NEW + "/manifest.json", json.dumps(manifest).encode())
            self.manifest = manifest
            self.token = binascii.hexlify(os.urandom(12)).decode()
            self.index = self.offset = self.received = 0
            self.total = total
            self.phase, self.error = "receiving", ""
            return dict(token=self.token)
        if op == "cancel":
            if self.phase in ("receiving", "verified", "error"):
                boot.clear(boot.NEW)
            self.manifest = self.token = None
            self.index = self.offset = self.received = self.total = 0
            self.phase, self.error = "idle", ""
            return {}
        if op == "chunk":
            self.require_token(request)
            if self.phase != "receiving" or self.index >= len(self.manifest["files"]):
                raise ValueError("Transfert non actif")
            name, size, checksum = self.manifest["files"][self.index]
            if request.get("name") != name or type(request.get("offset")) is not int or request["offset"] != self.offset:
                raise ValueError("Bloc hors séquence")
            encoded = request.get("data")
            if type(encoded) is not str or len(encoded) > 1024:
                raise ValueError("Bloc trop long")
            data = binascii.a2b_base64(encoded)
            if not 0 < len(data) <= CHUNK or self.offset + len(data) > size:
                raise ValueError("Taille de bloc invalide")
            path = boot.NEW + "/" + name
            try:
                with open(path, "ab" if self.offset else "wb") as stream:
                    if stream.write(data) != len(data):
                        raise OSError("Écriture incomplète")
                self.offset += len(data)
                self.received += len(data)
                if self.offset == size:
                    if boot.digest(path) != (size, checksum):
                        raise ValueError("SHA-256 incorrect : " + name)
                    self.index += 1
                    self.offset = 0
            except Exception:
                self.phase, self.error = "error", "Écriture ou SHA-256 incorrect"
                raise
            return dict(received=self.received)
        if op == "finish":
            self.require_token(request)
            if self.phase != "receiving" or self.received != self.total or self.index != len(self.manifest["files"]):
                raise ValueError("Transfert incomplet")
            boot.sync()
            boot.verify(boot.NEW)
            self.phase = "verified"
            return {}
        if op in ("install", "rollback", "restart"):
            if not ready_for(mqtt, journal, rows):
                raise ValueError("MQTT et base locale ou restaurée des voies actives requis")
            if op == "install":
                self.require_token(request)
                if self.phase != "verified":
                    raise ValueError("Paquet non vérifié")
            elif op == "rollback" and boot.state() != "ready":
                raise ValueError("Aucune sauvegarde disponible")
            self.action = op
            return {}
        raise ValueError("Action OTA inconnue")

    def abort_pending(self, reason):
        if self.action:
            self.action = None
            self.phase, self.error = "error", reason

    def perform(self, flush):
        """Après réponse HTTP et publication MQTT; aucun changement actif avant reboot."""
        if not self.action:
            return
        op = self.action
        self.action = None
        try:
            if op == "install":
                boot.prepare(self.version)
            elif op == "rollback":
                boot.verify(boot.OLD)
            flush()
            if op == "install":
                boot.set_state("install")
            elif op == "rollback":
                boot.set_state("rollback")
        except Exception as error:
            self.phase, self.error = "error", str(error)[:160]
            print("OTA annulée:", error)
            return
        import machine
        machine.soft_reset()
