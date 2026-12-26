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
    if NUMBERS.findall(source) != NUMBERS.findall(target):
        raise ValueError('Numbers changed; review explicitly before importing')

class Memory:
    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("""CREATE TABLE IF NOT EXISTS memory (
          context TEXT NOT NULL, source TEXT NOT NULL, source_hash TEXT NOT NULL,
          target TEXT NOT NULL, status TEXT NOT NULL, provenance TEXT NOT NULL,
          lang TEXT NOT NULL, PRIMARY KEY(context,source_hash))""")
        self.db.execute("CREATE TABLE IF NOT EXISTS draft_cache (lang TEXT, source_hash TEXT, source TEXT, result TEXT, reason TEXT, PRIMARY KEY(lang,source_hash))")
        self.db.commit()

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
            row=self.db.execute('SELECT target,status FROM memory WHERE context=? AND source_hash=? AND source=?', (context,fingerprint(source),source)).fetchone()
            return {'target':row[0], 'status':row[1]} if row else None

    def put(self, context, source, target, lang, status='draft', provenance='local-model'):
        if not context or len(context)>2048 or status not in ('draft','approved'):
            raise ValueError('Invalid context/status')
        validate_pair(source,target)
        if status=='approved' and not provenance.strip():
            raise ValueError('Reviewed source provenance required')
        with self.lock:
            # Machine output must never demote a reviewed pair.
            old=self.get(context,source)
            if old and old['status']=='approved' and status=='draft': return
            self.db.execute('INSERT OR REPLACE INTO memory VALUES(?,?,?,?,?,?,?)',
                (context,source,fingerprint(source),target,status,provenance,lang))
            self.db.commit()

    def rows(self, status=None):
        with self.lock:
            sql='SELECT context,source,source_hash,target,status,provenance,lang FROM memory'
            args=()
            if status: sql+=' WHERE status=?'; args=(status,)
            sql+=' ORDER BY context,source_hash'
            return [dict(zip(('context','source','source_hash','target','status','provenance','lang'),r)) for r in self.db.execute(sql,args)]

    def export(self, folder):
        folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
        approved=self.rows('approved'); drafts=self.rows('draft')
        for name, rows in [('approved.jsonl',approved),('review_queue.jsonl',drafts),('training.jsonl',approved)]:
            (folder/name).write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),encoding='utf-8')
        # One pair per line, with escaping to keep multiline dialogue aligned.
        (folder/'source.jsonl').write_text(''.join(json.dumps(r['source'],ensure_ascii=False)+'\n' for r in approved),encoding='utf-8')
        (folder/'target.jsonl').write_text(''.join(json.dumps(r['target'],ensure_ascii=False)+'\n' for r in approved),encoding='utf-8')
        return {'approved':len(approved),'draft':len(drafts)}

    def close(self):
        with self.lock:self.db.close()
