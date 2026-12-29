"""Learn compound names from distinct reviewed name pairs, without neural inference."""
import re
from collections import defaultdict,Counter
from display_pipeline import display_valid
from translation_rules import validate_terms

WORD=re.compile(r"[a-z一-鿿ぁ-ヿー][a-z一-鿿ぁ-ヿー' ]{0,47}")
KO=re.compile('[가-힣]+(?: [가-힣]+){0,6}')
STOP=set('a an the my your his her their our its in to from of on for by and with is no not'.split())

def key(s):
    return ' '.join(s.casefold().replace('’',"'").split())

def splits(s):
    if s.isascii():
        for i,ch in enumerate(s):
            if ch==' ' and s[:i] not in STOP and s[i+1:] not in STOP:
                yield s[:i],s[i+1:]
    elif ' ' not in s:
        for i in range(1,len(s)):
            if s[i] not in '的の' and i<=15 and len(s)-i<=15:
                yield s[:i],s[i:]

class CompoundNames:
    def __init__(self,pairs):
        unique={}
        for src,tgt in pairs:
            s=key(src)
            if not WORD.fullmatch(s):continue
            if unique.setdefault(s,tgt)!=tgt:unique[s]=''
        self.known=unique
        counts=[defaultdict(Counter),defaultdict(Counter)]
        for s,t in unique.items():
            if not KO.fullmatch(t) or ' ' not in t:continue
            first,last=t.split()[0],t.split()[-1]
            for left,right in splits(s):
                if s.isascii():
                    if ' ' not in left and len(s.split())==len(t.split()):counts[0][left][first]+=1
                    if ' ' not in right and len(s.split())==len(t.split()):counts[1][right][last]+=1
                else:
                    if unique.get(right)==t.partition(' ')[2]:counts[0][left][first]+=1
                    if unique.get(left)==t.rpartition(' ')[0]:counts[1][right][last]+=1
        self.edges=[]
        for side in counts:
            edge={}
            for part,c in side.items():
                best,n=c.most_common(1)[0]
                if n>=3 and n>=.90*sum(c.values()) and part not in STOP:
                    if part in unique and unique[part]!=best:continue
                    edge[part]=best
            self.edges.append(edge)

        # CJK compounds can prepend a multiword modifier even without a space.
        # Require several independently translated heads and agreement on the entire prefix.
        evidence=defaultdict(Counter)
        for s,t in unique.items():
            if s.isascii() or not KO.fullmatch(t):continue
            for l,r in splits(s):
                noun=unique.get(r)
                if noun and t.endswith(' '+noun):
                    evidence[l][t[:-len(noun)-1]]+=1
        for l,c in evidence.items():
            value,n=c.most_common(1)[0]
            if n>=3 and n>=.90*sum(c.values()) and unique.get(l,value)==value:
                self.edges[0][l]=value
            elif len(c)>1:self.edges[0].pop(l,None)
        # Match repeated bilingual boundaries in families where the base item
        # does not exist alone. Both sides must vary immediately at the cut.
        neighbors=defaultdict(list)
        for s,t in unique.items():
            if s.isascii() or not KO.fullmatch(t) or ' ' not in t:continue
            for l,r in splits(s):
                if len(l)>=2 and len(r)>=2:
                    neighbors[l].append((r,t))
        for l,items in neighbors.items():
            if l in evidence or l in unique or len(items)<4 or len({r[0] for r,t in items})<3:continue
            counts=Counter(t.split()[0] for r,t in items)
            first,n=counts.most_common(1)[0]
            if n==len(items) and len({t.split()[1] for r,t in items})>=3:
                self.edges[0][l]=first
        # Remove an independently learned prefix to learn the complete remaining noun.
        # Keep every Korean token, including multi-word translations.
        tails=defaultdict(Counter)
        for s,t in unique.items():
            if not KO.fullmatch(t):continue
            for l,r in splits(s):
                a=self.edges[0].get(l)
                if a and t.startswith(a+' '):tails[r][t[len(a)+1:]]+=1
        for r,c in tails.items():
            if len(c)==1 and sum(c.values())>=2 and r not in unique:
                self.edges[1][r]=next(iter(c))
            elif len(c)>1:self.edges[1].pop(r,None)

        # A standalone noun can have a different meaning in compounds.
        # Only infer a new head if several distinct modifiers agree on its boundary.
        heads=defaultdict(list)
        for s,t in unique.items():
            if s.isascii() or not KO.fullmatch(t) or ' ' not in t:continue
            for l,r in splits(s):
                if len(r)>=2:
                    heads[r].append((l.rstrip('の的'),t))
        for r,items in heads.items():
            if len(items)<3 or len({l[-1:] for l,t in items})<3:continue
            endings=Counter(t.split()[-1] for l,t in items)
            last,n=endings.most_common(1)[0]
            if len({t.split()[-2] for l,t in items})<3:continue
            if r in unique:
                if not any(t.endswith(' '+unique[r]) for l,t in items):
                    self.known[r]=''
            elif n==len(items) and r not in tails:
                self.edges[1][r]=last

    def predict(self,ctx,src):
        if not ctx.startswith(('STRINGS.NAMES.','STRINGS.SKIN_NAMES.')):return
        s=key(src)
        if s in self.known or not WORD.fullmatch(s):return
        candidates=set()
        for l,r in splits(s):
            a=self.edges[0].get(l)
            b=self.known.get(r,self.edges[1].get(r))
            if not a:continue
            if not b or not KO.fullmatch(b) or a==b.split()[0]:continue
            candidates.add(a+' '+b)
        if len(candidates)!=1:return
        out=candidates.pop()
        if not display_valid(src,out):return
        try:validate_terms(src,out,ctx)
        except ValueError:return
        return out
