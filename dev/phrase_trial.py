"""Test untouched source groups. No examples are written back to translation memory."""
from pathlib import Path
import sys,json,hashlib,random,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME,BUNDLE
from phrase_learner import PhraseLearner,owner
from local_model import chrf,language
from bridge import ArgosBackend
from versioning import VERSION
def held(s):return int(hashlib.sha256(s.encode()).hexdigest()[:8],16)%10==0
data=[json.loads(line) for line in (BUNDLE/'companion/reviewed_memory.jsonl').open(encoding='utf8')]
train=[(x['context'],x['source'],x['target']) for x in data if not held(x['source'])]
test=[x for x in data if held(x['source']) and owner(x['context'])]
random.Random(941).shuffle(test)
t=time.perf_counter()
model=PhraseLearner(train)
build=time.perf_counter()-t
hits={}
for x in test:
 s=x['source'];value=model.predict(x['context'],s)
 if value:hits.setdefault(s,(value,x))
print('build',build,'train',len(train),'labels',len(model.labels),'test',len(test),'hit',len(hits),flush=True)
base=ArgosBackend()
results=[]
for s,(value,x) in list(hits.items())[:80]:
 ref=x['target'];raw=base(language(s),s) or ''
 results.append([s,ref,raw,value,round(chrf(raw,ref),2),round(chrf(value,ref),2)])
out=dict(version=VERSION,train=len(train),test=len(test),hit_sources=len(hits),tested=len(results),build_seconds=build,
 mean_base=sum(r[-2] for r in results)/max(len(results),1),mean_adapted=sum(r[-1] for r in results)/max(len(results),1),
 improved=sum(r[-1]>r[-2] for r in results),worse=sum(r[-1]<r[-2] for r in results))
print(out,flush=True)
out['rows']=results
(RUNTIME/('phrases-'+VERSION+'.json')).write_text(json.dumps(out,ensure_ascii=False,indent=2),'utf8')
