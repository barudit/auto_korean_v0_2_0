"""Compare model-ranked Korean hypotheses on disjoint dialogue groups."""
from cross_speech import RUNTIME,BUNDLE,group
from bilingual_score import fit,load,rows_for
from game_catalog import read_catalog
from translation_memory import Memory
from runtime_paths import STORE
from local_model import chrf
from refinement import choose,penalty
from alignment import Alignment,select
from parallel_speech import improve,language_rows
from voice import Voice
from versioning import VERSION
import torch,time,hashlib,json,tempfile,sqlite3,sys
torch.set_num_threads(2)
cache=RUNTIME/'temp'/'heldout-rank.pt'
samples=[]
seen=set()
for path in sorted([*RUNTIME.glob('cross-speech-*.json'),*RUNTIME.glob('speech-options-v1-*.json')]):
    for row in json.loads(path.read_text('utf8')):
        c,s,t,l,a,opts=row
        if (s,t) in seen:continue
        samples.append([path.name.startswith('cross-'),*row])
        seen.add((s,t))
reserved={group(x) for _,c,s,t,*_ in samples for x in (s,t)}
def clean(s,t):return group(s) not in reserved and group(t) not in reserved
catalog=read_catalog()
with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
    from pathlib import Path
    src=sqlite3.connect((STORE/'cache_reviewed.sqlite3').as_uri()+'?mode=ro',uri=True)
    memory=Memory(Path(d)/'test.sqlite')
    src.backup(memory.db);src.close()
    pairs=[(s,t) for s,t in rows_for(memory,catalog) if clean(s,t)]
    training=[(r['context'],r['source'],r['target']) for r in memory.rows('approved') if r['context'].startswith(('STRINGS.CHARACTERS.','DIALOGUE.')) and clean(r['source'],r['target'])]
    memory.close()
digest=hashlib.sha256(repr(pairs).encode()).hexdigest()
print(len(samples),len(pairs),len(training),flush=True)
if cache.exists() and torch.load(cache,map_location='cpu',weights_only=True).get('digest')==digest:
    model=load(cache)
else:
    model,history=fit(pairs)
    print(history,flush=True)
    torch.save(dict(schema=1,state=model.state_dict(),lex=model.lex,digest=digest),cache)
voice=Voice(training)
align=Alignment(training)
ja=Alignment([(c,s,t) for c,s,t in language_rows(catalog,'ja') if clean(s,t)])
out=[]
for cross,c,s,t,l,a,opts in samples:
    if not a:continue
    first=choose(s,c,a,[a]+opts)
    old=select(align,voice,c,s,first,opts)
    if l=='ja':old=improve(ja,voice,c,s,old,opts)
    scores=model.scores(s,[old]+opts)
    if not scores:continue
    out.append([cross,c,s,t,l,old,opts,scores,[voice.polish(c,s,x) for x in [old]+opts],[voice.fluency(x) for x in [old]+opts]])
print(len(out),flush=True)
(RUNTIME/'temp'/'rank-trials.json').write_text(json.dumps(out,ensure_ascii=False),'utf8')
