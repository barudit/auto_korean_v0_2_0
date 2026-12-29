"""Conservative surface edits for machine dialogue only."""
import re
from display_pipeline import display_valid,TOKENS
from translation_rules import validate_terms
from meaning_guard import warning

# Preserve modality and tense; do not turn declaratives into questions.
QUESTIONS={'할 수 있습니까':('할 수 있어','할 수 있나','할 수 있니'),
           '입니까':('이야','인가','이니'), '합니까':('해','하나','하니'),
           '있습니까':('있어','있나','있니'), '없습니까':('없어','없나','없니'),
           '됩니까':('돼','되나','되니'),'아닙니까':('아니야','아닌가','아니니')}
STATEMENTS={
    '야 합니다':('야 해','야 한다'),
    '야 한다':('야 해','야 한다'),
    '수 있다':('수 있어','수 있다','수 있군','수 있구나'),
    '수 없다':('수 없어','수 없다','수 없군','수 없구나'),
    '고 있다':('고 있어','고 있다','고 있군','고 있구나'),
    '쉽습니다':('쉬워','쉽다','쉽군','쉽구나'),
    '어렵습니다':('어려워','어렵다','어렵군','어렵구나'),
    '느낍니다':('느껴','느낀다','느끼는군','느끼는구나'),
    '만듭니다':('만들어','만든다','만드는군','만드는구나'),
    '보인다':('보여','보인다','보이는군','보이는구나'),
    '같다':('같아','같다','같군','같구나'),
    '좋아한다':('좋아해','좋아한다','좋아하는군','좋아하는구나'),
    '것이다':('거야','거다','것이군','것이구나'),
}
def surface(voice,who,ctx,src,tgt):
    if not tgt or voice.examples.get(who,0)<40 or len(src)>160 or TOKENS.search(src):return tgt
    if not display_valid(src,tgt) or re.search('[A-Za-z\n]',tgt):return tgt
    text=tgt.rstrip('.!?。！？…~ ')
    if not text or re.search('[.!?。！？]',text):return tgt
    tail=tgt[len(text):]
    q=bool(re.search('[?？]',tail))
    if q!=bool(re.search('[?？]',src)):return tgt
    text=re.sub(r'([가-힣]야)(?=한다|합니다)',r'\1 ',text)
    text=re.sub(r'([가-힣]고)(?=있다|있습니다)',r'\1 ',text)
    text=re.sub(r'(?<= )수(?=있다|없다|있습니다|없습니다|있습니까|없습니까)','수 ',text)
    text=re.sub(r'^(나는|우리는)(이 |그 |이런 |그런 )',r'\1 \2',text)
    tails=voice.questions[who] if q else voice.tails[who]
    if who!='speech.WX78' and voice.tails[who]['니다']+voice.tails[who]['니까']<.15*voice.examples[who]:
        for before,opts in (QUESTIONS if q else STATEMENTS).items():
            if not opts or not text.endswith(before):continue
            start=text[:-len(before)]
            if before.startswith(('수 ','것','같다')) and not start.endswith(' '):break
            if before.startswith(('야 ','고 ')) and (not start or start.endswith(' ')):break
            variants=[]
            for opt in opts:
                if before=='입니까' and start.endswith(('아닙','입')):continue
                if before=='입니까':
                    if not start or not '가'<=start[-1]<='힣':continue
                    if (ord(start[-1])-44032)%28==0:opt={'이야':'야','인가':'인가','이니':'니'}[opt]
                val=start+opt
                # Demand evidence for the speaker's terminal form, not just global frequency.
                if tails[val[-1]]<(.003 if q else .025)*voice.examples[who] or tails[val[-2:]]<2:continue
                score=sum(tails[val[-n:]]**.5 for n in (1,2,3) if len(val)>=n)+voice.fluency(val)
                variants.append((score,val))
            if variants:text=max(variants)[1]
            break
    result=text+tail
    if result==tgt or not display_valid(src,result) or warning(src,result):return tgt
    try:validate_terms(src,result,ctx)
    except ValueError:return tgt
    return result
