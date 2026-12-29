"""Collect previously unseen dialogue independently of any local active checkpoint."""
from pathlib import Path
import json,sys,random,time,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import BUNDLE,RUNTIME
from bridge import source_language,ArgosBackend
from translation_memory import fingerprint
from display_pipeline import TOKENS
from phrase_learner import normalized
from collections import defaultdict
def split(seed):
    train=[];sets=defaultdict(dict);keys=set()
    for line in (BUNDLE/'companion/reviewed_memory.jsonl').open(encoding='utf8'):
        r=json.loads(line)
        c,s,t=r['context'],r['source'],r['target']
        if not c.startswith('STRINGS.CHARACTERS.'):continue
        k=normalized(s).strip('.!?。！？ ')
        if int(fingerprint(k)[:8],16)%10:
            train.append((c,s,t));continue
        lang=source_language(s)
        if lang and lang==r['lang'] and len(k)>=5 and len(s)<=95 and not TOKENS.search(s):
            sets[lang][k]=(c,s,t,lang)
    rng=random.Random(344)
    test=[]
    for lang,group in sets.items():
        values=list(group.values());rng.shuffle(values)
        test+=values[seed*75:(seed+1)*75]
    rng.shuffle(test)
    return train,test
def path(seed):return RUNTIME/('speech-options-v1-'+str(seed)+'.json')
if __name__=='__main__':
    base=ArgosBackend()
    for seed in map(int,sys.argv[1:] or [0,1,2]):
        _,test=split(seed);out=[]
        for c,s,t,l in test:
            default=base(l,s)
            choices=[h.value.strip() for h in base.routes[l].hypotheses(s,3)]
            out.append([c,s,t,l,default,choices])
        path(seed).write_text(json.dumps(out,ensure_ascii=False),'utf8')
        print(seed,len(out),flush=True)
