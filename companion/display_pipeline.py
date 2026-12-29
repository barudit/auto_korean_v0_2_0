"""Immediate Korean display helpers; placeholders are never training labels."""
import re
from translation_memory import FORMAT,NUMBERS,validate_pair
HANGUL=re.compile('[가-힣]')
FOREIGN=re.compile('[\u3400-\u9fff\u3040-\u30ff\u0400-\u052f]')
TOKENS=re.compile(FORMAT.pattern+'|[+-]?'+NUMBERS.pattern+r'(?:%(?![A-Za-z%]))?')

UNITS={'일':('days','day','天','日','日間'),'시간':('hours','hour','小时','小時','時間'),
       '분':('minutes','minute','mins','min','分钟','分鐘','分間'),'초':('seconds','second','secs','sec','秒','秒钟','秒間'),
       '회':('times','次','回'),'배':('倍',)}
UNIT_MAP={suffix:unit for unit,forms in UNITS.items() for suffix in forms}
def duration(source):
    match=re.fullmatch(r'([+-]?(?:\d+(?:\.\d+)?|%[ds]))\s*([A-Za-z一-鿿]+)',source.strip())
    if match:
        value,word=match.groups()
        if word.casefold() in UNIT_MAP:return value+UNIT_MAP[word.casefold()]

def quantities(text):
    text=FORMAT.sub(' ',text).replace('−','-').replace('％','%')
    return [(sign,digits,percent) for sign,digits,percent in re.findall(r'([+-]?)\s*(\d+(?:\.\d+)?)\s*(%?)',text)]

def pending_text(source):
    # Preserve argument signatures and numeric order even in a temporary label.
    tokens=[m.group(0)for m in TOKENS.finditer(source)]
    return '번역 중…'+(' ('+' · '.join(tokens)+')'if tokens else '')

def display_valid(source,target):
    try:validate_pair(source,target)
    except (ValueError,TypeError):return False
    return isinstance(target,str) and quantities(source)==quantities(target) and not FOREIGN.search(target)

def translate_preserving_templates(call,source):
    quick=duration(source)
    if quick:return quick
    matches=list(TOKENS.finditer(source))
    if not matches:return call(source)
    markers=[];masked=[];offset=0
    for i,m in enumerate(matches):
        marker='ZXQPH'+chr(65+i//26)+chr(65+i%26)+'QXZ'
        markers.append(marker);masked.extend((source[offset:m.start()],marker));offset=m.end()
    masked.append(source[offset:]);result=call(''.join(masked))
    if isinstance(result,str)and all(len(re.findall(re.escape(x),result,re.I))==1 for x in markers):
        for marker,m in zip(markers,matches):result=re.sub(re.escape(marker),lambda _:m.group(0),result,flags=re.I)
        if display_valid(source,result):return result
    if not FORMAT.search(source) and re.search(r'[ぁ-ヿ一-鿿]',source):
        # Keep context intact when splitting at digits would leave orphaned counters.
        plain=call(source)
        if display_valid(source,plain) and '뚱 베어' not in plain:return plain
    # If a model damages marker tokens, translate the surrounding prose separately.
    result=[];offset=0
    for m in matches:
        segment=source[offset:m.start()]
        if segment.strip():
            translated=call(segment)
            if not isinstance(translated,str):return None
            result.append(translated)
        else:result.append(segment)
        result.append(m.group(0));offset=m.end()
    segment=source[offset:]
    if segment.strip():
        translated=call(segment)
        if not isinstance(translated,str):return None
        result.append(translated)
    else:result.append(segment)
    target=''.join(result)
    return target if display_valid(source,target) and '뚱 베어' not in target else None
