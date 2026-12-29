"""CPU bilingual contrastive training. Scores drafts, never generates text."""
import collections,random,re,time
import torch
from torch import nn
from torch.nn import functional as F

def features(s,korean=False):
    if korean:
        for word in re.findall('[가-힣]+',s):
            yield '^'+word[0]
            if len(word)>1:
                for i in range(len(word)-1):yield word[i:i+2]
    else:
        yield from re.findall("[a-z]+",s.lower())
        for word in re.findall('[ぁ-ヿ一-鿿]+',s):
            yield from word
            for i in range(len(word)-1):yield word[i:i+2]

class BilingualScore(nn.Module):
    def __init__(self,lex,size=48):
        super().__init__()
        self.lex=lex;self.size=size
        self.tables=nn.ModuleList(nn.EmbeddingBag(len(d)+1,size,mode='sum',padding_idx=0,sparse=True) for d in lex)
        for t in self.tables:nn.init.normal_(t.weight,0,.05)
    def encode(self,s,side):
        lex=self.lex[side]
        return [lex[w] for w in features(s,side==1) if w in lex][:80]
    def vectors(self,lines,side):
        ids=[];offsets=[]
        for line in lines:
            offsets.append(len(ids));ids.extend(line)
        return F.normalize(self.tables[side](torch.tensor(ids,dtype=torch.long),torch.tensor(offsets,dtype=torch.long)),dim=-1)
    @torch.inference_mode()
    def scores(self,src,options):
        a=self.encode(src,0);b=[self.encode(t,1) for t in options]
        if not a or not all(b):return None
        return (self.vectors(b,1)@self.vectors([a],0).T).flatten().tolist()

def fit(pairs,epochs=4,seed=7543,stop=lambda:False):
    rng=random.Random(seed)
    counts=[collections.Counter(),collections.Counter()]
    for s,t in pairs:
        counts[0].update(sorted(set(features(s))));counts[1].update(sorted(set(features(t,True))))
    lex=[{k:i+1 for i,(k,n) in enumerate(d.most_common(24000)) if n>=4} for d in counts]
    torch.manual_seed(seed)
    net=BilingualScore(lex)
    examples=[(net.encode(s,0),net.encode(t,1)) for s,t in pairs]
    examples=[(a,b) for a,b in examples if a and b]
    opt=torch.optim.SparseAdam(net.parameters(),lr=.012)
    history=[]
    for epoch in range(epochs):
        rng.shuffle(examples)
        losses=[]
        for i in range(0,len(examples)-1,192):
            if i%3072==0 and stop():return None,history
            x,y=zip(*examples[i:i+192])
            logits=net.vectors(x,0)@net.vectors(y,1).T*12
            ids=torch.arange(len(x))
            loss=(F.cross_entropy(logits,ids)+F.cross_entropy(logits.T,ids))*.5
            opt.zero_grad();loss.backward();opt.step()
            losses.append(float(loss.detach()))
        history.append(round(sum(losses)/len(losses),4))
    net.eval()
    return net,history

def normalized(text):
    return re.sub(r'[\W_]+','',text.casefold())

def partition(pairs):
    """Stable Korean groups with all language variants kept out of training."""
    from hashlib import sha256
    from local_model import language
    groups={l:[] for l in ('en','zh','ja')}
    forbidden=set()
    for s,t in pairs:
        key=normalized(t)
        if int(sha256(key.encode()).hexdigest()[:8],16)%20==0:
            forbidden.add(normalized(s))
            groups[language(s)].append((s,t))
    train=[(s,t) for s,t in pairs if normalized(s) not in forbidden]
    for lang,rows in groups.items():
        random.Random(4717).shuffle(rows)
        seen=set();test=[]
        for s,t in rows:
            if len(s)<5 or len(t)<4 or normalized(t) in seen:continue
            test.append((s,t));seen.add(normalized(t))
            if len(test)==192:break
        groups[lang]=test
    return train,groups

@torch.inference_mode()
def retrieval(model,pairs):
    if not pairs:return 0
    a=model.vectors([model.encode(s,0) for s,t in pairs],0)
    b=model.vectors([model.encode(t,1) for s,t in pairs],1)
    return int(((a@b.T).argmax(dim=1)==torch.arange(len(pairs))).sum())

from pathlib import Path
from learning_control import read_json,write_json
from runtime_paths import RUNTIME
from hashlib import sha256

def load(path):
    data=torch.load(path,weights_only=True,map_location='cpu')
    if data['schema']!=1:raise ValueError('Unsupported scorer')
    model=BilingualScore(data['lex'])
    model.load_state_dict(data['state'])
    return model.eval()

