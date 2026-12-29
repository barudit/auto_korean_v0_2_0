from cross_speech import corpus,location,group,BUNDLE,RUNTIME
import sys,json,random,time,torch,re
from bilingual_score import fit
from local_model import chrf
from refinement import choose,penalty
from display_pipeline import display_valid
from parallel_speech import person
torch.set_num_threads(2)
start=time.monotonic()
tests={str(seed):json.loads(location(seed).read_text('utf8')) for seed in [71849,135899,584921,811634]}
reserved=set();contexts=set()
for rows in tests.values():
    for c,s,t,*_ in rows:reserved.update((group(s),group(t)));contexts.add(c)
pairs=set()
for c,e,j,z,t in corpus():
    if c not in contexts and not reserved.intersection(map(group,(e,j,z,t))):
        pairs.update((s,t) for s in (e,j,z))
for r in map(json.loads,(BUNDLE/'companion/reviewed_memory.jsonl').open(encoding='utf8')):
    c,s,t=r['context'],r['source'],r['target']
    if c.startswith('STRINGS.CHARACTERS.') and c not in contexts and not reserved.intersection(map(group,(s,t))):pairs.add((s,t))
pairs=sorted((s,t) for s,t in pairs if len(s)<110 and len(t)<100)
print('pairs',len(pairs),round(time.monotonic()-start,2),flush=True)
from bilingual_score import partition,retrieval,audit,low_agreement
train,groups=partition(pairs)
model,history=fit(train)
print('retrieval',[(k,retrieval(model,v),len(v))for k,v in groups.items()],history,flush=True)
print(audit(model,groups))
report={}
for seed,rows in tests.items():
    pairs=[(r[1],r[2]) for r in rows]
    bad=[(s,pairs[i-1][1])for i,(s,t)in enumerate(pairs)]
    report[seed]=dict(n=len(rows),reviewed_flagged=sum(low_agreement(model,pairs)),mismatches_flagged=sum(low_agreement(model,bad)))
print(report)
(RUNTIME/'bilingual-filter.json').write_text(json.dumps(report,indent=2),'utf8')
