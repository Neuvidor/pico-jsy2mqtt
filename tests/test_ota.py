"""OTA 2, paquet réel et temps simulé. Exécuter depuis la racine après build."""
import os,sys,time,json,tempfile,base64,shutil
from pathlib import Path
from unittest.mock import patch,Mock
root=Path.cwd()
sys.path.insert(0,str(root/'source'))
import ota_boot as boot
from ota import Manager,CHUNK,TIMEOUT
manifest=json.loads(Path('ota-v2.json').read_text())
bundle=root/'dist'/('ota-'+manifest['version'])
data={name:(bundle/name).read_bytes() for name,_,_ in manifest['files']}
blocks=[(name,offset,b[offset:offset+CHUNK]) for name,b in data.items() for offset in range(0,len(b),CHUNK)]
total=boot.validate(manifest)
journal=Mock(checked=15,fault=False)
clock=0
time.ticks_ms=lambda:clock
time.ticks_diff=lambda a,b:a-b
class Cut(BaseException):pass
class Reset(BaseException):pass
sys.modules['machine']=Mock(soft_reset=Mock(side_effect=Reset))
def raises(exc,fn):
    try:fn()
    except exc:return
    raise AssertionError('Expected '+str(exc))
def post(op,**kw):
    return m.handle(dict(op=op,token=m.token,**kw),True,journal)
def begin(pack=manifest):
    global m
    m=Manager('1.6.15')
    return post('begin',manifest=pack)['received']
def send(block):
    name,offset,b=block
    return post('chunk',name=name,offset=offset,data=base64.b64encode(b).decode())['received']
def finish():
    post('finish');post('finish')
    assert m.received==total and m.phase=='verified'
def install():
    post('install')
    raises(Reset,lambda:m.perform(lambda:None))
def protect():
    for path in protected:assert Path(path).read_bytes()==path.encode()
def reboot():
    boot.recover();protect()
protected=['config.py','meters.json','channels-v16.json','pcnt-commissioned.flag','.ota-state']
def run():
    global m,clock
    for name in protected:Path(name).write_bytes(name.encode())
    reboot()
    assert begin()==0
    raises(ValueError,lambda:post('finish'))
    raises(ValueError,lambda:post('install'))
    raises(ValueError,lambda:send(blocks[1]))
    for pack in [dict(manifest,protocol=1),dict(manifest,version='1.6.15'),
                 dict(manifest,files=[['../a',1,'a'*64]]+manifest['files'][1:])]:
        raises(ValueError,lambda:begin(pack))
    with patch.object(os,'statvfs',return_value=(4096,0,0,1)):
        raises(OSError,begin)
    done=0
    for i,block in enumerate(blocks):
        # Reboot before every block, then lost response after the write.
        reboot();assert begin()==done
        done+=len(block[2])
        assert send(block)==done and send(block)==done
    reboot();assert begin()==total
    finish();reboot();assert begin()==total;finish()
    raises(ValueError,lambda:m.handle(dict(op='install',token=m.token),False,journal))
    raises(ValueError,lambda:m.handle(dict(op='install',token=m.token),True,Mock(checked=1,fault=False)))
    post('install');m.abort_pending('MQTT coupé');assert not m.action
    begin();finish();post('install')
    m.perform(lambda:(_ for _ in ()).throw(OSError('journal')))
    assert m.phase=='error' and boot.state()=='idle'
    begin();finish();post('install')
    raises(Cut,lambda:m.perform(lambda:(_ for _ in ()).throw(Cut())))
    reboot();assert not boot.TRIAL and not boot.ACTIVE
    # Cut just before/after each state rename.
    rename=os.rename
    for phase in ('install','trial','ready'):
        for after in (False,True):
            boot.mark('idle','');reboot()
            assert begin()==total;finish();post('install')
            def cut(a,b):
                if b!=boot.STATE:return rename(a,b)
                if after:rename(a,b)
                raise Cut()
            if phase!='install':raises(Reset,lambda:m.perform(lambda:None))
            if phase=='ready':reboot()
            with patch.object(os,'rename',side_effect=cut):
                raises(Cut,dict(install=lambda:m.perform(lambda:None),trial=reboot,ready=boot.healthy)[phase])
            reboot()
            if boot.TRIAL:reboot()
            assert boot.ACTIVE==(boot.SLOTS[0] if phase=='ready' and after else '')
    boot.mark('idle','');reboot()
    begin();finish();install();reboot()
    clock+=180001;raises(RuntimeError,boot.deadline)
    reboot();assert not boot.ACTIVE and 'Retour' in boot.HISTORY[0]
    # Damaged final file and partial page, including a cut in a block.
    folder=Path(boot.inactive())
    damaged=folder/blocks[-1][0]
    damaged.write_bytes(b'X'*len(data[blocks[-1][0]]))
    assert begin()==total-len(data[blocks[-1][0]])
    post('cancel');begin()
    send(blocks[0]);clock+=TIMEOUT
    assert m.status()['phase']=='paused' and not m.token
    assert begin()==CHUNK
    partial=folder/blocks[0][0]
    with partial.open('ab') as f:f.write(b'torn')
    reboot();assert begin()==0
    name,offset,b=blocks[0];send((name,offset,b'X'*len(b)))
    for block in blocks[1:]:
        if block[0]!=name:break
        if block[1]+len(block[2])==len(data[name]):
            raises(ValueError,lambda:send(block));break
        send(block)
    assert m.phase=='error' and begin()==0
    for block in blocks:send(block)
    finish();install();reboot()
    assert boot.TRIAL and boot.verify(boot.ACTIVE)==manifest
    boot.healthy();reboot()
    assert boot.ACTIVE==boot.SLOTS[0] and not boot.TRIAL
    # Next installation writes B only. Rollback keeps A intact.
    begin(dict(manifest,version='1.6.17'))
    for block in blocks:send(block)
    finish();install();reboot();assert boot.ACTIVE==boot.SLOTS[1]
    reboot();assert boot.ACTIVE==boot.SLOTS[0] and boot.verify(boot.ACTIVE)==manifest
    # Intervention pendant le lancement, avant que l'application ne valide.
    import gc
    path=sys.path[:]
    old=boot.ACTIVE
    boot.mark("install",old,boot.SLOTS[1])
    fake=Mock(PROJECT_VERSION="1.6.17")
    fake.main.side_effect=MemoryError("simulation")
    with patch.dict(sys.modules,{"app":fake}),patch.object(gc,'mem_free',return_value=64000,create=True):
        raises(Reset,boot.launch)
        assert sys.path[0]=="/"+boot.SLOTS[1] and fake.main.called
    sys.path[:]=path
    reboot()
    assert boot.ACTIVE==old and "MemoryError" in str(boot.HISTORY)
    # Chaque fichier du lot d'essai doit bloquer le démarrage si corrompu.
    for name in data:
        file=Path(boot.SLOTS[1])/name
        file.write_bytes(data[name][:-1])
        boot.mark("install",old,boot.SLOTS[1])
        reboot();raises(ValueError,boot.activate_cache);reboot()
        assert boot.ACTIVE==old
        file.write_bytes(data[name])
    # Corruption du lot déjà validé, repli sur la base USB.
    (Path(old)/"app.mpy").write_bytes(b"bad")
    boot.activate_cache()
    assert not boot.ACTIVE and boot.state()=="idle"
    assert len(boot.HISTORY)<=5
    print('OK',len(blocks),'blocks',total,'bytes, interruptions, duplicates, expiry, SHA, two slots')
with tempfile.TemporaryDirectory() as d:
    os.chdir(d)
    try:run()
    finally:os.chdir(root)
