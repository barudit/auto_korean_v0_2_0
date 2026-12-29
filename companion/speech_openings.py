"""Reuse a speaker's consistent opening line without changing the rest."""
import re
from collections import Counter,defaultdict
from display_pipeline import TOKENS,display_valid
from translation_rules import validate_terms
from meaning_guard import warning

PAIR=re.compile(r'^([^.!?。！？…\n]{1,24})([!?！？])\s*([^.!?。！？…\n]{3,96}[.!?。！？]?)$')
def split(text):
    m=PAIR.fullmatch(text)
    if m and m[1].strip() and m[3].strip():
        return m[1].strip().casefold(),('!' if m[2] in '!！' else '?'),m[3]

class Openings:
    def __init__(self,rows):
        votes=defaultdict(Counter)
        seen=set()
        for who,s,t in rows:
            if not who or not who.startswith('speech.') or not t:continue
            a=split(s)
            if not a:continue
            b=split(t)
            if not b or a[1]!=b[1] or not re.fullmatch('[가-힣 ]{1,20}',b[0]):continue
            k=(who,*a[:2])
            if (k,b[2],b[0]) in seen:continue
            seen.add((k,b[2],b[0]))
            votes[k][b[0]]+=1
        self.words={}
        for k,counts in votes.items():
            word,n=counts.most_common(1)[0]
            if n>=2 and n==sum(counts.values()):self.words[k]=word

def improve(ctx,src,tgt,phrases,catalog):
    if not tgt or not ctx.startswith(('STRINGS.CHARACTERS.','DIALOGUE.')) or TOKENS.search(src):return tgt
    a=split(src)
    if not a:return tgt
    b=split(tgt)

    from game_catalog import family,key
    from phrase_learner import owner
    candidates=set()
    for model,who in ((phrases,owner(ctx)),(catalog,family(ctx))):
        table=getattr(model,'openings',None)
        if table:
            word=table.words.get((who,*a[:2]))
            if word:candidates.add(word)
    if len(candidates)!=1:return tgt
    word=candidates.pop()
    if warning(a[0],word):return tgt
    # Only use an independently attested, complete line from this speaker.
    endings=set()
    if catalog:
        line=getattr(catalog,'labels',{}).get(family(ctx),{}).get(key(a[2]))
        if line and not warning(a[2],line):endings.add(line)
    if phrases:
        from phrase_learner import format_key
        if getattr(phrases,'labels',{}).get((owner(ctx),format_key(a[2]))):
            line=phrases.predict(ctx,a[2])
            if line and not warning(a[2],line):endings.add(line)
    if len(endings)==1:
        tail=endings.pop()
        if ('?' in tail or '？' in tail)!=bool(re.search('[?？]',a[2])):return tgt
    elif b and a[1]==b[1]:
        tail=b[2]
    else:return tgt
    if word in tail:return tgt
    new=word+a[1]+' '+tail
    if not display_valid(src,new) or warning(src,new):return tgt
    try:validate_terms(src,new,ctx)
    except ValueError:return tgt
    from refinement import penalty
    return new if penalty(src,new,ctx)<=penalty(src,tgt,ctx) else tgt
