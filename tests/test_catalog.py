"""Catalog source and queue invariants without requiring the game."""
import tempfile,sys,unittest,zipfile,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME
from game_catalog import Catalog,read_catalog,KOREAN,ARCHIVE
from fast_path import BatchCache
from unittest.mock import patch

def entry(ctx,en,out):
    return f'msgctxt "{ctx}"\r\nmsgid "{en}"\r\nmsgstr "{out}"\r\n\r\n'

class CatalogTests(unittest.TestCase):
    def test_context_and_english_revision_must_both_match(self):
        with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
            root=Path(d)
            self.assertIsNone(read_catalog(root))
            z=root/ARCHIVE;z.parent.mkdir(parents=True)
            with zipfile.ZipFile(z,'w') as f:
                f.writestr('scripts/languages/korean.po',entry('STRINGS.NAMES.X','Object','물건')+entry('STRINGS.NAMES.Y','Later','다음'))
                f.writestr('scripts/languages/japanese.po',entry('STRINGS.NAMES.X','Object','品物')+entry('STRINGS.NAMES.Y','Old','故物'))
            ko=root/KOREAN;ko.parent.mkdir(parents=True);ko.write_text(entry('STRINGS.NAMES.X','Object','물품'),'utf8')
            catalog=read_catalog(root)
            self.assertEqual(catalog.lookup('STRINGS.NAMES.Q','品物'),'물품')
            self.assertIsNone(catalog.lookup('STRINGS.NAMES.Q','故物'))
            self.assertIsNone(catalog.lookup('DIALOGUE.WENDY.Q','品物'))
    def test_ambiguous_and_speaker_specific(self):
        c=Catalog()
        c.add('STRINGS.CHARACTERS.WENDY.X','Stay','있어 줘')
        c.add('STRINGS.CHARACTERS.WILLOW.X','Stay','가만있어!')
        c.add('STRINGS.NAMES.X','Light','빛')
        c.add('STRINGS.NAMES.Y','Light','조명')
        c.finish()
        self.assertIsNone(c.lookup('CUSTOM_UI.X','Light'))
        self.assertEqual(c.lookup('DIALOGUE.WILLOW.X','Stay'),'가만있어!')
        self.assertIsNone(c.lookup('DIALOGUE.WICKERBOTTOM.X','Stay'))
    def test_generalize_modifier_only_after_consistent_evidence(self):
        c=Catalog()
        for i,word in enumerate(('Car','Road','Box')):
            c.add('STRINGS.NAMES.X'+str(i),'Emerald '+word,'비취색 '+('차','길','상자')[i])
        c.add('STRINGS.NAMES.Z','Wheel','바퀴')
        c.finish()
        self.assertEqual(c.lookup('STRINGS.NAMES.MOD_WHEEL','Emerald Wheel'),'비취색 바퀴')
        self.assertIsNone(c.lookup('STRINGS.NAMES.MOD_WHEEL','Emerald Wheelhouse'))
    def test_quantities_never_introduced(self):
        c=Catalog();c.add('STRINGS.NAMES.ITEM','Berry','열매 5개');c.finish()
        self.assertIsNone(c.lookup('STRINGS.NAMES.ITEM','Berry'))
    def test_prefetch_excludes_templates_and_duplicates(self):
        cache=BatchCache()
        with patch('fast_path.run_route',return_value=['안녕!','눈']) as run:
            cache.prefetch(True,'en',['Hello!','Hello!','%s','Snow','Fire 2'])
            run.assert_called_once_with(True,['Hello!','Snow'])
            self.assertEqual(cache.cache[('en','Snow')],'눈')
            cache.prefetch(True,'en',['Snow','Fire','Ash'])
            self.assertEqual(run.call_count,1)
    def test_batch_failure_falls_back(self):
        cache=BatchCache()
        with patch('fast_path.run_route',side_effect=RuntimeError('test')):
            cache.prefetch(True,'zh',['下雨','刮风'])
            self.assertFalse(cache.cache)
            self.assertEqual(cache.failed,1)
