"""Sparse lexical agreement between source units and Korean syllable pairs."""
import re, math
from collections import Counter,defaultdict
def tokens(text):
    words=set(re.findall(r"[a-z]{3,}",text.lower()))
    for run in re.findall('[一-鿿ぁ-ヿ]+',text):
        words.update(run[i:i+2] for i in range(len(run)-1))
    return words
def pairs(text):
    result=set()
    for word in re.findall('[가-힣]+',text):
        result.update(word[i:i+2] for i in range(len(word)-1))
        result.add('^'+word[0])
    return result
class Alignment:
    def __init__(self,rows):
        sources=Counter();targets=Counter();sample=[]
        for ctx,src,tgt in rows:
            if len(src)>96 or len(tgt)>85 or not ctx.startswith(('DIALOGUE.','STRINGS.CHARACTERS.')):continue
            a=tokens(src);b=pairs(tgt)
            sources.update(a);targets.update(b)
            sample.append((src,tgt))
        co=defaultdict(Counter)
        for src,tgt in sample:
            words=[w for w in tokens(src) if 6<=sources[w]<len(sample)*.1]
            if not words:continue
            grams=[g for g in pairs(tgt) if 5<=targets[g]<len(sample)*.08]
            for word in words:co[word].update(grams)
        self.weights={}
        for w,counts in co.items():
            weights={g:n/math.sqrt(sources[w]*targets[g]) for g,n in counts.items()
                     if n>=4 and n*len(sample)>6*sources[w]*targets[g]}
            kept={g:round(v,4) for g,v in weights.items() if v>.075}
            if kept:self.weights[w]=kept
    def evidence(self,src,tgt):
        grams=pairs(tgt)
        return {w:max((d[g] for g in grams if g in d),default=0)
                for w in tokens(src) if (d:=self.weights.get(w))}

def select(align,voice,ctx,src,original,options):
    from refinement import penalty
    from translation_rules import validate_terms
    from display_pipeline import display_valid,TOKENS
    if not ctx.startswith(('STRINGS.CHARACTERS.','DIALOGUE.')) or TOKENS.search(src) or not original:return original
    evidence=align.evidence(src,original)
    if not evidence:return original
    prior=penalty(src,original,ctx)
    best=original;threshold=.09
    for candidate in options:
        if not candidate or candidate==original or re.search('[A-Za-z一-鿿ぁ-ヿ]',candidate):continue
        if not .72*len(original)<=len(candidate)<=1.36*len(original):continue
        if not display_valid(src,candidate) or penalty(src,candidate,ctx)>prior:continue
        if any(bool(re.search(p,original))!=bool(re.search(p,candidate)) for p in
               ('못|않|없|아니|안 |금지|마십시오','[?？]','[!！]')):continue
        try:validate_terms(src,candidate,ctx)
        except ValueError:continue
        observed=align.evidence(src,candidate)
        gains=[observed[k]-v for k,v in evidence.items()]
        if min(gains)<-.08 or sum(gains)<.075:continue
        delta=sum(gains)+.04*(voice.fluency(candidate)-voice.fluency(original))
        if delta>threshold:best,threshold=candidate,delta
    return best
