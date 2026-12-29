import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME
from translation_memory import Memory
class NativeSpeechReuseTests(unittest.TestCase):
 def test_only_identical_same_character_unambiguous_lines_are_reused(self):
  with tempfile.TemporaryDirectory(dir=RUNTIME/'temp')as d:
   m=Memory(Path(d)/'speech.db')
   try:
    m.put('STRINGS.CHARACTERS.SUKI.DESCRIBE.LAMP','这是一盏灯。','등불이로구나.','zh','approved','existing reviewed SUKI')
    m.put('STRINGS.CHARACTERS.SHINKU.DESCRIBE.LAMP','这是一盏灯。','등불이군.','zh','approved','existing reviewed SHINKU')
    self.assertEqual(m.reusable_approved('DIALOGUE.SUKI.NATIVE_TALKER','这是一盏灯。')['target'],'등불이로구나.')
    self.assertEqual(m.reusable_approved('DIALOGUE.SHINKU.NATIVE_TALKER','这是一盏灯。')['target'],'등불이군.')
    self.assertIsNone(m.reusable_approved('DIALOGUE.WILSON.NATIVE_TALKER','这是一盏灯。'))
    self.assertIsNone(m.reusable_approved('DIALOGUE.SUKI.NATIVE_TALKER','这是另外一盏灯。'))
    m.put('STRINGS.CHARACTERS.SUKI.DESCRIBE.OTHER','这是一盏灯。','또 다른 등불이로다.','zh','approved','another contextual line')
    self.assertIsNone(m.reusable_approved('DIALOGUE.SUKI.NATIVE_TALKER','这是一盏灯。'))
   finally:m.close()

 def test_speaker_before_item_alias(self):
  from translation_rules import profile_id
  self.assertEqual(profile_id('STRINGS.CHARACTERS.WENDY.DESCRIBE.SHINKU_DOLL'),'WENDY')
  self.assertEqual(profile_id('DIALOGUE.SETSURO.DESCRIBE.ILUNETH_FLOWER'),'YUKISHIO')
 def test_examine_ambiguous(self):
  with tempfile.TemporaryDirectory(dir=RUNTIME/'temp')as d:
   m=Memory(Path(d)/'speech.db')
   try:
    for path,ko in [('DESCRIBE.FIRE.A','불이야.'),('DESCRIBE.FIRE.B','불이네.'),('DESCRIBE.SNOW','눈이야.')]:
     m.put('STRINGS.CHARACTERS.WENDY.'+path,'Look here!',ko,'en','approved','test')
    m.put('STRINGS.CHARACTERS.GENERIC.DESCRIBE.BERRY','Berry!','베리야!','en','approved','test')
    self.assertEqual(m.reusable_approved('DIALOGUE.WILSON.DESCRIBE.BERRY','Berry!')['target'],'베리야!')
    self.assertIsNone(m.reusable_approved('DIALOGUE.WILSON.DESCRIBE.ROCK','Berry!'))
    self.assertIsNone(m.reusable_approved('DIALOGUE.WENDY.DESCRIBE.BERRY','Berry!'))
    self.assertIsNone(m.reusable_approved('DIALOGUE.WENDY.DESCRIBE.FIRE','Look here!'))
    self.assertEqual(m.reusable_approved('DIALOGUE.WENDY.DESCRIBE.SNOW','Look here!')['target'],'눈이야.')
   finally:m.close()
if __name__=='__main__':unittest.main()
