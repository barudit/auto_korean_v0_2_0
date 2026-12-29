"""Test new CJK name composition after withholding whole source and Korean target groups."""
from pathlib import Path
import sys,zipfile,json,hashlib,re,time,statistics
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME
from game_catalog import ROOT,ARCHIVE,KOREAN,parse,Catalog
from compound_names import key,CompoundNames
from bridge import source_language
from display_pipeline import display_valid
from versioning import VERSION
def corpus():
    with zipfile.ZipFile(ROOT/ARCHIVE) as z:
        def table(name):
            return {c:(e,t) for c,e,t in parse(z.read('scripts/languages/'+name+'.po').decode('utf-8-sig')) if c.startswith(('STRINGS.NAMES.','STRINGS.SKIN_NAMES.'))}
        ko=table('korean')
        if (ROOT/KOREAN).exists():
            for c,e,t in parse((ROOT/KOREAN).read_text('utf-8-sig')):
                if c in ko and ko[c][0]==e and display_valid(e,t):ko[c]=(e,t)
        for name in ['chinese_s','chinese_t','japanese']:
            for c,(e,s) in table(name).items():
                if c in ko and ko[c][0]==e and re.search('[一-鿿ぁ-ヿ]',s) and display_valid(s,ko[c][1]):
                    yield name,c,s,ko[c][1]
def norm(s):return re.sub(r'\W','',key(s))
seed=sys.argv[1]
rows=list(corpus())
print(Counter(x[0] for x in rows),flush=True)
out=[];seen=set()
for fold in range(5):
    test=[x for x in rows if int(hashlib.sha256((seed+norm(x[3])).encode()).hexdigest()[:8],16)%5==fold]
    sources={norm(x[2]) for x in test}
    targets={norm(x[3]) for x in test}
    contexts={x[1] for x in test}
    c=Catalog()
    for lang,ctx,s,t in rows:
        if norm(s) not in sources and norm(t) not in targets and ctx not in contexts:c.add(ctx,s,t)
    c.finish()
    for lang,ctx,s,t in test:
        if (lang,s,t) in seen or c.lookup(ctx,s):continue
        seen.add((lang,s,t))
        start=time.perf_counter()
        p=c.compose_name(ctx,s)
        ms=(time.perf_counter()-start)*1000
        if p and source_language(s):out.append([lang,s,t,p,ms,ctx])
for lang in sorted(set(r[0] for r in rows)):
    samples=[r for r in out if r[0]==lang]
    print(lang,len(samples),sum(r[2]==r[3] for r in samples),flush=True)
    for r in [r for r in samples if r[2]!=r[3]][:6]:print(r[1:4])
    print([r[1:3] for r in samples if r[2]==r[3]][:4])

if 'run' not in sys.argv:sys.exit()
from bridge import ArgosBackend
from local_model import chrf
from context_patterns import suggest
from translation_memory import Memory
import tempfile
base=ArgosBackend()
with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
    memory=Memory(Path(d)/'empty.db')
    try:
        for row in out:
            lang,s,t,p,ms,ctx=row
            start=time.perf_counter()
            old=suggest(memory,ctx,s) or base(source_language(s),s) or ''
            row.extend([old,(time.perf_counter()-start)*1000,chrf(old,t),chrf(p,t)])
    finally:memory.close()
stats={}
for lang in sorted(set(r[0] for r in rows)):
    sample=[r for r in out if r[0]==lang]
    metrics=dict(total=sum(r[0]==lang for r in rows),matches=len(sample),exact=sum(x[2]==x[3] for x in sample),old_exact=sum(x[2]==x[6] for x in sample),better=sum(x[-1]>x[-2] for x in sample),worse=sum(x[-1]<x[-2] for x in sample),old_chrf=statistics.mean(x[-2] for x in sample),new_chrf=statistics.mean(x[-1] for x in sample),old_ms=statistics.median(x[7] for x in sample),new_ms=statistics.median(x[4] for x in sample),items=sum(r[5].startswith('STRINGS.NAMES.') for r in sample),item_exact=sum(r[5].startswith('STRINGS.NAMES.') and r[2]==r[3] for r in sample))
    print(lang,metrics,flush=True)
    stats[lang]=metrics
(RUNTIME/('asian-names-'+VERSION+'-'+seed+'.json')).write_text(json.dumps(dict(summary=stats,rows=out),ensure_ascii=False,indent=2),'utf8')
