"""Load shipped reviewed pairs once per changed seed; preserve local corrections."""
import hashlib,json
from pathlib import Path
from runtime_paths import STORE
from translation_memory import Memory
from learning_control import read_json,write_json

def seed_reviewed():
    path=Path(__file__).with_name('reviewed_memory.jsonl')
    if not path.exists():return {'imported':0,'reason':'no_seed'}
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    stamp=STORE/'seed_state.json';db=STORE/'cache_reviewed.sqlite3'
    if db.exists()and read_json(stamp).get('sha256')==digest:return {'imported':0,'reason':'unchanged','approved_count':read_json(stamp).get('approved_count',0)}
    m=Memory(db);added=held=0
    try:
        for line in path.read_text('utf-8-sig').splitlines():
            if not line.strip():continue
            r=json.loads(line)
            if r.get('status')!='approved' or not r.get('provenance'):continue
            old=m.get(r['context'],r['source'])
            if old and old['status']=='approved':continue
            try:
                m.put(r['context'],r['source'],r['target'],r.get('lang','unknown'),'approved',r.get('provenance')or'Shipped reviewed seed',commit=False)
                added+=1
                if added%100==0:m.db.commit()
            except ValueError:held+=1
        m.db.commit()
        total=m.db.execute("SELECT COUNT(*) FROM memory WHERE status='approved'").fetchone()[0]
    finally:m.close()
    write_json(stamp,{'sha256':digest,'imported':added,'held':held,'approved_count':total})
    return {'imported':added,'held':held,'approved_count':total}
