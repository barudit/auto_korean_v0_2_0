from pathlib import Path
import tempfile,sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from numeric_forms import NumericForms
from runtime_paths import RUNTIME
from bridge import TranslationService
CTX='CUSTOM_UI.123.Status'
class NumericTests(unittest.TestCase):
    def test_template_types(self):
        m=NumericForms([(CTX,'Power %d/%d (%.1f%%)','힘 %d/%d (%.1f%%)'),(CTX,'Day {day} of 30','30일 중 {day}일')])
        self.assertEqual(m.render(CTX,'Power 8/8 (25.5%)'),'힘 8/8 (25.5%)')
        self.assertIsNone(m.render(CTX,'Power 8.3/8 (25.5%)'))
        self.assertIsNone(m.render(CTX,'Power 8/8 (25.50%)'))
        self.assertIsNone(m.render(CTX,'Day 3 of 30'))
    def test_dialogue_boundaries(self):
        m=NumericForms([('STRINGS.CHARACTERS.GENERIC.DESCRIBE.FISH','Weight: {weight}','무게: {weight}')])
        self.assertEqual(m.render('DIALOGUE.WILSON.DESCRIBE.FISH','Weight: 3.7'),'무게: 3.7')
        self.assertIsNone(m.render('DIALOGUE.WENDY.DESCRIBE.FISH','Weight: 3.7'))
        self.assertIsNone(m.render('DIALOGUE.WILSON.DESCRIBE.FOOD','Weight: 3.7'))
    def test_number_particles(self):
        m=NumericForms([(CTX,'Use %d','%d를 사용'),(CTX,'Move %.1f','%.1f로 이동')])
        for value,p in ((1,'을'),(2,'를'),(10,'을'),(100000000,'을')):
            self.assertEqual(m.render(CTX,'Use '+str(value)),str(value)+p+' 사용')
        self.assertEqual(m.render(CTX,'Move 2.1'),'2.1로 이동')
        self.assertEqual(m.render(CTX,'Move 2.0'),'2.0으로 이동')
    def test_scope_and_conflicts(self):
        a=('CUSTOM_UI.REVIEWED.RIMURU.PAGE','Page %d of 10','쪽 %d / 10')
        b=('CUSTOM_UI.REVIEWED.RIMURU.OTHER','Page %d of 10','페이지 %d / 10')
        c='CUSTOM_UI.Text.RimuruGuideBook'
        self.assertEqual(NumericForms([a]).render(c,'Page 8 of 10'),'쪽 8 / 10')
        self.assertIsNone(NumericForms([a,b]).render(c,'Page 8 of 10'))
        self.assertIsNone(NumericForms([a]).render('CUSTOM_UI.345.Other','Page 8 of 10'))
        self.assertIsNone(NumericForms([a]).render(c,'Page 8 of 20'))
    def test_learn_constant(self):
        m=NumericForms([(CTX,'Charge 1 of 10','충전 1 / 10'),(CTX,'Charge 2 of 10','충전 2 / 10')])
        self.assertEqual(m.render(CTX,'Charge 3 of 10'),'충전 3 / 10')
        self.assertIsNone(m.render(CTX,'Charge 3 of 11'))
        self.assertIsNone(m.render('CUSTOM_UI.456.Status','Charge 3 of 10'))
    def test_corrections_and_no_disk_growth(self):
        with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
            svc=TranslationService(lambda l,s:'오류',Path(d)/'trial.db',{},show_drafts=True,force_korean=True)
            try:
                mem=svc.memory
                mem.put(CTX,'Time %d sec','시간 %d초','en','approved','reviewed')
                svc.relearn()
                for i in range(500):
                    self.assertEqual(svc.lookup('Time %d sec'%i,CTX,True)['text'],'시간 %d초'%i)
                self.assertEqual(mem.rows('draft'),[])
                self.assertEqual(svc.work.qsize(),0)
                mem.put(CTX,'Time %d sec','남은 시간 %d초','en','approved','user-correction')
                svc.relearn()
                self.assertEqual(svc.lookup('Time 2 sec',CTX,True)['text'],'남은 시간 2초')
                mem.put(CTX,'Time 2 sec','딱 2초','en','approved','user-correction')
                svc.relearn()
                self.assertEqual(svc.lookup('Time 2 sec',CTX,True)['text'],'딱 2초')
                mem.hold(CTX,'Time %d sec','남은 시간 %d초','en','held',force=True)
                svc.relearn()
                self.assertFalse(svc.lookup('Time 3 sec',CTX,True).get('numeric_form'))
            finally:svc.close()
