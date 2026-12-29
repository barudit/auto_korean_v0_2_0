"""Configurable terminology, speaker profiles and review prioritization."""
import json,re,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
_cache={}

def config(name,default):
    p=HERE/name
    try:
        now=time.monotonic()
        entry=_cache.get(name)
        if entry and now-entry[2]<.25:return entry[1]
        stamp=p.stat().st_mtime_ns
        data=entry[1] if entry and entry[0]==stamp else json.loads(p.read_text('utf-8-sig'))
        _cache[name]=(stamp,data,now)
        return data
    except (OSError,ValueError):return default

def profile_id(context):
    profiles=config('speaker_profiles.json',{})
    if context in profiles or re.fullmatch("[A-Z][A-Z0-9_]{1,60}",context):return context
    # Match a named speaker before examining the item or the screen path.
    match=re.match(r'^(?:STRINGS\.CHARACTERS\.|DIALOGUE\.)([A-Za-z0-9_]+)(?:\.|$)',context)
    if match:
        speaker=match[1].upper()
        if speaker in profiles:return speaker
        for key,p in profiles.items():
            if key not in ('UI','OTHER') and any(a.upper()==speaker for a in p.get('context_aliases',[])):return key
        return speaker
    upper=context.upper()
    for key,p in profiles.items():
        if key in ('UI','OTHER'):continue
        if any(alias.upper() in upper for alias in p.get('context_aliases',[key])):return key
    return 'UI'if any(x in context for x in ('UI.','CUSTOM_UI','NAMES.','RECIPE_DESC.'))else'OTHER'

def source_has(text,term):
    if re.search('[A-Za-z]',term) and not re.search('[\u3400-\u9fff]',term):
        return bool(re.search(r'(?<![A-Za-z])'+re.escape(term)+r'(?![A-Za-z])',text,re.I))
    return term in text

from functools import lru_cache
@lru_cache(maxsize=2048)
def _terms(source,stamp):
    return tuple(r for r in config('terminology.json',{'terms':[]}).get('terms',[]) if any(source_has(source,s)for s in r['sources']))

def active_terms(source):
    rules=config('terminology.json',{'terms':[]})
    if len(source)>512:return _terms.__wrapped__(source,0)
    return _terms(source,_cache.get('terminology.json',(0,))[0])

def exact_term(source):
    for r in active_terms(source):
        if any(source.casefold()==s.casefold()for s in r['sources']):return r['target']
    return None

def correct_terms(source,target):
    if not isinstance(target,str):return target
    for r in active_terms(source):
        for alias in sorted(r.get('output_aliases',[]),key=len,reverse=True):target=target.replace(alias,r['target'])
    return target

def term_issues(source,target,context=''):
    compact=re.sub(r'\s+','',target)
    strict=any(x in context for x in ('NAMES.','RECIPE_DESC.','CUSTOM_UI','UI.'))or exact_term(source)is not None
    return [{'term':r['target'],'strict':strict or r.get('strict_in_dialogue',False)}for r in active_terms(source)if re.sub(r'\s+','',r['target'])not in compact]

def validate_terms(source,target,context):
    errors=[r['term']for r in term_issues(source,target,context)if r['strict']]
    if errors:raise ValueError('Locked terminology missing: '+', '.join(errors))

def assess(source,target,context,held_reason=None):
    reasons=[];priority=10
    if held_reason:reasons.append(held_reason);priority+=65
    terms=term_issues(source,target,context)
    if terms:reasons.append('용어 사전 확인: '+', '.join(r['term']for r in terms));priority+=35
    if re.search(r'([가-힣]{2,})\s+\1(?:\s|$)',target) and len(source.split())==len(set(source.lower().split())):
        reasons.append('의심스러운 중복 번역');priority+=40
    if re.search(r'(^|\s)(?:www\.|https?://)|공급 업체|사이트맵|^\(주\)$|로그인|제품정보',target) and not re.search(r'log ?in|sign ?in|登录|登入|ログイン|supplier|product info',source,re.I):
        reasons.append('문맥과 무관한 상용 문구 의심');priority+=45
    from boilerplate import boilerplate
    if boilerplate(source,target):reasons.append('관련 없는 자동 생성 안내 문구');priority+=90
    from meaning_guard import warning
    issue=warning(source,target)
    if issue:reasons.append(issue);priority+=45
    if re.search('[\u3400-\u9fff]',target):reasons.append('번역 결과에 중국어가 남음');priority+=30
    visible=re.sub(r'<[^>]*>|\{[^}]*\}|%(?:\d+\$)?[-+#0]*(?:\d+|\*)?(?:\.(?:\d+|\*))?[cdiouxXeEfgGqs%]','',target)
    shortcuts={'ctrl','shift','enter','space','escape','backspace','delete','mouse'}
    leftovers=[word for word in re.findall(r'[A-Za-z]{4,}',visible)if word.lower()not in shortcuts]
    if '뚱 베어' in target or re.search(r'\b(axe|hat|gem|pig|rat|ice|red|fox|bow|log|key)\b',visible,re.I):
        reasons.append('짧은 외국어 또는 분절 오역 의심');priority+=40
    if leftovers:reasons.append('영문 잔여 확인: '+', '.join(leftovers[:4]));priority+=20
    if len(target)<max(2,len(source)*.35):reasons.append('원문보다 지나치게 짧음');priority+=25
    if len(target)>max(30,len(source)*4):reasons.append('번역이 지나치게 길어짐');priority+=20
    p=config('speaker_profiles.json',{}).get(profile_id(context),{})
    if p.get('voice')=='casual' and re.search(r'(습니다|십시오)[.!?。]?$ ',target+' '):reasons.append('화자 말투 확인');priority+=10
    return {'review_priority':min(100,priority),'review_reasons':reasons,'speaker_profile':profile_id(context),'priority_is_calibrated_probability':False}
