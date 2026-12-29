"""Learn Korean dialogue endings and local fluency only from reviewed examples."""
import re,math
from collections import Counter,defaultdict
from display_pipeline import display_valid,TOKENS
from translation_rules import validate_terms
from phrase_learner import owner
ENDINGS={
    '수 없습니다':('수 없어','수 없군','수 없구나','수 없다'),
    '수 있습니다':('수 있어','수 있군','수 있구나','수 있다'),
    '것입니다':('거야','거다','거란다','것이군'),
    '것 같습니다':('것 같아','것 같군','것 같구나','것 같다'),
    '입니다':('이야','이다','이군','이구나'),
    '있습니다':('있어','있다','있군','있구나'),
    '없습니다':('없어','없다','없군','없구나'),
    '아닙니다':('아니야','아니다','아니군','아니구나'),
    '같습니다':('같아','같다','같군','같구나'),
    '좋습니다':('좋아','좋다','좋군','좋구나'),
    '필요합니다':('필요해','필요하다','필요하군','필요하구나'),
    '않습니다':('않아',),
    '했습니다':('했어','했다','했군','했구나'),
    '었습니다':('었어','었다','었군','었구나'),
    '았습니다':('았어','았다','았군','았구나'),
    '됩니다':('돼','된다','되는군','되는구나'),
    '보입니다':('보여','보인다','보이는군','보이는구나'),
    '합니다':('해',),
    '겠습니다':('겠어','겠다','겠군','겠구나'),
}
def clean(t):return re.sub(r'\s+',' ',t.strip().rstrip('.!?。！？…~ '))
def syllables(t):return ''.join(re.findall('[가-힣 ]',t))
def adjust(stem,ending):
    if ending not in ('이야','이다','이군','이구나'):return ending
    if not stem or not '가'<=stem[-1]<='힣':return
    if (ord(stem[-1])-44032)%28:return ending
    return {'이야':'야','이다':'다','이군':'로군','이구나':'구나'}[ending]

class Voice:
    def __init__(self,rows):
        self.tails=defaultdict(Counter)
        self.questions=defaultdict(Counter)
        self.grams=Counter()
        self.examples=Counter()
        for ctx,src,tgt in rows:
            who=owner(ctx)
            if not who or not who.startswith('speech.') or len(tgt)>210:continue
            text=syllables(clean(tgt)).strip()
            if not text:continue
            self.examples[who]+=1
            self.tails[who].update(text[-i:] for i in range(1,min(4,len(text))+1))
            if tgt.rstrip().endswith(('?','？')):
                self.questions[who].update(text[-i:] for i in range(1,min(4,len(text))+1))
            seq='^'+text+'$'
            self.grams.update(seq[i:i+2] for i in range(len(seq)-1))
    def fluency(self,text):
        seq='^'+syllables(clean(text))+'$'
        return sum(math.log(1+self.grams[seq[i:i+2]]) for i in range(len(seq)-1))/(len(seq)-1)
    def polish(self,ctx,src,tgt):
        from speech_surface import surface
        who=owner(ctx)
        if who=='speech.WILSON' and self.examples[who]<40:who='speech.GENERIC'
        adjusted=surface(self,who,ctx,src,tgt)
        return self.original(ctx,src,adjusted,who)
    def original(self,ctx,src,tgt,who=None):
        who=who or owner(ctx)
        if not tgt or self.examples[who]<40 or len(src)>160 or TOKENS.search(src):return tgt
        if not display_valid(src,tgt) or re.search(r'[A-Za-z\n?？]',tgt+('?' if src.endswith(('?','？')) else '')):return tgt
        text=clean(tgt)
        if not text or not tgt.startswith(text):return tgt
        if '니다' in text[:-4] or '십시오' in text or who=='speech.WX78':return tgt
        suffix=tgt[len(text):]
        for before,options in ENDINGS.items():
            if not text.endswith(before):continue
            stem=text[:-len(before)]
            if not stem or (before=='합니다' and stem.endswith(('야','야 ','려','려 '))):return tgt
            tails=self.tails[who]
            if tails['니다']>self.examples[who]*.2:return tgt
            variants=[]
            if before=='합니다':
                if who in ('speech.WOLFGANG','speech.WAXWELL','speech.SUKI','speech.WICKERBOTTOM'):
                    return tgt
                if stem.endswith(('감사','죄송')):return tgt
            if before=='않습니다' and who in ('speech.WOLFGANG','speech.SUKI'):return tgt
            for option in options:
                ending=adjust(stem,option)
                if not ending:continue
                value=stem+ending
                score=sum(math.log1p(tails[value[-n:]]) for n in (1,2,3) if len(value)>=n)
                if option.endswith(('구나','군')) and tails[option[-2:]]<.035*self.examples[who]:continue
                variants.append((score+self.fluency(value),value))
            if not variants:return tgt
            score,best=max(variants)
            result=best+suffix
            if score<6 or not display_valid(src,result):return tgt
            try:validate_terms(src,result,ctx)
            except ValueError:return tgt
            return result
        return tgt
