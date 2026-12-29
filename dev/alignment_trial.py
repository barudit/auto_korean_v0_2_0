from speech_examples import split,path,RUNTIME
from voice import Voice
from alignment import Alignment
from local_model import chrf
from refinement import penalty
import sys,json,time
start=time.perf_counter()
train,_=split(0)
voice=Voice(train)
align=Alignment(train)
print('time',time.perf_counter()-start,len(align.weights))
for i in map(int,sys.argv[1:]):
    diff=[]
    for ctx,s,t,l,b,alts in json.loads(path(i).read_text('utf8')):
        from alignment import select
        y=select(align,voice,ctx,s,b,alts)
        if y==b:continue
        diff.append([s,b,y,round(chrf(b,t),2),round(chrf(y,t),2)])
    print(i,len(diff),sum(r[-1]>r[-2] for r in diff),sum(r[-1]<r[-2] for r in diff),sum(r[-1]-r[-2] for r in diff)/150)
    if i==0:
        for r in diff[:7]:print(r[:3])
