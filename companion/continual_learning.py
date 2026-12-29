"""Automatic bounded learning jobs and validated-model draft inference."""
from runtime_paths import STORE,RUNTIME
from pathlib import Path
import hashlib,json,os,subprocess,sys,threading,time,uuid
from translation_memory import Memory,validate_pair
from translation_rules import config,correct_terms,exact_term,profile_id
from learning_control import LEARNING,active_path,read_json
HERE=Path(__file__).resolve().parent

def signature(rows):
    data=b'stream-filter-v2'+json.dumps([(r['context'],r['source'],r['target'],r.get('training_weight'),r.get('provenance'))for r in rows],ensure_ascii=False).encode()
    for name in ('speaker_profiles.json','terminology.json'):
        data+=(HERE/name).read_bytes()
    return hashlib.sha256(data).hexdigest()

def maybe_start(force=False,startup=False):
    settings=config('learning_settings.json',{'enabled':False})
    if not settings.get('enabled')and not force:return {'started':False,'reason':'disabled'}
    LEARNING.mkdir(parents=True,exist_ok=True)
    state=read_json(LEARNING/'state.json');now=time.time()
    if state.get('status')=='training'and now-state.get('started',0)<900:return {'started':False,'reason':'training'}
    m=Memory(STORE/'cache_reviewed.sqlite3')
    try:
        rows=m.rows('approved')
        from self_training import settings as self_options,select_pseudo
        pseudo,pseudo_exclusions=select_pseudo(m,{r['source']for r in rows},set(),self_options(settings))
    finally:m.close()
    if len(rows)<100:return {'started':False,'reason':'not_enough_approved_data'}
    digest=signature(rows+pseudo);last=read_json(LEARNING/'last_evaluation.json')
    unchanged=last.get('dataset')==digest
    if not force:
        interval=settings.get('continuation_interval_seconds',7200)if unchanged else settings.get('min_interval_seconds',1800)
        if unchanged and last.get('rounds_for_dataset',0)>=settings.get('max_rounds_same_dataset',6):return {'started':False,'reason':'waiting_for_new_approved_data'}
        wait=max(0,interval-(now-state.get('finished',state.get('started',0))))
        if wait and not(startup and settings.get('train_on_start',True)):return {'started':False,'reason':'cooldown','next_training_in_seconds':round(wait)}
    job_id=uuid.uuid4().hex
    training_python=RUNTIME/'venv/Scripts/python.exe'
    args=[str(training_python)if training_python.exists()else sys.executable,str(HERE/'train_local.py'),'--job-id',job_id,'--steps',str(settings.get('steps_per_job',600)),'--time-budget',str(settings.get('time_budget_seconds',180)),'--eval-size',str(settings.get('validation_examples',64))]
    flags=(subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS) if os.name=='nt'else 0
    log=(LEARNING/'automatic-training.log').open('a',encoding='utf-8')
    try:p=subprocess.Popen(args,cwd=HERE,stdout=log,stderr=subprocess.STDOUT,creationflags=flags)
    finally:log.close()
    return {'started':True,'pid':p.pid,'job_id':job_id,'approved_count':len(rows),'self_training_candidates':len(pseudo)}

