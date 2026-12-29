"""Small, same-language batches. Never wait for more work or join sentences."""
from collections import OrderedDict,deque
from time import perf_counter
import re

def run_route(route, texts):
    from argostranslate import settings
    if hasattr(route,'underlying'):
        return run_route(route.underlying,texts)
    if hasattr(route,'t1'):
        return run_route(route.t2,run_route(route.t1,texts))
    pkg=route.pkg
    if route.translator is None:
        route.translate(texts[0])
    inputs=[];lengths=[]
    for text in texts:
        sentences=route.sentencizer.split_sentences(text)
        if not 1<=len(sentences)<=5:raise ValueError('unexpected sentence count')
        lengths.append(len(sentences))
        inputs.extend(pkg.tokenizer.encode(sentence) for sentence in sentences)
    prefix=pkg.target_prefix
    results=route.translator.translate_batch(inputs, target_prefix=[[prefix]]*len(inputs) if prefix else None,
        replace_unknowns=True, beam_size=max(1,settings.beam_size),num_hypotheses=1,length_penalty=.2)
    if len(results)!=len(inputs):raise ValueError('missing inference result')
    translated=[];start=0
    for count in lengths:
        tokens=[token for row in results[start:start+count] for token in row.hypotheses[0]]
        translated.append(pkg.tokenizer.decode(tokens).removeprefix(prefix).strip())
        start+=count
    return translated

class BatchCache:
    def __init__(self):
        self.cache=OrderedDict()
        self.batches=self.failed=self.hits=0
    def prefetch(self,route,lang,texts,limit=4):
        if not texts or (lang,texts[0]) in self.cache:return
        items=[t for t in dict.fromkeys(texts) if (lang,t) not in self.cache and len(t)<=42
               and not re.search(r'[\d%{}<>\n\r]',t)][:limit]
        if not items or items[0]!=texts[0]:return
        if len(items)<2 or not route:return
        try:
            results=run_route(route,items)
            if len(results)!=len(items):return
            for source,target in zip(items,results):
                if target:self.cache[lang,source]=target
            while len(self.cache)>128:self.cache.popitem(last=False)
            self.batches+=1
        except Exception:
            self.failed+=1  # incompatible backend falls back to normal inference

class Timing:
    def __init__(self):
        self.samples=deque(maxlen=512)
    def add(self,start):
        self.samples.append(round(1000*(perf_counter()-start),3))
    def summary(self):
        data=sorted(self.samples.copy())
        return {'n':len(data),'median_ms':data[len(data)//2] if data else None,
                'p95_ms':data[(95*len(data)-1)//100] if data else None}
