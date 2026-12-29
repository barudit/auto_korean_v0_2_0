"""Train and validate local weights. Approved validation with separate bounded low-weight pseudo labels."""
from runtime_paths import STORE,RUNTIME
import argparse,hashlib,json,os,random,time
from pathlib import Path
from contextlib import contextmanager
from translation_memory import Memory,validate_pair

LEARNING=RUNTIME/'learning'

def atomic_json(path,value):
    from learning_control import write_json
    write_json(path,value)


@contextmanager
def training_lock():
    LEARNING.mkdir(parents=True,exist_ok=True);f=(LEARNING/'training.lock').open('a+b');locked=False
    try:
        if f.tell()==0:f.write(b'0');f.flush()
        f.seek(0)
        if os.name=='nt':
            import msvcrt
            try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1);locked=True
            except OSError:pass
        else:
            import fcntl
            try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);locked=True
            except OSError:pass
        yield locked
    finally:
        if locked:
            f.seek(0)
            if os.name=='nt':
                import msvcrt;msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:
                import fcntl;fcntl.flock(f,fcntl.LOCK_UN)
        f.close()

def approved_dataset(memory):
    from collections import defaultdict,Counter
    import re
    rows=memory.rows('approved');counts=defaultdict(Counter);exclusions=Counter();trust={}
    from local_model import speaker
    for r in rows:
        if r['provenance'].startswith('Exact reviewed ') and 'reuse: ' in r['provenance']:
            exclusions['review_alias']+=1;continue
        if memory.get_hold(r['context'],r['source']):exclusions['review_hold']+=1;continue
        if len(r['source'])>160 or len(r['target'])>220:exclusions['long_text']+=1;continue
        if re.search('[%{}<>]',r['source']):exclusions['protected_formats']+=1;continue
        if re.search('[가-힣]',r['source']):exclusions['already_korean_source']+=1;continue
        try:
            validate_pair(r['source'],r['target'])
            from translation_rules import validate_terms
            validate_terms(r['source'],r['target'],r['context'])
        except ValueError:exclusions['invalid_pair']+=1;continue
        key=(r['source'],speaker(r['context']))
        origin=r.get('provenance','').lower()
        weight=1.5 if origin.startswith('user-correction') else .9 if '2391246365' in origin else 1.
        trust[key,r['target']]=max(weight,trust.get((key,r['target']),0))
        counts[key][r['target']]+=weight
    selected=[]
    for (source,role),targets in counts.items():
        ranked=targets.most_common()
        if len(ranked)>1 and ranked[0][1]==ranked[1][1]:exclusions['ambiguous_labels']+=1;continue
        selected.append({'source':source,'target':ranked[0][0],'context':role,'training_weight':trust[(source,role),ranked[0][0]]})
    train=[];validation=[]
    for r in selected:
        (validation if int(hashlib.sha256(r['source'].encode()).hexdigest()[:8],16)%10==0 else train).append(r)
    # Stable source-based separation prevents the same source leaking across speakers/splits.
    assert not ({r['source']for r in train}&{r['source']for r in validation})
    from continual_learning import signature
    fingerprint=signature(rows)
    return rows,train,validation,fingerprint,dict(exclusions)

