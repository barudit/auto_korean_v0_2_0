"""Evaluate combined surface realization and candidate selection against initial drafts."""
from speech_examples import split,path,RUNTIME
from phrase_learner import PhraseLearner
from local_model import chrf
from refinement import penalty,choose
from alignment import select
from display_pipeline import display_valid
import sys,json,time
start=time.perf_counter()
train,_=split(0)
model=PhraseLearner(train)
print('seconds',time.perf_counter()-start)
for i in map(int,sys.argv[1:]):
    rows=json.loads(path(i).read_text('utf8'))
    out=[]
    for ctx,s,t,l,b,alts in rows:
        base=choose(s,ctx,b,[b]+alts) if penalty(s,b,ctx)>10 else b
        target=select(model.alignment,model.voice,ctx,s,base,alts)
        y=model.voice.polish(ctx,s,target)
        out.append([s,t,b,base,y,round(chrf(b,t),2),round(chrf(base,t),2),round(chrf(y,t),2),
            bool(display_valid(s,base) and not display_valid(s,y))])
    report=dict(n=len(rows),changed=sum(r[3]!=r[4] for r in out),improved=sum(r[7]>r[6] for r in out),worse=sum(r[7]<r[6] for r in out),
      invalid=sum(r[-1] for r in out),mean=[sum(r[k] for r in out)/len(rows) for k in [5,6,7]])
    print(i,report,flush=True)
    (RUNTIME/('voice-combined-'+str(i)+'.json')).write_text(json.dumps(dict(report,rows=out),ensure_ascii=False,indent=2),'utf8')
