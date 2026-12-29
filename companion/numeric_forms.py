"""Apply reviewed numeric format strings without caching every timer tick."""
import re
from collections import defaultdict
from translation_memory import NUMBERS,FORMAT
from translation_rules import validate_terms
from display_pipeline import display_valid
from meaning_guard import warning

SLOT=re.compile(r'%(?:[diug]|(?:\.\d{1,2})?f|s)|\{(?:num|count|weight|day|hours|minutes|seconds|time|level|points|doodad_count|doodad_net)\}')
STAT=re.compile(r'^(?:STRINGS\.CHARACTERS|DIALOGUE)\.([A-Za-z0-9_]+)\.(.*)')
OWNERS=('RIMURU','SUIGINTOU','SHINKU','ILUNETH')
def scope(context):
    role=STAT.match(context)
    if role:
        return 'speech.'+('GENERIC' if role[1].upper()=='WILSON' else role[1].upper())
    if context.startswith('CUSTOM_UI.'):
        part=context.split('.')[1]
        if part.isdigit():return 'mod.'+part
        names=[name for name in OWNERS if name in context.upper()]
        if len(names)==1:return 'owner.'+names[0]
    return context

def split(text):
    return tuple(NUMBERS.split(text)),NUMBERS.findall(text)

def template(text):
    args=[];parts=[];pos=0
    for m in FORMAT.finditer(text):
        parts.append(text[pos:m.start()])
        item=m[0]
        if item=='%%':parts.append('%')
        elif SLOT.fullmatch(item):
            args.append(item);parts.append('\0')
        else:return None
        pos=m.end()
    parts.append(text[pos:])
    raw=''.join(parts)
    if not args or len(args)>10 or raw.count('\0')!=len(args) or re.search(r'[\d.\0]\0|\0[\d\0]|\0\.\d',raw):return
    return raw,args

def fits(token,value):
    if len(value)>14:return False
    if token in ('%d','%i','%u'):return value.isdecimal()
    if token.startswith('%.'):
        n=int(token[2:-1])
        return ('.' in value and len(value.split('.')[1])==n) if n else '.' not in value
    return True

def particle(value,tail):
    # Sino-Korean reading for plain counts and decimals only. A terminal zero
    # in 10 is 십, in 1.0 it is 영. Avoid guessing above 억.
    if not re.match(r'(?:은|는|이|가|을|를|과|와|으?로)(?:\s|[.,!?]|$)',tail):return tail
    if '.' not in value and (len(value)>12 or (len(value)>1 and value.startswith('0'))):return
    if not value.isascii():return
    last='영일이삼사오육칠팔구'[int(value[-1])]
    if '.' not in value and value!='0' and last=='영':
        zeroes=len(value)-len(value.rstrip('0'))
        last='억' if zeroes>=8 else '만' if zeroes>=4 else '십백천'[zeroes-1]
    from speech_names import inflect
    k=2 if tail.startswith('으로') else 1
    return inflect(last,tail[:k])+tail[k:]

def instantiate(raw,values):
    parts=raw.split('\0')
    out=[parts[0]]
    for v,tail in zip(values,parts[1:]):
        tail=particle(v,tail)
        if tail is None:return
        out.extend([v,tail])
    return ''.join(out)

class NumericForms:
    def __init__(self,rows):
        self.index=defaultdict(list)
        literals=defaultdict(dict)
        for ctx,s,t in rows:
            if not ctx.startswith(('CUSTOM_UI.','STRINGS.UI.','STRINGS.CHARACTERS.','DIALOGUE.','STRINGS.ACTIONS.')):continue
            if len(s)<=200 and NUMBERS.search(s) and not FORMAT.search(s) and display_valid(s,t) and not warning(s,t):
                shape,nums=split(s)
                if len(nums)<=8 and re.search('[A-Za-z一-鿿ぁ-ヿ]',s) and not re.search(r'[a-zA-Z_]\d|\d\.\d+\.\d',s):
                    literals[ctx,shape][tuple(nums)]=NUMBERS.sub('\x00',t)

            if len(s)>320 or not ('%' in s or '{' in s) or '\0' in s+t:continue
            a,b=template(s),template(t)
            if not a or not b or a[1]!=b[1]:continue
            raw,slots=a
            if '%s' in slots and STAT.match(ctx):continue
            if not re.search('[A-Za-z一-鿿ぁ-ヿ]',raw):continue
            parts=re.split(r'(\d+(?:\.\d+)?|\0)',raw)
            self.index[scope(ctx),tuple(parts[::2])].append((ctx,parts[1::2],slots,b[0]))

        for (ctx,shape),examples in literals.items():
            if len(examples)<2 or len(set(examples.values()))!=1:continue
            columns=list(zip(*examples))
            constants=[v[0] if len(set(v))==1 else '\x00' for v in columns]
            parts=next(iter(examples.values())).split('\x00')
            out=[parts[0]]
            for k,part in zip(constants,parts[1:]):out.extend([k,part])
            if len(parts)!=len(constants)+1:continue
            # If two numbers always move together their order cannot be learned.
            variable=[v for v in columns if len(set(v))>1]
            if len(set(variable))!=len(variable):continue
            self.index[scope(ctx),shape].append((ctx,constants,['%g']*len(variable),''.join(out)))

    def render(self,ctx,s):
        if len(s)>320 or not NUMBERS.search(s) or FORMAT.search(s):return
        shape,nums=split(s)
        matches=self.index.get((scope(ctx),shape),())
        if not matches or len(matches)>128:return
        exact=set();others=set()
        for owner,constants,slots,target in matches:
            if owner!=ctx:
                if ctx.startswith('DIALOGUE.'):
                    if '.DESCRIBE.' in ctx and '.DESCRIBE.'+ctx.split('.DESCRIBE.')[1].split('.')[0]+'.' not in owner+'.':continue
                elif ctx.startswith('CUSTOM_UI.'):
                    if not owner.startswith('CUSTOM_UI.REVIEWED.'):continue
                else:continue
            values=[n for k,n in zip(constants,nums) if k=='\0']
            if any(k!='\0' and k!=n for k,n in zip(constants,nums)):continue
            if not all(fits(k,n) for k,n in zip(slots,values)):continue
            named={}
            if any(k.startswith('{') and named.setdefault(k,n)!=n for k,n in zip(slots,values)):continue
            text=instantiate(target,values)
            if not text or not display_valid(s,text) or warning(s,text):continue
            try:validate_terms(s,text,ctx)
            except ValueError:continue
            (exact if owner==ctx else others).add(text)
        choices=exact or others
        if len(choices)==1:return choices.pop()
