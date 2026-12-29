"""Low-weight teacher/student self-training; pseudo labels never become approved memory."""
import hashlib,json,re,time
from collections import Counter,defaultdict
from translation_memory import validate_pair
from translation_rules import assess,validate_terms,profile_id

def settings(config):
    data=config.get('self_training',{})
    return data if isinstance(data,dict)else{}

def select_pseudo(memory,approved_sources,heldout_sources,options,now=None,observe=True):
    now=time.time()if now is None else now
    from boilerplate import boilerplate
    excluded=Counter();groups=defaultdict(list)
    if options.get('enabled')is not True:return [],{'disabled':1}
    memory.db.execute('CREATE TABLE IF NOT EXISTS pseudo_observations (context TEXT,source_hash TEXT,target_hash TEXT,first_seen REAL,last_seen REAL,count INTEGER,PRIMARY KEY(context,source_hash))')
    for row in memory.rows('draft'):
        source,target,context=row['source'],row['target'],row['context']
        reason=None
        quality=memory.get_quality(context,source)
        if source in heldout_sources or int(hashlib.sha256(source.encode()).hexdigest()[:8],16)%10==0:reason='heldout_source'
        elif source in approved_sources:reason='approved_source'
        elif boilerplate(source,target):reason='unrelated_web_label'
        elif memory.get_hold(context,source):reason='review_hold'
        elif quality.get('engine')not in ('argos-fallback','argos-teacher'):reason='not_independent_teacher'
        elif any(v in context.lower()for v in ('chat','playername','ocr.','image_ocr','dialogue.','.timing_probe','.autoko_test')):reason='excluded_context'
        elif not 6<=len(source)<=120 or not 3<=len(target)<=180:reason='length'
        elif re.search('[%{}<>가-힣]',source)or re.search('[\u3400-\u9fff\u3040-\u30ffA-Za-z]',target):reason='format_or_untranslated'
        else:
            try:validate_pair(source,target);validate_terms(source,target,context)
            except ValueError:reason='protected_content'
        if not reason:
            from refinement import penalty
            if penalty(source,target,context)>35:reason='risk'
        if not reason and assess(source,target,context)['review_reasons']:reason='quality_review'
        if not reason and len(target)>8 and max(Counter(target).values())/len(target)>.4:reason='repetition'
        if reason:excluded[reason]+=1;continue
        digest=hashlib.sha256(target.encode()).hexdigest();key=row['source_hash']
        old=memory.db.execute('SELECT target_hash,first_seen,last_seen,count FROM pseudo_observations WHERE context=? AND source_hash=?',(context,key)).fetchone()
        first=now if not old or old[0]!=digest else old[1]
        count=1 if not old or old[0]!=digest else old[3]+int(now-old[2]>=1)
        last=now if not old or old[0]!=digest or count>old[3] else old[2]
        if observe:memory.db.execute('INSERT OR REPLACE INTO pseudo_observations VALUES(?,?,?,?,?,?)',(context,key,digest,first,last,count))
        if count<int(options.get('min_observations',2))or now-first<float(options.get('min_stable_seconds',60)):
            excluded['waiting_for_stability']+=1;continue
        groups[(source,profile_id(context))].append(row)
    if observe:memory.db.commit()
    selected=[]
    for (source,role),rows in groups.items():
        if len({r['target']for r in rows})!=1:excluded['conflicting_drafts']+=len(rows);continue
        selected.append({'source':source,'target':rows[0]['target'],'context':role,'pseudo_label':True,'training_weight':float(options.get('weight',.2))})
    selected.sort(key=lambda r:hashlib.sha256((r['context']+'\0'+r['source']).encode()).hexdigest())
    cap=max(0,int(options.get('max_examples',2048)))
    return selected[:cap],dict(excluded)

def combine(approved_train,validation,pseudo,options):
    heldout={r['source']for r in validation};known={r['source']for r in approved_train}
    cap=min(int(options.get('max_examples',2048)),max(0,int(len(approved_train)*float(options.get('max_fraction',.1)))))
    chosen=[r for r in pseudo if r['source']not in heldout and r['source']not in known][:cap]
    if len(chosen)<int(options.get('minimum_examples',32)):chosen=[]
    return [dict(r,pseudo_label=False,training_weight=r.get('training_weight',1.))for r in approved_train]+chosen,chosen
