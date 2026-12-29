import unittest,tempfile,sys,json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME
from game_catalog import Catalog
from parallel_speech import language_rows,load_models,improve

class CrossLanguageTests(unittest.TestCase):
    def setUp(self):
        self.catalog=Catalog()
        self.catalog.signature='fixture1'
        for i in range(160):
            j=chr(0x4e00+i)
            k=chr(0xac00+i)
            self.catalog.add('STRINGS.CHARACTERS.WENDY.X','木の花'+j if i<8 else j+'かな'+j,'나무 꽃'+k if i<8 else k+'라는 물건')
            self.catalog.add('STRINGS.CHARACTERS.WENDY.X','树花'+j if i<8 else j+'礼物'+j,'나무 꽃'+k if i<8 else k+'라는 물건')
        self.catalog.finish()
    def test_no_cross_language(self):
        ja={s for _,s,_ in language_rows(self.catalog,'ja')}
        zh={s for _,s,_ in language_rows(self.catalog,'zh')}
        self.assertTrue(ja and zh and not ja.intersection(zh))
    def test_cache_and_invalidation(self):
        with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
            models,status=load_models(self.catalog,d)
            self.assertEqual(status,'learned')
            self.assertGreater(len(models['ja'].weights),0)
            self.assertGreater(len(models['zh'].weights),0)
            second,status=load_models(self.catalog,d)
            self.assertEqual(status,'cached')
            self.assertEqual(second['ja'].weights,models['ja'].weights)
            filepath=Path(d)/'lexical-v1.json'
            self.assertNotIn('나무 꽃',filepath.read_text('utf8'))
            filepath.write_text('broken','utf8')
            self.assertEqual(load_models(self.catalog,d)[1],'learned')
            self.catalog.signature='fixture2'
            self.assertEqual(load_models(self.catalog,d)[1],'learned')
    def test_guards(self):
        for ctx,src in [('DIALOGUE.WENDY.X','バラバラ！'),('STRINGS.NAMES.A','青空の花')]:
            self.assertEqual(improve(object(),None,ctx,src,'파란 꽃',['붉은 꽃']),'파란 꽃')
        with patch('parallel_speech.select',side_effect=lambda *args:args[-1]) as call:
            improve(object(),None,'DIALOGUE.WENDY.X','花は必要だ','꽃이 필요해',['꽃이 필요하겠어?','꽃을 버려','꽃이 필요하네'])
            self.assertEqual(call.call_args.args[-1],['꽃이 필요하네'])

    def test_refresh_corrected_pairs_without_training_on_drafts(self):
        from bridge import TranslationService
        from translation_memory import Memory
        with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
            s=TranslationService(lambda *args:None,Path(d)/'test.db',{})
            m=Memory(s.memory.path)
            try:
                s.relearn()
                first=s.phrases
                m.put('CUSTOM_UI.TEST','New text','새 문구','en')
                s.relearn()
                self.assertIs(s.phrases,first)
                ctx='DIALOGUE.WENDY.X'
                s.memory.put(ctx,'Good night!','잘 자!','en','approved','user-correction')
                s.relearn()
                self.assertEqual(s.phrases.predict(ctx,'GOOD NIGHT!'),'잘 자!')
                m.put(ctx,'Good night!','잘 자렴!','en','approved','user-correction')
                s.relearn()
                self.assertEqual(s.phrases.predict(ctx,'GOOD NIGHT!'),'잘 자렴!')
                s.memory.hold(ctx,'Good night!','잘 자렴!','en','review',force=True)
                s.relearn()
                self.assertIsNone(s.phrases.predict(ctx,'GOOD NIGHT!'))
            finally:m.close();s.close()
    def test_person_shift_guard(self):
        with patch('parallel_speech.select',side_effect=lambda *args:args[-1]):
            self.assertEqual(improve(object(),None,'DIALOGUE.X.A','私は家にいる','나는 여기에 있어',['당신은 여기에 있어']),[])
