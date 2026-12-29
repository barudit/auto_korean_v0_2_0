"""Replay the six-job schedule offline, with fixed training rows and no model updates."""
from pathlib import Path
import sys,sqlite3,tempfile,random,itertools,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME,STORE
from translation_memory import Memory
from train_local import approved_dataset
from translation_rules import config
from training_stream import TrainingStream
from self_training import select_pseudo,combine
from versioning import VERSION
settings=config('learning_settings.json',{})
profiles=config('speaker_profiles.json',{})
with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
    m=Memory(Path(d)/'sample.db')
    src=sqlite3.connect((STORE/'cache_reviewed.sqlite3').as_uri()+'?mode=ro',uri=True)
    src.backup(m.db);src.close()
    try:
        approved,rows,val,_,_=approved_dataset(m)
        options=settings['self_training']
        pseudo,_=select_pseudo(m,{r['source'] for r in approved},{r['source'] for r in val},options,observe=False)
        rows,_=combine(rows,val,pseudo,options)
    finally:m.close()
weights=[max(.1,min(5.,float(profiles.get(r['context'],{}).get('training_weight',1))*float(r.get('training_weight',1))))for r in rows]
n=settings['steps_per_job']*16
prior={};old=set();new=set();report=[]
cum=list(itertools.accumulate(weights))
for job in range(settings['max_rounds_same_dataset']):
    old.update(random.Random(1701).choices(range(len(rows)),cum_weights=cum,k=n))
    stream=TrainingStream(rows,weights,prior)
    stream.take(n);new.update(stream.seen);prior=stream.metadata()
    report.append(dict(job=job+1,old=len(old),new=len(new)))
print(len(rows),report)
assert len(new)>len(old)
(RUNTIME/('coverage-'+VERSION+'.json')).write_text(json.dumps(dict(pool=len(rows),per_job=n,coverage=report),indent=2),'utf8')
