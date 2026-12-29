"""Exercise actual numeric formatting, not semantic accuracy of unknown prose."""
import sys,time,json,re,statistics,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import BUNDLE,RUNTIME,PROJECT
sys.path.insert(0,str(PROJECT/'Testing Tool/codex_lua_validation'))
from lupa import lua51,luajit21
from versioning import VERSION
from numeric_forms import NumericForms,SLOT,FORMAT
from bridge import TranslationService
rows=[(r['context'],r['source'],r['target']) for r in map(json.loads,(BUNDLE/'companion/reviewed_memory.jsonl').open(encoding='utf8'))]
model=NumericForms(rows)
results={}
for engine in [lua51,luajit21]:
    lua=engine.LuaRuntime(unpack_returned_tuples=True)
    fmt=lua.eval('string.format')
    expected=[];missed=[];wrong=[];seen=set();adjusted=0
    for ctx,s,t in rows:
        slots=FORMAT.findall(s)
        if not slots or not any(SLOT.fullmatch(x) for x in slots) or '%s' in slots:continue
        if not all(SLOT.fullmatch(x) or x=='%%' for x in slots):continue
        if not ctx.startswith(('CUSTOM_UI.','STRINGS.UI.','STRINGS.CHARACTERS.','STRINGS.ACTIONS.')):continue
        for i in [7,23]:
            def render(v):
                for x in slots:
                    if x.startswith('{'):v=v.replace(x,str(i))
                return fmt(v,*[i+k for k,x in enumerate(slots) if x.startswith('%') and x!='%%']) if '%' in v else v
            try:src=render(s);ref=render(t)
            except Exception:continue
            if (ctx,src,ref) in seen:continue
            seen.add((ctx,src,ref))
            pred=model.render(ctx,src)
            if not pred:missed.append((ctx,src,ref))
            elif pred!=ref and '마소 %.1f를 소모해' in t and pred==ref.replace('.0를 소모해','.0을 소모해'):
                adjusted+=1
            elif pred!=ref:wrong.append((ctx,src,ref,pred))
            else:expected.append((ctx,src))
    print(engine.__name__,len(seen),len(expected),len(missed),len(wrong),wrong[:2],missed[:2],flush=True)
    results[engine.__name__]=dict(n=len(seen),correct=len(expected),particle_adjusted=adjusted,declined=len(missed),wrong=len(wrong))
    assert not wrong and len(expected)>100
with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
    svc=TranslationService(lambda l,s:'기본 초벌',Path(d)/'trial.db',{},show_drafts=True,force_korean=True)
    try:
        ctx='CUSTOM_UI.123.Status'
        svc.memory.put(ctx,'Recharge: %d/%d','충전량 %d/%d','en','approved','fixture')
        svc.relearn()
        elapsed=[]
        for i in range(1000):
            start=time.perf_counter()
            r=svc.lookup('Recharge: %d/1000'%i,ctx,True)
            elapsed.append((time.perf_counter()-start)*1000)
            assert r.get('numeric_form') and r['text']=='충전량 %d/1000'%i
        results['ticks']=dict(n=len(elapsed),median_ms=statistics.median(elapsed),p95_ms=sorted(elapsed)[949],drafts=len(svc.memory.rows('draft')),queued=svc.work.qsize())
        print(results['ticks'])
    finally:svc.close()
(RUNTIME/('numeric-'+VERSION+'.json')).write_text(json.dumps(results,indent=2),'utf8')
