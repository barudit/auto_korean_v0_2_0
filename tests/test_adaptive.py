import tempfile,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME
from translation_memory import Memory
from refinement import choose,penalty
from context_patterns import suggest

class ContextTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory(dir=RUNTIME/'temp');self.addCleanup(d.cleanup)
        self.m=Memory(Path(d.name)/'memory.sqlite');self.addCleanup(self.m.close)
    def test_mod_boundaries(self):
        self.m.put('CUSTOM_UI.123.Panel','Level','층','en','approved','human')
        self.assertIsNone(self.m.reusable_approved('CUSTOM_UI.456.Panel','Level'))
        self.assertEqual(self.m.reusable_approved('CUSTOM_UI.123.Other','Level')['target'],'층')
    def test_number_frame(self):
        self.m.put('CUSTOM_UI.123.Speed','Speed +20%','속도 +20%','en','approved','human')
        self.assertEqual(suggest(self.m,'CUSTOM_UI.123.Speed','Speed +30%'),'속도 +30%')
        self.assertIsNone(suggest(self.m,'CUSTOM_UI.123.Speed','Speed -30%'))
    def test_voices(self):
        for who,end in [('WILSON','필요하겠군.'),('SUKI','필요하구나.'),('WX78','필요.')]:
            self.assertTrue(suggest(self.m,'DIALOGUE.'+who+'.X','I need more twigs.').endswith(end))
    def test_name_from_review(self):
        self.m.put('STRINGS.NAMES.NEW','Orb','보주','en','approved','human')
        self.assertEqual(suggest(self.m,'STRINGS.NAMES.X','Ancient Orb'),'고대 보주')
        self.assertEqual(suggest(self.m,'STRINGS.NAMES.X','古い帽子'),'낡은 모자')
    def test_refine(self):
        self.assertEqual(choose('Cannot eat 3','CUSTOM_UI.TEST','3개 먹기',['2개 못 먹어','3개는 먹을 수 없어']),'3개는 먹을 수 없어')
        self.assertEqual(choose('Moon','STRINGS.NAMES.MOON','달',['달빛']),'달')

class LearnedTests(unittest.TestCase):
    def test_no_cross_role_and_conflict(self):
        from phrase_learner import PhraseLearner
        rows=[('STRINGS.CHARACTERS.WILSON.X','A fire!','불이다!'),('DIALOGUE.WILSON.X','Run!','뛰어!')]
        model=PhraseLearner(rows)
        self.assertEqual(model.predict('DIALOGUE.WILSON.X','A FIRE! Run!'),'불이다! 뛰어!')
        self.assertIsNone(model.predict('DIALOGUE.WILLOW.X','A FIRE!'))
        self.assertIsNone(PhraseLearner(rows+[('DIALOGUE.WILSON.X','Run.','달려.')]).predict('DIALOGUE.WILSON.X','Run!'))
    def test_recovery_integrity(self):
        from unittest.mock import patch
        import learning_control as lc
        with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d,patch.object(lc,'LEARNING',Path(d)),patch.object(lc,'PROJECT',Path(d)):
            p=Path(d)/'active.pt';p.write_bytes(b'broken')
            self.assertFalse(lc.recover_if_current((str(p),0),'fault'))
            self.assertTrue(lc.recover_if_current((str(p),p.stat().st_mtime_ns),'fault'))
            self.assertIsNone(lc.active_path())
            self.assertTrue(lc.read_json(Path(d)/'deployment.json')['manual_hold'])
    def test_dashboard(self):
        from dashboard import render
        self.assertIn('게임 연결됨',render(dict(game_connected=True,queued=20)))
    def test_retry_dark_background(self):
        try:from PIL import Image
        except ImportError:self.skipTest('Pillow')
        from types import SimpleNamespace
        from image_translation import read_lines
        def engine(im):
            if im.getpixel((0,0))[0]>100:return SimpleNamespace(txts=None)
            return SimpleNamespace(boxes=[[(0,0),(90,30)]],txts=['帽子'],scores=[.99])
        lines,tries=read_lines(engine,Image.new('RGBA',(60,40)),.8)
        self.assertEqual((lines[0]['w'],tries),(30,1))

    def test_units_and_signs(self):
        from display_pipeline import display_valid,translate_preserving_templates
        for src,tgt in [('25天','25일'),('45 seconds','45초'),('10日間','10일'),('+1.5小时','+1.5시간'),('%d回','%d회')]:
            self.assertEqual(translate_preserving_templates(None,src),tgt)
        for value in ('피해 +25%','피해 25%','피해 -25'):
            self.assertFalse(display_valid('Damage -25%',value))

    def test_voice_independent_and_no_feedback(self):
        from bridge import TranslationService
        with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
            service=TranslationService(lambda *args:'등불이 없습니다.',Path(d)/'service.sqlite',{},show_drafts=True)
            try:
                for i in range(60):
                    service.memory.put('STRINGS.CHARACTERS.SUKI.X'+str(i),'Test '+str(i),str(i)+'개가 없구나.','en','approved','test')
                service.relearn()
                source='I have no lantern.'
                ctx='DIALOGUE.SUKI.X'
                service.lookup(source,ctx);service.work.join()
                self.assertEqual(service.lookup(source,ctx)['text'],'등불이 없구나.')
                self.assertEqual(service.memory.get(ctx,source)['target'],'등불이 없습니다.')
                self.assertEqual(service.phrases.voice.polish('DIALOGUE.OTHER.X',source,'등불이 없습니다.'),'등불이 없습니다.')
                self.assertEqual(service.phrases.voice.polish(ctx,'Lost 3','3개가 없습니다.'),'3개가 없습니다.')
                service.memory.put(ctx,source,'등불이 없습니다.','en','approved','human correction')
                self.assertEqual(service.lookup(source,ctx)['text'],'등불이 없습니다.')
            finally:service.close()

    def test_quantities_and_nouns(self):
        with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
            m=Memory(Path(d)/'m.db')
            try:
                for text,expected in [('あと4匹足りない。','4마리가 모자라.'),('私のシャベルはどこ？','내 삽은 어디 갔지?'),('もっと燃料が必要です。','연료가 더 필요해.'),('草がない。','풀이 없어.')]:
                    self.assertEqual(suggest(m,'DIALOGUE.WILLOW.X',text),expected)
                self.assertIsNone(suggest(m,'DIALOGUE.WILLOW.X','私の未知の剣はどこ？'))
            finally:m.close()
