"""Small trainable local translator; uses reviewed text and separately bounded low-weight teacher drafts."""
import hashlib,math,re
from collections import Counter
from pathlib import Path
import torch
from torch import nn
from torch.nn.utils.rnn import pack_padded_sequence,pad_packed_sequence

SPECIAL=['<PAD>','<BOS>','<EOS>','<UNK>','<zh>','<en>','<ja>']+['<speaker:'+s+'>' for s in ['VIKKOKO_ASCENDED','VIKKOKO','ILUNETH','SHINKU','UI','OTHER']]

def language(source):
    if re.search('[\u3040-\u30ff]',source):return 'ja'
    if re.search('[\u3400-\u9fff]',source):return 'zh'
    return 'en'

def speaker(context):
    from translation_rules import profile_id
    return profile_id(context)

class Vocabulary:
    def __init__(self,tokens):self.tokens=list(tokens);self.ids={t:i for i,t in enumerate(tokens)}
    @classmethod
    def build(cls,rows,previous=None):
        tokens=list(previous or SPECIAL);seen=set(tokens)
        chars=set(''.join(r['source']+r['target'] for r in rows))
        tokens.extend(sorted(chars-seen));seen=set(tokens)
        tokens.extend(sorted({'<speaker:'+speaker(r['context'])+'>'for r in rows}-seen));return cls(tokens)
    def source(self,text,context):return [self.ids['<'+language(text)+'>'],self.ids.get('<speaker:'+speaker(context)+'>',self.ids['<speaker:OTHER>'])]+[self.ids.get(c,3)for c in text]+[2]
    def target(self,text):return [1]+[self.ids.get(c,3)for c in text]+[2]
    def decode(self,ids):return ''.join(self.tokens[i]for i in ids if not self.tokens[i].startswith('<'))

class Translator(nn.Module):
    def __init__(self,size,embedding=80,hidden=128):
        super().__init__();self.config={'embedding':embedding,'hidden':hidden}
        self.source_embedding=nn.Embedding(size,embedding,padding_idx=0)
        self.target_embedding=nn.Embedding(size,embedding,padding_idx=0)
        self.encoder=nn.GRU(embedding,hidden,batch_first=True,bidirectional=True)
        self.bridge=nn.Linear(hidden*2,hidden)
        self.keys=nn.Linear(hidden*2,hidden,bias=False)
        self.decoder=nn.GRU(embedding,hidden,batch_first=True)
        self.combine=nn.Linear(hidden*3,hidden)
        self.output=nn.Linear(hidden,size)
    def encode(self,source,lengths):
        packed=pack_padded_sequence(self.source_embedding(source),lengths.cpu(),batch_first=True,enforce_sorted=False)
        enc,h=self.encoder(packed);enc,_=pad_packed_sequence(enc,batch_first=True,total_length=source.size(1))
        state=torch.tanh(self.bridge(torch.cat((h[-2],h[-1]),dim=1))).unsqueeze(0)
        return enc,state,self.keys(enc),source.eq(0)
    def attend(self,dec,enc,keys,mask):
        scores=torch.bmm(dec,keys.transpose(1,2))/math.sqrt(dec.size(-1))
        scores=scores.masked_fill(mask.unsqueeze(1),-1e4)
        context=torch.bmm(scores.softmax(-1),enc)
        return self.output(torch.tanh(self.combine(torch.cat((dec,context),dim=-1))))
    def forward(self,source,lengths,target):
        enc,state,keys,mask=self.encode(source,lengths)
        dec,_=self.decoder(self.target_embedding(target),state)
        return self.attend(dec,enc,keys,mask)

    @torch.inference_mode()
    def predict(self,vocab,source,context,max_length=220):
        ids=vocab.source(source,context)
        if len(source)>160 or ids.count(3)>max(0,len(source)//25):return None
        enc,state,keys,mask=self.encode(torch.tensor([ids]),torch.tensor([len(ids)]))
        token=torch.tensor([[1]]);result=[];score=0.0;ended=False
        controls=[i for i,t in enumerate(vocab.tokens)if i!=2 and t.startswith('<')]
        for _ in range(min(max_length,max(30,len(source)*4+30))):
            dec,state=self.decoder(self.target_embedding(token),state)
            probs=self.attend(dec,enc,keys,mask).log_softmax(-1)[0,0]
            # Never generate source/role control tokens.
            probs[0]=probs[1]=-1e9
            probs[controls]=-1e9
            choice=int(probs.argmax());score+=float(probs[choice])
            if choice==2:ended=True;break
            result.append(choice);token=torch.tensor([[choice]])
        if not ended or not result:return None
        text=vocab.decode(result)
        if len(text)>8 and max(Counter(text).values())/len(text)>.45:return None
        return {'text':text,'mean_logprob':score/(len(result)+1)}

def collate(rows,vocab):
    src=[vocab.source(r['source'],r['context'])for r in rows];tgt=[vocab.target(r['target'])for r in rows]
    source=torch.zeros(len(src),max(map(len,src)),dtype=torch.long)
    target=torch.zeros(len(tgt),max(map(len,tgt)),dtype=torch.long)
    for i,x in enumerate(src):source[i,:len(x)]=torch.tensor(x)
    for i,x in enumerate(tgt):target[i,:len(x)]=torch.tensor(x)
    return source,torch.tensor([len(x)for x in src]),target

def load_checkpoint(path,expand_rows=None):
    saved=torch.load(path,map_location='cpu',weights_only=True)
    if saved.get('schema')!=1:raise ValueError('Unsupported local checkpoint')
    vocab=Vocabulary.build(expand_rows,saved['tokens'])if expand_rows is not None else Vocabulary(saved['tokens'])
    model=Translator(len(vocab.tokens),**saved['config']);state=model.state_dict()
    old=saved['state'];growing={'source_embedding.weight','target_embedding.weight','output.weight','output.bias'}
    for key in state:
        if key in growing:
            count=old[key].size(0);state[key][:count].copy_(old[key])
        else:state[key].copy_(old[key])
    model.load_state_dict(state);return model,vocab,saved

def save_checkpoint(path,model,vocab,metadata):
    data={'schema':1,'state':model.state_dict(),'tokens':vocab.tokens,'config':model.config,**metadata}
    temporary=Path(str(path)+'.tmp');torch.save(data,temporary);temporary.replace(path)

def chrf(hypothesis,reference):
    a=''.join(hypothesis.split());b=''.join(reference.split());scores=[]
    for n in range(1,min(6,len(b))+1):
        x=Counter(a[i:i+n]for i in range(len(a)-n+1));y=Counter(b[i:i+n]for i in range(len(b)-n+1));overlap=sum((x&y).values())
        precision=overlap/max(1,sum(x.values()));recall=overlap/max(1,sum(y.values()))
        scores.append(5*precision*recall/max(1e-12,4*precision+recall))
    return 100*sum(scores)/len(scores)if scores else 0.0
