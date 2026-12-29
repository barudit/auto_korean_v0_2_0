from cross_speech import partition,location,RUNTIME
from parallel_speech import improve,load_models
from game_catalog import Catalog
import tempfile
from alignment import Alignment,select
from voice import Voice
from refinement import penalty,choose
from local_model import chrf
import sys,json,time
seed=int(sys.argv[1]);start=time.perf_counter()
parallel,train,test=partition(seed)
old=Alignment(train);voice=Voice(train)
print('rows',len(parallel),len(train),len(old.weights),flush=True)
catalog=Catalog()
for c,e,j,z,t in parallel:
    catalog.add(c,j,t);catalog.add(c,z,t)
catalog.finish()
with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
    shared,state=load_models(catalog,d)
    cached,state2=load_models(catalog,d)
    assert state=='learned' and state2=='cached'
    assert all(shared[k].weights==cached[k].weights for k in shared)
print('signals',[(lang,len(v.weights)) for lang,v in shared.items()],time.perf_counter()-start,flush=True)
predictions=json.loads(location(seed).read_text('utf8'))
assert {(row[0],row[1],row[2]) for row in predictions}=={(c,s,t) for c,e,j,z,t in test for s in [e,j,z]}
report={}
for lang in ['en','ja','zh']:
    rows=[]
    for ctx,src,ref,l,original,alts in predictions:
        if l!=lang:continue
        before=choose(src,ctx,original,[original]+alts) if penalty(src,original,ctx)>10 else original
        first=select(old,voice,ctx,src,before,alts)
        second=improve(shared.get(lang),voice,ctx,src,first,alts) if lang=='ja' else first
        v1=voice.polish(ctx,src,first);v2=voice.polish(ctx,src,second)
        rows.append([src,ref,original,v1,v2]+[round(chrf(t,ref),3) for t in [original,v1,v2]])
    stats=dict(n=len(rows),means=[sum(r[i] for r in rows)/len(rows) for i in (5,6,7)],changed=sum(r[3]!=r[4] for r in rows),better=sum(r[6]<r[7] for r in rows),worse=sum(r[6]>r[7] for r in rows))
    print(lang,stats,flush=True)
    report[lang]=dict(stats,rows=rows)
(RUNTIME/f'cross-release-{seed}.json').write_text(json.dumps(report,ensure_ascii=False),'utf8')
