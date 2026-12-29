import sys,tempfile,threading,unittest,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME
from bridge import TranslationService,source_language
from display_pipeline import pending_text,display_valid,translate_preserving_templates
from translation_memory import validate_pair

class ImmediateDraftTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=RUNTIME/'temp');self.folder=Path(self.tmp.name);self.services=[]
    def make(self,backend):
        s=TranslationService(backend,self.folder/'cache.db',{},show_drafts=True,force_korean=True);self.services.append(s);return s
    def tearDown(self):
        for s in self.services:s.close()
        self.tmp.cleanup()
    def test_new_text_is_queued_and_replaced_in_same_session(self):
        event=threading.Event();s=self.make(lambda l,t:event.wait(2)and'새로운 초벌')
        result=s.lookup('An unseen phrase','STRINGS.UI.TEST')
        self.assertEqual(result['state'],'pending');self.assertIn('번역 중',result['text'])
        event.set();s.work.join()
        self.assertEqual(s.lookup('An unseen phrase','STRINGS.UI.TEST')['text'],'새로운 초벌')
        self.assertEqual(s.memory.get('STRINGS.UI.TEST','An unseen phrase')['status'],'draft')
    def test_mixed_korean_translates_only_foreign_runs_and_preserves_formats(self):
        calls=[]
        def backend(lang,text):calls.append(text);return{'地表':'지상','巨兽':'거인'}[text]
        service=self.make(backend);text='기존 한국어: 地表 / 巨兽 %s 10'
        service.lookup(text,'CUSTOM_UI.Test',True);service.work.join()
        result=service.lookup(text,'CUSTOM_UI.Test',True)
        self.assertEqual(result['text'],'기존 한국어: 지상 / 거인 %s 10')
        self.assertEqual(set(calls),{'地表','巨兽'})
        self.assertFalse(result['reviewed'])
        self.assertEqual(service.memory.get('CUSTOM_UI.Test',text)['status'],'draft')
    def test_reviewed_mixed_sentence_wins_over_fragment_drafts(self):
        service=self.make(lambda l,t:'초벌')
        service.memory.put('CUSTOM_UI.Test','기존 문구 地表','기존 문구 지상','mixed','approved','reviewed mixed screen')
        self.assertEqual(service.lookup('기존 문구 地表','CUSTOM_UI.Test')['text'],'기존 문구 지상')
        self.assertEqual(service.lookup('기존 한글 %s 10','CUSTOM_UI.Test'),{'state':'skip'})

    def test_fraction_percentage_prose_and_paths_are_distinguished(self):
        self.assertEqual(source_language('伤害 +50% / 防御 -10%',allow_templates=True),'zh')
        self.assertIsNone(source_language('images/icon.xml',allow_templates=True))
        self.assertIsNone(source_language('https://example.com',allow_templates=True))
        seen=[]
        def backend(value):seen.append(value);return value.replace('Damage','피해')
        result=translate_preserving_templates(backend,'Damage -50%')
        self.assertEqual(result,'피해 -50%')
        self.assertNotIn('-50%',seen[0])

    def test_new_model_revision_refreshes_old_draft_for_next_lookup(self):
        class Backend:
            supports_context=True
            def __init__(self):self.revision='one';self.last_info={};self.calls=[]
            def engine_tag(self,c):return self.revision
            def __call__(self,l,t,c):self.calls.append(self.revision);return '초기 초벌'if self.revision=='one'else'재학습한 초벌'
        b=Backend();s=self.make(b);s.lookup('Original phrase','A');s.work.join()
        self.assertEqual(s.lookup('Original phrase','A')['text'],'초기 초벌')
        b.revision='two'
        old=s.lookup('Original phrase','A');self.assertEqual(old['text'],'초기 초벌');self.assertTrue(old['refresh_pending'])
        s.work.join();self.assertEqual(s.lookup('Original phrase','A')['text'],'재학습한 초벌')
        self.assertEqual(b.calls,['one','two'])
    def test_old_unversioned_draft_is_shown_and_refreshed(self):
        class Backend:
            supports_context=True
            last_info={}
            def engine_tag(self,c):return 'new-model'
            def __call__(self,l,t,c):return '새 초벌'
        s=self.make(Backend());s.memory.put('A','Original phrase','저장된 초벌','en')
        result=s.lookup('Original phrase','A');self.assertEqual(result['text'],'저장된 초벌');self.assertTrue(result['refresh_pending'])
        s.work.join();self.assertEqual(s.lookup('Original phrase','A')['text'],'새 초벌')
    def test_temporary_label_preserves_formats_and_numeric_order(self):
        for text in ('Gain %s for 10 seconds.','Damage: %02d / {maximum}','Power 10 and 20','<color=20>Power %s</color>'):
            target=pending_text(text);validate_pair(text,target);self.assertIn('번역 중',target)
    def test_basic_draft_is_shown_despite_terminology_review_hold(self):
        s=self.make(lambda l,t:'사용하지 않음')
        s.memory.put('STRINGS.NAMES.TEST','Blue Gem','파란 보석','en')
        s.memory.hold('STRINGS.NAMES.TEST','Blue Gem','파란 보석','en','Terminology review')
        result=s.lookup('Blue Gem','STRINGS.NAMES.TEST')
        self.assertEqual(result['text'],'파란 보석');self.assertFalse(result['reviewed'])
    def test_wrong_numbers_and_remaining_chinese_never_become_fake_translation(self):
        s=self.make(lambda l,t:None)
        for source,target in [('Gain 10','20 획득'),('New item','마법帽')]:
            result=s.draft_response(source,'A',target)
            self.assertEqual(result['state'],'review');self.assertTrue(result['temporary']);self.assertIn('검수 대기',result['text'])
            validate_pair(source,result['text'])
        self.assertFalse(s.memory.rows('approved'))
    def test_template_and_number_masking_keeps_original_arguments(self):
        def call(text):return text.replace('Gain','획득').replace('for','동안').replace('seconds','초')
        source='Gain %s for 10 seconds.';target=translate_preserving_templates(call,source)
        self.assertTrue(display_valid(source,target));self.assertIn('%s',target);self.assertIn('10',target)
    def test_damaged_markers_fall_back_to_translating_prose_segments(self):
        def call(text):
            if 'ZXQPH'in text:return '토큰이 빠진 번역'
            return '얻기 'if 'Gain'in text else' 동안'
        source='Gain %s for 10';target=translate_preserving_templates(call,source)
        self.assertIsNotNone(target);validate_pair(source,target)
    def test_template_language_is_allowed_only_when_requested(self):
        self.assertIsNone(source_language('Gain %s'))
        self.assertEqual(source_language('Gain %s',True),'en')
        self.assertIsNone(source_language('scripts/code.lua',True))
    def test_visible_item_is_processed_before_background_queue(self):
        started=threading.Event();release=threading.Event();calls=[]
        def backend(l,t):
            calls.append(t)
            if t=='First request':started.set();release.wait(2)
            return '임시 번역'
        s=self.make(backend);s.lookup('First request','A');self.assertTrue(started.wait(1))
        s.lookup('Background one','B');s.lookup('Background two','C')
        s.lookup('Visible item','D',priority=True)
        release.set();s.work.join()
        self.assertEqual(calls,['First request','Visible item','Background one','Background two'])
    def test_boosting_queued_item_does_not_run_model_twice(self):
        started=threading.Event();release=threading.Event();calls=[]
        def backend(l,t):
            calls.append(t)
            if t=='First request':started.set();release.wait(2)
            return '임시 번역'
        s=self.make(backend);s.lookup('First request','A');self.assertTrue(started.wait(1))
        s.lookup('Now visible','B');s.lookup('Now visible','B',priority=True)
        release.set();s.work.join();self.assertEqual(calls.count('Now visible'),1)
    def test_missing_translation_keeps_pending_korean_not_training_label(self):
        s=self.make(lambda l,t:None);s.lookup('Unknown phrase','A');s.work.join()
        result=s.lookup('Unknown phrase','A');self.assertEqual(result['state'],'review');self.assertIn('검수 대기',result['text'])
        s.memory.export(self.folder/'exports')
        self.assertEqual((self.folder/'exports/training.jsonl').read_text('utf-8'),'')

    def test_partial_english_draft_stays_visible_but_is_flagged_for_review(self):
        s=self.make(lambda l,t:None)
        result=s.draft_response('An unfamiliar lantern glows.','CUSTOM_UI.NEW','낯선 lantern glows.')
        self.assertEqual(result['state'],'ready');self.assertTrue(result['needs_review'])
        self.assertTrue(any('영문 잔여'in x for x in result['review_reasons']))
        self.assertFalse(result['reviewed']);self.assertFalse(s.memory.rows('approved'))

if __name__=='__main__':unittest.main()
