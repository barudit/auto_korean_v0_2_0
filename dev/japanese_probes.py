"""Authored general-language probes, no persistent training writes."""
from speech_examples import BUNDLE,RUNTIME
from bridge import TranslationService,ArgosBackend
from continual_learning import LearnedDraftBackend
from phrase_learner import PhraseLearner
from pathlib import Path
import time,json,tempfile
samples=['この橋はもう渡れない。','朝までここで待とう。','誰かが私たちを見ている。','木の下に隠れよう！','今はお腹が空いていない。','明日はきっと晴れるよ。','私の斧はどこ？','あと3本足りない。','何かが近づいてくる！','火に近づきすぎないで。','この魚はまだ生きている。','あの音が聞こえるか？','もっと光が必要だ。','やっと家に着いた。','寒くて眠れない。','ここには何もない。']
with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
    model=TranslationService(LearnedDraftBackend(ArgosBackend()),Path(d)/'test.db',{},show_drafts=True,force_korean=True)
    rows=[]
    for line in (BUNDLE/'companion/reviewed_memory.jsonl').open(encoding='utf8'):
        r=json.loads(line)
        if r['source'] not in samples:rows.append((r['context'],r['source'],r['target']))
    model.phrases=PhraseLearner(rows)
    out=[]
    for source in samples:
        ctx='DIALOGUE.WILLOW.TEST'
        model.lookup(source,ctx,True);model.work.join();res=model.lookup(source,ctx,True)
        out.append([source,res.get('text'),res.get('needs_review',False)])
        print(source,res.get('text'))
    model.close()
    (RUNTIME/'japanese-probes-035.json').write_text(json.dumps(out,ensure_ascii=False),'utf8')
