import json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME
from translation_memory import Memory,validate_pair
from bridge import TranslationService

class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=RUNTIME/'temp')
        self.path=Path(self.temp.name)/'cache.sqlite3'
        self.calls=[]
        self.service=TranslationService(lambda lang,text:self.calls.append((lang,text)) or '수정 등불',self.path,{})
    def tearDown(self):
        self.service.close();self.temp.cleanup()
    def test_context_and_source_guard(self):
        m=self.service.memory
        m.put('STRINGS.CHARACTERS.A.DESCRIBE.LAMP','Crystal Lantern','수정 등불','en','approved','reviewed original')
        m.put('STRINGS.CHARACTERS.B.DESCRIBE.LAMP','Crystal Lantern','반짝이는 등불이군.','en','approved','reviewed B voice')
        self.assertEqual(self.service.lookup('Crystal Lantern','STRINGS.CHARACTERS.A.DESCRIBE.LAMP')['text'],'수정 등불')
        self.assertEqual(self.service.lookup('Crystal Lantern','STRINGS.CHARACTERS.B.DESCRIBE.LAMP')['text'],'반짝이는 등불이군.')
        self.assertEqual(self.calls,[])
        self.assertEqual(self.service.lookup('Changed Lantern','STRINGS.CHARACTERS.A.DESCRIBE.LAMP')['state'],'pending')
        self.service.work.join()
        self.assertEqual(self.service.lookup('Changed Lantern','STRINGS.CHARACTERS.A.DESCRIBE.LAMP')['state'],'review')
    def test_drafts_not_live_and_dedup(self):
        for _ in range(4):self.service.lookup('Crystal Lantern','context A')
        self.service.work.join()
        self.assertEqual(self.service.lookup('Crystal Lantern','context A'),{'state':'review'})
        self.assertEqual(self.service.lookup('Crystal Lantern','context B'),{'state':'review'})
        self.assertEqual(len(self.calls),1)
        self.service.memory.put('context A','Crystal Lantern','검수한 등불','en','approved','reviewed')
        self.assertEqual(self.service.lookup('Crystal Lantern','context A')['text'],'검수한 등불')
        self.assertEqual(self.service.lookup('Crystal Lantern','context B')['state'],'review')
    def test_training_approved_only(self):
        m=self.service.memory
        m.put('A','Lamp','등불','en','approved','reviewed')
        m.put('B','Light','빛','en')
        out=Path(self.temp.name)/'exports'
        self.assertEqual(m.export(out),{'approved':1,'draft':1})
        rows=[json.loads(x) for x in (out/'training.jsonl').read_text('utf-8').splitlines()]
        self.assertEqual([r['source'] for r in rows],['Lamp'])
        m.put('A','Lamp','미검수 등불','en')
        self.assertEqual(m.get('A','Lamp')['target'],'등불')
    def test_formats_and_numbers(self):
        validate_pair('Gain %s in 10 seconds.','10초 동안 %s 획득.')
        for source,target in [('Gain %s','%d 획득'),('Gain 10','20 획득'),('Hello','영문\x01')]:
            with self.assertRaises(ValueError):validate_pair(source,target)
    def test_equivalent_decimal_format_is_not_a_changed_effect(self):
        validate_pair('Damage 0.1%, total 1.0%.','피해 0.1%, 합계 1%.')
        with self.assertRaises(ValueError):validate_pair('Damage 0.1%, total 1.0%.','피해 0.1%, 합계 10%.')

    def test_rejected_model_attempt_not_retried(self):
        from unittest.mock import patch
        import workflow
        folder=Path(self.temp.name)/'rejected';folder.mkdir()
        f=folder/'input.jsonl'
        f.write_text(json.dumps({'context':'A','source':'Gain 10','lang':'en'})+'\n',encoding='utf-8')
        calls=[]
        with patch.object(workflow,'STORE',folder),patch('bridge.ArgosBackend',return_value=lambda l,t:calls.append(t) or '20 획득'):
            for _ in range(2):
                with patch.object(sys,'argv',['workflow','draft',str(f)]):workflow.main()
        self.assertEqual(len(calls),1)
        m=Memory(folder/'cache_reviewed.sqlite3');self.assertIsNone(m.get('A','Gain 10'));self.assertTrue(m.get_hold('A','Gain 10'));m.close()

    def test_existing_korean_preserved(self):
        self.assertEqual(self.service.lookup('기존 한글','A'),{'state':'skip'})
        self.assertEqual(self.calls,[])
    def test_workflow_dedup_and_seed_preserves_approval(self):
        from unittest.mock import patch
        import workflow
        folder=Path(self.temp.name)/'workflow';folder.mkdir()
        candidates=folder/'input.jsonl'
        rows=[{'context':c,'source':'Crystal Lantern','lang':'en'} for c in ('A','B')]
        candidates.write_text(''.join(json.dumps(r)+'\n' for r in rows),encoding='utf-8')
        calls=[]
        with patch.object(workflow,'STORE',folder),patch('bridge.ArgosBackend',return_value=lambda l,t:calls.append(t) or '수정 등불'):
            for _ in range(2):
                with patch.object(sys,'argv',['workflow','draft',str(candidates)]):workflow.main()
        self.assertEqual(len(calls),1)
        m=Memory(folder/'cache_reviewed.sqlite3');m.put('A','Crystal Lantern','나만의 검수 번역','en','approved','later correction');m.close()
        candidates.write_text(json.dumps({'context':'A','source':'Crystal Lantern','target':'오래된 번역','lang':'en','provenance':'shipped seed'},ensure_ascii=False)+'\n',encoding='utf-8')
        with patch.object(workflow,'STORE',folder),patch.object(sys,'argv',['workflow','seed',str(candidates)]):workflow.main()
        m=Memory(folder/'cache_reviewed.sqlite3')
        self.assertEqual(m.get('A','Crystal Lantern')['target'],'나만의 검수 번역')
        m.close()
if __name__=='__main__':unittest.main()
