"""Independent, reproducible grouped comparison. Never uses the live cache or model."""
import sys,time,random,json,hashlib,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME,BUNDLE
from bridge import TranslationService,ArgosBackend,source_language,LocalServer
from continual_learning import LearnedDraftBackend
from local_model import chrf
from translation_memory import fingerprint
from versioning import VERSION
from speed import stats
import threading,urllib.request
from dashboard import render
seed=int(sys.argv[1]) if len(sys.argv)>1 else 491717
rng=random.Random(seed)
with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
    base=ArgosBackend()
    service=TranslationService(LearnedDraftBackend(base),Path(d)/'cache.db',{},show_drafts=True,force_korean=True)
    groups={'en':[],'zh':[],'ja':[]}
    rows=[]
    for line in (BUNDLE/'companion/reviewed_memory.jsonl').open(encoding='utf8'):
        r=json.loads(line);src=r['source']
        if int(fingerprint(src)[:8],16)%10==0:
            if 3<=len(src)<=96 and source_language(src)==r['lang'] and r['lang'] in groups:groups[r['lang']].append(r)
        else:rows.append((r['context'],src,fingerprint(src),r['target'],'approved',r['provenance'],r['lang']))
    service.memory.db.executemany('INSERT OR IGNORE INTO memory VALUES(?,?,?,?,?,?,?)',rows);service.memory.db.commit()
    service.relearn()
    print('heldout groups',list(map(len,groups.values())),len(service.phrases.labels),flush=True)
    sample=[]
    for lang,items in groups.items():
        rng.shuffle(items)
        sample+=list({r['source']:r for r in items}.values())[:40]
    rng.shuffle(sample)
    raw={}
    for r in sample:raw[r['source']]=base(r['lang'],r['source']) or ''
    # Fresh wrapper to clear Argos paragraph caches between arms.
    def clear(route):
        if hasattr(route,'cache'):route.cache.clear()
        if hasattr(route,'t1'):clear(route.t1);clear(route.t2)
    for route in base.routes.values():clear(route)
    outputs=[];first=[]
    for r in sample:
        s=r['source'];c=r['context'];ref=r['target'];start=time.perf_counter()
        result=service.lookup(s,c,True)
        while result.get('state')=='pending' and time.perf_counter()-start<3:
            time.sleep(.005);result=service.lookup(s,c,True)
        first.append((time.perf_counter()-start)*1000)
        service.work.join()
        result=service.lookup(s,c,True)
        value=result.get('text','') if result.get('state')=='ready' else ''
        outputs.append([s,ref,raw[s],value,round(chrf(raw[s],ref),2),round(chrf(value,ref),2),c])
    report=dict(version=VERSION,n=len(outputs),first=stats(first),empty=sum(not r[3] for r in outputs),
        baseline=sum(r[4] for r in outputs)/len(outputs),candidate=sum(r[5] for r in outputs)/len(outputs),
        improved=sum(r[5]>r[4] for r in outputs),worse=sum(r[5]<r[4] for r in outputs),counts=service.stats)
    print(report,flush=True)
    with LocalServer(('127.0.0.1',0),service) as server:
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with urllib.request.urlopen('http://127.0.0.1:%d/v1/status'%server.server_port,timeout=3) as response:
                print(render(json.load(response)))
        finally:server.shutdown();thread.join()
    service.close()
    report['rows']=outputs
    (RUNTIME/('general-'+VERSION+'-'+str(seed)+'.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf8')
