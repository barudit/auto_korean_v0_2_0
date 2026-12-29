from cross_speech import partition,location,RUNTIME,BUNDLE,group
from speech_names import SpeechNames
from voice import Voice
from local_model import chrf
from versioning import VERSION
import sys,json,time,re
seed=int(sys.argv[1])
_,train,test=partition(seed)
held={group(s) for r in test for s in r[1:]}
for line in (BUNDLE/'companion/reviewed_memory.jsonl').open(encoding='utf8'):
    r=json.loads(line)
    if r['context'].startswith(('STRINGS.NAMES.','STRINGS.CHARACTER_NAMES.')) and group(r['source']) not in held and group(r['target']) not in held:train.append((r['context'],r['source'],r['target']))
start=time.perf_counter()
model=SpeechNames(train)
print(len(model.labels),len(model.trusted),time.perf_counter()-start,[(k,model.labels.get(k)) for k in ['turkey','kelp','anchor','wolfgang','axe']])
voice=Voice(train)
inputs=json.loads(location(seed).read_text('utf8'))
assert {(r[0],r[1],r[2]) for r in inputs}=={(c,s,t) for c,e,j,z,t in test for s in [e,j,z]}
data=[]
for ctx,s,t,lang,original,options in inputs:
    old=voice.polish(ctx,s,original)
    new=voice.polish(ctx,s,model.restore(ctx,s,original))
    if old!=new:data.append([lang,s,t,old,new,chrf(old,t),chrf(new,t),ctx])
for r in data:print(r[0],r[3][:35],'->',r[4][:35],round(r[6]-r[5],2))
stats=dict(n=len(inputs),changed=len(data),better=sum(r[6]>r[5] for r in data),worse=sum(r[6]<r[5] for r in data),mean_diff=sum(r[6]-r[5] for r in data)/len(inputs))
print(stats)
(RUNTIME/('noun-trial-'+VERSION+'-'+str(seed)+'.json')).write_text(json.dumps(dict(summary=stats,rows=data),ensure_ascii=False),'utf8')