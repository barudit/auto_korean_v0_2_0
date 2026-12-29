"""Local-only asynchronous bridge for the DST Auto Korean development mod."""
from __future__ import annotations

from runtime_paths import configure, STORE
configure()

from context_patterns import role,suggest
from refinement import Revision,revise,penalty
from fast_path import Timing, BatchCache
import argparse
import json
import os
import queue
import re
import sqlite3
import threading
import time
from versioning import VERSION
from translation_memory import Memory
from console_stop import ConsoleStop
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable

HERE = Path(__file__).resolve().parent
PORT = 18746
MAX_BODY = 256 * 1024
MAX_TEXT_BYTES = 4096
MAX_BATCH = 16
MAX_QUEUE = 512
HANGUL = re.compile(r"[\u1100-\u11ff\u3130-\u318f\uac00-\ud7a3]")
KANA = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff]")
HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
LATIN = re.compile(r"[A-Za-z]")
CYRILLIC = re.compile(r"[\u0400-\u052f]")
TECHNICAL = re.compile(r"[%{}<>\\/\x00-\x08\x0b-\x1f\x7f]|^\s*[\d\W_]+$|^[\w-]+_[\w-]+$|^[\w-]+\.[\w]+$")


def source_language(text: str, allow_templates=False) -> str | None:
    """Conservative language detection; Han-only Japanese is ambiguous."""
    if not isinstance(text, str) or not 2 <= len(text.encode("utf-8")) <= MAX_TEXT_BYTES:
        return None
    if allow_templates:
        from translation_memory import FORMAT
        text=FORMAT.sub(" ",text)
        if '://'in text or '\\'in text:return None
        if '/'in text and re.fullmatch(r'[\w./-]+',text):return None
        text=text.replace('/',' ').replace('%',' ')
    if HANGUL.search(text) or TECHNICAL.search(text):
        return None
    if KANA.search(text):
        return "ja"
    if HAN.search(text):
        return "zh"
    if CYRILLIC.search(text):
        return None
    return "en" if LATIN.search(text) else None


def valid_translation(text: str) -> bool:
    return isinstance(text, str) and bool(HANGUL.search(text)) and len(text.encode("utf-8")) <= MAX_TEXT_BYTES * 4 and not re.search(r"[\x00-\x08\x0b-\x1f\x7f]", text)


def read_glossary(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict) or not all(isinstance(k, str) and isinstance(v, str) and valid_translation(v) for k, v in value.items()):
        raise ValueError("glossary.json must contain source-text: Korean-text pairs")
    return value


class ArgosBackend:
    def __init__(self):
        os.environ.setdefault("ARGOS_DEVICE_TYPE", "cpu")
        os.environ.setdefault("OMP_NUM_THREADS", "2")
        from argostranslate import translate
        self.batch=BatchCache()
        self.translate = translate
        languages = translate.get_installed_languages()
        self.languages = {language.code: language for language in languages}
        if "ko" not in self.languages or "en" not in self.languages:
            raise RuntimeError("English-to-Korean model missing. Run setup.bat in the main folder first.")
        self.available = []
        self.routes = {}
        for lang in ("en", "zh", "ja"):
            if lang in self.languages:
                try:
                    route = self.languages[lang].get_translation(self.languages["ko"])
                    if route is not None:
                        self.available.append(lang)
                        self.routes[lang] = route
                except Exception:
                    pass
        if "en" not in self.routes:
            raise RuntimeError("English-to-Korean route missing. Run setup.bat in the main folder first.")

    def __call__(self, lang: str, text: str) -> str | None:
        from boilerplate import recover
        route=self.routes.get(lang)
        if (lang,text) in self.batch.cache:
            self.batch.hits+=1
            value=self.batch.cache.pop((lang,text))
        else:value=route.translate(text).strip() if route is not None else None
        return recover(route,lang,text,value)


class TranslationQueue(queue.PriorityQueue):
    # Give revisions a turn amid continuous background preloading.
    def _init(self,maxsize):
        super()._init(maxsize)
        self.preloads=0

    def _get(self):
        if self.queue[0][0]==1 and self.preloads>=6:
            import heapq
            index=min((i for i,x in enumerate(self.queue) if x[0]==2 and isinstance(x[2],Revision)),
                      key=lambda i:self.queue[i][1],default=None)
            if index is not None:
                job=self.queue.pop(index)
                heapq.heapify(self.queue)
                self.preloads=0
                return job
        result=super()._get()
        if result[0]==1:self.preloads=min(6,self.preloads+1)
        elif result[0]==2:self.preloads=0
        return result