def rows_for(memory,catalog):
    from display_pipeline import TOKENS,display_valid
    from translation_rules import validate_terms
    from boilerplate import boilerplate
    pairs=set()
    held={s for (s,) in memory.db.execute("SELECT source FROM review_holds")}
    known=set()
    for row in memory.rows('approved'):
        c,s,t=row['context'],row['source'],row['target']
        if not c.startswith(('STRINGS.CHARACTERS.','DIALOGUE.')) or s in held or row['provenance'].startswith('Exact reviewed '):continue
        if len(s)>=110 or len(t)>=100 or TOKENS.search(s) or not display_valid(s,t) or boilerplate(s,t):continue
        try:validate_terms(s,t,c)
        except ValueError:continue
        pairs.add((s,t));known.add(s)
    if catalog:
        from parallel_speech import language_rows
        for lang in ('ja','zh'):
            for _,s,t in language_rows(catalog,lang):
                if s not in known and s not in held and len(s)<110 and len(t)<100 and not boilerplate(s,t):pairs.add((s,t))
    # Never let generator validation sources supervise its training filter.
    return sorted((s,t) for s,t in pairs if int(sha256(s.encode()).hexdigest()[:8],16)%10!=0)

def train_ranker(memory,folder,stop):
    from game_catalog import read_catalog
    folder=Path(folder)
    path=folder/'dialogue-score.pt'
    state=folder/'dialogue-score.json'
    from game_catalog import ROOT,ARCHIVE,KOREAN
    stamp=sha256(b'filter-v1')
    for file in (ROOT/ARCHIVE,ROOT/KOREAN,Path(__file__).with_name('terminology.json')):
        if file.is_file():
            stat=file.stat()
            stamp.update(repr((stat.st_mtime_ns,stat.st_size)).encode())
    for row in memory.db.execute("SELECT context,source,target,provenance FROM memory WHERE status='approved' ORDER BY context,source_hash"):
        stamp.update(repr(row).encode())
    for row in memory.db.execute('SELECT source FROM review_holds ORDER BY source'):
        stamp.update(repr(row).encode())
    last=read_json(state)
    valid_file=path.is_file() and path.stat().st_size<32000000 and sha256(path.read_bytes()).hexdigest()==last.get('checksum')
    if last.get('inputs')==stamp.hexdigest() and last.get('accepted') and valid_file:return last
    if stop():return {'accepted':False,'reason':'deferred'}
    catalog=read_catalog()
    if stop():return {'accepted':False,'reason':'deferred'}
    pairs=rows_for(memory,catalog)
    del catalog
    digest=sha256(repr(pairs).encode()).hexdigest()
    if last.get('dataset')==digest and (valid_file or not last.get('accepted')):
        last['inputs']=stamp.hexdigest()
        write_json(state,last)
        return last
    train,groups=partition(pairs)
    if len(train)<5000 or stop():return {'accepted':False,'reason':'limited'}
    model,history=fit(train,stop=stop)
    if model is None or stop():return {'accepted':False,'reason':'deferred'}
    previous=None
    if valid_file:
        try:previous=load(path)
        except Exception:pass
    scores={k:retrieval(model,v) for k,v in groups.items()}
    prior={k:retrieval(previous,v) if previous else 0 for k,v in groups.items()}
    passed=all(len(v)==192 and scores[k]>=max(116,prior[k]) for k,v in groups.items()) and sum(scores.values())>sum(prior.values())
    checks=audit(model,groups)
    passed=passed and all(v['reviewed_flagged']<=4 and v['mismatches_flagged']>=45 for v in checks.values())
    result=dict(inputs=stamp.hexdigest(),audit=checks,dataset=digest,accepted=passed,trained=len(train),loss=history,correct=scores,previous=prior,per_language={k:len(v) for k,v in groups.items()})
    if passed and not stop():
        temp=path.with_suffix('.tmp')
        try:
            torch.save(dict(schema=1,lex=model.lex,state=model.state_dict()),temp)
            check=load(temp)
            if any(retrieval(check,v)!=scores[k] for k,v in groups.items()):raise ValueError('Score reload mismatch')
            result["checksum"]=sha256(temp.read_bytes()).hexdigest()
            temp.replace(path)
        finally:temp.unlink(missing_ok=True)
    elif passed:return {'accepted':False,'reason':'deferred'}
    write_json(state,result)
    return result

@torch.inference_mode()
def low_agreement(model,pairs):
    """Abstain for unseen scripts, very short inputs, or poor token coverage."""
    x=[];y=[];eligible=[]
    for s,t in pairs:
        a=model.encode(s,0);b=model.encode(t,1)
        eligible.append(len(a)>=3 and len(b)>=3 and len(a)>=.65*len(list(features(s))) and len(b)>=.65*len(list(features(t,True))))
        x.append(a);y.append(b)
    if not x:return []
    scores=(model.vectors(x,0)*model.vectors(y,1)).sum(1).tolist()
    return [ok and score<.04 for ok,score in zip(eligible,scores)]

def audit(model,groups):
    result={}
    for lang,rows in groups.items():
        wrong=[(s,rows[i-1][1]) for i,(s,t) in enumerate(rows)]
        result[lang]=dict(n=len(rows),reviewed_flagged=sum(low_agreement(model,rows)),mismatches_flagged=sum(low_agreement(model,wrong)))
    return result

def filter_pseudo(folder,pseudo,info):
    if not pseudo or not info.get('accepted'):return pseudo
    model=load(Path(folder)/'dialogue-score.pt')
    flags=low_agreement(model,[(r['source'],r['target']) for r in pseudo])
    return [r for r,flag in zip(pseudo,flags) if not flag]
