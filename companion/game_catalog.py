"""Read installed DST bilingual catalogs in memory. Never import them as approved user pairs."""
from pathlib import Path
import hashlib,json,re,zipfile,time
from collections import Counter,defaultdict
from display_pipeline import display_valid
from translation_rules import validate_terms,exact_term
from phrase_learner import owner,normalized
from context_patterns import MOD,NOUN
ROOT=Path('D:/Steam/steamapps')
ARCHIVE="common/Don't Starve Together/data/databundles/scripts.zip"
KOREAN='workshop/content/322330/2391246365/scripts/languages/ko.po'
TRIPLE=re.compile(r'^msgctxt "(STRINGS\.(?:NAMES|CHARACTERS|RECIPE_DESC|ACTIONS|UI|SKIN_NAMES)\.[A-Za-z0-9_.]+)"\r*\nmsgid ("[^\r\n]+")\r*\nmsgstr ("[^\r\n]+")\r*$',re.M)
def parse(text):
    for ctx,en,target in TRIPLE.findall(text):
        try:
            src=en[1:-1] if '\\' not in en else json.loads(en)
            tgt=target[1:-1] if '\\' not in target else json.loads(target)
        except ValueError:continue
        if 0<len(src)<=256 and 0<len(tgt)<=256 and not re.search(r'[\x00-\x1f%{}<>]',src+tgt):
            yield ctx,src,tgt

def family(ctx):
    if ctx.startswith(('STRINGS.NAMES.','STRINGS.SKIN_NAMES.')):return 'name'
    if ctx.startswith(('STRINGS.UI.','STRINGS.ACTIONS.')):return 'ui'
    who=owner(ctx)
    return 'speech.GENERIC' if who=='speech.WILSON' else who

def key(s):return normalized(s) if s.isascii() else s.strip()
def merge(data,k,v):
    old=data.setdefault(k,v)
    if old!=v:data[k]=''

class Catalog:
    def __init__(self):
        self.labels=defaultdict(dict)
        self.prefixes=defaultdict(Counter)
        self.tags=Counter()
        self.compounds={}
        self.name_sources=defaultdict(dict)
        self.accepted=0
        self.signature='none'
    def add(self,ctx,source,korean):
        group=family(ctx)
        if not group or not re.search('[가-힣]',korean) or re.search('[가-힣]',source):return
        if re.search('[一-鿿ぁ-ヿ]',korean) or source==korean:return
        value=key(source)
        if not value:return
        merge(self.labels[group],value,korean)
        if group=='name' and not source.isascii():
            merge(self.name_sources[ctx.split('.')[1]],value,korean)
        if group=='name' and len(source)<72:
            a=value.split();b=korean.split()
            if len(a)==len(b)==2 and a[0].isalpha() and re.fullmatch('[가-힣]+',b[0]):
                self.prefixes[a[0]][b[0]]+=1
    def finish(self):
        from speech_openings import Openings
        self.openings=Openings((who,s,t) for who,d in self.labels.items() if who.startswith('speech.') for s,t in d.items())
        from compound_names import CompoundNames
        self.compounds={group:CompoundNames(data.items()) for group,data in self.name_sources.items()}
        shared=CompoundNames((s,t) for s,t in self.labels['name'].items() if not s.isascii())
        for model in self.compounds.values():
            for modifier,translation in shared.edges[0].items():
                if modifier not in model.known:
                    model.edges[0].setdefault(modifier,translation)
        self.modifiers=dict(MOD)
        for term,counts in self.prefixes.items():
            top,n=counts.most_common(1)[0]
            if n>=3 and n>=.85*sum(counts.values()) and term not in ('a','an','the','of','my','your','his','her','its'):
                self.modifiers.setdefault(term,top)
        self.sorted_mods=sorted(self.modifiers,key=len,reverse=True)
        self.accepted=sum(sum(bool(t) for t in group.values()) for group in self.labels.values())
    def compose_name(self,ctx,src):
        if ctx.startswith(('STRINGS.NAMES.','STRINGS.SKIN_NAMES.')) and not src.isascii() and 3<=len(src.strip())<=48:
            model=self.compounds.get(ctx.split('.')[1])
            if model:return model.predict(ctx,src)

    def lookup(self,ctx,src):
        if len(src)>256 or re.search('[%{}<>\n]',src):return
        term=exact_term(src)
        if term:return term
        group=family(ctx)
        word=key(src)
        ui=ctx.startswith('CUSTOM_UI.')
        if ui:
            candidates={m[word] for m in (self.labels['name'],self.labels['ui']) if word in m}
            target=candidates.pop() if len(candidates)==1 else None
        else:target=self.labels.get(group,{}).get(word)
        if not target and (ui or group=='name') and word in NOUN and word not in self.labels['name']:
            target=NOUN[word]
        if target is None and (ui or group=='name') and len(word)<=60:
            word=re.sub('^(?:the|an|a) +','',word)
            for prefix in self.sorted_mods:
                if not word.startswith(prefix):continue
                remaining=word[len(prefix):]
                if prefix.isascii() and not remaining.startswith(' '):continue
                noun=remaining.strip()
                ko=self.labels['name'].get(noun,NOUN.get(noun))
                if ko and re.fullmatch('[가-힣 ]{1,22}',ko):
                    target=self.modifiers[prefix]+' '+ko;break
        if not target or not display_valid(src,target):return
        try:validate_terms(src,target,ctx)
        except ValueError:return
        return target

def read_catalog(root=ROOT):
    result=Catalog();archive=root/ARCHIVE;ko=root/KOREAN
    if not archive.is_file():return
    started=time.perf_counter()
    stamp=hashlib.sha256()
    with zipfile.ZipFile(archive) as z:
        def data(name):
            entry=z.getinfo('scripts/languages/'+name+'.po')
            if entry.file_size>48*1024**2:raise ValueError('oversize language file')
            stamp.update(str(entry.CRC).encode())
            return z.read(entry).decode('utf-8-sig')
        pairs={ctx:(src,tgt) for ctx,src,tgt in parse(data('korean'))}
        if ko.is_file() and ko.stat().st_size<48*1024**2:
            raw=ko.read_bytes();stamp.update(raw)
            for ctx,en,tgt in parse(raw.decode('utf-8-sig')):
                if ctx in pairs and pairs[ctx][0]==en and re.search('[가-힣]',tgt):pairs[ctx]=(en,tgt)
        for ctx,(en,target) in pairs.items():result.add(ctx,en,target)
        for lang in ('japanese','chinese_s','chinese_t'):
            if 'scripts/languages/'+lang+'.po' not in z.namelist():continue
            for ctx,en,src in parse(data(lang)):
                if ctx in pairs and pairs[ctx][0]==en and src!=en:
                    result.add(ctx,src,pairs[ctx][1]);result.tags[lang]+=1
    result.finish();result.signature=stamp.hexdigest()[:16]
    result.seconds=round(time.perf_counter()-started,3)
    return result
