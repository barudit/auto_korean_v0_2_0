"""Deterministic, weighted example stream resumable across bounded CPU jobs."""
import bisect,hashlib,itertools,math,random

class TrainingStream:
    def __init__(self,rows,weights,prior):
        if not rows or len(rows)!=len(weights) or any(w<=0 or not math.isfinite(w) for w in weights):
            raise ValueError('Invalid training weights')
        digest=hashlib.sha256(b'systematic-1')
        for row,w in zip(rows,weights):
            digest.update(repr((row['context'],row['source'],row['target'],w)).encode())
        self.key=digest.hexdigest()
        self.rows=rows
        self.weights=weights
        self.position=int(prior.get('sample_position',0)) if prior.get('stream_key')==self.key else 0
        self.start=self.position
        self.epoch=None
        self.seen=set()

    def _schedule(self,epoch):
        rng=random.Random(self.key+':'+str(epoch))
        # Randomize row order before systematic sampling so low-weight labels
        # in a contiguous block do not always occupy the same strata.
        order=list(range(len(self.rows)))
        rng.shuffle(order)
        cumulative=list(itertools.accumulate(self.weights[i] for i in order))
        stride=cumulative[-1]/len(order)
        phase=rng.random()
        self.indices=[order[min(len(order)-1,bisect.bisect_right(cumulative,(i+phase)*stride))] for i in range(len(order))]
        rng.shuffle(self.indices)
        self.epoch=epoch

    def take(self,n):
        batch=[]
        while len(batch)<n:
            epoch,index=divmod(self.position,len(self.rows))
            if epoch!=self.epoch:self._schedule(epoch)
            ids=self.indices[index:index+n-len(batch)]
            batch.extend(self.rows[i] for i in ids)
            self.seen.update(ids)
            self.position+=len(ids)
        return batch

    def metadata(self):
        return dict(stream_key=self.key,sample_position=self.position,sample_start=self.start,
                    distinct_rows_this_job=len(self.seen),stream_size=len(self.rows))

class MixedStream:
    """A changing teacher pool must not restart the reviewed permutation."""
    def __init__(self,rows,weights,prior):
        if len(rows)!=len(weights):raise ValueError('Missing training weights')
        gold=[];silver=[];gw=[];sw=[]
        for r,w in zip(rows,weights):
            if r.get('pseudo_label'):
                silver.append(r);sw.append(w)
            else:
                gold.append(r);gw.append(w)
        self.reviewed=TrainingStream(gold,gw,prior.get('reviewed_stream',{}))
        same=prior.get('reviewed_stream',{}).get('stream_key')==self.reviewed.key
        saved=prior.get('teacher_stream',{}) if same else {}
        self.teacher=TrainingStream(silver,sw,saved)
        self.changed=same and saved.get('stream_key')!=self.teacher.key
        self.ratio=math.fsum(sw)/(math.fsum(gw)+math.fsum(sw))
        self.start=self.position=int(prior['sample_position']) if same else 0
        self.credit=float(prior.get('teacher_credit',0)) if same else 0.
        if not 0<=self.credit<1:raise ValueError('Invalid teacher credit')
    def take(self,n):
        mask=[]
        for _ in range(n):
            self.credit+=self.ratio
            mask.append(self.credit>=1)
            if mask[-1]:self.credit-=1
        count=sum(mask)
        reviewed=iter(self.reviewed.take(n-count))
        teacher=iter(self.teacher.take(count))
        self.position+=n
        return [next(teacher if use_teacher else reviewed) for use_teacher in mask]
    def metadata(self):
        return dict(reviewed_stream=self.reviewed.metadata(),teacher_stream=self.teacher.metadata(),
                    sample_position=self.position,sample_start=self.start,teacher_credit=self.credit,
                    teacher_pool_changed=self.changed,teacher_ratio=self.ratio,
                    stream_size=len(self.reviewed.rows)+len(self.teacher.rows),
                    distinct_rows_this_job=len(self.reviewed.seen)+len(self.teacher.seen))

def restore_optimizer(opt,saved,model):
    """Preserve Adam moments for old token IDs, zero-initialize appended IDs."""
    import torch
    opt.load_state_dict(saved)
    growing={'source_embedding.weight','target_embedding.weight','output.weight','output.bias'}
    expanded=0
    for name,param in model.named_parameters():
        state=opt.state.get(param,{})
        for key in ('exp_avg','exp_avg_sq','max_exp_avg_sq'):
            val=state.get(key)
            if val is None or val.shape==param.shape:continue
            if name not in growing or val.shape[1:]!=param.shape[1:] or val.size(0)>=param.size(0):
                raise ValueError('Unexpected optimizer shape for '+name)
            buf=torch.zeros_like(param)
            buf[:val.size(0)].copy_(val)
            state[key]=buf
            expanded+=1
    return expanded
