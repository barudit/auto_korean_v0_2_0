import sys,tempfile,unittest,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME
from ensure_features import ensure_defaults
class FeatureMigrationTests(unittest.TestCase):
 def test_old_settings_receive_new_missing_keys_without_overwriting_explicit_choices(self):
  with tempfile.TemporaryDirectory(dir=RUNTIME/'temp')as tmp:
   root=Path(tmp);defaults={'learning_settings.json':{'self_training':{'enabled':True,'weight':.2}},'speaker_profiles.json':{'SUKI':{'voice':'classical'}},'image_settings.json':{'enabled':True},'../outside.json':{'bad':True}}
   (root/'config_defaults.json').write_text(json.dumps(defaults));(root/'learning_settings.json').write_text(json.dumps({'steps_per_job':777,'self_training':{'enabled':False}}));(root/'image_settings.json').write_text('{"enabled":false}')
   ensure_defaults(root);data=json.loads((root/'learning_settings.json').read_text())
   self.assertEqual(data['steps_per_job'],777);self.assertFalse(data['self_training']['enabled']);self.assertEqual(data['self_training']['weight'],.2)
   self.assertFalse(json.loads((root/'image_settings.json').read_text())['enabled']);self.assertFalse((root.parent/'outside.json').exists())
   self.assertEqual(ensure_defaults(root),[])
 def test_legacy_config_without_self_training_gets_the_new_default(self):
  with tempfile.TemporaryDirectory(dir=RUNTIME/'temp')as tmp:
   root=Path(tmp);(root/'config_defaults.json').write_text('{"learning_settings.json":{"self_training":{"enabled":true}}}')
   (root/'learning_settings.json').write_text('{"enabled":true,"time_budget_seconds":90}')
   ensure_defaults(root);data=json.loads((root/'learning_settings.json').read_text());self.assertTrue(data['self_training']['enabled']);self.assertEqual(data['time_budget_seconds'],90)
if __name__=='__main__':unittest.main()
