from pathlib import Path
import sys,tempfile,sqlite3,time,torch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME,STORE
from translation_memory import Memory
from bilingual_score import train_ranker,load,filter_pseudo
import json
from versioning import VERSION
torch.set_num_threads(2)
with tempfile.TemporaryDirectory(dir=RUNTIME/'temp') as d:
    path=Path(d)
    source=sqlite3.connect((STORE/'cache_reviewed.sqlite3').as_uri()+'?mode=ro',uri=True)
    memory=Memory(path/'trial.db')
    source.backup(memory.db)
    source.close()
    try:
        start=time.monotonic()
        info=train_ranker(memory,path,lambda:time.monotonic()-start>135)
        print(info,flush=True)
        if not info['accepted']:raise ValueError('Rejected filter')
        examples=json.loads((RUNTIME/'learning/pseudo_dataset.json').read_text('utf8'))['examples']
        info['examples']=len(examples)
        info['kept']=len(filter_pseudo(path,examples,info))
        info['seconds']=round(time.monotonic()-start,2)
        model=load(path/'dialogue-score.pt')
        stamp=(path/'dialogue-score.pt').stat().st_mtime_ns
        assert train_ranker(memory,path,lambda:False)['dataset']==info['dataset']
        assert stamp==(path/'dialogue-score.pt').stat().st_mtime_ns
        info['unchanged_skip']=True
        (RUNTIME/('scorer-'+VERSION+'.json')).write_text(json.dumps(info,indent=2),'utf8')
    finally:memory.close()
