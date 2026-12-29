from pathlib import Path
import sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from boilerplate import boilerplate
from bridge import TranslationService
from runtime_paths import RUNTIME
from self_training import select_pseudo
from refinement import choose
class WebTests(unittest.TestCase):
    def test_seasons(self):
        from context_patterns import seasonal
        for s,t in [('冬の訪れ','겨울의 도래'),('End of Summer','여름의 끝'),('春天的开始','봄의 시작')]:
            self.assertEqual(seasonal(s),t)
        self.assertIsNone(seasonal('the arrival of a visitor'))
    def test_web(self):
        for src,t in [('Creepy!','눈이 없다. 한국어'),('Run away!','자세히 보기 새가 온다!'),('Go away.','기타 제품'),('Take it.','이름 *'),('别怕！','자주 묻는 질문'),('暖かい。','뚱 베어'),('Hello!','관련 기사')]:
            self.assertTrue(boilerplate(src,t))
    def test_real_ui(self):
        for src,t in [('FAQ','자주 묻는 질문'),('한국어','한국어'),('Korean','한국어'),('Read more','더 보기'),('Name *','이름 *'),('関連リンク','관련 링크'),('公告','공지사항'),('A little prettier','더 보기 좋아졌어'),('Bear','뚱 베어')]:
            self.assertFalse(boilerplate(src,t))
    def test_hold(self):
        src='Something is coming!'
        with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
            s=TranslationService(None,Path(d)/'t.sqlite3',{},show_drafts=True)
            try:
                self.assertEqual(s.draft_response(src,'legacy','자주 묻는 질문')['state'],'review')
                s.memory.put('legacy',src,'자주 묻는 질문','en','approved','manual')
                self.assertEqual(s.lookup(src,'legacy')['text'],'자주 묻는 질문')
            finally:s.close()
    def test_exclude(self):
        with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
            s=TranslationService(None,Path(d)/'t.sqlite3',{})
            try:
                for i in range(10):
                    src='Listen to me'+chr(65+i)
                    s.memory.put('STRINGS.CHARACTERS.WENDY.LINE',src,'자주 묻는 질문','en')
                rows,counts=select_pseudo(s.memory,set(),set(),dict(enabled=True))
                self.assertFalse(rows)
                self.assertGreater(counts['unrelated_web_label'],0)
            finally:s.close()
