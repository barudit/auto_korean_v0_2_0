from pathlib import Path
import sys,json,hashlib,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from compound_names import CompoundNames,key
from game_catalog import Catalog
from runtime_paths import RUNTIME,BUNDLE
from versioning import VERSION
from context_patterns import suggest
from translation_memory import Memory,fingerprint
import tempfile
seed=sys.argv[1]
names=[r for r in map(json.loads,(BUNDLE/'companion/reviewed_memory.jsonl').open(encoding='utf8')) if r['context'].startswith(('STRINGS.NAMES.','STRINGS.SKIN_NAMES.'))]
out=[]
seen=set()
for fold in range(5):
    test=[r for r in names if int(fingerprint(seed+key(r['source']))[:8],16)%5==fold]
    targets={key(r['target']) for r in test}
    sources={key(r['source']) for r in test}
    train=[r for r in names if key(r['source']) not in sources and key(r['target']) not in targets]
    c=Catalog()
    for r in train:c.add(r['context'],r['source'],r['target'])
    c.finish()
    model=CompoundNames((r['source'],r['target']) for r in train)
    for r in test:
        s,t,ctx=r['source'],r['target'],r['context']
        if c.lookup(ctx,s):continue
        start=time.perf_counter()
        result=model.predict(ctx,s)
        ms=(time.perf_counter()-start)*1000
        if result and (key(s),t) not in seen:
            seen.add((key(s),t))
            out.append([s,t,result,ms,ctx,fold])
print(len(names),len(out),sum(t==p for s,t,p,*_ in out),flush=True)
for s,t,p,*_ in out:
    if t!=p:print(s,t,p)
if len(sys.argv)<3:sys.exit()
from bridge import ArgosBackend
from local_model import chrf
base=ArgosBackend()
with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
    for fold in range(5):
        m=Memory(Path(d)/('trial%d.db'%fold))
        test=[r for r in names if int(fingerprint(seed+key(r['source']))[:8],16)%5==fold]
        targets={key(r['target']) for r in test}
        sources={key(r['source']) for r in test}
        for r in names:
            if key(r['source']) not in sources and key(r['target']) not in targets:
                m.put(r['context'],r['source'],r['target'],r['lang'],'approved','trial',commit=False)
        m.db.commit()
        for row in out:
            s,t,p,ms,ctx,f=row[:6]
            if f!=fold:continue
            start=time.perf_counter()
            from bridge import source_language
            prev=suggest(m,ctx,s) or base(source_language(s),s) or ''
            row.extend([prev,(time.perf_counter()-start)*1000,chrf(prev,t),chrf(p,t)])
        m.close()
import statistics
summary=dict(total=len(names),added=len(out),exact=sum(x[1]==x[2] for x in out),old_exact=sum(x[1]==x[6] for x in out),better=sum(x[-1]>x[-2] for x in out),worse=sum(x[-1]<x[-2] for x in out),old_chrf=statistics.mean(x[-2] for x in out),new_chrf=statistics.mean(x[-1] for x in out),old_ms=statistics.median(x[7] for x in out),new_ms=statistics.median(x[3] for x in out))
print(summary)
(RUNTIME/('compound-'+VERSION+'-'+seed+'.json')).write_text(json.dumps(dict(summary=summary,rows=out),ensure_ascii=False,indent=2),'utf8')
