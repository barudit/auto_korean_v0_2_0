from pathlib import Path
import sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from bridge import TranslationService
from runtime_paths import RUNTIME
from phrase_learner import PhraseLearner
from game_catalog import Catalog
from speech_openings import improve

CTX='STRINGS.CHARACTERS.WENDY.DESCRIBE.TREE'
ROWS=[(CTX,'Ouch! That hurts.','아야! 아프잖아.'),(CTX,'Ouch! My hand!','아야! 내 손!')]
SRC='Ouch! Hot!'
BAD='기타! 인기 있는!'
class OpeningTests(unittest.TestCase):
    def test_agreement(self):
        for rows in (ROWS[:1],ROWS[:1]*2,ROWS+[(CTX,'Ouch! A thorn!','악! 가시야!')]):
            self.assertEqual(improve(CTX,SRC,BAD,PhraseLearner(rows),None),BAD)
        model=PhraseLearner(ROWS)
        self.assertEqual(improve(CTX,SRC,BAD,model,None),'아야! 인기 있는!')
        for c in (CTX.replace('WENDY','WILLOW'),'STRINGS.NAMES.TREE'):
            self.assertEqual(improve(c,SRC,BAD,model,None),BAD)
        for s in ('Ouch? Hot!','Ouch! %d hot!','Ouch! Hot! Help!'):
            self.assertEqual(improve(CTX,s,BAD,model,None),BAD)
    def test_roles(self):
        catalog=Catalog()
        catalog.add('STRINGS.NAMES.HOT','Hot!','인기')
        catalog.add(CTX.replace('WENDY','WILLOW'),'Hot!','불이다!')
        catalog.finish()
        self.assertEqual(improve(CTX,SRC,BAD,PhraseLearner(ROWS),catalog),'아야! 인기 있는!')
        catalog.add(CTX,'Hot!','뜨거워!')
        self.assertEqual(improve(CTX,SRC,BAD,PhraseLearner(ROWS),catalog),'아야! 뜨거워!')
    def test_display_only(self):
        with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
            s=TranslationService(None,Path(d)/'c.sqlite3',{},show_drafts=True)
            try:
                for c,a,b in ROWS+[(CTX,'Hot!','뜨거워!')]:
                    s.memory.put(c,a,b,'en','approved','manual')
                s.memory.put(CTX,SRC,BAD,'en')
                s.relearn()
                self.assertEqual(s.lookup(SRC,CTX)['text'],'아야! 뜨거워!')
                self.assertEqual(s.memory.get(CTX,SRC)['target'],BAD)
                s.memory.put(CTX,SRC,'앗! 뜨겁잖아!','en','approved','manual')
                self.assertEqual(s.lookup(SRC,CTX)['text'],'앗! 뜨겁잖아!')
            finally:s.close()
