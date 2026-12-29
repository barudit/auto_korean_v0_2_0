import sys,unittest,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME
try:
    import torch
    import bilingual_score as score
except ImportError:torch=None

@unittest.skipUnless(torch,'Requires local torch runtime')
class BilingualTests(unittest.TestCase):
    def setUp(self):
        torch.set_num_threads(2)
    def test_groups_do_not_leak(self):
        rows=[('sample '+str(i),'기준 문장 '+str(i)) for i in range(1200)]
        rows.extend([('sample 1',t) for _,t in rows[:20]])
        train,groups=score.partition(rows)
        for test in groups.values():
            self.assertFalse({score.normalized(s) for s,t in train}&{score.normalized(s) for s,t in test})
            self.assertFalse({score.normalized(t) for s,t in train}&{score.normalized(t) for s,t in test})
        self.assertTrue(groups['en'])
    def test_cancel(self):
        model,history=score.fit([('campfire','모닥불')]*10,stop=lambda:True)
        self.assertIsNone(model)
    def test_unknown_and_short_abstain(self):
        model=score.BilingualScore([{'fire':1},{'모닥':1}])
        self.assertEqual(score.low_agreement(model,[('fire','모닥불'),('xyz','문장')]),[False,False])
    def test_input_integrity(self):
        from translation_memory import Memory
        with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
            m=Memory(Path(d)/'test.db')
            try:
                for i in range(15):
                    s='The forest '+chr(65+i)
                    m.put('STRINGS.CHARACTERS.WILLOW.X',s,'숲 '+chr(44032+i),'en','approved','reviewed')
                m.hold('STRINGS.CHARACTERS.WILLOW.X','The forest B','숲 각','en','recheck',force=True)
                m.put('DIALOGUE.WENDY.TALK','Draft','초벌','en')
                m.put('CUSTOM_UI.Text','Chat','채팅','en','approved','review')
                pairs=score.rows_for(m,None)
                self.assertTrue(pairs)
                self.assertFalse({'The forest B','Chat','Draft'}&{s for s,t in pairs})
                self.assertEqual(len(m.rows('approved')),16)
            finally:m.close()
    def test_deterministic_and_serializable(self):
        rows=[('cold wind','찬 바람'),('warm fire','따뜻한 불')]*5
        net,_=score.fit(rows,epochs=2)
        with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
            p=Path(d)/'test.pt'
            torch.save(dict(schema=1,lex=net.lex,state=net.state_dict()),p)
            loaded=score.load(p)
            self.assertEqual(net.scores('warm fire',['찬 바람','따뜻한 불']),loaded.scores('warm fire',['찬 바람','따뜻한 불']))