def promotion_eligible(baseline,previous,candidate,valid_count,total):
    return total>=16 and valid_count>=max(3,total//10) and candidate>=max(baseline,previous)+1.0

def run(args):
    with training_lock() as locked:
        if not locked:print('Another local training job is active.');return
        import torch
        from local_model import Translator,Vocabulary,collate,load_checkpoint,save_checkpoint,chrf
        from translation_rules import config
        torch.set_num_threads(max(1,min(4,int(config('learning_settings.json',{}).get('cpu_threads',2)))));torch.manual_seed(1701);random.seed(1701)
        stop=LEARNING/'stop.request'
        if stop.exists():stop.unlink()
        filter_seconds=0
        filter_status='disabled'
        flagged_count=0
        memory=Memory(STORE/'cache_reviewed.sqlite3')
        try:
            approved,train,val,fingerprint,excluded=approved_dataset(memory)
            from translation_rules import config
            from self_training import settings as self_options,select_pseudo,combine
            self_config=self_options(config('learning_settings.json',{}))
            pseudo,pseudo_excluded=select_pseudo(memory,{r['source']for r in approved},{r['source']for r in val},self_config)
            from continual_learning import signature
            # Match the scheduler's observed pool even when the training cap filters it.
            fingerprint=signature(approved+pseudo)
            mode=self_config.get('semantic_filter')
            if pseudo and mode in (True,'audit'):
                phase={'status':'training','phase':'semantic_filter','job_id':args.job_id,'pid':os.getpid(),'started':time.time()}
                atomic_json(LEARNING/'state.json',phase)
                start_filter=time.monotonic()
                try:
                    from bilingual_score import train_ranker,filter_pseudo
                    limit=max(0,min(120,args.time_budget-40))
                    info=train_ranker(memory,LEARNING,lambda:stop.exists() or time.monotonic()-start_filter>=limit) if limit>=15 else {}
                    if info.get('accepted'):
                        filtered=filter_pseudo(LEARNING,pseudo,info)
                        flagged_count=len(pseudo)-len(filtered)
                        kept={id(r) for r in filtered}
                        memory.set_semantic_flags([r for r in pseudo if id(r) not in kept])
                        if mode=='audit':
                            filter_status='audit'
                        else:
                            pseudo_excluded['semantic_mismatch']=flagged_count
                            pseudo=filtered
                            filter_status='verified'
                    else:
                        filter_status=info.get('reason','not_verified')
                except Exception as exc:
                    filter_status='unavailable_'+type(exc).__name__
                if mode is True and filter_status!='verified':
                    pseudo_excluded['awaiting_semantic_check']=len(pseudo)
                    pseudo=[]
                if stop.exists():
                    atomic_json(LEARNING/'state.json',dict(phase,status='interrupted',finished=time.time()))
                    return
                filter_seconds=time.monotonic()-start_filter
                torch.manual_seed(1701)
            train,pseudo=combine(train,val,pseudo,self_config)
        finally:memory.close()
        atomic_json(LEARNING/'pseudo_dataset.json',{'job_id':args.job_id,'label_status':'automatic_unreviewed_pseudo','approved_memory_unchanged':True,'weight':self_config.get('weight',0),'examples':pseudo,'exclusions':pseudo_excluded})
        if len(train)<64 or len(val)<16:raise ValueError('Not enough independent approved examples')
        val=sorted(val,key=lambda r:hashlib.sha256(r['source'].encode()).hexdigest())[:args.eval_size]
        checkpoint=LEARNING/('self_candidate.pt'if pseudo else'candidate.pt');prior={}
        restart=False
        if checkpoint.exists():
            model,vocab,prior=load_checkpoint(checkpoint,train)
            restart=bool(pseudo and prior.get('pseudo_policy')!='web-label-v2')
        if not checkpoint.exists() or restart:
            # Discard stale optimizer and unreviewed weights. Keep the
            # reviewed-only candidate intact as an optional warm start.
            prior={}
            clean=LEARNING/'candidate.pt'
            if pseudo and clean.exists():
                model,vocab,_=load_checkpoint(clean,train)
            else:
                vocab=Vocabulary.build(train)
                model=Translator(len(vocab.tokens))
        initial_hash=hashlib.sha256(b''.join(p.detach().numpy().tobytes()for p in model.parameters())).hexdigest()
        state={'pseudo_policy_reset':restart,'semantic_flags':flagged_count,'semantic_filter':filter_status,'filter_seconds':round(filter_seconds,2),'status':'training','started':time.time(),'pid':os.getpid(),'approved_count':len(approved),'usable_train':len(train),'validation_groups':len(val),'dataset':fingerprint,'job_id':args.job_id,'self_training_examples':len(pseudo),'self_training_weight':self_config.get('weight',0),'pseudo_exclusions':pseudo_excluded,'validation_approved_only':True}
        atomic_json(LEARNING/'state.json',state)
        from translation_rules import config
        profiles=config('speaker_profiles.json',{})
        sample_weights=[max(.1,min(5.,float(profiles.get(r['context'],{}).get('training_weight',1))*float(r.get('training_weight',1))))for r in train]
        from training_stream import TrainingStream,MixedStream,restore_optimizer
        stream=(MixedStream if pseudo else TrainingStream)(train,sample_weights,prior)
        model.train();opt=torch.optim.AdamW(model.parameters(),lr=.0015,weight_decay=.0001)
        state['optimizer_resumed']=bool(stream.start and prior.get('optimizer'))
        if state['optimizer_resumed']:state['expanded_moments']=restore_optimizer(opt,prior['optimizer'],model)
        start=time.monotonic();losses=[];steps=0;interrupted=False
        for step in range(args.steps):
            batch=stream.take(min(args.batch_size,len(train)));source,lengths,target=collate(batch,vocab)
            logits=model(source,lengths,target[:,:-1])
            loss=torch.nn.functional.cross_entropy(logits.reshape(-1,len(vocab.tokens)),target[:,1:].reshape(-1),ignore_index=0,label_smoothing=.03)
            opt.zero_grad();loss.backward();torch.nn.utils.clip_grad_norm_(model.parameters(),1.0);opt.step()
            losses.append(float(loss.detach()));steps=step+1
            if steps%50==0:
                state.update(**stream.metadata(),current_step=steps,planned_steps=args.steps,phase='training',elapsed_seconds=round(time.monotonic()-start,1))
                atomic_json(LEARNING/'state.json',state)
                print(json.dumps({'step':steps,'loss':sum(losses[-50:])/len(losses[-50:])}),flush=True)
            if steps%10==0 and stop.exists():interrupted=True;break
            if time.monotonic()-start+filter_seconds>args.time_budget:break
        from collections import Counter
        profile_counts=Counter(r['context']for r in train if not r.get('pseudo_label'))
        trained_profiles=sorted(k for k,n in profile_counts.items()if n>=25)
        total_steps=int(prior.get('steps',0))+steps
        state.update(stream.metadata())
        save_checkpoint(checkpoint,model,vocab,{**stream.metadata(),'pseudo_policy':'web-label-v2','optimizer':opt.state_dict(),'dataset':fingerprint,'steps':total_steps,'trained_profiles':trained_profiles,'profile_example_counts':dict(profile_counts)})
        final_hash=hashlib.sha256(b''.join(p.detach().numpy().tobytes()for p in model.parameters())).hexdigest()
        assert initial_hash!=final_hash,'Weights did not change'
        if interrupted:
            state.update(status='interrupted',finished=time.time(),steps=total_steps,weights_changed=True);atomic_json(LEARNING/'state.json',state);return
        state.update(phase='validation',current_step=steps);atomic_json(LEARNING/'state.json',state)
        model.eval()
        # Reference baseline is generated locally and cached; no labels are sent off-device.
        baseline_path=LEARNING/'baseline_eval.json';cache=json.loads(baseline_path.read_text('utf-8'))if baseline_path.exists()else{}
        baseline=None;baseline_text=[]
        for r in val:
            key=hashlib.sha256(r['source'].encode()).hexdigest()
            from boilerplate import boilerplate
            if key not in cache or boilerplate(r['source'],cache[key]):
                if baseline is None:
                    from bridge import ArgosBackend
                    baseline=ArgosBackend()
                from local_model import language
                cache[key]=baseline(language(r['source']),r['source'])or''
            baseline_text.append(cache[key])
        atomic_json(baseline_path,cache)
        from learning_control import active_path,publish
        old_active=active_path();active=None;active_vocab=None
        if old_active:active,active_vocab,active_saved=load_checkpoint(old_active);active.eval()
        regressions=0;improvements=0;risks=0
        from refinement import penalty
        baseline_scores=[];candidate_scores=[];active_scores=[];examples=[];usable=0
        from local_model import language
        for r,btext in zip(val,baseline_text):
            base_score=chrf(btext,r['target']);baseline_scores.append(base_score)
            def draft(net,lex):
                if net is None:return None
                allowed=trained_profiles if net is model else active_saved.get('trained_profiles',[])
                from translation_rules import profile_id
                if profile_id(r['context'])not in allowed:return None
                pred=net.predict(lex,r['source'],r['context'])
                if not pred or pred['mean_logprob'] < -3.0:return None
                try:
                    from translation_rules import correct_terms,validate_terms
                    pred['text']=correct_terms(r['source'],pred['text'])
                    if boilerplate(r['source'],pred['text']):return None
                    validate_pair(r['source'],pred['text']);validate_terms(r['source'],pred['text'],r['context'])
                except ValueError:return None
                return pred['text']
            candidate=draft(model,vocab);previous=draft(active,active_vocab)
            from translation_rules import correct_terms
            effective=correct_terms(r['source'],candidate or btext);usable+=candidate is not None
            candidate_scores.append(chrf(effective,r['target']));active_scores.append(chrf(previous or btext,r['target']))
            before=active_scores[-1];after=candidate_scores[-1]
            regressions+=int(after<before-5)
            improvements+=int(after>before+5)
            risks+=int(penalty(r['source'],effective,r['context'])>penalty(r['source'],previous or btext,r['context']))
            examples.append({'source':r['source'],'reference':r['target'],'argos':btext,'candidate':candidate})
        avg=lambda values:sum(values)/len(values)
        state['quality_guard']=dict(regressions=regressions,improvements=improvements,added_risks=risks)
        promote=not risks and improvements>regressions and promotion_eligible(avg(baseline_scores),avg(active_scores),avg(candidate_scores),usable,len(val))
        previous_state=json.loads((LEARNING/'last_evaluation.json').read_text('utf-8'))if (LEARNING/'last_evaluation.json').exists()else{}
        rounds=int(previous_state.get('rounds_for_dataset',0))+1 if previous_state.get('dataset')==fingerprint else 1
        result={**state,'status':'complete','finished':time.time(),'steps_this_job':steps,'steps':total_steps,'weights_changed':True,'resumed_from_steps':int(prior.get('steps',0)),'train_loss_start':sum(losses[:20])/min(20,len(losses)),'train_loss_end':sum(losses[-20:])/min(20,len(losses)),'baseline_chrf':avg(baseline_scores),'previous_active_chrf':avg(active_scores),'candidate_hybrid_chrf':avg(candidate_scores),'candidate_valid_count':usable,'promoted':False,'promotion_eligible':promote,'trained_profiles':trained_profiles,'profile_example_counts':dict(profile_counts),'rounds_for_dataset':rounds,'exclusions':excluded,'heldout_source_groups_disjoint':True,'external_training_service_used':False,'examples':examples}
        if promote:result['promoted']=publish(checkpoint,result)
        atomic_json(LEARNING/'last_evaluation.json',result);atomic_json(LEARNING/'state.json',{k:v for k,v in result.items()if k!='examples'})
        print(json.dumps({k:result[k]for k in ['steps','weights_changed','baseline_chrf','candidate_hybrid_chrf','promoted','train_loss_start','train_loss_end']},ensure_ascii=False),flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument('--job-id',default='manual');p.add_argument('--steps',type=int,default=600);p.add_argument('--batch-size',type=int,default=16);p.add_argument('--time-budget',type=int,default=180);p.add_argument('--eval-size',type=int,default=24);args=p.parse_args()
    if min(args.steps,args.batch_size,args.time_budget,args.eval_size)<1:p.error("Training limits must be positive")
    try:run(args)
    except Exception as e:
        LEARNING.mkdir(parents=True,exist_ok=True);atomic_json(LEARNING/'failure.json',{'time':time.time(),'error':type(e).__name__+': '+str(e)})
        old=json.loads((LEARNING/'state.json').read_text('utf-8'))if(LEARNING/'state.json').exists()else{}
        old.update(status='failed',finished=time.time(),error=str(e));atomic_json(LEARNING/'state.json',old)
        raise
if __name__=='__main__':main()
