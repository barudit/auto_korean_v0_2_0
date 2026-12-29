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
            for line in a.input.read_text('utf-8-sig').splitlines():
                if not line.strip():continue
                r=json.loads(line);source=r['source'];context=r['context']
                if a.action=='draft':
                    if memory.get(context,source) or memory.get_hold(context,source):continue
                    # Same conservative detector as the game service: retain existing Korean.
                    lang=source_language(source)
                    if not lang:continue
                    if backend is None:
                        from continual_learning import LearnedDraftBackend
                        backend=LearnedDraftBackend(ArgosBackend())
                    # A model revision or a different speaker must not reuse another draft.
                    cache_key=lang+'|'+backend.engine_tag(context)
                    attempt=memory.cached_draft(cache_key,source)
                    if attempt and attempt['reason']:
                        memory.hold(context,source,attempt['result'],lang,attempt['reason']);continue
                    result=attempt['result'] if attempt else backend(lang,source,context)
                    if not attempt:memory.cache_draft(cache_key,source,result)
                    try:
                        memory.put(context,source,result,lang)
                        memory.set_quality(context,source,dict(getattr(backend,'last_info',{})))
                    except ValueError as exc:memory.hold(context,source,result,lang,str(exc))
                else:
                    if a.action=='seed':
                        existing=memory.get(context,source)
                        if existing and existing['status']=='approved':continue
                    if not r.get('provenance'):raise ValueError('Reviewed provenance required')
                    if a.action=='approve':r['provenance']='user-correction: '+r['provenance']
                    try:memory.put(context,source,r['target'],r.get('lang','unknown'),'approved',r['provenance'])
                    except ValueError as exc:
                        if a.action!='seed':raise
                        memory.hold(context,source,r['target'],r.get('lang','unknown'),str(exc))
        print(json.dumps(memory.export(STORE/'exports'),ensure_ascii=False))
        if a.action in ('approve','seed'):
            from runtime_paths import STORE as canonical
            if STORE==canonical:
                from continual_learning import maybe_start
                print(json.dumps(maybe_start(),ensure_ascii=False))
    finally:memory.close()

if __name__=='__main__':main()
