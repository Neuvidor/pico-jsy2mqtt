"""Précision, migration, correction manuelle, synchronisation et redémarrage."""
import json,os,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path.cwd()/'source'))
import meters as m

def reject(fn):
    try:fn()
    except ValueError:return
    raise AssertionError('valeur acceptée')
def values(row,n):
    return m.apply({'pulse/1/count':n},[row])
def value(row,n):
    return values(row,n)['pulse/1/total']
rows=m.defaults()
r=dict(rows[0],input_unit='L',unit='m³',weight='1.000')
assert value(r,226)=='0.226'
m.correct(r,226+1964,'1245.678')
assert r['offset']=='1243.488'
assert value(r,2190)=='1245.678' and value(r,2191)=='1245.679'
m.correct(r,2190,'1245.678')
assert r['offset']=='1243.488'
m.correct(r,2190,'1.000')
assert r['offset']=='-1.190' and value(r,2190)=='1.000'
reject(lambda:m.correct(r,1189))
reject(lambda:m.correct(r,None,'123'))
reject(lambda:m.correct(r,2190,'-1'))
reject(lambda:m.correct(r,2190,'1.0001'))
reject(lambda:m.correct(dict(r,enabled=False),2190,'1'))
reject(lambda:m.rate(dict(r,input_unit='Wh')))
reject(lambda:m.number('0.0001',True))
assert m.number('-999999999.999',True)==-m.LIMIT
r.update(weight='0.250',offset='12.350')
for i,result in enumerate(['12.350','12.35025','12.3505','12.35075','12.351']):
    assert value(r,i)==result
m.correct(r,3,'12.350')
assert r['offset']=='12.34925'
assert value(r,3)=='12.350' and value(r,4)=='12.35025'
assert values(r,3)['pulse/1/raw_total']=='0.00075'
assert value(dict(r,weight='0.001',offset='0.000'),1)=='0.000001'
assert value(dict(r,unit='kWh',input_unit='Wh',offset='0.000'),1)=='0.00025'
assert value(dict(r,unit='Wh',input_unit='kWh',offset='0.000'),1)=='250.000'
assert value(dict(r,unit='L',input_unit='m³',offset='0.000'),1)=='250.000'
assert value(dict(r,unit='kg',input_unit='kg',offset='0.000'),1)=='0.250'
assert value(dict(r,offset='0.000'),10000000000000001)=='2500000000000.00025'
cwd=Path.cwd()
with tempfile.TemporaryDirectory() as tmp:
    os.chdir(tmp)
    old=[{k:v for k,v in a.items() if k in m.KEYS} for a in rows]
    old[0].update(weight='0.00025',unit='m³')
    Path('meters.json').write_text(json.dumps(old))
    migrated=m.load()
    assert migrated[0]['input_unit']=='m³' and value(migrated[0],1)=='0.00025'
    migrated[0]=r
    m.save(migrated)
    for _ in range(3):assert value(m.load()[0],4)=='12.35025'
    assert json.load(open('meters.json'))==old
    os.chdir(cwd)
print('OK conversions, 1964 impulsions, offset signé, migration, précision et relecture')
