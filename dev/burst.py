"""Loopback first-ready latency with a pre-existing background queue and concurrent UI.
Uses actual Argos, SQLite and approved seed. Never writes to the live store.
"""
import json,threading,tempfile,time,sys,http.client
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import BUNDLE,RUNTIME
from bridge import LocalServer,TranslationService,ArgosBackend,VERSION
from continual_learning import LearnedDraftBackend
from speed import stats
from translation_memory import fingerprint
background=['A sturdy new table','The last campfire','A pot of hot broth','A trail through the woods','Small fishing boat','Moonlit pond','Hidden treasure','Burnt grass','Footprints in the mud','Seeds in a bag','A spare coat','Warm and dry','A giant feather','Sharp wooden spear','Empty cave','A cup of milk']
sets=[
['A curious little invention','Bright green jacket','Frosted glass bottle','Sturdy iron bucket','A sparkling stone','Fine winter coat','Suspicious looking mushroom','The rising tide'],
['月下的小屋','丢失的钥匙','烤熟的鱼','神奇的果实','蓝色的雨衣','黑暗森林','奇怪的脚印','树枝做的工具'],
['風の吹く丘','赤い花びら','森の番人','冬の訪れ','木製の箱','魚の骨','金色の月','小さな釣り竿'],
['Something is hiding in that tree!','This might keep me warm.','这东西有点奇怪。','小心脚下的石头！','風が強くなった。','火を消さないで！','My feet are getting cold.','天快亮了。']]
def run():
    base=ArgosBackend()
    for language,src in [('en','Warm fire'),('zh','篝火'),('ja','焚き火')]:base(language,src)
    with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
        service=TranslationService(LearnedDraftBackend(base),Path(d)/'test.db',{},show_drafts=True,force_korean=True)
        if '--catalog' in sys.argv:service.load_catalog();service.learn_languages()
        with LocalServer(('127.0.0.1',0),service) as srv:
            rows=[]
            excluded=set(background+sum(sets,[]))
            for line in (BUNDLE/'companion/reviewed_memory.jsonl').open(encoding='utf8'):
                r=json.loads(line);s=r['source']
                if s not in excluded:rows.append((r['context'],s,fingerprint(s),r['target'],'approved',r['provenance'],r['lang']))
            service.memory.db.executemany('INSERT INTO memory VALUES(?,?,?,?,?,?,?)',rows);service.memory.db.commit()
            t=time.perf_counter();service.relearn();print('learning',time.perf_counter()-t,flush=True)
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            def ask(items):
                conn=http.client.HTTPConnection(*srv.server_address,timeout=5)
                try:
                    conn.request('POST','/v1/lookup',json.dumps(dict(client=dict(name='dst_auto_korean',version=VERSION),items=items)))
                    response=conn.getresponse()
                    assert response.status==200,response.status
                    return json.loads(response.read())['results']
                finally:conn.close()
            allrows=[];timings=[];cached=[]
            try:
                for j,texts in enumerate(sets):
                    ask([dict(text=s,context=f'CUSTOM_UI.WORLD{j}.X{k}')for k,s in enumerate(background)])
                    requests=[dict(text=s,context=('DIALOGUE.WILLOW.' if j==3 else 'CUSTOM_UI.BAR.')+str(k),priority=True)for k,s in enumerate(texts)]
                    remaining=dict(enumerate(requests));start=time.perf_counter();times=[]
                    while remaining and time.perf_counter()-start<8:
                        response=ask(list(remaining.values()))
                        ms=round(1000*(time.perf_counter()-start),2)
                        for k,res in zip(list(remaining),response):
                            if res.get('state') in ('ready','review','skip'):
                                row=remaining.pop(k);allrows.append([row['text'],res.get('text'),ms,res['state']]);times.append(ms)
                        if remaining:time.sleep(max(0,start+.1*(int(ms/100)+1)-time.perf_counter()))
                    if remaining:raise RuntimeError(str(remaining))
                    timings+=times
                    print(j,stats(times),flush=True)
                    for i in range(5):
                        t=time.perf_counter();ask(requests);cached.append((time.perf_counter()-t)*1000)
                report=dict(version=VERSION,first=stats(timings),cached_eight=stats(cached),ready=sum(r[-1]=='ready' for r in allrows),
                            hits=base.batch.hits,failed=base.batch.failed,errors=service.stats['errors'])
                import re
                from boilerplate import boilerplate
                report['web_labels']=sum(boilerplate(s,t) for s,t,_,state in allrows if state=='ready')
                report['latin_fragments']=sum(bool(re.search('[A-Za-z]{3,}',t)) for s,t,_,state in allrows if state=='ready')
                report['temporary']=sum('번역 검수 대기' in (t or '') or '번역 중' in (t or '') for s,t,_,_ in allrows)
                print(report)
                (RUNTIME/('burst-'+VERSION+('-catalog' if service.catalog else '')+'.json')).write_text(json.dumps(dict(report,rows=allrows),ensure_ascii=False,indent=2),'utf8')
            finally:srv.shutdown();service.close()
if __name__=='__main__':run()
