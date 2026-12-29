"""Conservative warnings for generated text. Never rewrite approved wording."""
import re

UP = re.compile(r'\b(?:increase[sd]?|increasing|raise[sd]?|boost(?:ed|s)?)\b|增加|提高|提升|上昇|増加|アップ', re.I)
DOWN = re.compile(r'\b(?:decrease[sd]?|decreasing|reduce[sd]?|reducing|lower(?:ed|s)?)\b|减少|減少|降低|缩短|短縮|減速|减速|下降|低下|ダウン', re.I)
CLAUSE = re.compile(r'[;；。!?！？\n，,]|(?<!\d)\.(?=\s|$)')
NUM = re.compile(r'\d+(?:\.\d+)?')
UP_KO = re.compile(r'증가|상승|높아|높입|올려|올린|오릅|오른|늘어|늘립|늘린|늘었|늘어남')
DOWN_KO = re.compile(r'감소|하락|낮아|낮춥|낮춘|내려|내린|줄어|줄입|줄인|줄었|줄어듦')
NEG = re.compile(r"\b(?:cannot|not|never|unable to|(?:ca|do|does|did|is|has|wo|are|could|should|would|was|were)n['’]t)\b|不能|不会|不會|无法|無法|不可|禁止|できない|ません|ない[。！!？?]?$",re.I)
NEG_KO = re.compile(r'못|않|없|모르|모른|모를|몰랐|몰라|아냐|아니|아닌|아닙|안\s|안[돼된됩]|말[아고자라지]|금지|불가|불능|지\s*마(?:[요렴려시라세요!?.]|$)|마[세시오라]|마라|싫|거부|면역|무효|차단')
SKIP = re.compile(r'\bnot (?:only|just)\b|不仅|不僅|だけでなく',re.I)

def warning(source,target):
    # Match a single quantity across clauses even when the translator reordered them.
    if len(source)>512 or len(target)>512:return basic(source,target)
    left,right=CLAUSE.split(source),CLAUSE.split(target)
    if len(left)>1 or len(right)>1:
        a,b=NUM.findall(source),NUM.findall(target)
        by_number={tuple(NUM.findall(t)):t for t in right}
        for clause in left:
            values=NUM.findall(clause)
            if len(values)!=1 or a.count(values[0])!=1 or b.count(values[0])!=1:continue
            match=by_number.get(tuple(values))
            if match and basic(clause,match)=='수치 증가·감소 방향 반전 의심':
                return '수치 증가·감소 방향 반전 의심'
        if not NEG.search(source):return
    return basic(source,target)

def basic(source,target):
    if NEG.search(source):
        if re.search(r",\s*(?:is|are|did|does|do|was|were|can|would)n['’]t\s+\w+\s*\?\s*$",source,re.I) and len(NEG.findall(source))==1:return
        if not SKIP.search(source) and not re.search(r'만\s*[^.。]{0,14}수 있|유지됩',target) and not NEG_KO.search(target):
            return '부정 표현 누락 가능성'
        return
    if not re.search(r'\d',source) or NEG_KO.search(target):
        return
    if re.search(r'감소\s*(?:속도|량|율|효과|[+])|증가\s*(?:량|율|효과|[-])',target):return
    up,down=bool(UP.search(source)),bool(DOWN.search(source))
    if up==down:return
    higher,lower=bool(UP_KO.search(target)),bool(DOWN_KO.search(target))
    if higher!=lower and higher!=up:
        return '수치 증가·감소 방향 반전 의심'