class Monitor:
    def __init__(self,service=None):
        self.stop_event=threading.Event();self.owned_job=None;self.service=service
        self.thread=threading.Thread(target=self.run,name='approved-data-learning',daemon=True);self.thread.start()
    def run(self):
        previous=None;previous_training=None;connected=None;startup=True;last_check=0
        while not self.stop_event.is_set():
            try:
                if time.monotonic()-last_check>=60 or startup:
                    busy=self.service and (len(self.service.pending)>8 or self.service.boosted)
                    if self.service and not busy and hasattr(self.service,"relearn"):self.service.relearn()
                    result={'started':False,'reason':'active_translation'} if busy else maybe_start(startup=startup);startup=False;last_check=time.monotonic()
                    self.owned_job=result.get('job_id',self.owned_job)
                    if result.get('started'):
                        old_state=read_json(LEARNING/'state.json');previous_training=(old_state.get('status'),old_state.get('finished'))
                    from learning_control import write_json
                    write_json(LEARNING/'monitor.json',dict(result,checked_at=time.time()))
                    label='started'if result.get('started')else result.get('reason')
                    if label!=previous:
                        messages={'started':'검수 자료와 조건을 통과한 초벌 후보로 자동 재학습을 시작했습니다.','training':'재학습 진행 중입니다.','disabled':'자동 재학습이 꺼져 있습니다.','not_enough_approved_data':'확정 번역 자료가 더 필요합니다.','waiting_for_new_approved_data':'이어 학습 횟수를 마쳐 새 확정 자료를 기다립니다.','cooldown':'다음 학습까지 약 '+str(round(result.get('next_training_in_seconds',0)/60))+'분 대기합니다.'}
                        print('[자동 재학습] '+messages.get(label,str(label)),flush=True);previous=label
                state=read_json(LEARNING/'state.json');identity=(state.get('status'),state.get('finished'))
                if identity!=previous_training and state.get('status')in ('complete','failed','interrupted'):
                    if state['status']=='complete':
                        print('[재학습 결과] 누적 '+str(state.get('steps',0))+'단계. '+('성능 기준 통과 — 새 모델 사용.'if state.get('promoted')else'성능 기준 미달 또는 교체 보류 — 기존 모델 유지.'),flush=True)
                    else:print('[재학습 상태] '+state['status'],flush=True)
                    previous_training=identity
                if state.get('status')=='training':
                    print('[학습 진행] '+str(state.get('phase','preparing'))+' | '+str(state.get('current_step',0))+'/'+str(state.get('planned_steps','?'))+'단계 | 초벌 후보 '+str(state.get('self_training_examples',0))+'개',flush=True)
                if self.service:
                    health=self.service.health();live=health['game_connected']
                    if live:
                        shown=health['displayed']
                        print('[게임 번역] 연결됨 | 요청 '+str(health['requested_items'])+' | 확정 응답 '+str(shown['approved'])+' | 초벌 응답 '+str(shown['draft'])+' | 처리 대기 '+str(health['queued'])+' | 검수 대기 응답 '+str(shown.get('review',0)),flush=True)
                        image=health.get('image_ocr')or{}
                        print('[이미지 번역] 요청 '+str(image.get('requested',0))+' | 캐시 '+str(image.get('cache_hits',0))+' | 읽은 이미지 '+str(image.get('recognized_assets',0))+' | 발견 문구 '+str(image.get('recognized_lines',0))+' | 인식 대기 '+str(image.get('pending',0)),flush=True)
                    elif connected is True:print('[게임 연결] 최근 90초간 요청 없음 — 재입장 또는 모드 상태를 확인하세요.',flush=True)
                    connected=live
            except Exception as exc:print('[자동 재학습] 상태 확인 오류: '+type(exc).__name__,flush=True)
            if self.stop_event.wait(10):break
    def close(self):
        self.stop_event.set();self.thread.join(timeout=2)
        state=read_json(LEARNING/'state.json')
        if self.owned_job and state.get('job_id')==self.owned_job and state.get('status')=='training':
            (LEARNING/'stop.request').write_text('translation service stopped',encoding='utf-8')

class LearnedDraftBackend:
    supports_context=True
    def engine_tag(self,context):
        now=time.monotonic()
        old=getattr(self,'_stamp',None)
        if not old or now-old[0]>.25:
            path=active_path()
            old=self._stamp=(now,path.stat().st_mtime_ns if path else None)
        return ("local-"+str(old[1])+":"+profile_id(context))if old[1] else("argos-profile:"+profile_id(context))
    def __init__(self,baseline):
        self.baseline=baseline;self.available=getattr(baseline,'available',[]);self.loaded=None;self.model=None;self.vocab=None;self.trained_profiles=set();self.last_info={}
    def __call__(self,lang,text,context=''):
        term=exact_term(text)
        if term:self.last_info={'engine':'locked-terminology'};return term
        path=active_path()
        if path:
            stamp=(str(path),path.stat().st_mtime_ns)
            try:
                if stamp!=self.loaded:
                    from local_model import load_checkpoint
                    self.model,self.vocab,saved=load_checkpoint(path);self.model.eval();self.loaded=stamp
                    self.trained_profiles=set(saved.get('trained_profiles',[]))
                if profile_id(context)in self.trained_profiles:
                    result=self.model.predict(self.vocab,text,context)
                    self.failures=0
                    if result and result['mean_logprob']>=-3.0:
                        target=correct_terms(text,result['text'])
                        from translation_rules import validate_terms
                        try:
                            from boilerplate import boilerplate
                            if boilerplate(text,target):raise ValueError("unrelated web label")
                            validate_pair(text,target)
                            validate_terms(text,target,context)
                        except ValueError:
                            self.last_info={'engine':'argos-fallback'}
                            return correct_terms(text,self.baseline(lang,text))
                        self.last_info={'engine':'trained-local','model':stamp[1],'mean_logprob':result['mean_logprob']}
                        return target
            except Exception as exc:
                self.failures=(getattr(self,'failures',0) if getattr(self,'failed_stamp',None)==stamp else 0)+1
                self.failed_stamp=stamp
                if self.failures>=3:
                    from learning_control import recover_if_current
                    try:
                        if recover_if_current(stamp,type(exc).__name__):
                            self._stamp=None;self.loaded=None;self.failures=0
                            print('[모델 복구] 반복 오류로 이전 모델 또는 기본 엔진으로 복구했습니다.',flush=True)
                    except OSError:pass
        target=self.baseline(lang,text);self.last_info={'engine':'argos-fallback'}
        return correct_terms(text,target)

def status():
    state=read_json(LEARNING/'state.json');deployment=read_json(LEARNING/'deployment.json')
    return {'learning':state,'deployment':deployment,'settings':config('learning_settings.json',{})}
