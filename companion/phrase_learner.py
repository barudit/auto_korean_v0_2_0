"""Non-parametric phrase learner. Never infer from machine-generated labels."""
import re,unicodedata
from display_pipeline import display_valid
from translation_rules import validate_terms

def normalized(s):
    s=unicodedata.normalize('NFC',s).replace('’',"'").replace('‘',"'")
    return re.sub(r'\s+',' ',s.strip()).casefold()

def owner(ctx):
    m=re.match(r'^(?:STRINGS\.CHARACTERS|DIALOGUE)\.([A-Za-z0-9_]+)\.',ctx)
    if m:return 'speech.'+m[1].upper()
    m=re.match(r'^CUSTOM_UI\.(\d+)\.',ctx)
    if m:return 'mod.'+m[1]
    if ctx.startswith('STRINGS.NAMES.'):return 'name'
    if ctx.startswith('STRINGS.RECIPE_DESC.'):return 'recipe'

def split(s):
    return [part.strip() for part in re.split(r'(?<=[.!?])\s+|(?<=[。！？])\s*',s) if part.strip()]

def format_key(s):
    return normalized(s).rstrip('.。!！')

class PhraseLearner:
    def __init__(self,rows,index=None):
        import hashlib
        self.digest=hashlib.sha256()
        from voice import Voice
        rows=list(rows) if not isinstance(rows,list) else rows
        from compound_names import CompoundNames
        self.compounds=CompoundNames((s,t) for c,s,t in rows if c.startswith(('STRINGS.NAMES.','STRINGS.SKIN_NAMES.')))
        from speech_names import SpeechNames
        self.speech_names=SpeechNames(rows)
        from numeric_forms import NumericForms
        self.numeric=NumericForms(rows)
        from speech_openings import Openings
        self.openings=Openings((owner(c),s,t) for c,s,t in rows if c.startswith(('STRINGS.CHARACTERS.','DIALOGUE.')))
        self.index_reused=False
        if index:
            try:
                self.restore(index)
                self.index_reused=True
                return
            except (ValueError,TypeError,KeyError,AttributeError):pass
        self.voice=Voice(rows)
        from alignment import Alignment
        self.alignment=Alignment(rows)
        labels={}
        for ctx,s,t in rows:
            speaker=owner(ctx)
            if not speaker or not 2<=len(s)<=160 or re.search(r'[<>{}%\n가-힣]',s):continue
            if not display_valid(s,t) or re.search(r'[A-Za-z]{3,}',t):continue
            key=speaker,format_key(s)
            if len(key[1])<2:continue
            self.digest.update(repr((key,t)).encode())
            old=labels.get(key)
            label=t.rstrip('.!。！')
            labels[key]=label if old is None or old==label else ''
        self.signature=self.digest.hexdigest()[:16]
        self.labels={k:v for k,v in labels.items() if v}
    def restore(self,index):
        from voice import Voice
        from alignment import Alignment
        from collections import Counter
        voice=Voice([])
        for field in ('examples','grams'):
            getattr(voice,field).update(index[field])
        for field in ('questions','tails'):
            getattr(voice,field).update({k:Counter(v) for k,v in index[field].items()})
        alignment=Alignment([])
        alignment.weights=index['weights']
        labels={(a,b):t for a,b,t in index['labels']}
        self.voice,self.alignment,self.labels=voice,alignment,labels

    def persist(self,path,identity):
        import hashlib,json,os,tempfile
        from versioning import VERSION
        data={k:getattr(self.voice,k) for k in ('examples','grams','tails','questions')}
        data.update(weights=self.alignment.weights,labels=[[a,b,t] for (a,b),t in self.labels.items()])
        payload=json.dumps(data,ensure_ascii=False,separators=(',',':')).encode()
        header=(VERSION+' '+identity+' '+hashlib.sha256(payload).hexdigest()+'\n').encode()
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as out:
            try:
                out.write(header)
                out.write(payload)
                out.close()
                os.replace(out.name,path)
            finally:
                out.close()
                if os.path.exists(out.name):os.unlink(out.name)

    def predict(self,ctx,s):
        who=owner(ctx)
        if not who or len(s)>256 or re.search(r'[<>{}%\n]',s):return
        pieces=split(s)
        if not 1<=len(pieces)<=4 or (len(pieces)>1 and not who.startswith('speech.')):return
        outputs=[]
        for part in pieces:
            korean=self.labels.get((who,format_key(part)))
            if not korean:return
            if part.endswith('...'):korean+='...'
            elif part.endswith(('！','!')):korean+='!'
            elif part.endswith(('。','.')):korean+='.'
            outputs.append(korean)
        text=' '.join(outputs)
        if not display_valid(s,text):return
        try:validate_terms(s,text,ctx)
        except ValueError:return
        return text

def learn(memory,previous=None,index_path=None):
    with memory.lock:
        rows=memory.db.execute("""SELECT context,source,target FROM memory m WHERE status='approved' AND provenance NOT LIKE 'Exact reviewed %reuse: %'
          AND NOT EXISTS(SELECT 1 FROM review_holds h WHERE h.context=m.context AND h.source_hash=m.source_hash) ORDER BY context,source_hash""").fetchall()
    # Draft-only commits by the training process also change SQLite data_version.
    # Avoid rebuilding all of the language tables in that case.
    import hashlib
    digest=hashlib.sha256()
    for row in rows:digest.update(repr(row).encode())
    identity=digest.hexdigest()
    if getattr(previous,'review_fingerprint',None)==identity:return previous
    index=None
    if index_path:
        import json
        from versioning import VERSION
        try:
            with index_path.open('rb') as f:
                version,key,checksum=f.readline(200).decode().split()
                if version==VERSION and key==identity:
                    body=f.read(64*1024*1024)
                    if not f.read(1) and hashlib.sha256(body).hexdigest()==checksum:
                        index=json.loads(body)
        except (OSError,ValueError,RecursionError):pass
    result=PhraseLearner(rows,index)
    if index_path and not result.index_reused:
        try:result.persist(index_path,identity)
        except OSError:pass
    result.review_fingerprint=identity
    result.signature=identity[:16]
    return result
