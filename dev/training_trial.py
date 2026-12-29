"""Dry-run real training with a detached memory snapshot and no live deployment."""
from pathlib import Path
import tempfile,sys,sqlite3,shutil,json
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME,STORE
import train_local as t,learning_control as lc
from versioning import VERSION
with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
    p=Path(d)
    src=sqlite3.connect((STORE/'cache_reviewed.sqlite3').as_uri()+'?mode=ro',uri=True)
    dst=sqlite3.connect(p/'cache_reviewed.sqlite3')
    src.backup(dst);src.close();dst.close()
    for name in ('self_candidate.pt','candidate.pt','baseline_eval.json'):
        if (lc.LEARNING/name).exists():shutil.copyfile(lc.LEARNING/name,p/name)
    t.STORE=lc.LEARNING=t.LEARNING=p
    lc.publish=lambda *a:False
    changing='changing' in sys.argv
    if 'resume' in sys.argv and not changing:
        # Freeze observation eligibility only. Otherwise a minute-long trial
        # can admit more pseudo-labels and intentionally reset the stream.
        import self_training,time
        snapshot=time.time()
        live_select=self_training.select_pseudo
        def stable_select(*args,**kwargs):
            return live_select(*args,now=snapshot,observe=False,**kwargs)
        self_training.select_pseudo=stable_select
    control='control' in sys.argv
    audit='audit' in sys.argv
    if control or not audit:
        import translation_rules
        original_config=translation_rules.config
        def control_config(name,default):
            value=original_config(name,default)
            if name=='learning_settings.json':
                return dict(value,self_training=dict(value['self_training'],semantic_filter=not control))
            return value
        translation_rules.config=control_config
    t.run(SimpleNamespace(steps=60,batch_size=12,eval_size=64,time_budget=180,job_id='offline-validation'))
    r=json.loads((p/'state.json').read_text('utf8'))
    from boilerplate import boilerplate
    pool=json.loads((p/'pseudo_dataset.json').read_text('utf8'))['examples']
    assert not any(boilerplate(row['source'],row['target']) for row in pool)
    r['web_labels_in_pool']=0
    assert r['weights_changed'] and r['heldout_source_groups_disjoint'] and not r['promoted']
    (RUNTIME/(('validation-control-' if control else 'validation-audit-' if audit else 'validation-')+VERSION+'.json')).write_text(json.dumps(r,ensure_ascii=False,indent=2),'utf8')
    if r.get('self_training_examples') and not control:
        assert r['semantic_filter']==('audit' if audit else 'verified')
    if 'resume' in sys.argv:
        if changing:
            # Require a real pool change even if all draft observations have matured.
            with sqlite3.connect(p/'cache_reviewed.sqlite3') as fixture:
                fixture.executemany("DELETE FROM memory WHERE source=? AND status='draft'",[(item['source'],) for item in pool[:20]])
            fixture.close()
        t.run(SimpleNamespace(steps=60,batch_size=12,eval_size=64,time_budget=180,job_id='offline-resume'))
        second=json.loads((p/'state.json').read_text('utf8'))
        if changing:
            assert second['dataset']!=r['dataset'] and second['teacher_pool_changed']
            assert second['reviewed_stream']['sample_start']==r['reviewed_stream']['sample_position']
            updated=json.loads((p/'pseudo_dataset.json').read_text('utf8'))['examples']
            assert not {x['source'] for x in updated}.intersection(x['source'] for x in pool[:20])
            second['new_examples']=len({x['source'] for x in updated}-{x['source'] for x in pool})
        else:assert second['dataset']==r['dataset']
        assert not second.get('pseudo_policy_reset')
        assert second['optimizer_resumed'] and second['sample_start']==r['sample_position']
        assert not second['promoted']
        (RUNTIME/('validation-resume-'+VERSION+'.json')).write_text(json.dumps(second,ensure_ascii=False,indent=2),'utf8')
        print(second['sample_start'],second['sample_position'],second['quality_guard'])
    print(r['candidate_valid_count'],r['self_training_examples'],r['quality_guard'])