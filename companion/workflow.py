"""Offline reviewed-memory workflow. No game or Steam interaction."""
from runtime_paths import STORE
import argparse,json
from pathlib import Path
from translation_memory import Memory

def main():
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['draft','approve','seed','export'])
    p.add_argument('input',nargs='?',type=Path)
    a=p.parse_args()
    memory=Memory(STORE/'cache_reviewed.sqlite3')
    try:
        if a.action!='export':
            if not a.input: p.error('JSONL input required')
            from bridge import source_language,ArgosBackend
            backend=None
            existing_drafts={(r["lang"],r["source"]):r["target"] for r in memory.rows() if r["status"]=="draft"}
            for line in a.input.read_text('utf-8-sig').splitlines():
                if not line.strip():continue
                r=json.loads(line);source=r['source'];context=r['context']
                if a.action=='draft':
                    if memory.get(context,source):continue
                    lang=r.get('lang') or source_language(source)
                    if not lang:continue
                    attempt=memory.cached_draft(lang,source)
                    if attempt and attempt['reason']:continue
                    result=attempt['result'] if attempt else existing_drafts.get((lang,source))
                    if result is None:
                        if backend is None:backend=ArgosBackend()
                        result=backend(lang,source)
                        memory.cache_draft(lang,source,result)
                        if result:existing_drafts[(lang,source)]=result
                    if result:
                        try:memory.put(context,source,result,lang)
                        except ValueError:continue
                else:
                    if a.action=='seed':
                        existing=memory.get(context,source)
                        if existing and existing['status']=='approved':continue
                    if not r.get('provenance'):raise ValueError('Reviewed provenance required')
                    memory.put(context,source,r['target'],r.get('lang','unknown'),'approved',r['provenance'])
        print(json.dumps(memory.export(STORE/'exports'),ensure_ascii=False))
    finally:memory.close()

if __name__=='__main__':main()
