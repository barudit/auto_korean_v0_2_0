from cross_speech import partition,location,RUNTIME
from voice import Voice
from local_model import chrf
from versioning import VERSION
import sys,json
seed=int(sys.argv[1])
_,train,test=partition(seed)
voice=Voice(train)
inputs=json.loads(location(seed).read_text('utf8'))
assert {(r[0],r[1],r[2]) for r in inputs}=={(c,s,t) for c,e,j,z,t in test for s in [e,j,z]}
data=[]
for ctx,s,t,lang,original,options in inputs:
    old=voice.original(ctx,s,original)
    new=voice.polish(ctx,s,original)
    if old!=new:
        data.append([lang,s,t,old,new,chrf(old,t),chrf(new,t),ctx])
for r in data:print(r[7].split('.')[2],r[3],'->',r[4],round(r[6]-r[5],2))
stats=dict(n=len(inputs),changed=len(data),better=sum(r[6]>r[5] for r in data),worse=sum(r[6]<r[5] for r in data),mean_diff=sum(r[6]-r[5] for r in data)/len(inputs))
print(stats)
(RUNTIME/('voice-trial-'+VERSION+'-'+str(seed)+'.json')).write_text(json.dumps(dict(summary=stats,rows=data),ensure_ascii=False),'utf8')
