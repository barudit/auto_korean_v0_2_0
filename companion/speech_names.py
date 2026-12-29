"""Restore game nouns left in English by local or pivot translation."""
import re
from collections import Counter,defaultdict
from display_pipeline import display_valid,TOKENS
from translation_rules import validate_terms
from meaning_guard import warning

WORD=re.compile(r"(?<![\w'-])([A-Za-zÀ-ÖØ-öø-ÿ]{3,32})(?![a-zA-ZÀ-ÖØ-öø-ÿ0-9_'-])( (?:으로|로|는|은|을|를|과|와|가|이|의)(?![가-힣])|[가-힣]*)")
EN=re.compile(r"(?<![a-zà-öø-ÿ'-])[a-zà-öø-ÿ]{3,32}(?![a-zà-öø-ÿ'-])")
KO=re.compile('[가-힣]{1,14}(?: [가-힣]{1,14}){0,2}')
PARTICLES=(('으로','로'),('은','는'),('을','를'),('이','가'),('과','와'))
SKIP=set("and are the was has that this what those their you they our its mine can will may him for she his her how yes not too new any all long off out why about one there with now made just take give find see get look nice sad more down back make who from time good well must turn have your use like into need very some over want here come could would still little big old only then such away does should where".split())
POST=set('은 는 이 가 을 를 와 과 의 도 에 에서 으로 로 에게 들 들이 들은 들을 만 처럼 랑 이랑 까지 보다 한테'.split())
ALIASES={'turkey':('터키',),'anchor':('앵커',),'anchors':('앵커',),'pig':('피그',),'pigs':('피그',)}
def inflect(noun,post):
    if post.startswith(('가되','이되','가된','이된','가될','이될','를위','을위','는더','은더')):
        return inflect(noun,post[0])+' '+post[1:]
    batchim=(ord(noun[-1])-44032)%28
    for a,b in PARTICLES:
        if post in (a,b):return a if batchim and not (b=='로' and batchim==8) else b
    if post.startswith('이') and post[1:] in ('야','다','지','고','네','군','구나','라','라서','라고'):
        if not batchim:return post[1:]
    return post

class SpeechNames:
    def __init__(self,rows):
        explicit={}
        chars=set()
        hits=defaultdict(Counter)
        totals=Counter()
        samples=set()
        for ctx,s,t in rows:
            if ctx.startswith(('STRINGS.NAMES.','STRINGS.CHARACTER_NAMES.')):
                w=s.lower()
                if EN.fullmatch(w) and w not in SKIP:
                    if explicit.setdefault(w,t)!=t:explicit[w]=''
                    if ctx.startswith('STRINGS.CHARACTER_NAMES.'):chars.add(w)
                continue
            if not ctx.startswith(('STRINGS.CHARACTERS.','DIALOGUE.')) or len(s)>120 or (s,t) in samples:continue
            samples.add((s,t))
            words=set(EN.findall(s.lower()))-SKIP
            if not words:continue
            nouns=set()
            for token in re.findall('[가-힣]{2,10}',t):
                nouns.add(token)
                for i in (1,2):
                    if len(token)>=2+i and token[-i:] in POST:nouns.add(token[:-i])
            totals.update(words)
            for word in words:hits[word].update(nouns)
        self.labels={w:t for w,t in explicit.items() if KO.fullmatch(t)}
        self.trusted=set(chars)
        for w,counts in hits.items():
            # Pool regular plurals only when both forms already point at the
            # same Korean noun. Do not strip a final s from arbitrary words.
            other=w[:-1] if w.endswith('s') else w+'s'
            total=totals[w]
            if (len(other)>=4 and counts and hits.get(other) and total>=2 and totals[other]>=2
                    and counts.most_common(1)[0][0]==hits[other].most_common(1)[0][0]):
                counts=counts+hits[other]
                total+=totals[other]
            if w in explicit:
                if explicit[w] and counts[explicit[w]]>=3:self.trusted.add(w)
                continue
            if total<8 or len(w)<4 or not counts:continue
            top,n=counts.most_common(1)[0]
            if n<7 or n<total*.68 or len(top)>6:continue
            if any(k!=top and v>=n*.7 for k,v in counts.items()):continue
            # Noun must occur with different case particles, not just as an invariant verb.
            if sum(top+suffix in counts for suffix in POST)<2:continue
            self.labels[w]=top
            self.trusted.add(w)

    def restore(self,ctx,src,tgt):
        if not tgt or not ctx.startswith(('STRINGS.CHARACTERS.','DIALOGUE.')) or len(src)>180 or TOKENS.search(src):return tgt
        words=set(EN.findall(src.lower()))
        pivot=bool(re.search('[一-鿿ぁ-ヿ]',src))
        def replace(m):
            raw,post=m.groups()
            word=raw.lower()
            if word not in words and not (pivot and word in self.trusted):return m[0]
            noun=self.labels.get(word)
            if not noun or noun in tgt:return m[0]
            return noun+inflect(noun,post.strip())
        result=WORD.sub(replace,tgt)
        for word in sorted(words.intersection(ALIASES)):
            noun=self.labels.get(word)
            if not noun or word not in self.trusted or noun in result:continue
            if word=='turkey' and not re.search(r'\b(?:a|the|that|this|my|your|roast|wild|like a) turkey\b',src,re.I):continue
            for alias in ALIASES[word]:
                result=re.sub(r'(?<!\w)'+alias+r'([가-힣]*)(?!\w)',lambda m:noun+inflect(noun,m[1]) if not m[1] or m[1] in POST else m[0],result)
        if result==tgt or not display_valid(src,result) or (warning(src,result) and not warning(src,tgt)):return tgt
        try:validate_terms(src,result,ctx)
        except ValueError:return tgt
        return result
