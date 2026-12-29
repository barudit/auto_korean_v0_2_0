import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from training_stream import TrainingStream
class TrainingStreamTests(unittest.TestCase):
    def setUp(self):
        self.rows=[dict(context='UI',source=str(i),target='시험'+str(i)) for i in range(100)]
        self.weights=[1.]*100
    def test_resumption_identical_to_uninterrupted(self):
        stream=TrainingStream(self.rows,self.weights,{})
        first=stream.take(63)
        next_job=TrainingStream(self.rows,self.weights,stream.metadata())
        second=next_job.take(87)
        self.assertEqual(len({r['source'] for r in (first+second)[:100]}),100)
        self.assertEqual(first+second,TrainingStream(self.rows,self.weights,{}).take(150))
    def test_low_confidence_stays_at_low_weight(self):
        stream=TrainingStream(self.rows,[1.]*50+[.2]*50,{})
        fraction=sum(int(r['source'])>=50 for r in stream.take(10000))/10000
        self.assertAlmostEqual(fraction,1/6,delta=.01)
    def test_correction_and_weight_change_reset(self):
        stream=TrainingStream(self.rows,self.weights,{})
        stream.take(63)
        self.assertFalse(TrainingStream(self.rows,[.5]*100,stream.metadata()).start)
        self.rows[0]['target']='교정'
        self.assertFalse(TrainingStream(self.rows,self.weights,stream.metadata()).start)
    def test_mixed_continues_reviewed_rows(self):
        from training_stream import MixedStream
        rows=self.rows+[dict(r,pseudo_label=True) for r in self.rows[:25]]
        weights=self.weights+[.2]*25
        first=MixedStream(rows,weights,{})
        a=first.take(51)
        second=MixedStream(rows[:100]+[dict(r,pseudo_label=True) for r in self.rows[25:50]],weights,first.metadata())
        b=second.take(54)
        self.assertTrue(second.changed)
        self.assertEqual(second.start,51)
        self.assertEqual(second.reviewed.start,49)
        self.assertEqual(len({r['source'] for r in a+b if not r.get('pseudo_label')}),100)
        self.assertTrue(all(int(r['source'])>=25 for r in b if r.get('pseudo_label')))
        self.assertEqual(second.position,105)
    def test_mixed_determinism_and_corrections(self):
        from training_stream import MixedStream
        rows=self.rows+[dict(r,pseudo_label=True) for r in self.rows[:25]]
        weights=self.weights+[.2]*25
        stream=MixedStream(rows,weights,{})
        a=stream.take(41)
        second=MixedStream(rows,weights,stream.metadata())
        self.assertEqual(a+second.take(522),MixedStream(rows,weights,{}).take(563))
        rows[0]['target']='수정된 표현'
        reset=MixedStream(rows,weights,second.metadata())
        self.assertEqual(reset.start,0)
        self.assertEqual(reset.reviewed.start,0)
    def test_pool_churn_weight(self):
        from training_stream import MixedStream
        meta={};teacher_count=0
        for i in range(100):
            rows=self.rows+[dict(context='UI',source=str(i),target='초벌',pseudo_label=True)]
            stream=MixedStream(rows,self.weights+[.2],meta)
            teacher_count+=sum(bool(r.get('pseudo_label')) for r in stream.take(31))
            meta=stream.metadata()
        self.assertEqual(teacher_count,6)
        self.assertEqual(meta['reviewed_stream']['sample_position'],3094)
    def test_progress(self):
        from dashboard import render
        info=render({'learning':{'optimizer_resumed':True,'distinct_rows_this_job':11,'sample_position':42}})
        self.assertIn('조정값 복원 예',info)
        self.assertIn('11종',info)
        self.assertIn('42회',info)
    def test_bad_weight(self):
        for w in [0,float('nan'),-1,float('inf')]:
            with self.assertRaises(ValueError):TrainingStream(self.rows,[w]*100,{})
