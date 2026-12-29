import sys,tempfile,unittest,hashlib
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME
from translation_memory import Memory
from self_training import select_pseudo,combine
class SelfTrainingTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(dir=RUNTIME/'temp');self.m=Memory(Path(self.tmp.name)/'memory.db')
  self.options={'enabled':True,'min_observations':2,'min_stable_seconds':60,'max_examples':40,'minimum_examples':1,'max_fraction':.1,'weight':.2}
  i=0
  while True:
   self.source='An unseen forest sentence '+str(i)
   if int(hashlib.sha256(self.source.encode()).hexdigest()[:8],16)%10:break
   i+=1
  self.target='숲의 낯선 문장이로구나 '+str(i);self.context='STRINGS.CHARACTERS.SUKI.DESCRIBE.NEW'
 def tearDown(self):self.m.close();self.tmp.cleanup()
 def put(self,context=None,target=None,engine='argos-fallback'):
  ctx=context or self.context;self.m.put(ctx,self.source,target or self.target,'en');self.m.set_quality(ctx,self.source,{'engine':engine,'engine_tag':'frozen-teacher'})
 def select(self,now,approved=(),heldout=()):return select_pseudo(self.m,set(approved),set(heldout),self.options,now=now)
 def test_stable_draft_is_low_weight_candidate_and_never_becomes_approved(self):
  self.put();self.assertEqual(self.select(100)[0],[])
  rows,_=self.select(161);self.assertEqual(len(rows),1);self.assertTrue(rows[0]['pseudo_label']);self.assertEqual(rows[0]['training_weight'],.2)
  self.assertEqual(self.m.get(self.context,self.source)['status'],'draft');self.assertEqual(self.m.rows('approved'),[])
 def test_hold_approved_and_validation_sources_never_enter_pseudo_training(self):
  self.put();self.select(100)
  self.assertEqual(self.select(161,heldout=[self.source])[0],[])
  self.assertEqual(self.select(162,approved=[self.source])[0],[])
  self.m.hold(self.context,self.source,self.target,'en','review needed',force=True)
  self.assertEqual(self.select(170)[0],[])
 def test_model_does_not_teach_itself_its_own_outputs(self):
  self.put(engine='trained-local');self.select(100);self.assertEqual(self.select(180)[0],[])
 def test_frequent_polling_does_not_postpone_stability(self):
  self.put()
  for i in range(121):rows,_=self.select(100+i/2)
  self.assertEqual(len(rows),1)
 def test_direction_reversal_cannot_train(self):
  self.source='Reduce cost by 10'
  while int(hashlib.sha256(self.source.encode()).hexdigest()[:8],16)%10==0:self.source+='!'
  self.put(target='비용 10 증가')
  self.select(100);rows,reasons=self.select(200)
  self.assertFalse(rows);self.assertEqual(reasons.get('risk'),1)
 def test_changed_draft_must_be_observed_again(self):
  self.put();self.select(100);self.put(target=self.target.replace('낯선','새로운'))
  self.assertEqual(self.select(200)[0],[]);self.assertEqual(len(self.select(261)[0]),1)
 def test_ocr_and_player_chat_are_not_pseudo_labels(self):
  self.put(context='CUSTOM_UI.IMAGE_OCR.test');self.put(context='CUSTOM_UI.PlayerName')
  self.select(100);self.assertEqual(self.select(180)[0],[])
 def test_conflicting_same_speaker_drafts_are_excluded(self):
  self.put();self.put(context=self.context+'OTHER',target=self.target.replace('낯선','이상한'))
  self.select(100);rows,why=self.select(180);self.assertEqual(rows,[]);self.assertEqual(why['conflicting_drafts'],2)
 def test_training_mix_keeps_heldout_source_out_and_limits_pseudo_count(self):
  approved=[{'source':'Known '+str(i),'target':'확정 문장','context':'SUKI'}for i in range(100)]
  validation=[{'source':'Never train','target':'검증 문장','context':'SUKI'}]
  pseudo=[{'source':'Pseudo '+str(i),'target':'초벌 문장','context':'SUKI','pseudo_label':True,'training_weight':.2}for i in range(30)]+validation
  train,used=combine(approved,validation,pseudo,self.options)
  self.assertEqual(len(used),10);self.assertEqual(len(train),110);self.assertNotIn('Never train',{r['source']for r in train})
if __name__=='__main__':unittest.main()
