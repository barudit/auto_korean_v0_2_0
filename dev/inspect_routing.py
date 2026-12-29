"""Check reuse routing, not translation accuracy, on ambiguous reviewed item descriptions."""
from pathlib import Path
from collections import defaultdict
import sys,json,tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME,BUNDLE
from translation_memory import Memory, fingerprint
from versioning import VERSION
groups=defaultdict(list)
for line in (BUNDLE/'companion/reviewed_memory.jsonl').open(encoding='utf8'):
    r=json.loads(line);c=r['context']
    if c.startswith('STRINGS.CHARACTERS.'):
        groups[c.split('.')[2],r['source']].append((c,r['target']))
amb={k:v for k,v in groups.items() if len({t for c,t in v})>1}
metrics=dict(version=VERSION,ambiguous=len(amb),cases=0,generic_reused=0,context_correct=0,no_choice=0,wrong=0)
with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
    m=Memory(Path(d)/'check.sqlite')
    for (speaker,s),items in amb.items():
        for c,t in items:
            m.db.execute('insert into memory values(?,?,?,?,?,?,?)',(c,s,fingerprint(s),t,'approved','routed fixture','en'))
    m.db.commit()
    for (speaker,s),items in amb.items():
        for c,t in items:
            if not c.startswith('STRINGS.CHARACTERS.'+speaker+'.DESCRIBE.'):continue
            metrics['cases']+=1
            role='WILSON' if speaker=='GENERIC' else speaker
            general=m.reusable_approved('DIALOGUE.'+role+'.NATIVE_TALKER',s)
            if general:metrics['generic_reused']+=1
            pair=m.reusable_approved('DIALOGUE.'+role+'.DESCRIBE.'+c.split('.')[4],s)
            metrics['no_choice' if pair is None else 'context_correct' if pair['target']==t else 'wrong']+=1
    m.close()
print(metrics)
assert not metrics['wrong'] and metrics['context_correct']>metrics['generic_reused']
(RUNTIME/('inspect-routing-'+VERSION+'.json')).write_text(json.dumps(metrics,indent=2),'utf8')