class TranslationService:
    """Deduplicated bounded queue and SQLite cache; HTTP never waits on inference."""

    def __init__(self, backend: Callable[[str, str], str | None], db_path: Path, glossary: dict[str, str], namespace: str = "argos-v1", show_drafts=False, force_korean=False, warming=False):
        self.memory = Memory(db_path.with_name(db_path.stem + "_reviewed.sqlite3"))
        self.contexts = {}
        self.show_drafts=show_drafts
        self.force_korean=bool(force_korean and show_drafts)
        self.retry_at={}
        self.last_game_contact=0
        self.client_version=None
        self.layout={}
        self.requested_items=0
        self.displayed={"approved":0,"draft":0,"numeric":0}
        self.backend = backend
        self.glossary = glossary
        self.namespace = namespace
        self.lock = threading.RLock()
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS translations (engine TEXT, lang TEXT, source TEXT, result TEXT, PRIMARY KEY(engine, lang, source))")
        self.db.commit()
        self.work = TranslationQueue(MAX_QUEUE)
        self.catalog=None
        self.lexical={}
        self.lexical_state="absent"
        self.phrases=None
        self.ready_event=threading.Event()
        self.phase='starting' if warming else 'ready'
        if not warming:self.ready_event.set()
        self.closing=False
        self.latency=Timing()
        self.queue_serial=0
        self.boosted=set()
        self.pending: set[tuple[str, str]] = set()
        self.skipped: set[tuple[str, str]] = set()
        self.stats = {"translated": 0, "cache_hits": 0, "skipped": 0, "errors": 0}
        self.revising={}
        self.stats.update(refined=0,replaced=0,revision_errors=0)
        self.worker = threading.Thread(target=self._worker, daemon=True, name="translate-worker")
        self.worker.start()

    def load_catalog(self):
        from game_catalog import read_catalog
        try:
            self.catalog=read_catalog()
            if self.catalog:
                print('[기본 게임 용어] 언어별 표현 '+str(self.catalog.accepted)+'개 연결',flush=True)
        except Exception as exc:
            print('[기본 게임 용어] 자료를 읽지 못해 기존 번역을 계속합니다. '+type(exc).__name__,flush=True)

    def learn_languages(self):
        if not self.catalog:return
        from parallel_speech import load_models
        try:
            self.lexical,self.lexical_state=load_models(self.catalog)
        except Exception as exc:
            self.lexical_state="error"
            print('[언어 학습] 기본 번역 유지',type(exc).__name__,flush=True)

    def relearn(self):
        from phrase_learner import learn
        with self.memory.lock:
            current=self.memory.db.execute('PRAGMA data_version').fetchone()[0],self.memory.review_generation
        if current==getattr(self,'learned_at',None):return
        self.phrases=learn(self.memory,self.phrases,getattr(self,"index_path",None))
        self.learned_at=current

    def engine_tag(self,context):
        return self.namespace+":"+VERSION+":"+(self.catalog.signature if self.catalog else "")+":"+(self.phrases.signature if self.phrases else "")+":"+role(context)+":"+self.backend.engine_tag(context) if getattr(self.backend,'supports_context',False) else self.namespace

    def contact(self,client,count=0):
        now=time.time()
        version=client.get('version')if isinstance(client,dict)and client.get('name')=='dst_auto_korean'else None
        if not isinstance(version,str)or not re.fullmatch(r'[0-9.]{1,20}',version):version='legacy'
        with self.lock:
            fresh=now-self.last_game_contact>90
            self.last_game_contact=now;self.client_version=version;self.requested_items+=count
            if fresh:self.layout={}
            layout=client.get('layout') if isinstance(client,dict) else None
            if isinstance(layout,dict) and all(type(layout.get(k)) is int and 0<=layout[k]<=100000 for k in ('fit','overflow')):
                self.layout={k:layout[k] for k in ('fit','overflow')}
        if fresh:print('[게임 연결 확인] 게임 모드 → start.bat 번역 프로그램 통신 수신. 버전: '+version,flush=True)

    def enqueue(self,text,context,lang=None,priority=False):
        lang=lang or source_language(text,allow_templates=self.force_korean)
        if not lang:return False
        key=(lang,text)
        with self.lock:
            if self.retry_at.get(key,0)>time.monotonic():return False

            if key not in self.pending or (priority and key not in self.boosted):
                if not priority and self.work.qsize()>=MAX_QUEUE-64:return False
                try:
                    self.queue_serial+=1;self.work.put_nowait((0 if priority else 1,self.queue_serial,key));self.pending.add(key)
                    if priority:self.boosted.add(key)
                except queue.Full:return False
            self.contexts.setdefault(key,set()).add(context)
        return True

    def pending_response(self,text):
        if self.force_korean:
            from display_pipeline import pending_text
            return {'state':'pending','text':pending_text(text),'temporary':True}
        return {'state':'review'}

    def maybe_refresh(self,text,context):
        if not self.force_korean or not getattr(self.backend,'supports_context',False):return False
        quality=self.memory.get_quality(context,text)
        if quality.get('engine_tag')!=self.engine_tag(context)or(quality.get('retry_after')and quality['retry_after']<=time.time()):return self.enqueue(text,context)
        return False

    def review_response(self,text,context,reason):
        if not self.force_korean:return {'state':'review'}
        with self.lock:self.displayed['review']=self.displayed.get('review',0)+1
        from display_pipeline import pending_text
        marker=pending_text(text).replace('번역 중','번역 검수 대기',1)
        return {'state':'review','text':marker,'temporary':True,'review_reason':str(reason)}

    def draft_response(self,text,context,target):
        from translation_memory import validate_pair
        from translation_rules import correct_terms,validate_terms
        from display_pipeline import display_valid
        if not self.show_drafts:return {'state':'review'}
        if not self.force_korean and self.memory.get_hold(context,text):return {'state':'review'}
        refreshing=self.maybe_refresh(text,context)
        from boilerplate import boilerplate
        if boilerplate(text,target):
            return self.review_response(text,context,'무관한 자동 생성 문구')
        target=correct_terms(text,target)
        try:
            validate_pair(text,target)
            if not self.force_korean:validate_terms(text,target,context)
            if not valid_translation(target)or(self.force_korean and not display_valid(text,target)):raise ValueError('Invalid display text')
        except ValueError as exc:
            self.memory.hold(context,text,target,source_language(text,True)or'unknown',str(exc))
            return self.review_response(text,context,exc)
        # Surface realization only. Keep original teacher output in the training store.
        styled=False
        if self.phrases and context.startswith(('DIALOGUE.','STRINGS.CHARACTERS.')):
            glossary=getattr(self.phrases,'speech_names',None)
            restored=glossary.restore(context,text,target) if glossary else target
            from speech_openings import improve
            adjusted=improve(context,text,restored,self.phrases,self.catalog)
            polished=self.phrases.voice.polish(context,text,adjusted)
            styled=polished!=target
            target=polished
        with self.lock:
            self.displayed['draft']+=1
            if styled:self.displayed['styled']=self.displayed.get('styled',0)+1
        response={'state':'ready','text':target,'reviewed':False}
        from translation_rules import assess
        if styled:response["styled"]=True
        review=assess(text,target,context)
        if review['review_reasons']:
            response.update(needs_review=True,review_reasons=review['review_reasons'])
            with self.lock:self.displayed['review']=self.displayed.get('review',0)+1
        started=self.revising.get((context,text))
        if refreshing or started is not None:
            response['refresh_pending']=True
            if started is not None:
                response['retry_seconds']=.5 if time.monotonic()-started<2 else 2
        return response

    def lookup_mixed(self,text,context,priority=False):
        # Keep every existing Korean/non-CJK character in place. Only untranslated
        # Han/Kana runs are looked up; composed machine results remain drafts.
        # Item names can contain punctuation (e.g. 胃袋·星界囊); keep the
        # whole approved noun instead of asking the model about its fragments.
        item_ui=context.startswith('CUSTOM_UI.') and any(key in context.upper()for key in ('HOVER','INVENTORY','ITEM','CRAFTING','INGREDIENT','CONTAINER'))
        if item_ui:
            for prefix in ('물 묻은 ','미끄러운 ','축축한 ','눅눅한 ','포화된 ','물기있는 ','무너진 ','질척한 '):
                if not text.startswith(prefix):continue
                noun=text[len(prefix):]
                pair=self.memory.reusable_approved('STRINGS.NAMES.__UI_COMPOSITION',noun)
                if pair:
                    target=prefix+pair['target']
                    try:self.memory.put(context,text,target,'mixed','draft','Exact Korean base adjective plus complete approved item name')
                    except ValueError:break
                    return {'state':'ready','text':target,'reviewed':False}
                break
        pattern=re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3040-\u30ff\u31f0-\u31ff]+")
        pending=False;refreshing=False
        def fragment(match):
            nonlocal pending,refreshing
            result=self.lookup(match.group(),context+'.CJK_FRAGMENT',priority=priority)
            if result.get('state')!='ready':pending=True
            if result.get('refresh_pending'):refreshing=True
            return result.get('text')or'번역 중…'
        target=pattern.sub(fragment,text)
        if not pending:
            from display_pipeline import display_valid
            if not display_valid(text,target):return self.pending_response(text)
            try:self.memory.put(context,text,target,'mixed','draft','CJK-only composition; existing Korean preserved')
            except ValueError:return self.pending_response(text)
        result={'state':'pending'if pending else'ready','text':target,'reviewed':False}
        if pending:result['temporary']=True
        if refreshing:result.update(refresh_pending=True,retry_seconds=1)
        return result

    def lookup(self, text: str, context: str = "legacy", priority=False) -> dict:
        # Rimuru's authored WrapChinese inserts display breaks even inside "10".
        # Reuse only an exact, approved unwrapped source in this specific native UI.
        # Never store the broken numeric rendering as an approved training pair.
        if context.startswith('CUSTOM_UI.') and 'RimuruGuideBook' in context and '\n' in text and HAN.search(text):
            normalized=text.replace('\r','').replace('\n','')
            reused=self.memory.reusable_approved(context,normalized)
            if reused:
                from translation_memory import validate_pair
                try:validate_pair(normalized,reused['target'])
                except ValueError:pass
                else:return {'state':'ready','text':reused['target'],'reviewed':True,'native_soft_wrap':True}
        if HANGUL.search(text):
            if not (HAN.search(text)or KANA.search(text)):return {"state":"skip"}
            exact=self.memory.get(context,text)
            if not exact or exact['status']!='approved':
                reused=self.memory.reusable_approved(context,text)
                if reused:
                    try:
                        self.memory.put(context,text,reused['target'],'mixed','approved','Exact reviewed mixed UI reuse: '+reused['context'])
                        exact=self.memory.get(context,text)
                    except ValueError:pass
            if exact and exact['status']=='approved' and not self.memory.get_hold(context,text):
                return {'state':'ready','text':exact['target'],'reviewed':True}
            return self.lookup_mixed(text,context,priority)
        reviewed = self.memory.get(context, text)
        if not reviewed or reviewed['status']!='approved':
            reused=self.memory.reusable_approved(context,text)
            if reused:
                try:
                    self.memory.put(context,text,reused['target'],source_language(text)or'unknown','approved','Exact reviewed context-family reuse: '+reused['context'])
                    reviewed=self.memory.get(context,text)
                except ValueError:pass
        if self.show_drafts and (not reviewed or reviewed['status']!='approved') and any(ch.isdecimal() for ch in text):
            forms=getattr(self.phrases,'numeric',None)
            if forms and not self.memory.get_hold(context,text):
                value=forms.render(context,text)
                if value:
                    with self.memory.lock:
                        current=self.memory.db.execute('PRAGMA data_version').fetchone()[0],self.memory.review_generation
                        if current==getattr(self,'learned_at',None):
                            self.displayed['numeric']+=1
                            return {'state':'ready','text':value,'reviewed':False,'numeric_form':True}
        if reviewed:
            if reviewed['status']!='approved':
                if priority and self.force_korean and self.memory.get_quality(context,text).get('engine_tag')!=self.engine_tag(context):self.enqueue(text,context,priority=True)
                return self.draft_response(text,context,reviewed['target'])
            from translation_rules import correct_terms,validate_terms
            target=correct_terms(text,reviewed['target'])
            try:validate_terms(text,target,context)
            except ValueError as exc:
                self.memory.hold(context,text,target,source_language(text)or'unknown',str(exc),force=True)
                if self.force_korean:
                    from display_pipeline import display_valid
                    if display_valid(text,target):return {'state':'ready','text':target,'reviewed':True,'terminology_review':True}
                    return self.pending_response(text)
                return {"state":"review"}
            with self.lock:self.displayed['approved']+=1
            return {"state":"ready","text":target}
        held=self.memory.held_draft(context,text)
        if held:
            if self.force_korean:
                self.maybe_refresh(text,context)
                return self.draft_response(text,context,held['target'])
            return {"state":"review"}
        lang = source_language(text,allow_templates=self.force_korean)
        if lang is None:
            return {"state": "skip"}
        if text in self.glossary:
            return {"state": "ready", "text": self.glossary[text]}
        key = (lang, text)
        with self.lock:
            row = self.db.execute("SELECT result FROM translations WHERE engine=? AND lang=? AND source=?", (self.engine_tag(context), *key)).fetchone()
            if row and valid_translation(row[0]):
                self.stats["cache_hits"] += 1
                try:
                    self.memory.put(context, text, row[0], lang)
                    self.memory.set_quality(context,text,{"engine_tag":self.engine_tag(context),"engine":"cache"})
                    return self.draft_response(text,context,row[0])
                except ValueError as exc:
                    self.memory.hold(context,text,row[0],lang,str(exc))
                    return self.pending_response(text)
            attempt = self.memory.cached_draft(lang,text) if not getattr(self.backend,'supports_context',False) else None
            if attempt:
                if attempt['reason']:
                    self.memory.hold(context,text,attempt['result'],lang,attempt['reason'])
                    if self.force_korean:self.enqueue(text,context,lang,priority)
                    return self.pending_response(text)
                self.memory.put(context,text,attempt['result'],lang)
                return self.draft_response(text,context,attempt['result'])
            if key in self.skipped:
                return {"state": "skip"}
            self.enqueue(text,context,lang,priority)
        if self.force_korean:return self.pending_response(text)
        return {"state": "pending"}

    def activate(self,backend):
        with self.lock:
            if self.closing:return
            self.backend=backend
            self.phase='ready'
            self.ready_event.set()

    def _worker(self):
        self.ready_event.wait()
        contextual=getattr(self.backend,'supports_context',False)
        while True:
            priority,_,key=self.work.get()
            if key is None:self.work.task_done();return
            if isinstance(key,Revision):
                try:
                    if not self.closing:revise(self,key)
                except Exception:self.stats["revision_errors"]+=1
                finally:self.work.task_done()
                continue
            if self.closing:
                self.work.task_done();continue
            lang,text=key;results={};processed=set()
            started=time.perf_counter()
            base=getattr(self.backend,"baseline",None)
            try:
                while True:
                    with self.lock:
                        contexts=set(self.contexts.get(key,set()))-processed
                        if not contexts:
                            self.pending.discard(key)
                            self.boosted.discard(key)
                            self.contexts.pop(key,None)
                            break
                    from translation_rules import profile_id
                    for context in contexts:
                        group=context if contextual else 'shared'
                        if group not in results:
                            used_tag=self.engine_tag(context)
                            call=(lambda source:self.backend(lang,source,context))if contextual else(lambda source:self.backend(lang,source))
                            learned=self.phrases.predict(context,text) if self.phrases else None
                            catalog=self.catalog.lookup(context,text) if self.catalog and not learned else None
                            names=getattr(self.phrases,'compounds',None)
                            compound=names.predict(context,text) if contextual and names and not (learned or catalog) else None
                            if contextual and self.catalog and not (learned or catalog or compound):
                                compound=self.catalog.compose_name(context,text)
                            patterned=learned or catalog or compound or (suggest(self.memory,context,text) if isinstance(base,ArgosBackend) else None)
                            if patterned:
                                result=patterned
                            elif self.force_korean:
                                if isinstance(base,ArgosBackend) and (not priority or not self.boosted):
                                    # Snapshot only jobs already available at the same priority.
                                    # Never wait for the rest of a batch or run inference under a queue lock.
                                    with self.work.mutex:
                                        other=[k[1] for p,seq,k in self.work.queue[:20]
                                               if p==priority and isinstance(k,tuple) and k[0]==lang]
                                    base.batch.prefetch(base.routes.get(lang),lang,[text]+other,6 if priority==0 else 3)
                                from display_pipeline import translate_preserving_templates
                                result=translate_preserving_templates(call,text)
                            else:result=call(text)
                            info=dict(getattr(self.backend,'last_info',{}));info['engine_tag']=used_tag
                            if patterned:info={'engine':'phrase' if learned else ('catalog' if catalog else 'compound' if compound else 'pattern'),'engine_tag':used_tag}
                            if contextual and not patterned and context.startswith(('DIALOGUE.','STRINGS.CHARACTERS.')):
                                from speech_rescue import unusable,rescue
                                if unusable(text,result):
                                    replacement=rescue(context,text,self.phrases,self.catalog)
                                    if replacement:
                                        result=replacement
                                        info={'engine':'speech-rescue','engine_tag':used_tag}
                            results[group]=(result,info)
                            if not contextual:self.memory.cache_draft(lang,text,result)
                        result,info=results[group]
                        with self.lock:
                            if isinstance(result,str)and valid_translation(result):
                                self.db.execute('INSERT OR REPLACE INTO translations VALUES(?,?,?,?)',(info['engine_tag'],lang,text,result));self.db.commit()
                                try:self.memory.put(context,text,result,lang,commit=False)
                                except ValueError as exc:
                                    self.memory.hold(context,text,result,lang,str(exc));info['retry_after']=time.time()+30
                            else:
                                self.memory.hold(context,text,result,lang,'Model returned no valid Korean result');info['retry_after']=time.time()+30
                            self.memory.set_quality(context,text,info)
                            if (self.force_korean and isinstance(base,ArgosBackend) and isinstance(result,str) and result
                                and info.get("engine") in ("argos-fallback","trained-local")
                                and len(self.revising)<80 and self.work.qsize()<MAX_QUEUE-80
                                and (context,text) not in self.revising and (penalty(text,result,context)>10 or (context.startswith(("DIALOGUE.","STRINGS.CHARACTERS.")) and len(text)<=100 and len(self.revising)<12))
                                and not self.memory.get_hold(context,text)):
                                self.queue_serial+=1
                                job=Revision(lang,text,context,result,info["engine_tag"])
                                self.work.put_nowait((2,self.queue_serial,job))
                                self.revising[context,text]=time.monotonic()
                            processed.add(context)
                    self.stats['translated']+=len(contexts)
            except Exception as exc:
                print('[translator] '+type(exc).__name__+': translation failed; original kept.',flush=True)
                with self.lock:
                    if self.force_korean:self.retry_at[key]=time.monotonic()+30
                    else:self.skipped.add(key)
                    self.stats['errors']+=1
                    self.pending.discard(key);self.boosted.discard(key);self.contexts.pop(key,None)
            finally:
                if results:self.latency.add(started)
                self.work.task_done()

    def close(self):
        self.closing=True
        self.ready_event.set()
        manager=getattr(self,'image_ocr',None)
        if manager:manager.close()
        self.work.join()
        self.queue_serial+=1
        self.work.put((2,self.queue_serial,None))
        self.worker.join(timeout=10)
        if self.worker.is_alive(): raise RuntimeError("Translation worker still active")
        self.db.close()
        self.memory.close()

    def health(self) -> dict:
        with self.lock:
            return {"phase":self.phase,"index_reused":getattr(self.phrases,"index_reused",False),"layout":dict(self.layout),"lexical_state":self.lexical_state,"lexical_counts":{k:len(v.weights) for k,v in self.lexical.items()},"catalog_entries":self.catalog.accepted if self.catalog else 0,"learned_phrases":len(self.phrases.labels) if self.phrases else 0,"refining":len(self.revising),"worker_ms":self.latency.summary(),"status":"ok","name":"dst_auto_korean","mode":getattr(self,"mode","foreground"),"version":VERSION,"protocol":2,"review_required":True,"draft_preview":self.show_drafts,"game_connected":bool(self.last_game_contact and time.time()-self.last_game_contact<90),"last_game_contact":self.last_game_contact,"client_version":self.client_version,"requested_items":self.requested_items,"displayed":dict(self.displayed),"queued":len(self.pending),'image_ocr':self.image_ocr.health()if getattr(self,'image_ocr',None)else None,**self.stats}


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, service):
        self.service = service
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    server: LocalServer

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, fmt, *args):
        pass  # avoid logging translation content/large amounts of requests.

    def _send(self, code: int, payload: dict):
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _local(self) -> bool:
        if self.client_address[0] != "127.0.0.1":
            return False
        # Refuse browser-origin requests and DNS-rebinding hosts. Game doesn't need CORS.
        if self.headers.get("Origin") or self.headers.get("Sec-Fetch-Site"):
            return False
        host = self.headers.get("Host", "").lower()
        return host in {"127.0.0.1", "localhost", f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}

    def do_GET(self):
        if not self._local():
            self._send(403, {"error": "local game requests only"})
        elif self.path == "/v1/status":
            from continual_learning import status
            self._send(200,dict(self.server.service.health(),**status()))
        elif self.path == "/health":
            self._send(200, self.server.service.health())
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._local():
            return self._send(403, {"error": "local game requests only"})
        if self.path not in ("/v1/lookup","/v1/image_lookup","/v1/control/stop"):
            return self._send(404, {"error": "not found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY:
                # A close with unread POST data can reset WinSock before the
                # client receives 413. Discard a bounded amount without parsing.
                if length>MAX_BODY:
                    self.connection.settimeout(.2)
                    try:self.rfile.read(min(length,MAX_BODY+65536))
                    except OSError:pass
                    finally:self.connection.settimeout(10)
                return self._send(413, {"error": "invalid body size"})
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if self.path=='/v1/image_lookup':
                items=body.get('items')if isinstance(body,dict)else None
                if not isinstance(items,list)or not 1<=len(items)<=4 or any(not isinstance(i,dict)or not isinstance(i.get('atlas'),str)or not isinstance(i.get('texture'),str)for i in items):return self._send(400,{'error':'invalid image items'})
                manager=getattr(self.server.service,'image_ocr',None)
                if manager is None:return self._send(200,{'results':[{'state':'unavailable'}for _ in items]})
                self.server.service.contact(body.get('client'),0)
                return self._send(200,{'results':[manager.lookup(i['atlas'],i['texture'])for i in items]})
            if self.path=='/v1/control/stop':
                if not isinstance(body,dict)or body.get('action')!='stop':return self._send(400,{'error':'invalid action'})
                self._send(200,{'status':'stopping','name':'dst_auto_korean'})
                threading.Thread(target=self.server.shutdown,daemon=True).start()
                return
            if isinstance(body,dict) and body.get('heartbeat')is True:
                client=body.get('client')
                if not isinstance(client,dict)or client.get('name')!='dst_auto_korean':return self._send(400,{'error':'invalid client'})
                self.server.service.contact(client)
                from hashlib import sha256
                revision=sha256(self.server.service.engine_tag('heartbeat').encode()).hexdigest()[:24]
                return self._send(200,{'status':'connected','version':VERSION,'revision':revision})
            items = body.get("items") if isinstance(body, dict) else None
            if items is None and isinstance(body,dict) and isinstance(body.get("texts"),list):
                items = [{"text":t,"context":"legacy"} for t in body["texts"]]
            if not isinstance(items,list) or not 1 <= len(items) <= MAX_BATCH:
                return self._send(400, {"error":"invalid items"})
            if any(not isinstance(i,dict) or not isinstance(i.get("text"),str) or not isinstance(i.get("context"),str)
                   or not 1 <= len(i["context"]) <= 2048 or len(i["text"].encode("utf-8")) > MAX_TEXT_BYTES for i in items):
                return self._send(400, {"error":"invalid item"})
        except (ValueError, UnicodeError, OSError):
            return self._send(400, {"error": "invalid JSON"})
        self.server.service.contact(body.get("client"),len(items))
        # Publish a request group before the worker starts the first inference.
        with self.server.service.lock:
            results=[self.server.service.lookup(i["text"],i["context"],i.get("priority") is True) for i in items]
        self._send(200,{"results":results})


DEMO = {"Crystal Lantern": "수정 등불", "A lamp for the cold night.": "추운 밤을 위한 등불.", "Moonlit Workshop": "달빛 작업장"}


def warmed_backend():
    backend = ArgosBackend()
    for lang,sample in (("en","Warm fire"),("zh","篝火"),("ja","焚き火")):
        if lang in backend.available:
            try:backend(lang,sample)
            except Exception as exc:print("[사전 준비]",lang,type(exc).__name__)
    return backend

def main():
    parser = argparse.ArgumentParser(description="DST automatic Korean translation companion")
    parser.add_argument("--background", action="store_true", help="serve without keyboard input; stop with stop_translation.bat")
    parser.add_argument("--demo", action="store_true", help="serve only the three synthetic test phrases without Argos")
    parser.add_argument("--check", action="store_true", help="verify installed English model with a synthetic phrase and exit")
    parser.add_argument("--check-all", action="store_true", help="verify English, Chinese and Japanese models and exit")
    options = parser.parse_args()
    if options.demo and (options.check or options.check_all):
        parser.error("--demo cannot be combined with model checks")
    try:
        if options.demo:
            backend = lambda lang, text: DEMO.get(text)
            namespace = "demo-v1"
            print("DEMO: only three synthetic test phrases are translated.")
        else:
            from reviewed_bootstrap import seed_reviewed
            seed=seed_reviewed()
            print('[검수 번역] 확정 자료 '+str(seed.get('approved_count',0))+'건 연결 완료. 이번에 추가한 자료: '+str(seed.get('imported',0))+'건.',flush=True)
            backend = warmed_backend() if options.check or options.check_all else None
            namespace = "argos-v1"

        if options.check or options.check_all:
            cases = [("en", "A lamp for the cold night.")]
            if options.check_all:
                cases += [("zh", "这是一盏灯。"), ("ja", "これはランプです。")]
            for lang, sample in cases:
                text = backend(lang, sample)
                if not valid_translation(text):
                    raise RuntimeError(f"{lang} model produced no Korean output.")
                print(f"Model test result {lang}:", text)
            return
        monitor=None
        if not options.demo:
            from continual_learning import LearnedDraftBackend,Monitor
            backend=LearnedDraftBackend(backend)

        data = STORE
        data.mkdir(exist_ok=True)
        glossary = read_glossary(HERE / "glossary.json")
        from translation_rules import config
        preview=config('display_settings.json',{}).get('show_drafts',True) and not options.demo
        service = TranslationService(backend, data / "cache.sqlite3", glossary, namespace,warming=not options.demo,show_drafts=preview,force_korean=preview and config('display_settings.json',{}).get('force_korean',True))
        cancel=threading.Event()
        starter=None
        failures=[]
        def initialize():
            nonlocal monitor
            try:
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=1,thread_name_prefix='model-warmup') as pool:
                    model=pool.submit(warmed_backend)
                    for phase,load in [('catalog',service.load_catalog),('phrases',service.relearn),('languages',service.learn_languages)]:
                        if cancel.is_set():return
                        service.phase=phase
                        load()
                    service.phase='model'
                    trained=LearnedDraftBackend(model.result())
                if cancel.is_set():return
                monitor=Monitor(service)
                service.activate(trained)
                print('[자동 한글화] 초벌 및 정밀 번역 준비 완료',flush=True)
            except Exception as exc:
                failures.append(exc)
                if not cancel.is_set():server.shutdown()
        service.mode="background"if options.background else"foreground"
        try:
            with LocalServer(("127.0.0.1", PORT), service) as server:
                if not options.demo:
                    from image_translation import ImageTranslator
                    service.index_path=data/"phrase-index-v1.json"
                    service.image_ocr=ImageTranslator(service)
                    print('[자동 한글화] 검수 번역 사용 가능. 새 문구는 준비되는 대로 번역합니다.',flush=True)
                    starter=threading.Thread(target=initialize,name='translation-init',daemon=True)
                    starter.start()
                print("[자동 한글화 "+VERSION+"] 게임 연결 대기 중. 세계에 입장하면 자동으로 번역합니다.",flush=True)
                print("[화면 표시] 초벌 번역 "+("켜짐 — 검수 번역 우선, 초벌은 조건부 후보 학습"if preview else"꺼짐 — 검수된 번역만 표시"),flush=True)
                print(f"Auto Korean ready: http://127.0.0.1:{server.server_port}", flush=True)
                stopper = None if options.background else ConsoleStop(server)
                if stopper:stopper.start()
                print("백그라운드 번역 실행 중. stop_translation.bat로 종료합니다."if options.background else"Keep this window open while playing. Ctrl+G to stop.",flush=True)
                try:server.serve_forever()
                finally:
                    cancel.set()
                    if stopper:stopper.close()
        finally:
            cancel.set()
            if starter:starter.join()
            if monitor is not None:monitor.close()
            service.close()
        if failures:raise failures[0]
    except KeyboardInterrupt:
        print("\nStopped.")
    except Exception as exc:
        print(f"Startup error: {exc}", flush=True)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
