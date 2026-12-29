import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from voice import Voice
from boilerplate import boilerplate,recover
from refinement import penalty
from unittest.mock import Mock

class SpeechSurfaceTests(unittest.TestCase):
    def setUp(self):
        self.v=Voice([('STRINGS.CHARACTERS.GENERIC.DESCRIBE.X','Test','할 수 있어!'),
                      ('STRINGS.CHARACTERS.WAXWELL.DESCRIBE.X','Test','누구인가?'),
                      ('STRINGS.CHARACTERS.WENDY.DESCRIBE.X','Test','다시 가야 해.'),
                      ('STRINGS.CHARACTERS.SUKI.DESCRIBE.X','Test','가야 합니다.')]*60)
    def test_speaker(self):
        self.assertEqual(self.v.polish('DIALOGUE.WILSON.TALK','I can do it!','할 수있다!'),'할 수 있어!')
        self.assertEqual(self.v.polish('DIALOGUE.WAXWELL.TALK','What is it?','무엇입니까?'),'무엇인가?')
        self.assertEqual(self.v.polish('DIALOGUE.WENDY.TALK','Must go.','가야합니다.'),'가야 해.')
        self.assertEqual(self.v.polish('DIALOGUE.SUKI.TALK','Must go.','가야 합니다.'),'가야 합니다.')
    def test_safe(self):
        for s,t in [('Go 2 times','2회 가야합니다.'),('Go?','가야합니다.'),('Go %s','%s 가야합니다.')]:
            self.assertEqual(self.v.polish('DIALOGUE.WENDY.TALK',s,t),t)
        self.assertEqual(self.v.polish('STRINGS.UI.BUTTON','Go','가야합니다.'),'가야합니다.')
    def test_boilerplate(self):
        self.assertFalse(boilerplate('Product information','제품 정보'))
        self.assertTrue(boilerplate('HUNT','토토사이트'))
        self.assertGreater(penalty('Find the forest','회사소개','DIALOGUE.WEBBER.TALK'),35)
        self.assertEqual(recover(None,'en','FIRE DETECTED','관련 상품'),'화재 감지')
        self.assertIsNone(recover(None,'en','NO FIRE DETECTED','관련 상품'))
        route=Mock()
        route.translate.return_value='유기 spawnpoint'
        self.assertEqual(recover(route,'en','ORGANIC SPAWNPOINT','회사소개'),'유기체 생성 지점')
        route.translate.side_effect=['제품 정보','작은 상자']
        self.assertEqual(recover(route,'en','SMALL BOX','회사 소개'),'작은 상자')
        route.translate.side_effect=None
        route.translate.return_value='회사 소개'
        self.assertIsNone(recover(route,'en','UNKNOWN WORD','회사 소개'))
