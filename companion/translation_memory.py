from decimal import Decimal
"""Context-specific reviewed translation memory and reusable machine drafts."""
import hashlib
import json
import re
import sqlite3
import threading
from pathlib import Path

FORMAT = re.compile(r'%(?:\d+\$)?[-+#0]*(?:\d+|\*)?(?:\.(?:\d+|\*))?[cdiouxXeEfgGqs%]|\{[^{}]*\}|<[^<>]*>')
NUMBERS = re.compile(r'\d+(?:\.\d+)?')

def fingerprint(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()

def validate_pair(source, target):
    if not isinstance(source, str) or not isinstance(target, str) or not target.strip():
        raise ValueError('Empty/non-text pair')
    if not re.search(r'[가-힣]', target):
        raise ValueError('Korean target required')
    if re.search(r'[\x00-\x08\x0b-\x1f\x7f]', target):
        raise ValueError('Control characters in target')
    if FORMAT.findall(source) != FORMAT.findall(target):
        raise ValueError('Formatting placeholders changed')
    if [Decimal(n) for n in NUMBERS.findall(source)] != [Decimal(n) for n in NUMBERS.findall(target)]:
        raise ValueError('Numbers changed; review explicitly before importing')

class Memory:
    def __init__(self, path):
        self.path=Path(path).resolve()
        self.lock = threading.RLock()
        self.review_generation=0
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("""CREATE TABLE IF NOT EXISTS memory (
          context TEXT NOT NULL, source TEXT NOT NULL, source_hash TEXT NOT NULL,
          target TEXT NOT NULL, status TEXT NOT NULL, provenance TEXT NOT NULL,
          lang TEXT NOT NULL, PRIMARY KEY(context,source_hash))""")
        self.db.execute("CREATE TABLE IF NOT EXISTS draft_cache (lang TEXT, source_hash TEXT, source TEXT, result TEXT, reason TEXT, PRIMARY KEY(lang,source_hash))")
        self.db.execute("CREATE TABLE IF NOT EXISTS review_holds (context TEXT,source_hash TEXT,source TEXT,target TEXT,lang TEXT,reason TEXT,PRIMARY KEY(context,source_hash))")
        self.db.execute("CREATE TABLE IF NOT EXISTS draft_quality (context TEXT,source_hash TEXT,metadata TEXT,PRIMARY KEY(context,source_hash))")
        self.db.execute("CREATE INDEX IF NOT EXISTS memory_source_status ON memory(source_hash,status)")
        self.db.commit()

    def set_quality(self,context,source,metadata):
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO draft_quality VALUES(?,?,?)",(context,fingerprint(source),json.dumps(metadata,ensure_ascii=False)))
            self.db.commit()

    def hold(self,context,source,target,lang,reason,force=False):
        with self.lock:
            existing=self.get(context,source)
            if existing and existing['status']=='approved' and not force:return
            if existing and existing['status']=='approved' and not self.get_hold(context,source):self.review_generation+=1
            self.db.execute("INSERT OR REPLACE INTO review_holds VALUES(?,?,?,?,?,?)",(context,fingerprint(source),source,target or '',lang,str(reason)))
            self.db.commit()

    def get_hold(self,context,source):
        with self.lock:
            return self.db.execute('SELECT reason FROM review_holds WHERE context=? AND source_hash=?',(context,fingerprint(source))).fetchone()

    def get_quality(self,context,source):
        with self.lock:
            row=self.db.execute('SELECT metadata FROM draft_quality WHERE context=? AND source_hash=?',(context,fingerprint(source))).fetchone()
            return json.loads(row[0])if row else {}

    def held_draft(self,context,source):
        with self.lock:
            row=self.db.execute('SELECT target,reason FROM review_holds WHERE context=? AND source_hash=?',(context,fingerprint(source))).fetchone()
            return {'target':row[0],'reason':row[1]}if row else None

    def cached_draft(self, lang, source):
        with self.lock:
            row=self.db.execute("SELECT result,reason FROM draft_cache WHERE lang=? AND source_hash=? AND source=?",(lang,fingerprint(source),source)).fetchone()
            return {'result':row[0],'reason':row[1]} if row else None

    def cache_draft(self, lang, source, result):
        reason=''
        try:validate_pair(source,result)
        except ValueError as exc:reason=str(exc)
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO draft_cache VALUES(?,?,?,?,?)",(lang,fingerprint(source),source,result if isinstance(result,str) else None,reason))
            self.db.commit()
        return reason

    def get(self, context, source):
        with self.lock:
            row=self.db.execute('SELECT target,status,provenance FROM memory WHERE context=? AND source_hash=? AND source=?', (context,fingerprint(source),source)).fetchone()
            if row and row[1]=='approved' and row[2].startswith('Exact reviewed ') and 'reuse: ' in row[2]:
                # A reused display name follows its reviewed owner, including later corrections.
                owner=self.reusable_approved(context,source)
                if not owner or self.get_hold(context,source):return None
                return {'target':owner['target'],'status':'approved'}
            return {'target':row[0], 'status':row[1]} if row else None

    def reusable_approved(self,context,source):
        # Exact source reuse only; never transfer dialogue between speakers.
        if context.startswith('DIALOGUE.'):
            match=re.match(r'^DIALOGUE\.([A-Z0-9_]+)(?:\.|$)',context)
            if not match:return None
            role=match[1]
            # Wilson's base-game text lives under GENERIC. Never share it with other speakers.
            canonical='GENERIC' if role=='WILSON' else role
            examine=re.fullmatch(r'DIALOGUE\.[A-Z0-9_]+\.DESCRIBE\.([A-Z0-9_]{1,96})',context)
            if examine:
                stem='STRINGS.CHARACTERS.'+canonical+'.DESCRIBE.'+examine[1]
                with self.lock:
                    exact=self.db.execute('''SELECT m.target,m.context FROM memory m
                      WHERE m.source_hash=? AND m.source=? AND m.status='approved'
                      AND (m.context=? OR m.context GLOB ?)
                      AND m.provenance NOT LIKE 'Exact reviewed %reuse: %'
                      AND NOT EXISTS(SELECT 1 FROM review_holds h WHERE h.context=m.context AND h.source_hash=m.source_hash)''',
                      (fingerprint(source),source,stem,stem+'.*')).fetchall()
                if exact:
                    if len({row[0] for row in exact})!=1:return None
                    return {'target':exact[0][0],'context':exact[0][1]}
                return None
            with self.lock:
                rows=self.db.execute("SELECT m.target,m.context FROM memory m WHERE m.source_hash=? AND m.source=? AND m.status='approved' AND m.provenance NOT LIKE 'Exact reviewed %reuse: %' AND (m.context LIKE ? OR m.context LIKE ?) AND NOT EXISTS(SELECT 1 FROM review_holds h WHERE h.context=m.context AND h.source_hash=m.source_hash)",
                    (fingerprint(source),source,'STRINGS.CHARACTERS.'+canonical+'.%','DIALOGUE.'+role+'.%')).fetchall()
            rows=[row for row in rows if row[1].startswith(('STRINGS.CHARACTERS.'+canonical+'.','DIALOGUE.'+role+'.'))]
            targets={row[0] for row in rows}
            return {'target':rows[0][0],'context':rows[0][1]}if len(targets)==1 else None
        is_ui=context.startswith(('CUSTOM_UI.','STRINGS.UI.'))
        family=next((p for p in ('STRINGS.NAMES.','STRINGS.RECIPE_DESC.')if context.startswith(p)),None)
        if not is_ui and family is None:return None
        families=('CUSTOM_UI.','STRINGS.UI.')if is_ui else(family,)
        def find(prefixes):
            conditions=' OR '.join('m.context LIKE ?'for _ in prefixes)
            with self.lock:
                return self.db.execute("SELECT m.target,m.context FROM memory m WHERE m.source_hash=? AND m.source=? AND m.status='approved' AND m.provenance NOT LIKE 'Exact reviewed %reuse: %' AND ("+conditions+") AND NOT EXISTS(SELECT 1 FROM review_holds h WHERE h.context=m.context AND h.source_hash=m.source_hash)",
                    (fingerprint(source),source,*(p+'%'for p in prefixes))).fetchall()
        rows=find(families)
        if is_ui:
            # Prefer the known screen owner's reviewed labels over another mod's
            # context-dependent use of a shared button caption.
            scope=context.split('.')[1] if context.startswith('CUSTOM_UI.') else ''
            if scope.isdigit():
                local=[r for r in rows if r[1].startswith('CUSTOM_UI.'+scope+'.')]
                rows=local or [r for r in rows if not re.match(r'^CUSTOM_UI\.[0-9]+\.',r[1])]
            owner=next((p for p in ('ILUNETH','RIMURU','SUIGINTOU','SHINKU')if p in context.upper()),None)
            owned=[r for r in rows if owner and owner in r[1].upper()]
            if owned:rows=owned
        targets={r[0]for r in rows}
        if len(targets)==1:return {'target':rows[0][0],'context':rows[0][1]}
        if not rows and is_ui and len(source)<=100 and not FORMAT.search(source):
            # Dynamic item-name Text widgets must use reviewed item terminology.
            rows=find(('STRINGS.NAMES.',));targets={r[0]for r in rows}
            if len(targets)==1:return {'target':rows[0][0],'context':rows[0][1]}
        if not rows and is_ui and '\n'in source and re.search('[\u3400-\u9fff]',source):
            normalized=source.replace('\r','').replace('\n','')
            if normalized!=source:return self.reusable_approved(context,normalized)
        return None

    def put(self, context, source, target, lang, status='draft', provenance='local-model', commit=True):
        if not context or len(context)>2048 or status not in ('draft','approved'):
            raise ValueError('Invalid context/status')
        validate_pair(source,target)
        if status=='approved':
            from translation_rules import validate_terms
            validate_terms(source,target,context)
        if status=='approved' and not provenance.strip():
            raise ValueError('Reviewed source provenance required')
        with self.lock:
            # Machine output must never demote a reviewed pair.
            old=self.get(context,source)
            if old and old['status']=='approved' and status=='draft': return
            self.db.execute('INSERT OR REPLACE INTO memory VALUES(?,?,?,?,?,?,?)',
                (context,source,fingerprint(source),target,status,provenance,lang))
            if status=='approved':self.review_generation+=1
            if status=='approved':self.db.execute('DELETE FROM review_holds WHERE context=? AND source_hash=?',(context,fingerprint(source)))
            if commit:self.db.commit()

    def rows(self, status=None):
        with self.lock:
            sql='SELECT context,source,source_hash,target,status,provenance,lang FROM memory'
            args=()
            if status: sql+=' WHERE status=?'; args=(status,)
            sql+=' ORDER BY context,source_hash'
            return [dict(zip(('context','source','source_hash','target','status','provenance','lang'),r)) for r in self.db.execute(sql,args)]

    def set_semantic_flags(self,rows):
        # No duplicate sentence storage. A changed draft stops matching immediately.
        with self.lock,self.db:
            self.db.execute('CREATE TABLE IF NOT EXISTS semantic_flags (role TEXT,source_hash TEXT,target_hash TEXT,PRIMARY KEY(role,source_hash))')
            self.db.execute('DELETE FROM semantic_flags')
            self.db.executemany('INSERT OR REPLACE INTO semantic_flags VALUES (?,?,?)',
                [(r['context'],fingerprint(r['source']),fingerprint(r['target'])) for r in rows])

    def export(self, folder):
        folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
        approved=[r for r in self.rows('approved') if not (
            r['provenance'].startswith('Exact reviewed ') and 'reuse: ' in r['provenance'])]
        drafts=self.rows('draft')
        from translation_rules import assess
        with self.lock:
            flags=set(self.db.execute('SELECT role,source_hash,target_hash FROM semantic_flags')) if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='semantic_flags'").fetchone() else set()
            holds=[dict(zip(('context','source_hash','source','target','lang','held_reason'),r))for r in self.db.execute('SELECT context,source_hash,source,target,lang,reason FROM review_holds')]
            metadata={(r[0],r[1]):json.loads(r[2])for r in self.db.execute('SELECT context,source_hash,metadata FROM draft_quality')}
        blocked={(r['context'],r['source_hash'])for r in holds}
        approved=[r for r in approved if (r['context'],r['source_hash'])not in blocked]
        drafts=[r for r in drafts if (r['context'],r['source_hash'])not in blocked]
        for r in holds:r['status']='held'
        drafts+=holds
        from translation_rules import profile_id
        for r in drafts:
            r.update(assess(r['source'],r['target'],r['context'],r.get('held_reason')))
            if flags and r['status']=='draft' and (profile_id(r['context']),r['source_hash'],fingerprint(r['target'])) in flags:
                r['review_priority']+=45
                r['review_reasons'].append('원문과 뜻이 다를 가능성')
            r['model_metadata']=metadata.get((r['context'],r['source_hash']),{})
        drafts.sort(key=lambda r:(-r['review_priority'],r['context'],r['source_hash']))
        for name, rows in [('approved.jsonl',approved),('review_queue.jsonl',drafts),('training.jsonl',approved)]:
            (folder/name).write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),encoding='utf-8')
        # One pair per line, with escaping to keep multiline dialogue aligned.
        (folder/'source.jsonl').write_text(''.join(json.dumps(r['source'],ensure_ascii=False)+'\n' for r in approved),encoding='utf-8')
        (folder/'target.jsonl').write_text(''.join(json.dumps(r['target'],ensure_ascii=False)+'\n' for r in approved),encoding='utf-8')
        return {'approved':len(approved),'draft':len(drafts)}

    def close(self):
        with self.lock:self.db.close()
