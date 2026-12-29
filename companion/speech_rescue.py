"""Bounded rescue for speech when local MT returned no usable text."""
import re
from speech_openings import split
from boilerplate import boilerplate
from display_pipeline import display_valid,TOKENS
from translation_rules import validate_terms
from meaning_guard import warning

# These are complete reactions. Never perform a substring replacement.
REACTIONS={}
for ko,aliases in (
    ('그만해','stop it|cut it out|やめて|やめろ|やめてよ|住手|停下|别这样'),
    ('도와줘','help me|助けて|救命|帮帮我'),
    ('조심해','watch out|be careful|気をつけて|小心|当心'),
    ('도망쳐','run away|逃げて|逃げろ|快跑|快逃'),
    ('기다려','wait|wait a minute|待って|ちょっと待って|等等|等一下'),
    ('아파','it hurts|痛い|好痛|好疼'),
    ('불이야','火事だ|着火了'),
    ('너무 추워','too cold|寒すぎる|太冷了'),
    ('너무 더워','too hot|暑すぎる|太热了'),
    ('너무 뜨거워','熱すぎる|太烫了'),
    ('너무 어두워','too dark|暗すぎる|太黑了'),
    ('너무 밝아','too bright|明るすぎる|太亮了'),
    ('너무 무거워','too heavy|重すぎる|太重了'),
    ('너무 멀어','too far|too far away|遠すぎる|太远了')):
    for alias in aliases.split('|'):REACTIONS[alias]=ko

def reaction(who,s,ctx):
    if who=='speech.WX78':
        if s!=s.upper():return
        m=re.fullmatch(r'([A-Z]+) (UPGRADED|DOWNGRADED|DAMAGED|RESTORED|DESTROYED|ACTIVATED|DEACTIVATED|OVERLOADED)([.!]?)',s)
        if not m:return
        part={'EXOSKELETON':'외골격','SYSTEM':'시스템','CIRCUIT':'회로','BATTERY':'배터리','MODULE':'모듈','SHIELD':'보호막','ARMOR':'장갑','PROCESSOR':'처리 장치','SENSOR':'감지기'}.get(m[1])
        if part:
            state={'UPGRADED':'성능 향상','DOWNGRADED':'성능 저하','DAMAGED':'손상','RESTORED':'복구','DESTROYED':'파괴','ACTIVATED':'활성화','DEACTIVATED':'비활성화','OVERLOADED':'과부하'}
            return part+' '+state[m[2]]+m[3]
        return
    if who not in ('speech.GENERIC','speech.WILSON','speech.WILLOW','speech.WURT','speech.WEBBER','speech.WALTER','speech.WENDY','speech.WINONA'):return
    if s.endswith(('!','！')):
        value=REACTIONS.get(s[:-1].strip().casefold())
        if value in ('너무 추워','너무 더워') and '.DESCRIBE.' in ctx:
            if re.search(r'\.DESCRIBE\.(?:WINTER|SUMMER|WEATHER|SNOW|RAIN|HEATWAVE)(?:\.|$)',ctx):pass
            elif re.search(r'\.DESCRIBE\.(?:DUMBBELL|HEATROCK|ICE|FROZEN|HOTSPRING|LAVA|FIRE|COLD|THERMAL|BLUEGEM|REDGEM|FOOD|SOUP|TEA|DRINK|WEAPON|SWORD|ARMOR|HAT|CHEST|BOTTLE|POT|ROCK)',ctx):
                value='너무 차가워' if value=='너무 추워' else '너무 뜨거워'
        if value:return value+'!'

def unusable(src,tgt):
    return (not tgt or boilerplate(src,tgt) or not display_valid(src,tgt)
            or '뚱 베어' in tgt or bool(re.search(r'자주 묻는 질문|토토사이트|^기타 제품$',tgt)))

def rescue(ctx,src,phrases,catalog):
    if not ctx.startswith(('STRINGS.CHARACTERS.','DIALOGUE.')) or TOKENS.search(src) or len(src)>128:return
    from game_catalog import family,key
    from phrase_learner import owner
    who=owner(ctx)
    a=split(src)
    if a:
        heads=set()
        for model,actor in ((phrases,who),(catalog,family(ctx))):
            table=getattr(model,'openings',None)
            if table:
                word=table.words.get((actor,*a[:2]))
                if word:heads.add(word)
        if len(heads)!=1:return
        head=heads.pop()
        if warning(a[0],head):return
        source=a[2]
        endings=set()
        if phrases:
            line=phrases.predict(ctx,source)
            if line:endings.add(line)
        if catalog:
            line=catalog.labels.get(family(ctx),{}).get(key(source))
            if line:endings.add(line)
        if len(endings)>1:return
        tail=endings.pop() if endings else reaction(who,source,ctx)
        if not tail or warning(source,tail) or not display_valid(source,tail):return
        if bool(re.search('[?？]',source))!=bool(re.search('[?？]',tail)):return
        result=head+a[1]+' '+tail
    else:result=reaction(who,src,ctx)
    if unusable(src,result) or warning(src,result) or re.search('[A-Za-z]',result):return
    try:validate_terms(src,result,ctx)
    except ValueError:return
    return result
