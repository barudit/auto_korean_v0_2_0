import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from compound_names import CompoundNames
from runtime_paths import RUNTIME
from bridge import TranslationService

CTX='STRINGS.NAMES.MOD_ITEM'
PAIRS=[('Ruby Axe','루비 도끼'),('Ruby Hat','루비 모자'),('Ruby Sword','루비 검'),('Moon Chest','달빛 상자')]
class Backend:
    supports_context=True
    def engine_tag(self,c):return 'test'
    def __call__(self,*args):return '기본 번역'

class Names(unittest.TestCase):
    def test_guard(self):
        m=CompoundNames(PAIRS)
        self.assertEqual(m.predict(CTX,'Ruby Moon Chest'),'루비 달빛 상자')
        self.assertIsNone(m.predict(CTX,'Ruby Rare Moon Chest'))
        self.assertIsNone(m.predict('DIALOGUE.WENDY.TALK','Ruby Moon Chest'))
        self.assertIsNone(m.predict(CTX,'Ruby Hat'))
        self.assertIsNone(CompoundNames(PAIRS+[('Moon Chest','월광 상자')]).predict(CTX,'Ruby Moon Chest'))
        self.assertIsNone(CompoundNames(PAIRS[:1]*5+PAIRS[-1:]).predict(CTX,'Ruby Moon Chest'))
    def test_full_tail(self):
        m=CompoundNames(PAIRS+[(x+' Costume Chest',k+' 의상 상자') for x,k in [('Ruby','루비'),('Gold','황금'),('Iron','철')]]+
                        [('Gold Axe','황금 도끼'),('Gold Hat','황금 모자'),('Gold Sword','황금 검'),
                         ('Iron Axe','철 도끼'),('Iron Hat','철 모자'),('Iron Sword','철 검'),
                         ('Frost Axe','서리 도끼'),('Frost Hat','서리 모자'),('Frost Sword','서리 검')])
        self.assertEqual(m.predict(CTX,'Frost Costume Chest'),'서리 의상 상자')
    def test_asian_names(self):
        for metal in ['冰','氷の']:
            m=CompoundNames([(metal+x,'얼음 '+y)for x,y in [('石','돌'),('木','나무'),('花','꽃')]]+
                            [('石','돌'),('木','나무'),('花','꽃'),('箱','상자')])
            self.assertEqual(m.predict(CTX,metal+'箱'),'얼음 상자')
    def test_service_draft_and_correction(self):
        with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
            svc=TranslationService(Backend(),Path(d)/'trial.db',{},show_drafts=True,force_korean=True)
            try:
                for i,(s,t) in enumerate(PAIRS):
                    svc.memory.put(CTX+str(i),s,t,'en','approved','review')
                svc.relearn()
                s='Ruby Moon Chest'
                svc.lookup(s,CTX,True);svc.work.join()
                self.assertEqual(svc.lookup(s,CTX,True)['text'],'루비 달빛 상자')
                self.assertEqual(svc.memory.get(CTX,s)['status'],'draft')
                self.assertEqual(svc.memory.get_quality(CTX,s)['engine'],'compound')
                svc.memory.put(CTX+'3','Moon Chest','달의 상자','en','approved','review')
                svc.relearn()
                svc.lookup(s,CTX,True);svc.work.join()
                self.assertEqual(svc.lookup(s,CTX,True)['text'],'루비 달의 상자')
                svc.memory.put(CTX,s,'붉은 달의 상자','en','approved','review')
                self.assertEqual(svc.lookup(s,CTX,True)['text'],'붉은 달의 상자')
            finally:svc.close()
    def test_catalog_preserves_multitoken_modifier(self):
        from game_catalog import Catalog
        c=Catalog()
        for src,t in [('南瓜','호박'),('草莓','딸기'),('西瓜','수박'),('榴莲','두리안')]:
            c.add(CTX,src,t)
            if src!='榴莲':c.add(CTX,'巨型腐烂'+src,'거대한 썩은 '+t)
        c.finish()
        self.assertEqual(c.compose_name(CTX,'巨型腐烂榴莲'),'거대한 썩은 두리안')
        self.assertIsNone(c.compose_name('DIALOGUE.WILLOW.TALK','巨型腐烂榴莲'))
        self.assertIsNone(c.compose_name(CTX,'巨型腐烂未知榴莲'))
    def test_catalog_declines_short_or_ambiguous(self):
        from game_catalog import Catalog
        c=Catalog()
        for src,t in [('石','돌'),('花','꽃'),('木','나무'),('洞','구멍'),('木箱','상자')]:
            c.add(CTX,src,t)
            if src not in ('洞','木箱'):c.add(CTX,'空'+src,'빈 '+t)
        c.add(CTX,'木箱','나무 상자')
        c.finish()
        self.assertIsNone(c.compose_name(CTX,'空洞'))
        self.assertIsNone(c.compose_name(CTX,'空木箱'))
    def test_japanese_service(self):
        from game_catalog import Catalog
        c=Catalog()
        for src,t in [('ナス','가지'),('カブ','순무'),('キノコ','버섯'),('ニンジン','당근')]:
            c.add(CTX,src,t)
            if src!='ニンジン':c.add(CTX,'月夜の'+src,'달밤의 '+t)
        c.finish()
        with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
            svc=TranslationService(Backend(),Path(d)/'test.db',{},show_drafts=True,force_korean=True)
            try:
                svc.catalog=c
                s='月夜のニンジン'
                svc.lookup(s,CTX,True);svc.work.join()
                self.assertEqual(svc.lookup(s,CTX,True)['text'],'달밤의 당근')
                self.assertEqual(svc.memory.get(CTX,s)['status'],'draft')
                self.assertEqual(svc.memory.get_quality(CTX,s)['engine'],'compound')
            finally:svc.close()

    def test_no_skin_noun_in_armor(self):
        from game_catalog import Catalog
        c=Catalog()
        for s,t in [('ナス','가지'),('カブ','순무'),('キノコ','버섯')]:
            c.add(CTX,s,t)
            c.add(CTX,'月夜の'+s,'달밤의 '+t)
        c.add('STRINGS.SKIN_NAMES.SWIM','スーツ','전신 수영복')
        c.finish()
        self.assertIsNone(c.compose_name(CTX,'月夜のスーツ'))
        self.assertEqual(c.compose_name('STRINGS.SKIN_NAMES.SUIT','月夜のスーツ'),'달밤의 전신 수영복')
    def test_compound_head_evidence(self):
        from game_catalog import Catalog
        c=Catalog()
        for s,t in [('ナス','가지'),('カブ','순무'),('キノコ','버섯')]:
            c.add(CTX,s,t)
            c.add(CTX,'月夜の'+s,'달밤의 '+t)
        for s,t in [('草','풀'),('木','나무'),('大理石','대리석')]:
            c.add(CTX,s+'のスーツ',t+' 갑옷')
        c.finish()
        self.assertEqual(c.compose_name(CTX,'月夜のスーツ'),'달밤의 갑옷')
