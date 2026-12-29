"""Compare coverage when the rolling teacher pool changes every bounded job."""
from pathlib import Path
import sys,json,sqlite3
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME,STORE
from training_stream import TrainingStream,MixedStream
from versioning import VERSION

def coverage(stream_type,gold,pool):
    prior={};seen=set();drafts=0;repeats=0
    for i in range(6):
        teacher=pool[i*20:i*20+1900]
        stream=stream_type(gold+teacher,[1.]*len(gold)+[.2]*len(teacher),prior)
        for row in stream.take(7200):
            if row.get('pseudo_label'):drafts+=1
            else:
                key=(row['context'],row['source'])
                if key in seen:repeats+=1
                seen.add(key)
        prior=stream.metadata()
    return dict(distinct=len(seen),repeats=repeats,drafts=drafts,position=prior['sample_position'])

with sqlite3.connect((STORE/'cache_reviewed.sqlite3').as_uri()+'?mode=ro',uri=True) as db:
    gold=[dict(context=c,source=s,target=t) for c,s,t in db.execute("select context,source,target from memory where status='approved' order by context,source_hash limit 100000")]
db.close()
pool=json.loads((RUNTIME/'learning/pseudo_dataset.json').read_text('utf8'))['examples']
assert len(gold)==100000 and len(pool)>=2000
result=dict(legacy=coverage(TrainingStream,gold,pool),mixed=coverage(MixedStream,gold,pool))
print(result)
assert result['mixed']['repeats']==0 and result['mixed']['distinct']>result['legacy']['distinct']
(RUNTIME/('coverage-'+VERSION+'.json')).write_text(json.dumps(result),'utf8')
