from pathlib import Path
import tempfile,sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME
from bridge import TranslationService
from phrase_learner import learn

class StartupTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(dir=RUNTIME/'temp')
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)
        self.calls=[]
        self.service=TranslationService(lambda *a:self.calls.append(a),self.path/'cache.sqlite3',{},show_drafts=True,warming=True)
        self.addCleanup(self.shutdown)
        self.ctx='STRINGS.CHARACTERS.GENERIC.DESCRIBE.LANTERN'
        self.service.memory.put(self.ctx,'Bright light!','눈부셔!','en','approved','manual')
    def shutdown(self):
        if not self.service.closing:self.service.close()
    def test_warmup(self):
        s=self.service
        self.assertEqual(s.lookup('Bright light!',self.ctx)['text'],'눈부셔!')
        for i in range(5):self.assertEqual(s.lookup('Cold night',self.ctx,True)['state'],'pending')
        self.assertEqual(s.health()['queued'],1)
        self.assertEqual(self.calls,[])
        s.activate(lambda *a:'추운 밤')
        s.work.join()
        self.assertEqual(s.lookup('Cold night',self.ctx)['text'],'추운 밤')
        self.assertEqual(s.health()['phase'],'ready')
        self.assertEqual(self.calls,[])
    def test_cancel(self):
        self.service.lookup('Cold night',self.ctx)
        self.shutdown()
        self.assertFalse(self.service.worker.is_alive())
        self.assertEqual(self.calls,[])
    def test_index(self):
        path=self.path/'index'
        build=lambda:learn(self.service.memory,index_path=path)
        a,b=build(),build()
        self.assertFalse(a.index_reused)
        self.assertTrue(b.index_reused)
        self.assertTrue(a.labels)
        self.assertEqual(a.labels,b.labels)
        for field in ('questions','examples','grams','tails'):
            self.assertEqual(getattr(a.voice,field),getattr(b.voice,field))
        path.write_bytes(path.read_bytes()[:-3])
        self.assertFalse(build().index_reused)
        self.assertTrue(build().index_reused)
        self.service.memory.put(self.ctx,'Cold night','추운 밤','en','approved','manual')
        self.assertFalse(build().index_reused)
        self.assertTrue(build().index_reused)
