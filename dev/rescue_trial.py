from cross_speech import corpus,group,RUNTIME
from speech_openings import improve,split
from speech_rescue import rescue,unusable
from game_catalog import Catalog,family
from bridge import ArgosBackend,source_language
from local_model import chrf
from versioning import VERSION
import hashlib,json
import sys
if '--replay' in sys.argv:
    previous=json.loads((RUNTIME/('rescue-'+VERSION+'.json')).read_text('utf8'))
    base=None
else:
    base=ArgosBackend()
rows=list(corpus())
def evaluate(fold):
    test=[];train=[];seen=set()
    for c,e,j,z,t in rows:
        if int(hashlib.sha256(group(t).encode()).hexdigest(),16)%4==fold:
            test.append((c,e,j,z,t));seen.update(group(s) for s in (e,j,z))
        else:train.append((c,e,j,z,t))
    model=Catalog()
    for c,e,j,z,t in train:
        for s in (e,j,z):
            if group(s) not in seen:model.add(c,s,t)
    model.finish()
    data=[]
    for c,e,j,z,t in test:
        for s,l in ((e,'en'),(j,'ja'),(z,'zh')):
            a=split(s)
            if not (a and (family(c),*a[:2]) in model.openings.words and source_language(s)==l):continue
            if base is None:
                record=previous[fold]['data'][len(data)]
                assert record[:4]==[c,s,l,t]
                old=original=record[4]
            else:
                original=base(l,s)
                old=improve(c,s,original,None,model)
            result=rescue(c,s,None,model) if unusable(s,original) else None
            new=improve(c,s,result,None,model) if result else old
            if new!=old:print(fold,s,t,'|',old,'->',new,flush=True)
            data.append([c,s,l,t,old,new,chrf(old or '',t) if old else 0,chrf(new or '',t) if new else 0])
    stats=dict(eligible=len(data),empty_before=sum(not r[4] for r in data),empty_after=sum(not r[5] for r in data),changed=sum(r[4]!=r[5] for r in data),better=sum(r[-1]>r[-2] for r in data),worse=sum(r[-1]<r[-2] for r in data),before=sum(r[-2] for r in data)/len(data),after=sum(r[-1] for r in data)/len(data))
    print(stats,flush=True)
    return dict(stats=stats,data=data)
results=[evaluate(fold) for fold in range(4)]
(RUNTIME/('rescue-'+VERSION+'.json')).write_text(json.dumps(results,ensure_ascii=False),'utf8')
