from pathlib import Path
import sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from bridge import TranslationService
from runtime_paths import RUNTIME
from phrase_learner import PhraseLearner
from speech_rescue import rescue,unusable
CTX='STRINGS.CHARACTERS.WURT.DESCRIBE.ICEBOX'
class Broken:
    supports_context=True
    def engine_tag(self,ctx):return 'test'
    def __call__(self,*args):return None
class Rescue(unittest.TestCase):
    def test_context(self):
        self.assertEqual(rescue(CTX,'Too cold!',None,None),'너무 차가워!')
        self.assertEqual(rescue('DIALOGUE.WURT.ANNOUNCE_COLD','Too cold!',None,None),'너무 추워!')
        self.assertEqual(rescue('DIALOGUE.WX78.ALERT','MODULE DAMAGED!',None,None),'모듈 손상!')
        self.assertIsNone(rescue(CTX,'MODULE DAMAGED!',None,None))
    def test_guard(self):
        for text in ['Fire!','Too cold?','Too cold! %s','Help me! Do not go!','Not too cold!']:
            self.assertIsNone(rescue(CTX,text,None,None))
        self.assertIsNone(rescue('STRINGS.NAMES.ICE','Too cold!',None,None))
        self.assertTrue(unusable('Hey!','사이트맵'))
        self.assertFalse(unusable('Hey!','이봐!'))
    def test_learned_tail(self):
        model=PhraseLearner([(CTX,'Ow! My arm!','아야! 내 팔!'),(CTX,'Ow! My foot!','아야! 내 발!'),(CTX,'A sharp thorn!','날카로운 가시야!')])
        self.assertEqual(rescue(CTX,'Ow! A sharp thorn!',model,None),'아야! 날카로운 가시야!')
        self.assertIsNone(rescue(CTX,'Ow! Something unknown!',model,None))
    def test_bridge(self):
        with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
            s=TranslationService(Broken(),Path(d)/'c.sqlite3',{},show_drafts=True,force_korean=True)
            try:
                for en,ko in [('Ow! My arm!','아야! 내 팔!'),('Ow! My foot!','아야! 내 발!')]:
                    s.memory.put(CTX,en,ko,'en','approved','manual')
                s.relearn()
                src='Ow! Too cold!'
                s.memory.hold(CTX,src,None,'en','Model returned no valid Korean result')
                s.lookup(src,CTX,True)
                s.work.join()
                self.assertEqual(s.lookup(src,CTX)['text'],'아야! 너무 차가워!')
                self.assertEqual(s.memory.get_quality(CTX,src)['engine'],'speech-rescue')
                self.assertEqual(s.memory.get(CTX,src)['status'],'draft')
            finally:s.close()
