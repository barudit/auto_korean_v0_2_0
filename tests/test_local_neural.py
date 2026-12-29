import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME
try:
    import torch
    from local_model import Vocabulary,Translator,collate,load_checkpoint,save_checkpoint,chrf
    HAVE_TORCH=True
except ImportError:HAVE_TORCH=False

@unittest.skipUnless(HAVE_TORCH,'Run neural tests with the installed Python 3.11 model environment')
class NeuralTests(unittest.TestCase):
    def setUp(self):
        torch.set_num_threads(2);torch.manual_seed(7)
        self.temp=tempfile.TemporaryDirectory(dir=RUNTIME/'temp');self.path=Path(self.temp.name)
        self.rows=[{'source':'Alpha','target':'알파','context':'UI'},{'source':'Beta','target':'베타','context':'UI'}]
    def tearDown(self):self.temp.cleanup()
    def test_optimizer_appended_tokens(self):
        from training_stream import restore_optimizer
        model=Translator(25,embedding=8,hidden=12)
        opt=torch.optim.AdamW(model.parameters())
        for p in model.parameters():p.grad=torch.ones_like(p)
        opt.step()
        larger=Translator(29,embedding=8,hidden=12)
        resumed=torch.optim.AdamW(larger.parameters())
        self.assertEqual(restore_optimizer(resumed,opt.state_dict(),larger),8)
        state=resumed.state[larger.output.weight]
        self.assertTrue(torch.equal(state['exp_avg'][:25],opt.state[model.output.weight]['exp_avg']))
        self.assertEqual(state['exp_avg'][25:].abs().sum().item(),0)
        for p in larger.parameters():p.grad=torch.ones_like(p)
        resumed.step()
        self.assertEqual(state['step'].item(),2)
        self.assertTrue(torch.isfinite(larger.output.weight).all())
    def test_actual_optimization_changes_weights_and_reduces_loss(self):
        vocab=Vocabulary.build(self.rows);model=Translator(len(vocab.tokens),embedding=16,hidden=24)
        src,lengths,tgt=collate(self.rows,vocab);opt=torch.optim.Adam(model.parameters(),lr=.02)
        before=model.output.weight.detach().clone();first=None
        for i in range(25):
            logits=model(src,lengths,tgt[:,:-1]);loss=torch.nn.functional.cross_entropy(logits.reshape(-1,len(vocab.tokens)),tgt[:,1:].reshape(-1),ignore_index=0)
            if first is None:first=float(loss.detach())
            opt.zero_grad();loss.backward();opt.step()
        self.assertLess(float(loss.detach()),first*.6);self.assertFalse(torch.equal(before,model.output.weight))
    def test_safe_checkpoint_resume_and_vocabulary_growth_preserve_existing_rows(self):
        vocab=Vocabulary.build(self.rows);model=Translator(len(vocab.tokens),embedding=16,hidden=24)
        path=self.path/'candidate.pt';save_checkpoint(path,model,vocab,{'steps':25})
        restored,lex,meta=load_checkpoint(path,self.rows+[{'source':'新字','target':'새 글자','context':'UI'}])
        self.assertEqual(meta['steps'],25);self.assertGreater(len(lex.tokens),len(vocab.tokens))
        self.assertEqual(lex.tokens[:len(vocab.tokens)],vocab.tokens)
        self.assertTrue(torch.equal(restored.source_embedding.weight[:len(vocab.tokens)],model.source_embedding.weight))
    def test_source_group_split_prevents_duplicate_speaker_leakage(self):
        from translation_memory import Memory
        from train_local import approved_dataset
        m=Memory(self.path/'dataset.db')
        try:
            for i in range(200):
                for role in ('VIKKOKO','SHINKU'):
                    m.put('STRINGS.CHARACTERS.'+role+'.DESCRIBE.X'+str(i),'例文 '+str(i),'예문 '+str(i),'zh','approved','test fixture reviewed')
            m.hold('STRINGS.CHARACTERS.VIKKOKO.DESCRIBE.HELD','Held source','보류 예문','en','review needed',force=True)
            m.put('STRINGS.CHARACTERS.VIKKOKO.DESCRIBE.HELD','Held source','보류 예문','en','approved','test fixture reviewed')
            m.hold('STRINGS.CHARACTERS.VIKKOKO.DESCRIBE.HELD','Held source','보류 예문','en','review needed',force=True)
            _,train,val,_,excluded=approved_dataset(m)
            self.assertEqual(excluded['review_hold'],1)
            self.assertNotIn('Held source',{r['source']for r in train+val})
            self.assertTrue(train and val);self.assertFalse({r['source']for r in train}&{r['source']for r in val})
        finally:m.close()
    def test_short_degenerate_output_cannot_win_by_unigram_overlap(self):
        reference='확정 번역을 일관되게 유지합니다.'
        self.assertEqual(chrf(reference,reference),100)
        self.assertLess(chrf('확',reference),chrf('확정 번역을 유지합니다.',reference))
if __name__=='__main__':unittest.main()
