import sys,threading,time,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME
from bridge import TranslationQueue,TranslationService,ArgosBackend
from continual_learning import LearnedDraftBackend
from refinement import Revision
from fast_path import BatchCache

class RevisionTests(unittest.TestCase):
    def test_preload_fairness_and_visible_priority(self):
        q=TranslationQueue(20)
        for i in range(12):q.put((1,i,('en',str(i))))
        q.put((2,18,Revision('en','source','ctx','target','tag')))
        for _ in range(6):self.assertEqual(q.get()[0],1)
        q.put((0,20,('en','now')))
        self.assertEqual(q.get()[0],0)
        self.assertEqual(q.get()[0],2)
        self.assertEqual(q.get()[1],6)
    def fixture(self):
        d=tempfile.TemporaryDirectory(dir=RUNTIME/'temp');self.addCleanup(d.cleanup)
        backend=object.__new__(ArgosBackend)
        entered=threading.Event();release=threading.Event()
        def alternatives(text,count):
            entered.set()
            if not release.wait(8):raise RuntimeError('test timed out')
            return [SimpleNamespace(value='불을 피울 수 없어.')]
        backend.routes={'en':SimpleNamespace(translate=lambda text:'불을 피울 수 있어.',hypotheses=alternatives)}
        backend.batch=BatchCache()
        s=TranslationService(LearnedDraftBackend(backend),Path(d.name)/'cache.sqlite3',{},show_drafts=True,force_korean=True)
        self.addCleanup(s.close);self.addCleanup(release.set)
        key=('Cannot light a fire.','DIALOGUE.WILLOW.TEST')
        s.lookup(*key,priority=True)
        self.assertTrue(entered.wait(4))
        return s,key,release
    def test_late_revision_replaces_only_the_draft(self):
        service,key,release=self.fixture()
        time.sleep(2.1)
        draft=service.lookup(*key,priority=True)
        self.assertEqual(draft['text'],'불을 피울 수 있어.')
        self.assertTrue(draft['refresh_pending'])
        self.assertEqual(draft['retry_seconds'],2)
        release.set();service.work.join()
        final=service.lookup(*key,priority=True)
        self.assertNotIn('refresh_pending',final)
        self.assertEqual(final['text'],'불을 피울 수 없어.')
        self.assertEqual(service.stats['replaced'],1)
    def test_human_correction_beats_late_revision(self):
        service,key,release=self.fixture()
        service.memory.put(key[1],key[0],'불이 안 붙어!','en','approved','user-correction')
        release.set();service.work.join()
        self.assertEqual(service.lookup(*key)['text'],'불이 안 붙어!')
        self.assertEqual(service.stats['replaced'],0)

    def test_correction_of_item_owner_reaches_ui_alias(self):
        with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
            service=TranslationService(lambda *args:None,Path(d)/'cache.db',{})
            try:
                source='Spell book'
                def update(value):
                    service.memory.put('STRINGS.NAMES.TEST',source,value,'en','approved','user-correction')
                update('주문서')
                self.assertEqual(service.lookup(source,'CUSTOM_UI.Bag')['text'],'주문서')
                update('마법서')
                self.assertEqual(service.lookup(source,'CUSTOM_UI.Bag')['text'],'마법서')
                service.memory.hold('STRINGS.NAMES.TEST',source,'마법서','en','check',force=True)
                self.assertIsNone(service.memory.get('CUSTOM_UI.Bag',source))
                self.assertIsNone(service.memory.reusable_approved('CUSTOM_UI.Other',source))
            finally:service.close()
