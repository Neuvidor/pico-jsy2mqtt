"""Émulation explicite du contrat NVS (set_blob / commit / get_blob)."""
class FakeNVS:
    def __init__(self, durable=None):
        self.durable = {} if durable is None else durable
        self.pending = {}
        self.commits = 0
        self.sets = 0
        self.fail_commit = False
        self.fail_read = False
        self.on_commit = None

    def get_blob(self, key, buffer):
        if self.fail_read:
            raise OSError(0x110c)
        if key not in self.durable:
            raise OSError(0x1102)
        value = self.durable[key]
        if len(value) > len(buffer):
            raise OSError(0x110c)
        buffer[:len(value)] = value
        return len(value)

    def set_blob(self, key, value):
        self.sets += 1
        self.pending[key] = bytes(value)

    def commit(self):
        if self.on_commit:
            self.on_commit()
        if self.fail_commit:
            self.pending.clear()
            raise OSError(0x1108)
        self.durable.update(self.pending)
        self.pending.clear()
        self.commits += 1


def main():
    import os, sys, tempfile, time
    from unittest.mock import Mock, patch
    sys.path.insert(0,"source")
    import index_store as store
    from test_restore import Memory, boot

    def attach(mem, nvs, legacy):
        j=store.nvs_rtc(mem, legacy, nvs)
        with patch.dict(sys.modules,{"machine":Mock()}):
            j.attach(boot(Memory()).counters)
        return j

    with tempfile.TemporaryDirectory() as tmp, patch.object(time,"ticks_diff",lambda a,b:a-b,create=True):
        clock=[0]
        with patch.object(time,"ticks_ms",side_effect=lambda:clock[0],create=True):
            store.MARKER=os.path.join(tmp,"marker")
            prefix=os.path.join(tmp,"legacy")
            legacy=store.FlashBackup(prefix)
            mem=Memory()
            old=boot(mem)
            old.restore((199,10,20,30))
            legacy.write(store.latest_record(mem.read()),mirror=True)
            nvs=FakeNVS()
            j=attach(Memory(),nvs,legacy)
            assert j.saved==(199,10,20,30) and j.local_source=="flash"
            assert j.flash_tick(0,force=True) and nvs.commits==2
            assert j.flash.per_pulse and j.diagnostics()["nonvolatile_mode"]=="nvs"
            assert j.diagnostics()["flash_interval_s"]==0.25
            assert not j.diagnostics()["nonvolatile_pending"]
            assert j.restore((199,10,20,30)) is None
            assert j.flash_tick(1) and not j.flash_pending
            before=nvs.commits
            legacy_before=legacy.record
            # 10000 contrôles sans changement : aucun commit supplémentaire.
            for i in range(10000):
                clock[0]+=250
                j.request_checkpoint(object()); j.service(clock[0])
            assert nvs.commits==before
            # 1000 fronts successifs répartis sur quatre voies.
            expected=list(j.saved)
            for i in range(1000):
                k=i%4
                clock[0]+=300
                j.counters[k].hw.value.return_value+=1
                expected[k]+=1
                j.request_checkpoint(object()); j.service(clock[0])
                assert j.saved==tuple(expected)
                assert store.decode(j.flash.record)[0]==j.seq
                assert not j.diagnostics()["nonvolatile_pending"]
            assert nvs.commits==before+1000
            assert legacy.record==legacy_before
            # Coupure secteur + broker absent : retrouver les quatre index NVS.
            j=attach(Memory(),FakeNVS(nvs.durable),store.FlashBackup(prefix))
            assert j.saved==tuple(expected) and j.local_source=="nvs" and j.checked==0
            assert j.flash_tick(clock[0])
            # Échec commit : dernier état durable conservé, reprise après 250 ms.
            j.flash.nvs.fail_commit=True
            j.counters[0].hw.value.return_value+=1
            expected[0]+=1
            j.request_checkpoint(object()); j.service(clock[0])
            assert j.flash_error=="OSError" and j.diagnostics()["nonvolatile_pending"]
            before=j.flash.nvs.commits
            j.flash.nvs.fail_commit=False
            clock[0]+=249
            j.request_checkpoint(object()); j.service(clock[0])
            assert j.flash.nvs.commits==before
            clock[0]+=1
            j.request_checkpoint(object()); j.service(clock[0])
            assert j.flash.nvs.commits==before+1 and not j.flash_error
            assert j.saved==tuple(expected)
            # Impulsion pendant commit: pas de réentrance; Timer rattrape.
            def during():
                j.counters[1].hw.value.return_value+=1
                j.request_checkpoint(object())
            j.flash.nvs.on_commit=during
            j.counters[0].hw.value.return_value+=1
            expected[0]+=1
            expected[1]+=1
            clock[0]+=250
            j.request_checkpoint(object()); j.service(clock[0])
            j.flash.nvs.on_commit=None
            clock[0]+=250
            j.request_checkpoint(object()); j.service(clock[0])
            assert j.saved==tuple(expected)
            assert not j.diagnostics()["nonvolatile_pending"]
            # Sauvegarde compatible avant OTA; fichier mis à jour hors routine.
            assert j.flash_tick(clock[0],force=True,compatibility=True)
            assert store.FlashBackup(prefix).record==j.flash.record
            # Une clé corrompue ne détruit pas la seconde.
            bad=j.flash.nvs.durable.copy()
            bad["idx%d"%j.flash.slot]=b"bad"
            j=attach(Memory(),FakeNVS(bad),store.FlashBackup(prefix))
            assert j.saved==tuple(expected)
            # NVS absente au démarrage: mode dégradé visible, sans faux zéro.
            with patch.dict(sys.modules,{"esp32":Mock(NVS=Mock(side_effect=OSError(0x110d)))}):
                fallback=store.nvs_rtc(Memory(),store.FlashBackup(prefix))
            assert fallback.storage_warning and fallback.flash.mode=="flash"
            assert fallback.saved==tuple(expected)
    print("OK - 1000 impulsions NVS, 10000 contrôles sans écriture, migration, coupure, commit et rattrapage")

if __name__=="__main__":
    main()
