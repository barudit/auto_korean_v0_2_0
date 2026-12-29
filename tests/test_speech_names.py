from pathlib import Path
import sys,unittest,tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME
from speech_names import SpeechNames,inflect
from bridge import TranslationService
D='DIALOGUE.WOLFGANG.TALK'
ROWS=[('STRINGS.CHARACTER_NAMES.wolfgang','Wolfgang','볼프강'),('STRINGS.NAMES.REEDS','Reeds','갈대')]
class SpeechNameTests(unittest.TestCase):
    def test_case_particles(self):
        model=SpeechNames(ROWS)
        self.assertEqual(model.restore(D,'Find Wolfgang','Wolfgang를 찾아.'),'볼프강을 찾아.')
        self.assertEqual(model.restore(D,'Wolfgang needs reeds.','Wolfgang는 reeds 을 원해.'),'볼프강은 갈대를 원해.')
        self.assertEqual(inflect('불','으로'),'로')
        self.assertEqual(inflect('빛','로'),'으로')
        self.assertEqual(inflect('모닥불','가되었다'),'이 되었다')
    def test_protected(self):
        model=SpeechNames(ROWS)
        for c,s,t in [('STRINGS.UI.X','Wolfgang','Wolfgang는 최고.'),(D,'Wolfgang %s','Wolfgang이 %s'),(D,'Unknown','Wolfgang이 와.'),(D,'Wolfgang','Wolfgang-ID라네.')]:
            self.assertEqual(model.restore(c,s,t),t)
    def test_accented_words_are_not_partial_matches(self):
        model=SpeechNames([('STRINGS.NAMES.SOUFFLE','Soufflé','수플레')])
        self.assertEqual(model.restore(D,'My soufflé!','내 soufflé!'),'내 수플레!')
        self.assertEqual(model.restore(D,'My soufflé!','내 souffléé!'),'내 souffléé!')
    def test_conflict(self):
        model=SpeechNames(ROWS+[('STRINGS.NAMES.WOLF','Wolfgang','다른 이름')])
        self.assertEqual(model.restore(D,'Wolfgang','Wolfgang이 와.'),'Wolfgang이 와.')
    def test_pivot(self):
        model=SpeechNames(ROWS)
        self.assertEqual(model.restore(D,'沃尔夫冈很强。','Wolfgang는 강해.'),'볼프강은 강해.')
        self.assertEqual(model.restore(D,'未知','Reeds는 낯설어.'),'Reeds는 낯설어.')
    def test_review_evidence_and_disambiguation(self):
        rows=[(D,'The turkey '+s,'칠면조'+('가' if i%2 else '는')+' '+t)
              for i,(s,t) in enumerate(zip(['runs','flies','hops','falls','sleeps','eats','drinks','swims','walks','hides'],
               ['달려','날아','뛰어','넘어져','잔다','먹어','마셔','헤엄쳐','걸어','숨어']))]
        model=SpeechNames(rows)
        self.assertEqual(model.restore(D,'It looks like a turkey!','터키처럼 보여!'),'칠면조처럼 보여!')
        self.assertEqual(model.restore(D,'He was in Turkey.','터키에 있었어.'),'터키에 있었어.')
        self.assertNotIn('turkey',SpeechNames(rows[:2]*20).labels)
        variant=[(c,s.replace('turkey','soufflé' if i<6 else 'soufflés'),t.replace('칠면조','수플레')) for i,(c,s,t) in enumerate(rows)]
        self.assertEqual(SpeechNames(variant).restore(D,'My soufflé!','내 soufflé!'),'내 수플레!')
    def test_service_keeps_teacher_and_reviews_unchanged(self):
        with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
            svc=TranslationService(lambda l,s:'Wolfgang는 강해.',Path(d)/'trial.db',{},show_drafts=True,force_korean=True)
            try:
                svc.memory.put(*ROWS[0],'en','approved','reviewed')
                svc.relearn()
                s='Wolfgang is strong.'
                svc.lookup(s,D,True);svc.work.join()
                self.assertEqual(svc.lookup(s,D,True)['text'],'볼프강은 강해.')
                self.assertEqual(svc.memory.get(D,s)['target'],'Wolfgang는 강해.')
                svc.memory.put(D,s,'볼프강 힘세다!','en','approved','user-correction')
                self.assertEqual(svc.lookup(s,D,True)['text'],'볼프강 힘세다!')
            finally:svc.close()
