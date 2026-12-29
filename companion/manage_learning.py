"""Local controls: automatic training, status, rollback and cooperative stop."""
from runtime_paths import STORE
import argparse,json
from continual_learning import maybe_start,status
from learning_control import LEARNING,rollback,resume
from translation_memory import Memory

def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=['status','train','rollback','resume','stop','review']);a=p.parse_args()
    if a.action=='status':result=status()
    elif a.action=='train':result=maybe_start(force=True)
    elif a.action=='rollback':result=rollback()
    elif a.action=='resume':result=resume()
    elif a.action=='stop':
        LEARNING.mkdir(parents=True,exist_ok=True);(LEARNING/'stop.request').write_text('user requested stop',encoding='utf-8');result={'stop_requested':True,'checkpoint_will_be_saved':True}
    else:
        m=Memory(STORE/'cache_reviewed.sqlite3')
        try:result=m.export(STORE/'exports')
        finally:m.close()
        result['review_file']=str(STORE/'exports/review_queue.jsonl')
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
