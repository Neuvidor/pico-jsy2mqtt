"""OTA 2. Le lot inactif est aussi le point de reprise après coupure."""
import os
import time
import json
import binascii
import ota_boot as boot
from meters import required_mask, ready_for

CHUNK = 768
TIMEOUT = 120000


class Manager:
    def __init__(self, version):
        self.version = version
        self.manifest = self.action = self.token = None
        self.index = self.offset = self.received = self.total = 0
        self.phase = "idle"
        self.error = ""
        self.folder = boot.inactive()
        self.last = None

    def expire(self):
        if self.token and not self.action and time.ticks_diff(time.ticks_ms(),self.stamp)>=TIMEOUT:
            self.token = self.last = self.manifest = None
            self.phase = "paused"
            boot.record("Session expirée · reprise à " + str(self.received))

    def status(self):
        self.expire()
        return dict(protocol=boot.PROTOCOL, phase=self.phase, received=self.received,
                    total=self.total, error=self.error, rollback=boot.state()=="ready",
                    trial=boot.TRIAL, version=self.version, history=boot.HISTORY)

    def start(self, manifest):
        import sys
        if sys.implementation.name=="micropython" and sys.implementation.version[:2]!=(1,27):
            raise ValueError("MicroPython 1.27 requis")
        total = boot.validate(manifest)
        if boot.version_tuple(manifest["version"]) <= boot.version_tuple(self.version):
            raise ValueError("Version supérieure requise")
        mode = boot.state()
        if mode not in ("idle","ready") or self.folder==boot.ACTIVE:
            raise ValueError("Transaction OTA en cours")
        folder = self.folder
        try:
            resume = boot.manifest_at(folder)==manifest
        except (OSError,ValueError,TypeError):
            resume = False
        self.token = self.last = None
        self.index = self.offset = self.received = 0
        self.total = total
        self.manifest = manifest
        if mode=="ready":
            boot.mark("idle",boot.ACTIVE)
        if resume and "manifest.json.tmp" in os.listdir(folder):
            os.remove(folder+"/manifest.json.tmp")
        if not resume:
            boot.clear(folder)
        else:
            for name,size,sha in manifest["files"]:
                path=folder+"/"+name
                if not boot.exists(path):
                    break
                n=os.stat(path)[6]
                if n==size and boot.digest(path)==(size,sha):
                    self.index+=1
                    self.received+=n
                else:
                    if 0<n<size and n%CHUNK==0:
                        self.offset=n
                        self.received+=n
                    else:
                        os.remove(path)
                    break
        stat=os.statvfs("/")
        if stat[0]*stat[3] < total-self.received+65536:
            raise OSError("Espace Flash insuffisant")
        if not resume:
            boot.atomic(folder+"/manifest.json",json.dumps(manifest).encode())
        self.token=binascii.hexlify(os.urandom(12)).decode()
        self.phase,self.error="receiving",""
        self.stamp=time.ticks_ms()
        boot.record("Transfert "+manifest["version"]+" · reprise à "+str(self.received))
        return dict(token=self.token,received=self.received)

    def handle(self, request, mqtt, journal, rows=None):
        self.expire()
        if type(request) is not dict or boot.TRIAL or self.action:
            raise ValueError("Requête invalide ou installation en cours")
        op=request.get("op")
        if op=="cancel":
            if self.manifest and boot.state()=="idle":
                boot.clear(self.folder)
            self.__init__(self.version)
            return {}
        if op=="begin":
            try:
                return self.start(request.get("manifest"))
            except OSError as err:
                self.fail(str(err))
                raise
        if op in ("restart","rollback"):
            if not ready_for(mqtt,journal,rows) or self.token:
                raise ValueError("MQTT et index requis, hors transfert")
            if op=="rollback" and boot.state()!="ready":
                raise ValueError("Aucune sauvegarde disponible")
            self.action=op
            return {}
        if not self.token or request.get("token")!=self.token:
            raise ValueError("Session expirée, reprendre le transfert")
        self.stamp=time.ticks_ms()
        if op=="install":
            if self.phase!="verified":
                raise ValueError("Paquet non vérifié")
            if not ready_for(mqtt,journal,rows):
                boot.record("Installation refusée · MQTT ou index indisponibles")
                raise ValueError("MQTT et index requis")
            self.action="install"
            self.phase="installing"
            return {}
        if op=="finish" and self.phase=="verified":
            return {}
        if self.phase!="receiving":
            raise ValueError("Transfert non actif")
        if op=="finish":
            if self.received!=self.total or self.index!=len(self.manifest["files"]):
                raise ValueError("Transfert incomplet")
            try:
                boot.sync()
                if boot.verify(self.folder)!=self.manifest:
                    raise ValueError("Manifeste modifié")
            except (OSError,ValueError) as err:
                self.fail("Vérification "+str(err))
                raise
            self.phase="verified"
            boot.record("SHA-256 vérifié "+self.manifest["version"])
            return {}
        if op!="chunk":
            raise ValueError("Action OTA inconnue")
        name,offset,encoded=request.get("name"),request.get("offset"),request.get("data")
        if type(encoded) is not str or len(encoded)>1024 or type(offset) is not int:
            raise ValueError("Bloc invalide")
        signature = (name,offset,boot.hashlib.sha256(encoded.encode()).digest())
        if self.last==signature:
            return dict(received=self.received)
        if self.index>=len(self.manifest["files"]):
            raise ValueError("Transfert terminé")
        expected,size,sha=self.manifest["files"][self.index]
        if name!=expected or offset!=self.offset:
            raise ValueError("Bloc hors séquence")
        data=binascii.a2b_base64(encoded)
        if len(data)!=min(CHUNK,size-offset):
            raise ValueError("Taille de bloc invalide")
        path=self.folder+"/"+name
        try:
            with open(path,"ab" if offset else "wb") as stream:
                if stream.write(data)!=len(data):
                    raise OSError("Écriture incomplète")
            self.offset+=len(data)
            if self.offset==size:
                if boot.digest(path)!=(size,sha):
                    raise ValueError("SHA-256 incorrect "+name)
                self.index+=1
                self.offset=0
        except (ValueError,OSError) as err:
            self.fail(name+" "+str(err))
            raise
        self.received+=len(data)
        self.last=signature
        return dict(received=self.received)

    def abort_pending(self, reason):
        if self.action:
            self.fail(reason)

    def fail(self, reason):
        self.action=self.token=self.last=None
        self.phase,self.error="error",str(reason)[:108]
        boot.record(self.error)

    def perform(self, flush):
        if not self.action:
            return
        try:
            flush()
            if self.action=="install":
                boot.record("Installation "+self.manifest["version"])
                boot.mark("install",boot.ACTIVE,self.folder)
            elif self.action=="rollback":
                target=boot.pointer()[2]
                if target:
                    boot.verify(target)
                boot.record("Retour demandé")
                boot.mark("install",boot.ACTIVE,target)
        except Exception as err:
            self.fail("Préparation "+str(err))
            return
        import machine
        machine.soft_reset()
