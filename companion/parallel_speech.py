"""Learn sparse cross-language correspondences locally. No source sentences are cached."""
from difflib import SequenceMatcher
from pathlib import Path
from alignment import Alignment,select
from learning_control import read_json,write_json
from runtime_paths import RUNTIME
from display_pipeline import display_valid,TOKENS
import re,math,hashlib
SCHEMA='pair-align-v1'

def language_rows(catalog,lang):
    for role,table in catalog.labels.items():
        if not role.startswith('speech.'):continue
        for src,tgt in table.items():
            if not tgt or TOKENS.search(src) or not display_valid(src,tgt):continue
            kana=bool(re.search('[ぁ-ヿ]',src))
            if lang=='ja' and not kana:continue
            if lang=='zh' and (kana or not re.search('[一-鿿]',src)):continue
            yield 'DIALOGUE.'+role[7:]+'.CATALOG',src,tgt

def load_models(catalog,folder=None):
    if not catalog:return {},'absent'
    dest=Path(folder or RUNTIME/'learning')/'lexical-v1.json'
    signature=hashlib.sha256((SCHEMA+catalog.signature).encode()).hexdigest()
    if dest.is_file() and dest.stat().st_size<24*1024**2:
        data=read_json(dest)
        if isinstance(data,dict) and data.get('signature')==signature:
            try:
                models={}
                for lang in ('zh','ja'):
                    weights=data[lang]
                    if not isinstance(weights,dict) or not all(isinstance(values,dict) and all(isinstance(x,(int,float)) and 0<x<=1 for x in values.values()) for values in weights.values()):break
                    models[lang]=Alignment([])
                    models[lang].weights=weights
                if len(models)==2:return models,'cached'
            except (KeyError,TypeError,ValueError):pass
    models={lang:Alignment(language_rows(catalog,lang)) for lang in ('ja','zh')}
    try:write_json(dest,dict(signature=signature,**{k:m.weights for k,m in models.items()}))
    except OSError:return models,'memory'
    return models,'learned'

def person(text):
    return set(re.findall(r'(?:^|\s)(나|내|저|제|우리|우린|저희|당신|너|네가|그들|그녀)(?=가|는|은|의|를|에게|한테|도|만|와|랑|\s|[!?.,]|$)',text))

def improve(align,voice,ctx,src,original,options):
    if not align or not original or not ctx.startswith(('STRINGS.CHARACTERS.','DIALOGUE.')):return original
    # Avoid partial matches inside repeated compounds and switches of speech act.
    if re.search(r'([ぁ-ヿ一-鿿]{1,3})\1',src):return original
    choices=[]
    for candidate in options:
        if not candidate or candidate==original:continue
        if person(original)!=person(candidate):
            plural=any(word in src for word in ('私たち','僕たち','ボクたち','俺たち','我々','我们','我們'))
            if not (plural and person(candidate) in ({'우리'},{'우린'},{'저희'})):continue
        if any(bool(re.search(pattern,original))!=bool(re.search(pattern,candidate)) for pattern in
               (r'세요|십시오|마라|마세요',r'겠|지도|필요|해야',r'[?？]',r'[!！]',r'하지 마|지 말')):continue
        if SequenceMatcher(None,original,candidate,autojunk=False).ratio()<.56:continue
        choices.append(candidate)
    return select(align,voice,ctx,src,original,choices)
