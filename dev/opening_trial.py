from cross_speech import corpus,group,RUNTIME
from speech_openings import Openings,improve,split
from game_catalog import family,Catalog
from bridge import ArgosBackend,source_language
from local_model import chrf

import hashlib,json,random
rows=list(corpus())
test=[];train=[];seen=set()
for c,e,j,z,t in rows:
    if int(hashlib.sha256(group(t).encode()).hexdigest(),16)%4==0:
        test.append((c,e,j,z,t));seen.update(group(s) for s in (e,j,z))
    else:train.append((c,e,j,z,t))
model=Catalog()
for c,e,j,z,t in train:
    for s in (e,j,z):
        if group(s) not in seen:model.add(c,s,t)
model.finish()
pairs=[]
for c,e,j,z,t in test:
    for s,lang in ((e,'en'),(j,'ja'),(z,'zh')):
        a=split(s)
        if a and source_language(s)==lang and (family(c),*a[:2]) in model.openings.words:pairs.append((c,s,lang,t))
random.Random(12017).shuffle(pairs)
print(len(pairs),len(model.openings.words),flush=True)
base=ArgosBackend()
data=[]
for c,s,l,t in pairs:
    original=base(l,s)
    if not original:continue
    new=improve(c,s,original,None,model)
    data.append([c,s,l,t,original,new,chrf(original,t),chrf(new,t)])
    if original!=new and (not split(original) or split(original)[2]!=split(new)[2]):print(s,t,original,'->',new,flush=True)
changed=[r for r in data if r[4]!=r[5]]
stats=dict(eligible=len(pairs),no_output=len(pairs)-len(data),total=len(data),changed=len(changed),better=sum(r[-1]>r[-2] for r in data),worse=sum(r[-1]<r[-2] for r in data),before=sum(r[-2] for r in data)/len(data),after=sum(r[-1] for r in data)/len(data))
print(stats)
(RUNTIME/'opening-test.json').write_text(json.dumps(dict(stats=stats,data=data),ensure_ascii=False),'utf8')
