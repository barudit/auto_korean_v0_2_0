import json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME
from translation_memory import Memory
import translation_rules as rules
import learning_control as control
import continual_learning as learning
from bridge import TranslationService

class FeatureTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=RUNTIME/'temp');self.root=Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def test_canonical_terms_cannot_be_approved_incorrectly(self):
        m=Memory(self.root/'terms.db')
        try:
            with self.assertRaises(ValueError):m.put('STRINGS.NAMES.X','Blue Gem','빨간 보석','en','approved','reviewed')
            m.put('STRINGS.NAMES.X','Blue Gem','푸른 보석','en','approved','reviewed')
            self.assertEqual(m.get('STRINGS.NAMES.X','Blue Gem')['target'],'푸른 보석')
        finally:m.close()
    def test_term_matching_does_not_match_parts_of_english_words(self):
        self.assertFalse(rules.source_has('Blue Gemini','Blue Gem'))
        self.assertTrue(rules.source_has('a blue gem here','Blue Gem'))
    def test_dictionary_correction_is_source_scoped(self):
        local={'terms':[{'sources':['Blue Gem'],'target':'푸른 보석','output_aliases':['파란 보석']}]}
        with patch.object(rules,'config',return_value=local):
            self.assertEqual(rules.correct_terms('Blue Gem shines','파란 보석이 빛나네.'),'푸른 보석이 빛나네.')
            self.assertEqual(rules.correct_terms('Another item','파란 보석'),'파란 보석')
    def test_profiles_keep_ascended_and_original_separate(self):
        self.assertEqual(rules.profile_id('STRINGS.CHARACTERS.VIKKOKO_ASCENDED.DESCRIBE.X'),'VIKKOKO_ASCENDED')
        self.assertEqual(rules.profile_id('STRINGS.CHARACTERS.VIKKOKO.DESCRIBE.X'),'VIKKOKO')
        self.assertEqual(rules.profile_id('STRINGS.NAMES.X'),'UI')
    def test_review_queue_ranks_held_errors_first_and_excludes_them_from_training(self):
        m=Memory(self.root/'quality.db')
        try:
            m.put('A','Lamp','등불','en')
            m.hold('B','Gain 10','20 획득','en','Numbers changed')
            m.put('C','Confirmed source','확정 번역','en','approved','reviewed')
            m.export(self.root/'exports')
            q=[json.loads(x)for x in (self.root/'exports/review_queue.jsonl').read_text('utf-8').splitlines()]
            self.assertEqual(q[0]['context'],'B');self.assertGreater(q[0]['review_priority'],q[1]['review_priority'])
            training=[json.loads(x)for x in (self.root/'exports/training.jsonl').read_text('utf-8').splitlines()]
            self.assertEqual([r['context']for r in training],['C'])
            m.put('B','Gain 10','10 획득','en','approved','corrected by reviewer')
            self.assertIsNone(m.get_hold('B','Gain 10'))
        finally:m.close()
    def test_contextual_backend_never_shares_another_speakers_draft(self):
        class Backend:
            supports_context=True
            def __init__(self):self.calls=[];self.last_info={}
            def engine_tag(self,c):return rules.profile_id(c)
            def __call__(self,l,t,c):
                role=rules.profile_id(c);self.calls.append(role)
                return '신쿠의 말투'if role=='SHINKU'else'위코코의 말투'
        backend=Backend();service=TranslationService(backend,self.root/'cache.db',{})
        a='STRINGS.CHARACTERS.VIKKOKO.DESCRIBE.X';b='STRINGS.CHARACTERS.SHINKU.DESCRIBE.X'
        try:
            service.lookup('Shared phrase',a);service.lookup('Shared phrase',b);service.work.join()
            self.assertEqual(service.memory.get(a,'Shared phrase')['target'],'위코코의 말투')
            self.assertEqual(service.memory.get(b,'Shared phrase')['target'],'신쿠의 말투')
            self.assertCountEqual(backend.calls,['VIKKOKO','SHINKU'])
            service.lookup('Shared phrase',a+'.OTHER');self.assertEqual(len(backend.calls),2)
        finally:service.close()
    def test_bad_draft_is_not_reinferred_repeatedly(self):
        calls=[];service=TranslationService(lambda l,t:calls.append(t)or'20 획득',self.root/'bad.db',{})
        try:
            service.lookup('Gain 10','A');service.work.join()
            self.assertEqual(service.lookup('Gain 10','A')['state'],'review')
            self.assertEqual(len(calls),1)
        finally:service.close()
    def test_rollback_restores_previous_model_and_blocks_automatic_overwrite(self):
        learn=self.root/'learning';learn.mkdir();(self.root/'BackUP').mkdir()
        candidate=learn/'candidate.pt';candidate.write_bytes(b'weights-one')
        with patch.object(control,'PROJECT',self.root),patch.object(control,'LEARNING',learn):
            self.assertTrue(control.publish(candidate,{'steps':1,'candidate_hybrid_chrf':10}))
            candidate.write_bytes(b'weights-two');self.assertTrue(control.publish(candidate,{'steps':2,'candidate_hybrid_chrf':12}))
            self.assertEqual(control.active_path().read_bytes(),b'weights-two')
            control.rollback();self.assertEqual(control.active_path().read_bytes(),b'weights-one')
            self.assertFalse(control.publish(candidate,{'steps':3,'candidate_hybrid_chrf':15}))
            control.resume();self.assertTrue(control.publish(candidate,{'steps':3,'candidate_hybrid_chrf':15}))
            self.assertEqual(len(list((self.root/'BackUP').glob('local_translation_model_v*.pt'))),1)
    def test_first_model_rollback_uses_original_baseline(self):
        learn=self.root/'learning';learn.mkdir();(self.root/'BackUP').mkdir()
        with patch.object(control,'PROJECT',self.root),patch.object(control,'LEARNING',learn):
            result=control.rollback();self.assertEqual(result['using'],'argos-fallback');self.assertIsNone(control.active_path())
    def test_invalid_deployment_path_is_not_loaded(self):
        learn=self.root/'learning';learn.mkdir();outside=self.root/'outside.pt';outside.write_bytes(b'not trusted')
        with patch.object(control,'PROJECT',self.root),patch.object(control,'LEARNING',learn):
            control.write_json(learn/'deployment.json',{'selected':str(outside),'use_active':True})
            self.assertIsNone(control.active_path())
    def test_promotion_requires_independent_validation_and_real_improvement(self):
        from train_local import promotion_eligible
        self.assertFalse(promotion_eligible(10,12,11,60,64))
        self.assertFalse(promotion_eligible(10,12,12.5,60,64))
        self.assertFalse(promotion_eligible(10,12,15,2,64))
        self.assertFalse(promotion_eligible(10,12,15,6,8))
        self.assertTrue(promotion_eligible(10,12,13,60,64))
    def test_offline_workflow_keeps_speaker_drafts_separate(self):
        import workflow
        class Backend:
            def __init__(self):self.calls=[];self.last_info={}
            def engine_tag(self,c):return rules.profile_id(c)
            def __call__(self,l,t,c):
                role=rules.profile_id(c);self.calls.append(role)
                return '신쿠의 초벌'if role=='SHINKU'else'위코코의 초벌'
        backend=Backend();input_path=self.root/'input.jsonl'
        contexts=['STRINGS.CHARACTERS.VIKKOKO.DESCRIBE.X','STRINGS.CHARACTERS.SHINKU.DESCRIBE.X']
        input_path.write_text(''.join(json.dumps({'source':'Shared draft','context':c})+'\n'for c in contexts),encoding='utf-8')
        with patch.object(workflow,'STORE',self.root),patch('bridge.ArgosBackend'),patch.object(learning,'LearnedDraftBackend',return_value=backend):
            with patch.object(sys,'argv',['workflow','draft',str(input_path)]):workflow.main()
        m=Memory(self.root/'cache_reviewed.sqlite3')
        try:
            self.assertNotEqual(m.get(contexts[0],'Shared draft')['target'],m.get(contexts[1],'Shared draft')['target'])
            self.assertCountEqual(backend.calls,['VIKKOKO','SHINKU'])
        finally:m.close()
    def test_auto_training_waits_when_disabled(self):
        with patch.object(learning,'config',return_value={'enabled':False}),patch.object(learning.subprocess,'Popen')as spawn:
            self.assertEqual(learning.maybe_start()['reason'],'disabled');spawn.assert_not_called()
    def test_auto_training_respects_running_job_and_new_data_cooldown(self):
        with patch.object(learning,'LEARNING',self.root),patch.object(learning,'config',return_value={'enabled':True}),patch.object(learning,'read_json',return_value={'status':'training','started':9999}),patch.object(learning.time,'time',return_value=10000):
            self.assertEqual(learning.maybe_start()['reason'],'training')
        rows=[{'context':str(i),'source':'source '+str(i),'target':'번역 '+str(i)}for i in range(100)]
        fake=Mock();fake.rows.return_value=rows
        def state(path):return {'finished':9999}if Path(path).name=='state.json'else{}
        with patch.object(learning,'LEARNING',self.root),patch.object(learning,'config',return_value={'enabled':True,'min_interval_seconds':1800}),patch.object(learning,'read_json',side_effect=state),patch.object(learning,'Memory',return_value=fake),patch.object(learning.time,'time',return_value=10000),patch.object(learning.subprocess,'Popen')as spawn:
            self.assertEqual(learning.maybe_start()['reason'],'cooldown');spawn.assert_not_called()
    def test_auto_training_launches_installed_runtime_without_input(self):
        rows=[{'context':str(i),'source':'source '+str(i),'target':'번역 '+str(i)}for i in range(100)]
        fake=Mock();fake.rows.return_value=rows
        installed=self.root/'venv/Scripts/python.exe'
        installed.parent.mkdir(parents=True)
        installed.touch()
        with patch.object(learning,'RUNTIME',self.root),patch.object(learning,'LEARNING',self.root),patch.object(learning,'config',return_value={'enabled':True}),patch.object(learning,'read_json',return_value={}),patch.object(learning,'Memory',return_value=fake),patch.object(learning.time,'time',return_value=10000),patch.object(learning.subprocess,'Popen',return_value=Mock(pid=4040))as spawn:
            result=learning.maybe_start();self.assertTrue(result['started'])
            args=spawn.call_args.args[0]
            self.assertIn('--job-id',args);self.assertEqual(str(installed),args[0])
            self.assertEqual(bool(spawn.call_args.kwargs['creationflags']),learning.os.name=='nt')
            with patch.object(learning,'RUNTIME',self.root/'clean'):
                self.assertTrue(learning.maybe_start()['started'])
                self.assertEqual(learning.sys.executable,spawn.call_args.args[0][0])
    def test_status_save_retries_windows_read_sharing_without_partial_json(self):
        import os
        path=self.root/'atomic.json';control.write_json(path,{'old':1})
        replace=os.replace;attempts=[]
        def transient(src,dst):
            attempts.append(str(src))
            if len(attempts)<3:raise PermissionError('temporary Windows reader')
            return replace(src,dst)
        with patch.object(control.os,'replace',side_effect=transient),patch.object(control.time,'sleep'):
            control.write_json(path,{'new':2})
        self.assertEqual(json.loads(path.read_text('utf-8')),{'new':2})
        self.assertEqual(len(attempts),3);self.assertEqual(list(self.root.glob('*.tmp')),[])

    def test_new_character_profiles_are_separate_without_manual_configuration(self):
        self.assertEqual(rules.profile_id('STRINGS.CHARACTERS.NEWCHARACTER_A.DESCRIBE.X'),'NEWCHARACTER_A')
        self.assertEqual(rules.profile_id('DIALOGUE.NEWCHARACTER_B.NATIVE_TALKER'),'NEWCHARACTER_B')
        self.assertNotEqual(rules.profile_id('STRINGS.CHARACTERS.NEWCHARACTER_A.DESCRIBE.X'),rules.profile_id('STRINGS.CHARACTERS.NEWCHARACTER_B.DESCRIBE.X'))

if __name__=='__main__':unittest.main()
