"""Offline parallel speech split. Hold out all translations of each selected unit."""
from pathlib import Path
import json,zipfile,sys,random,re,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME,BUNDLE
from game_catalog import ROOT,ARCHIVE,KOREAN,parse
from phrase_learner import normalized
from display_pipeline import display_valid,TOKENS
from bridge import ArgosBackend,source_language
def group(t):return re.sub(r'[\W_]+','',normalized(t))
def corpus():
    with zipfile.ZipFile(ROOT/ARCHIVE) as z:
        def table(name):
            return {c:(e,t) for c,e,t in parse(z.read('scripts/languages/'+name+'.po').decode('utf-8-sig')) if c.startswith('STRINGS.CHARACTERS.')}
        ko=table('korean')
        if (ROOT/KOREAN).exists():
            for c,e,t in parse((ROOT/KOREAN).read_text('utf-8-sig')):
                if c in ko and ko[c][0]==e and display_valid(e,t):ko[c]=(e,t)
        ja=table('japanese');zh=table('chinese_s')
        for c,(e,t) in ko.items():
            if c in ja and c in zh and ja[c][0]==zh[c][0]==e and all(display_valid(s,t) for s in (e,ja[c][1],zh[c][1])):
                yield (c,e,ja[c][1],zh[c][1],t)
def partition(seed):
    rows=list(corpus());random.Random(seed).shuffle(rows)
    reserved=set();ids=set();test=[]
    for c,e,j,z,t in rows:
        if not (source_language(j)=='ja' and source_language(z)=='zh' and source_language(e)=='en'):continue
        if any(len(s)<5 or len(s)>80 or TOKENS.search(s) for s in (e,j,z,t)):continue
        if reserved.intersection(map(group,(e,j,z,t))):continue
        if re.search('[A-Za-z]',j+z+t):continue
        reserved.update(map(group,(e,j,z,t)));ids.add(c)
        test.append([c,e,j,z,t])
        if len(test)==90:break
    def allowed(c,*texts):
        return c not in ids and not reserved.intersection(map(group,texts))
    parallel=[r for r in rows if allowed(*r)]
    training=[]
    for line in (BUNDLE/'companion/reviewed_memory.jsonl').open(encoding='utf8'):
        r=json.loads(line);c,s,t=r['context'],r['source'],r['target']
        if c.startswith('STRINGS.CHARACTERS.') and allowed(c,s,t):training.append((c,s,t))
    assert not any(reserved.intersection(map(group,r[1:])) for r in parallel+training)
    return parallel,training,test
def location(seed):return RUNTIME/f'cross-speech-{seed}.json'
if __name__=='__main__':
    seed=int(sys.argv[1])
    _,_,test=partition(seed);base=ArgosBackend()
    result=[]
    for l,idx in [('ja',2),('zh',3),('en',1)]:
        for row in test:
            src=row[idx]
            first=base(l,src);options=[h.value.strip() for h in base.routes[l].hypotheses(src,3)]
            result.append([row[0],src,row[-1],l,first,options])
        print(l,len(result),flush=True)
    location(seed).write_text(json.dumps(result,ensure_ascii=False),'utf8')
