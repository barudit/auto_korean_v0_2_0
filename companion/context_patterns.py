"""Conservative reusable language patterns. All generated outputs stay drafts."""
import re
from translation_rules import profile_id,exact_term,validate_terms
from display_pipeline import display_valid
from translation_memory import NUMBERS,FORMAT

def scope(ctx):
    parts=ctx.split('.')
    if ctx.startswith('CUSTOM_UI.') and len(parts)>2:return parts[1][:96]
    return ''

def role(ctx):
    return profile_id(ctx)+':'+(ctx if ctx.startswith(('CUSTOM_UI.','STRINGS.','DIALOGUE.')) else scope(ctx))

def number_frame(memory,ctx,src):
    values=NUMBERS.findall(src)
    # Multi-column forms need evidence for constants and independent fields.
    # NumericForms handles them before the worker is queued.
    if len(values)!=1 or FORMAT.search(src) or len(src)>180:return
    with memory.lock:
        rows=memory.db.execute("""SELECT source,target FROM memory m WHERE context=? AND status='approved'
            AND NOT EXISTS(SELECT 1 FROM review_holds h WHERE h.context=m.context AND h.source_hash=m.source_hash)
            LIMIT 64""",(ctx,)).fetchall()
    candidates=set()
    for source,target in rows:
        if FORMAT.search(source):continue
        if NUMBERS.sub('#',source)!=NUMBERS.sub('#',src):continue
        if NUMBERS.findall(source)!=NUMBERS.findall(target) or len(NUMBERS.findall(source))!=len(values):continue
        if len(set(NUMBERS.findall(source)))<len(values):continue
        if re.search(r'\d(?:은|는|이|가|을|를|과|와)',target):continue
        it=iter(values)
        candidates.add(NUMBERS.sub(lambda _:next(it),target))
    if len(candidates)==1:return candidates.pop()

NOUN={'箱':'상자','チェスト':'상자','木箱':'나무 상자','box':'상자','chest':'상자','箱子':'상자',
      'bone':'뼈','骨':'뼈','魚':'생선','魚の骨':'생선 뼈','月':'달','釣り竿':'낚싯대','釣竿':'낚싯대','竿':'낚싯대','fishing rod':'낚싯대',
      'bottle':'병','glass bottle':'유리병','bucket':'양동이','coat':'외투','jacket':'재킷','stone':'돌','道具':'도구',
      '光':'빛','水':'물','火':'불','木材':'목재','食料':'식량','食べ物':'먹을 것','石':'돌',
      '食物':'음식','武器':'무기','燃料':'연료','草':'풀','氷':'얼음','ロープ':'밧줄','薪':'장작','剣':'검'}
for ko,terms in [
 ('모자','hat|帽子|帽'),('꽃','flower|花'),('화분','flower pot|花盆|植木鉢'),('등불','lantern|灯笼|ランタン'),
 ('나뭇가지','twigs|twig|branches|branch|树枝|小枝'),('도끼','axe|斧头|斧'),('삽','shovel|铲子|シャベル'),
 ('보석','gem|宝石'),('숲','forest|森林|森'),('마법서','spellbook|magic book|魔法书|魔法の本'),
 ('정원','garden|花园|庭園'),('깃털','feather|羽毛|羽根'),('꽃잎','petals|petal|花瓣|花びら'),
 ('배낭','backpack|背包|リュック'),('반지','ring|戒指|指輪'),('열쇠','key|钥匙|鍵')]:
    for term in terms.split('|'):NOUN[term]=ko
MOD={'赤い':'붉은','青い':'푸른','白い':'하얀','緑の':'초록','黒い':'검은','冬の':'겨울','夏の':'여름',
     '红色的':'붉은','白色的':'하얀','黑色的':'검은','蓝色的':'푸른','木头做的':'나무','赤色の':'붉은',
     'sturdy':'튼튼한','frosted':'서리 낀','sparkling':'반짝이는','suspicious':'수상한','铁制':'철제'}
for ko,terms in [
 ('낡은','old|worn|破旧的|古い'),('작은','small|tiny|小小的|小さな'),('커다란','large|big|巨大的|大きな'),
 ('가시 돋친','thorny|带刺的|とげのある'),('은빛','silver|银色的|銀色の'),('황금','golden|金色的|金色の'),
 ('얼어붙은','frozen|冰冻的|凍った'),('고대','ancient|远古的|古代の'),('달빛','moonlight|moonlit|月光|月明かりの'),
 ('나무','wooden|木制|木製の'),('마법','magic|魔法|魔法の'),('겨울','winter|冬日|冬の')]:
    for term in terms.split('|'):MOD[term]=ko

SEASONS={word:ko for ko,words in [('봄','spring 春 春天 春季'),('여름','summer 夏 夏天 夏季'),('가을','autumn fall 秋 秋天 秋季'),('겨울','winter 冬 冬天 冬季')] for word in words.split()}
def seasonal(word):
    for pattern,end in ((r'(?:the )?(?:arrival|coming) of ([a-z]+)|([春夏秋冬][天季]?)(?:の訪れ|の到来|的到来|的到來|来临|來臨)','의 도래'),
                        (r'(?:the )?end of ([a-z]+)|([春夏秋冬][天季]?)(?:の終わり|的结束|的結束)','의 끝'),
                        (r'(?:the )?(?:beginning|start) of ([a-z]+)|([春夏秋冬][天季]?)(?:の始まり|的开始|的開始)','의 시작')):
        match=re.fullmatch(pattern,word.casefold())
        if match:
            season=SEASONS.get(match[1] or match[2])
            if season:return season+end

NOUN.update({'mushroom':'버섯','mushrooms':'버섯','footprints':'발자국','脚印':'발자국','足跡':'발자국','工具':'도구',
             'rising tide':'밀물','falling tide':'썰물','high tide':'만조','low tide':'간조'})
