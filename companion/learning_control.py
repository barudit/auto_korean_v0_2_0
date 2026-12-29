"""Bounded model deployment and rollback, kept separate from training."""
from pathlib import Path
import hashlib,json,shutil,time,os,uuid
from runtime_paths import PROJECT,RUNTIME
LEARNING=RUNTIME/'learning'

def read_json(path,default=None):
    try:return json.loads(Path(path).read_text('utf-8-sig'))
    except (OSError,ValueError):return {}if default is None else default

def write_json(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
        for attempt in range(9):
            try:os.replace(tmp,path);break
            except PermissionError:
                if attempt==8:raise
                time.sleep(.04*(attempt+1))
    finally:tmp.unlink(missing_ok=True)


def active_path():
    d=read_json(LEARNING/'deployment.json')
    if d.get('use_active')is False:return None
    path=Path(d.get('selected',str(LEARNING/'active.pt'))).resolve()
    if path.parent not in (LEARNING.resolve(),(PROJECT/'BackUP').resolve()):return None
    return path if path.is_file()else None

def publish(candidate,metrics):
    deployment=read_json(LEARNING/'deployment.json')
    if deployment.get('manual_hold'):return False
    previous=active_path();backup=None
    if previous:
        digest=hashlib.sha256(previous.read_bytes()).hexdigest()
        old_step=deployment.get('steps','unknown')
        backup=PROJECT/'BackUP'/('local_translation_model_v'+str(old_step)+'_'+digest[:8]+'.pt')
        if previous.resolve()!=backup.resolve():shutil.copy2(previous,backup)
        old=deployment.get('previous')
        if old:
            obsolete=Path(old).resolve()
            if obsolete!=backup.resolve()and obsolete.parent==(PROJECT/'BackUP').resolve()and obsolete.name.startswith('local_translation_model_v')and obsolete.suffix=='.pt':obsolete.unlink(missing_ok=True)
    target=LEARNING/'active.pt';tmp=LEARNING/'active.pt.tmp';shutil.copy2(candidate,tmp);tmp.replace(target)
    write_json(LEARNING/'deployment.json',{'use_active':True,'selected':str(target),'previous':str(backup)if backup else None,'previous_digest':digest if backup else None,'previous_steps':deployment.get('steps'),'steps':metrics['steps'],'model_id':hashlib.sha256(target.read_bytes()).hexdigest()[:16],'deployed_at':time.time(),'manual_hold':False,'validation_score':metrics['candidate_hybrid_chrf'],'self_training_examples':metrics.get('self_training_examples',0),'validation_approved_only':metrics.get('validation_approved_only',True),'training_data_signature':metrics.get('dataset')})
    return True

def rollback():
    d=read_json(LEARNING/'deployment.json');previous=d.get('previous')
    if previous:
        p=Path(previous).resolve()
        if p.parent!=(PROJECT/'BackUP').resolve()or not p.is_file():raise ValueError('Verified rollback checkpoint missing')
        d.update(use_active=True,selected=str(p),steps=d.get('previous_steps'),model_id=hashlib.sha256(p.read_bytes()).hexdigest()[:16])
    else:d.update(use_active=False,selected=None,model_id='argos-fallback')
    d.update(manual_hold=True,rollback_at=time.time())
    write_json(LEARNING/'deployment.json',d)
    return {'using':d['model_id'],'automatic_promotion_paused':True}

def recover_if_current(stamp,reason):
    """On repeated inference exceptions retire only the exact failed deployment."""
    path=active_path()
    if not path or (str(path),path.stat().st_mtime_ns)!=stamp:return False
    d=read_json(LEARNING/'deployment.json')
    if d.get('previous') and Path(d['previous']).resolve()==path.resolve():
        d['previous']=None
    prior=Path(d['previous']).resolve() if d.get('previous') else None
    if prior and prior.parent==(PROJECT/'BackUP').resolve() and prior.is_file() and d.get('previous_digest') and hashlib.sha256(prior.read_bytes()).hexdigest()==d['previous_digest']:
        d.update(selected=str(prior),model_id=d['previous_digest'][:16],steps=d.get('previous_steps'),previous=None)
    else:d.update(use_active=False,selected=None,model_id='argos-fallback')
    d.update(manual_hold=True,recovery_reason=reason,rollback_at=time.time())
    write_json(LEARNING/'deployment.json',d)
    return True


def resume():
    d=read_json(LEARNING/'deployment.json');d['manual_hold']=False;write_json(LEARNING/'deployment.json',d)
    return {'automatic_promotion_paused':False}
