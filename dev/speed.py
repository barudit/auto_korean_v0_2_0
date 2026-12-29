"""Offline end-to-end service benchmark, isolated DB, no Steam or UI."""
import sys, json, time, tempfile, statistics, math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from bridge import ArgosBackend,TranslationService,VERSION
from runtime_paths import RUNTIME
from continual_learning import LearnedDraftBackend
samples=['A silver lantern','A thorny branch','A tiny flower pot','This fire is about to go out!','I should find shelter before nightfall.','What a curious little creature!','冬日花园','月光宝石','远古的魔法书','天黑了，我们得生火。','这个东西不能吃。','我需要更多的树枝。','小さな花','夜の森','古い帽子','もうすぐ雨が降りそうだ。','これは食べられない。','早く家に帰ろう。']
def stats(t):
    return dict(n=len(t),median_ms=round(statistics.median(t),3),p95_ms=round(sorted(t)[math.ceil(len(t)*.95)-1],3))
def run():
    start=time.perf_counter()
    backend=LearnedDraftBackend(ArgosBackend())
    out={'version':VERSION,'init_s':time.perf_counter()-start,'rows':[]}
    with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
        s=TranslationService(backend,Path(d)/'test.sqlite',{},show_drafts=True,force_korean=True)
        try:
            times=[]
            for i,src in enumerate(samples):
                ctx=('STRINGS.NAMES.' if i%6<3 else 'DIALOGUE.WILSON.')+'BENCH.'+str(i)
                start=time.perf_counter()
                s.lookup(src,ctx,True);s.work.join()
                result=s.lookup(src,ctx,True)
                ms=(time.perf_counter()-start)*1000
                times.append(ms)
                out['rows'].append([src,result.get('text'),round(ms,2),result.get('state'),result.get('needs_review',False)])
            out['cold_inclusive']=stats(times)
            out['warm']=stats([x for i,x in enumerate(times) if i%6])
            times=[]
            for j in range(10):
                for i,src in enumerate(samples):
                    start=time.perf_counter();s.lookup(src,('STRINGS.NAMES.' if i%6<3 else 'DIALOGUE.WILSON.')+'BENCH.'+str(i),True)
                    times.append((time.perf_counter()-start)*1000)
            out['cache']=stats(times)
            out['ready']=sum(r[3]=='ready' for r in out['rows'])
            out['errors']=s.stats['errors']
        finally:s.close()
    print(json.dumps(out,ensure_ascii=False))
    (RUNTIME/('speed-'+VERSION+'.json')).write_text(json.dumps(out,ensure_ascii=False,indent=2),'utf8')
if __name__=='__main__':run()