MOD.update({'iron':'철제','metal':'금속','stone':'돌','suspicious looking':'수상한','suspicious-looking':'수상한',
            'strange':'이상한','奇怪的':'이상한','奇妙な':'기묘한','树枝做的':'나뭇가지로 만든','石头做的':'돌로 만든',
            '木头做的':'나무로 만든','lost':'잃어버린','丢失的':'잃어버린','失くした':'잃어버린'})

def noun(memory,word):
    if not word:return
    if exact_term(word):return exact_term(word)
    pair=memory.reusable_approved('STRINGS.NAMES.__TERM',word)
    if pair and re.fullmatch('[가-힣 ]{1,20}',pair['target']):return pair['target']
    return NOUN.get(word.casefold())

def subject(word):
    return word+('이' if (ord(word[-1])-44032)%28 else '가')

def field_speech(memory,ctx,src):
    """Closed constructions. Refuse unknown nouns, extra clauses and unsupported quantities."""
    if not ctx.startswith(('DIALOGUE.','STRINGS.CHARACTERS.')):return
    body=src.rstrip('.?!。？！')
    who=profile_id(ctx)
    missing=re.fullmatch(r'(?:あと|还差|还缺|再要)?(\d+)(個|本|枚|人|匹|羽|つ|个|只|块|根)(?:足りない|不足|足りません)',body)
    if missing:
        unit={'個':'개','本':'개','枚':'장','人':'명','匹':'마리','羽':'마리','つ':'개','个':'개','只':'마리','块':'개','根':'개'}[missing[2]]
        count=missing[1]+unit
        if who=='WX78':return count+' 부족.'
        return subject(count)+(' 모자라구나.' if who=='SUKI' else ' 모자라.')
    location=re.fullmatch(r"(?:私の|僕の|俺の|我的|where(?: is|'s) my )(.{1,22}?)(?:はどこ(?:だ|ですか)?|在哪里|在哪儿)?",body,re.I)
    if location and (body.lower().startswith('where') or re.search('はどこ|在哪里|在哪儿',body)):
        obj=noun(memory,location[1])
        if obj:return '내 '+obj+('은' if (ord(obj[-1])-44032)%28 else '는')+' 어디 갔지?'
    need=re.fullmatch(r'(もっと|さらに)?(.{1,20})が必要(?:だ|です)?',body)
    if need:
        obj=noun(memory,need[2])
        if obj:
            more=' 더' if need[1] else ''
            if who=='WX78':return obj+more+' 필요.'
            return subject(obj)+more+{'WILSON':' 필요하겠군.','SUKI':' 필요하구나.'}.get(who,' 필요해.')
    lack=re.fullmatch(r'(.{1,16})(?:がない|が足りない|がありません)',body)
    if lack:
        obj=noun(memory,lack[1])
        if obj:return subject(obj)+(' 부족해.' if body.endswith('足りない') else ' 없어.')

def compose(memory,ctx,src):
    if exact_term(src):return exact_term(src)
    from display_pipeline import duration
    unit=duration(src)
    if unit:return unit
    if FORMAT.search(src) or len(src)>180:return
    speech=field_speech(memory,ctx,src)
    if speech:return speech
    if NUMBERS.search(src):return number_frame(memory,ctx,src)
    word=re.sub('^(?:a|an|the) +','',src.strip(),flags=re.I)
    if ctx.startswith(('STRINGS.NAMES.','CUSTOM_UI.','STRINGS.UI.')) and len(word)<=48:
        season=seasonal(word)
        if season:return season
        if word.lower() in ('rising tide','falling tide','high tide','low tide'):return NOUN[word.lower()]
        for prefix in sorted(MOD,key=len,reverse=True):
            ko=MOD[prefix]
            if not word.casefold().startswith(prefix):continue
            rest=word[len(prefix):]
            if prefix.isascii() and not rest.startswith(' '):continue
            value=noun(memory,rest.strip())
            if value:return ko+' '+value
            material=re.fullmatch(r' (iron|stone|metal|wooden) ([a-z ]{2,24})',rest.casefold())
            if material and prefix not in ('iron','stone','metal','wooden'):
                value=noun(memory,material[2])
                if value:return ko+' '+MOD[material[1]]+' '+value
    if not ctx.startswith(('STRINGS.CHARACTERS.','DIALOGUE.')):return
    who=profile_id(ctx)
    request=re.fullmatch(r"(?:I need (?:more |some )?|我需要(?:更多的)?)([^.!?。！？]+)[.!?。！？]?",src,re.I)
    if request:
        obj=noun(memory,request[1])
        if not obj:return
        particle='이' if (ord(obj[-1])-44032)%28 else '가'
        more=' 더' if re.search(r'more |更多',src,re.I) else ''
        if who=='WX78':return obj+more+' 필요.'
        end={'SUKI':'필요하구나.','WILSON':'필요하겠군.','WENDY':'필요해.','WILLOW':'필요해!'}.get(who,'필요해.')
        return obj+particle+more+' '+end
    fire=re.fullmatch(r'(?:the |this )?(?:camp)?fire (?:is |’s )?(?:about to go out|dying out)|火快(?:要)?灭了|火が消えそうだ',src.rstrip('.!。！'),re.I)
    if fire:return {'WX78':'화염 소멸 임박.','WILSON':'불이 곧 꺼지겠군!','SUKI':'불이 곧 꺼지겠구나.'}.get(who,'불이 곧 꺼지겠어!')

def suggest(memory,ctx,src):
    value=compose(memory,ctx,src)
    if not value or not display_valid(src,value):return
    try:validate_terms(src,value,ctx)
    except ValueError:return
    return value
