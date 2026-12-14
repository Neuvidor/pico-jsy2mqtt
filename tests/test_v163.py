"""Index locaux, Flash alternée, reprise MQTT coopérative et coupures."""
import os, sys, tempfile, time, runpy, struct
from unittest.mock import Mock, patch
sys.path.insert(0,"source")
import index_store as store
import restore
import ota
import meters
from test_restore import Memory, boot, reader, ACK, frame, revision
from test_commission import probe, pong

def local(memory, prefix):
    j=store.local_rtc(memory, store.FlashBackup(prefix))
    with patch.dict(sys.modules, {"machine":Mock()}):
        j.attach(boot(Memory()).counters)
    return j

def inc(j,i,n):
    j.counters[i].hw.value.return_value += n
    j.checkpoint()

def check_local(j,i,n):
    assert j.local_mask & (1<<i)
    assert j.counters[i].count()==n

with tempfile.TemporaryDirectory() as tmp, patch.object(time,"ticks_diff",lambda a,b:a-b,create=True):
    store.MARKER=os.path.join(tmp,"marker")
    prefix=os.path.join(tmp,"pulse-index")
    # Mise en service, puis coupure RTC.
    j=local(Memory(),prefix)
    j.restore((195,None,None,None))
    assert j.flash_pending and j.publish_mask==0
    assert j.flash_tick(0) and j.publish_mask==1 and j.flash_writes==2
    assert j.flash_tick(1000) and j.flash_writes==2
    j=local(Memory(),prefix)
    assert j.local_source=="flash" and j.checked==0
    check_local(j,0,195)
    inc(j,0,3)
    check_local(j,0,198)
    assert j.publish_mask==0 and j.diagnostics()["pending"][0]==3
    assert j.flash_tick(0)
    inc(j,0,1)
    assert j.flash_tick(299999) and j.flash_writes==1
    assert j.flash_tick(300000) and j.flash_writes==2
    # Une copie Flash avant rapprochement contient base 195 et delta 4.
    j.restore((199,None,None,None))
    check_local(j,0,203)
    assert j.flash_pending and j.publish_mask==0
    # Coupure avant Flash: aucune publication possible; reprendre 199+4 une fois.
    j=local(Memory(),prefix)
    check_local(j,0,199)
    j.restore((199,None,None,None))
    check_local(j,0,203)
    # Panne de Flash : empêcher publication, puis reprise.
    with patch.object(j.flash,"write",side_effect=OSError("flash")):
        assert not j.flash_tick(0) and j.publish_mask==0
    assert not j.flash_tick(4999)
    assert j.flash_tick(5000) and j.publish_mask==1
    # La seconde copie ne doit plus contenir le delta 4 après publication.
    flash=store.FlashBackup(prefix)
    for i in range(2):
        with open(flash.path(i),"rb") as f: assert f.read()==flash.record
    with open(flash.path(flash.slot),"wb") as f: f.write(b"torn")
    # Coupure après publication 203 + corruption d'une copie : ne pas réadditionner le delta 4.
    j=local(Memory(),prefix)
    j.restore((203,None,None,None))
    assert j.flash_tick(0) and j.saved[0]==203
    # Journal RTC plus récent que Flash.
    inc(j,0,2)
    j=local(j.backend,prefix)
    assert j.local_source=="rtc" and j.saved[0]==205
    assert j.flash_tick(0)
    j.restore((203,None,None,None))
    assert j.flash_tick(1) and j.saved[0]==205
    # Corruption de la copie la plus récente: conserver l'autre valide.
    flash=store.FlashBackup(prefix)
    old=flash.path(1-flash.slot)
    with open(old,"rb") as f: previous=f.read()
    with open(flash.path(flash.slot),"wb") as f: f.write(b"torn")
    flash=store.FlashBackup(prefix)
    assert flash.damaged and flash.record==previous
    j=local(Memory(),prefix)
    assert j.local_mask==1 and j.saved[0]>=203
    # Si les deux copies et RTC manquent, ne jamais afficher zéro absolu.
    unknown=local(Memory(),os.path.join(tmp,"unknown"))
    inc(unknown,0,7)
    assert unknown.local_mask==0 and unknown.saved[0]==7
    assert unknown.flash_tick(0)
    unknown=local(Memory(),os.path.join(tmp,"unknown"))
    assert unknown.local_mask==0 and unknown.saved[0]==7
    # OTA autorisée avec une base locale intacte, publication retenue.
    j=local(Memory(),prefix)
    rows=meters.defaults()
    for row in rows[1:]: row["enabled"]=False
    assert j.checked==0 and ota.ready_for(True,j,rows)
    assert not ota.ready_for(False,j,rows)
    # Couper le broker ne change pas l'index local.
    inc(j,0,4)
    assert j.counters[0].count()==j.saved[0] and j.publish_mask==0
    # Vérifier le véritable snapshot Web et MQTT, sur le même journal.
    with patch.dict(sys.modules,{"machine":Mock(),"network":Mock(),"umqtt.simple":Mock(),"ustruct":struct}):
        app=runpy.run_path("source/app.py")
    raw={}
    app["snapshot_counters"](raw,j.counters,j,local=True)
    assert raw["pulse/1/count"]==j.saved[0]
    assert "pulse/2/count" not in raw
    raw={}
    app["snapshot_counters"](raw,j.counters,j)
    assert raw=={}
    # Un index déjà connu reste affiché même après rejet de la lecture distante.
    j.restore((False,None,None,None))
    assert j.local_mask==1 and j.publish_mask==0

    # Session coopérative: une trame maximum par appel, sans attendre sur socket vide.
    j=local(Memory(),os.path.join(tmp,"coop"))
    client=reader(ACK+frame(1,199)+revision(1,199)+probe+pong)
    poller=Mock()
    poller.poll.return_value=[]
    with patch("select.poll",return_value=poller):
        recovery=restore.Recovery(client,"JSY-MK-194G",j,"1.6.6")
        assert not recovery.step() and client.sock.read.call_count==0
        poller.poll.return_value=[(1,1)]
        for n in range(20):
            before=client.sock.read.call_count
            if recovery.step(): break
            assert client.sock.read.call_count-before<=4
        else: raise AssertionError("Lecture non terminée")
    assert j.saved[0]==199 and j.checked==1 and j.flash_pending
    client.sock.close.assert_called_once()
    assert j.flash_tick(0) and j.publish_mask==1

    # Le topic version ne répond pas: une paire validée suffit pour sa voie.
    j=local(Memory(),os.path.join(tmp,"partial"))
    client=reader(ACK+frame(1,210)+revision(1,211))
    with patch("select.poll",return_value=poller):
        recovery=restore.Recovery(client,"JSY-MK-194G",j,"1.6.6")
        for _ in range(20):
            if recovery.step(): break
        else: raise AssertionError("Lecture non terminée")
    assert j.checked==1 and j.saved[0]==211 and j.absent==0
    assert j.flash_tick(0) and j.publish_mask==1
    # Un raw_count isolé ne permet pas de déduire une absence de revision.
    j=local(Memory(),os.path.join(tmp,"isolated"))
    with patch("select.poll",return_value=poller):
        recovery=restore.Recovery(reader(ACK+frame(1,212)),"JSY-MK-194G",j,"1.6.6")
        for _ in range(20):
            if recovery.step(): break
        else: raise AssertionError("Lecture non terminée")
    assert j.local_mask==0 and j.absent==0

print("OK - Flash 5 min, copie alternée, coupures avant/après publication, autonomie Web et scan coopératif")
