from pathlib import Path
import sys,json,re,collections
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from meaning_guard import warning
from runtime_paths import RUNTIME,BUNDLE
from versioning import VERSION
stats=collections.Counter()
seen=set()
for line in (BUNDLE/'companion/reviewed_memory.jsonl').open(encoding='utf8'):
    r=json.loads(line)
    s,t=r['source'],r['target']
    if (s,t) in seen:continue
    seen.add((s,t))
    flag=warning(s,t)
    stats['pairs']+=1
    if flag:
        stats[flag]+=1
        if stats[flag]<=5:print(s[:80],t[:80])
    if re.search(r'\d',s) and len(re.findall('증가|감소',t))==1:
        stats['mutations']+=1
        bad=t.replace('증가','감소') if '증가' in t else t.replace('감소','증가')
        if not flag and warning(s,bad):stats['detected']+=1
        elif stats['mutations']-stats['detected']<=6:print('miss',s[:72],bad[:65])
print(stats)
(RUNTIME/('meaning-'+VERSION+'.json')).write_text(json.dumps(stats,ensure_ascii=False,indent=2),'utf8')
