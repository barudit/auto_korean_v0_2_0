"""Re-rank alternatives without overwriting reviews, newer drafts or holds."""
import re,time
from dataclasses import dataclass
from display_pipeline import display_valid,TOKENS
from translation_rules import assess,correct_terms,validate_terms,exact_term

@dataclass(frozen=True)
class Revision:
    lang:str
    source:str
    context:str
    target:str
    tag:str

def penalty(src,tgt,ctx):
    if not display_valid(src,tgt):return 1000
    cost=assess(src,tgt,ctx)['review_priority']
    if re.search(r'(^|\s)(?:www\.|https?://)|공급 업체|사이트맵|^\(주\)$|로그인',tgt):cost+=100
    if re.search(r'([가-힣]{2,})\s+\1(?:\s|$)',tgt) and len(src.split())==len(set(src.lower().split())):cost+=60
    if re.search(r'(.{2,8})\1{2}',tgt):cost+=65
    from meaning_guard import warning
    if warning(src,tgt):cost+=65
    if ctx.startswith('STRINGS.NAMES.') and tgt.endswith(('.','。')):cost+=10
    return cost

def alternatives(base,lang,src,ctx):
    if TOKENS.search(src) or len(src)>160 or '\n' in src:return []
    route=base.routes.get(lang)
    if route is None:return []
    return [h.value.strip() for h in route.hypotheses(src,3 if ctx.startswith(('DIALOGUE.','STRINGS.CHARACTERS.')) else 2)]

def choose(src,ctx,original,options):
    best=original
    score=penalty(src,original,ctx)
    short_only=assess(src,original,ctx)['review_reasons']==['원문보다 지나치게 짧음']
    if short_only and score==35:return original
    for output in options:
        if not output:continue
        candidate=correct_terms(src,output)
        if ctx.startswith('STRINGS.NAMES.'):candidate=candidate.rstrip('.。')
        from boilerplate import boilerplate
        if not display_valid(src,candidate) or boilerplate(src,candidate):continue
        try:validate_terms(src,candidate,ctx)
        except ValueError:continue
        value=penalty(src,candidate,ctx)
        # Retain already translated nouns instead of swapping them for a transliteration.
        if ctx.startswith('STRINGS.NAMES.'):
            known=re.findall('[가-힣]+',original)
            if known and not any(word in candidate for word in known):continue
        if value<score:best,score=candidate,value
    return best

def revise(service,job):
    s,c=job.source,job.context
    try:
        if service.engine_tag(c)!=job.tag:return
        options=alternatives(service.backend.baseline,job.lang,s,c)
        best=choose(s,c,job.target,[job.target]+options)
        if service.phrases:
            from alignment import select
            best=select(service.phrases.alignment,service.phrases.voice,c,s,best,options)
            # A new language must pass independent validation before it may change a draft.
            extra=service.lexical.get(job.lang) if job.lang=='ja' else None
            if extra:
                from parallel_speech import improve
                best=improve(extra,service.phrases.voice,c,s,best,options)
        from boilerplate import boilerplate
        if boilerplate(s,best):return
        with service.memory.lock:
            row=service.memory.get(c,s)
            if not row or row['status']!='draft' or row['target']!=job.target or service.memory.get_hold(c,s):return
            info=service.memory.get_quality(c,s)
            if info.get('engine_tag')!=job.tag or service.engine_tag(c)!=job.tag:return
            if best!=job.target:
                service.memory.put(c,s,best,job.lang,provenance='draft-reranked',commit=False)
                info['engine']='reranked'
                service.stats['replaced']+=1
            info.update(refined=True,alternatives=len(options),risk=penalty(s,best,c))
            service.memory.set_quality(c,s,info)
            service.stats['refined']+=1
    finally:
        with service.lock:service.revising.pop((c,s),None)
