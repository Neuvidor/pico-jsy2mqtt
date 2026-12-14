import os,sys
sys.path.insert(0,os.path.abspath('source'))
import meters
rows=meters.defaults()
def change(weight,enabled=True):
    return meters.edit(rows,dict(index=0,before=rows[0],row=dict(rows[0],weight=weight,enabled=enabled)))
for w in ('0','0.000','-1','1.0001','10000','0.0001','10000.000','1e3',''):
    try:change(w)
    except ValueError:continue
    raise AssertionError(w)
assert change('0',False)[0]['weight']=='0.000'
raw={'pulse/1/count':12345}
for w,result in [('0.25','3086.250'),('0.001','12.345'),('9999.999','123449987.655')]:
    assert meters.apply(raw,change(w))['pulse/1/total']==result
    assert raw=={'pulse/1/count':12345}
rows[0]['weight']='0.000123'
assert meters.validate(rows)==rows
assert meters.edit(rows,dict(index=0,before=rows[0],row=dict(rows[0],name='Test')))[0]['weight']=='0.000123'
print('OK')
