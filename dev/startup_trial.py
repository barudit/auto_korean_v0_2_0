"""Exercise real bridge.main in a private database on an ephemeral loopback port."""
from pathlib import Path
import sys,threading,time,sqlite3,json,shutil,hashlib,tempfile,http.client
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME,STORE,BUNDLE
import bridge,reviewed_bootstrap,continual_learning,image_translation,parallel_speech
from versioning import VERSION
repeat='--repeat' in sys.argv
index=RUNTIME/'temp'/('trial-'+VERSION+'.index')
real=bridge.LocalServer
ready=threading.Event()
class Server(real):
    def serve_forever(self,*args,**kw):
        global port
        global server_service
        server_service=self.service
        port=self.server_port;ready.set()
        return super().serve_forever(*args,**kw)
def post(path,body):
    conn=http.client.HTTPConnection('127.0.0.1',port,timeout=10)
    try:
        conn.request('POST',path,json.dumps(body))
        resp=conn.getresponse()
        assert resp.status==200
        return json.loads(resp.read())
    finally:conn.close()
def lookup(s,ctx):
    return post('/v1/lookup',{'client':{'name':'dst_auto_korean','version':VERSION},'items':[dict(text=s,context=ctx,priority=True)]})['results'][0]
with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
    root=Path(d)
    for name in ['cache_reviewed.sqlite3','cache.sqlite3']:
        src=sqlite3.connect((STORE/name).as_uri()+'?mode=ro',uri=True)
        dst=sqlite3.connect(root/name)
        src.backup(dst);src.close()
        if 'reviewed' in name:
            ctx,src_text,target=dst.execute("SELECT context,source,target FROM memory WHERE status='approved' AND source='Abigail' AND context='STRINGS.NAMES.ABIGAIL'").fetchone()
            count=dst.execute("SELECT COUNT(*) FROM memory WHERE status='approved'").fetchone()[0]
        dst.close()
    stamp=hashlib.sha256((BUNDLE/'companion/reviewed_memory.jsonl').read_bytes()).hexdigest()
    (root/'seed_state.json').write_text(json.dumps(dict(sha256=stamp,approved_count=count)),'utf8')
    (root/'learning').mkdir()
    cached=RUNTIME/'learning/lexical-v1.json'
    if cached.exists():shutil.copyfile(cached,root/'learning/lexical-v1.json')
    if repeat:shutil.copyfile(index,root/'phrase-index-v1.json')
    bridge.STORE=reviewed_bootstrap.STORE=root
    image_translation.RUNTIME=parallel_speech.RUNTIME=root
    bridge.PORT=0;bridge.LocalServer=Server
    continual_learning.Monitor=lambda service:None
    sys.argv=['bridge.py','--background']
    t=time.perf_counter()
    elapsed=lambda:round((time.perf_counter()-t)*1000,2)
    thread=threading.Thread(target=bridge.main,daemon=True);thread.start()
    assert ready.wait(120)
    try:
        connected=post('/v1/lookup',dict(heartbeat=True,client=dict(name='dst_auto_korean',version=VERSION)))
        report=dict(version=VERSION,heartbeat_ms=elapsed())
        assert connected['status']=='connected'
        first=lookup(src_text,ctx)
        assert first['text']==target and first['state']=='ready'
        report['approved_ms']=elapsed()
        while True:
            item=lookup('A tiny lantern beside a snowy tree','CUSTOM_UI.StartupTrial')
            if item['state']=='ready':break
            assert elapsed()<120000,item
            time.sleep(.05)
        report['novel_ms']=elapsed()
        assert bridge.valid_translation(item['text']),item
        assert not item.get('temporary')
        report['index_reused']=server_service.health()['index_reused']
        assert report['index_reused']==repeat
        if not repeat:shutil.copyfile(root/'phrase-index-v1.json',index)
        else:index.unlink()
        print(report,flush=True)
        (RUNTIME/('startup-'+VERSION+('-repeat' if repeat else '')+'.json')).write_text(json.dumps(report,indent=2),'utf8')
    finally:
        post('/v1/control/stop',dict(action='stop'));thread.join(25)
        assert not thread.is_alive()
