"""Read-only local mod-asset OCR. No desktop capture, input injection or external OCR."""
from pathlib import Path
import hashlib,json,queue,re,struct,threading,time
from xml.etree import ElementTree as ET
from runtime_paths import PROJECT,RUNTIME
from translation_rules import config

def roots():
    defaults=["D:/Steam/steamapps/workshop/content/322330","D:/Steam/steamapps/common/Don't Starve Together/mods",str(PROJECT/'Testing Tool/graphical_autoko_test/mods')]
    return [Path(p).resolve()for p in config('image_settings.json',{}).get('asset_roots',defaults)]

def resolve_atlas(value):
    if not isinstance(value,str)or len(value)>1024 or '\x00'in value:raise ValueError('Invalid atlas')
    s=value.replace('\\','/');p=Path(s)
    if p.is_absolute():candidates=[p]
    else:
        m=re.fullmatch(r'(?:\.\./)*mods/([^/]+)/(.+\.xml)',s)
        if not m:raise ValueError('Not a local mod atlas')
        name,rel=m.groups()
        if any(part in ('.','..')for part in Path(rel).parts):raise ValueError('Invalid atlas path')
        names=[name,name.removeprefix('workshop-')]
        candidates=[root/n/rel for root in roots()for n in names]
    for candidate in candidates:
        candidate=candidate.resolve()
        if any(candidate.is_relative_to(root)for root in roots())and candidate.suffix.lower()=='.xml'and candidate.is_file():return candidate
    raise ValueError('Atlas outside installed mod roots')

def decode_tex(data):
    from PIL import Image
    if len(data)<18 or data[:4]!=b'KTEX':raise ValueError('Not KTEX')
    header=struct.unpack_from('<I',data,4)[0];fmt=(header>>4)&31;mips=(header>>13)&31
    if not 1<=mips<=16:raise ValueError('Invalid mip count')
    width,height,pitch,size=struct.unpack_from('<HHHI',data,8);offset=8+10*mips
    if not 1<=width<=4096 or not 1<=height<=4096 or width*height>16_777_216:raise ValueError('Texture too large')
    if offset+size>len(data):raise ValueError('Truncated texture')
    raw=data[offset:offset+size]
    if fmt in (0,1,2):
        codec={0:(1,'DXT1'),1:(2,'DXT3'),2:(3,'DXT5')}[fmt]
        expected=((width+3)//4)*((height+3)//4)*(8 if fmt==0 else 16)
        if size!=expected:raise ValueError('Unexpected compressed texture length')
        image=Image.frombytes('RGBA',(width,height),raw,'bcn',codec)
    elif fmt in (4,5):
        mode='RGBA'if fmt==4 else'RGB';channels=len(mode)
        if pitch<width*channels or size<pitch*height:raise ValueError('Invalid pixel rows')
        image=Image.frombytes(mode,(width,height),raw,'raw',mode,pitch).convert('RGBA')
    else:raise ValueError('Unsupported texture compression')
    return image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)

def load_element(atlas,texture):
    if not isinstance(texture,str)or len(texture)>256:raise ValueError('Invalid texture name')
    if atlas.stat().st_size>1_000_000:raise ValueError('Oversized atlas')
    raw=atlas.read_bytes()
    if b'<!DOCTYPE'in raw.upper():raise ValueError('Unsupported XML declaration')
    doc=ET.fromstring(raw);entry=next((e for e in doc.findall('.//Element')if e.get('name')==texture),None);spec=doc.find('.//Texture')
    if entry is None or spec is None:raise ValueError('Texture element not found')
    filename=spec.get('filename','')
    if not filename or Path(filename).name!=filename:raise ValueError('Invalid texture filename')
    path=(atlas.parent/filename).resolve()
    if not path.is_relative_to(atlas.parent)or path.stat().st_size>64_000_000:raise ValueError('Invalid texture file')
    data=path.read_bytes();image=decode_tex(data);w,h=image.size
    uv=[float(entry.get(k,''))for k in ('u1','v1','u2','v2')]
    if any(not 0<=v<=1 for v in uv)or uv[0]>=uv[2]or uv[1]>=uv[3]:raise ValueError('Invalid atlas UV')
    box=(round(uv[0]*w),round((1-uv[3])*h),round(uv[2]*w),round((1-uv[1])*h))
    crop=image.crop(box)
    digest=hashlib.sha256(raw+data+texture.encode()).hexdigest()
    return crop,digest

def read_lines(engine,image,threshold):
    """One extra dark pass on empty transparent assets, normalized to original coordinates."""
    from PIL import Image
    scale=min(3,1440/max(image.size),max(1,960/max(image.size)))
    colors=[(245,240,220,255)]
    if 'A' in image.getbands() and image.getchannel('A').getextrema()[0]<180:
        colors.append((22,22,24,255))
    for index,color in enumerate(colors):
        canvas=Image.new('RGBA',image.size,color)
        canvas.alpha_composite(image.convert('RGBA'))
        size=(max(1,round(image.width*scale)),max(1,round(image.height*scale)))
        output=engine(canvas.convert('RGB').resize(size))
        lines=[]
        if output.txts is None:continue
        for box,text,score in zip(output.boxes,output.txts,output.scores):
            if float(score)<threshold or not re.search('[A-Za-z\u3400-\u9fff\u3040-\u30ff]',text) or re.search('[가-힣]',text):continue
            xs=[float(pt[0])*image.width/size[0] for pt in box]
            ys=[float(pt[1])*image.height/size[1] for pt in box]
            x,y=max(0,min(xs)),max(0,min(ys))
            w,h=min(image.width,max(xs))-x,min(image.height,max(ys))-y
            if w<=0 or h<=0:continue
            lines.append(dict(index=len(lines),text=text,confidence=float(score),x=x,y=y,w=w,h=h))
            if len(lines)>=64:break
        if lines:return lines,index
    return [],len(colors)-1

class ImageTranslator:
    def __init__(self,service):
        self.service=service;self.folder=RUNTIME/'image_ocr';self.folder.mkdir(parents=True,exist_ok=True)
        self.lock=threading.RLock();self.pending=set();self.cache={};self.queue=queue.Queue(maxsize=128);self.engine=None
        self.stats={'requested':0,'cache_hits':0,'contrast_retries':0,'empty_assets':0,'recognized_assets':0,'recognized_lines':0,'errors':0}
        self.index={};self.closed=False
        try:self.cache=json.loads((self.folder/'cache.json').read_text('utf-8'))
        except (OSError,ValueError):pass
        self.thread=threading.Thread(target=self.run,name='local-asset-ocr',daemon=True);self.thread.start()
    def _key(self,atlas,texture):
        p=resolve_atlas(atlas);stamp=('contrast-v2',config('image_settings.json',{}).get('min_confidence',.8),p.stat().st_mtime_ns,p.stat().st_size)
        # Include the sibling texture mtime so updates invalidate OCR even if XML is unchanged.
        stamp+=tuple((x.stat().st_mtime_ns,x.stat().st_size)for x in p.parent.glob('*.tex'))
        return p,hashlib.sha256((str(p)+'\0'+texture+str(stamp)).encode()).hexdigest()
    def lookup(self,atlas,texture):
        if config('image_settings.json',{}).get('enabled',True)is not True:return {'state':'disabled'}
        try:p,key=self._key(atlas,texture)
        except (ValueError,OSError):return {'state':'skip'}
        with self.lock:
            self.stats['requested']+=1;record=self.cache.get(key)
            if record is None:
                if key not in self.pending and not self.closed:
                    try:self.queue.put_nowait((key,p,texture));self.pending.add(key)
                    except queue.Full:return {'state':'pending'}
                return {'state':'pending'}
        with self.lock:self.stats['cache_hits']+=1
        if record.get('state')=='error':return {'state':'unavailable','reason':record.get('reason')}
        lines=[];waiting=False
        reviewed=config('image_overrides.json',{}).get(record['digest'],{})
        source_lines=reviewed.get('lines',record['lines'])
        for row in source_lines:
            text=row['text'];ctx='CUSTOM_UI.IMAGE_OCR.'+record['digest'][:24]+'.'+str(row['index'])
            result=self.service.lookup(text,ctx,True)
            if result.get('state')!='ready' or result.get('temporary'):waiting=True;continue
            if result.get('refresh_pending'):waiting=True
            if not re.search('[가-힣]',result.get('text','')):continue
            lines.append(dict(row,target=result['text'],reviewed=result.get('reviewed',False)))
        return {'state':'pending'if waiting else'ready','width':record['width'],'height':record['height'],'lines':lines,'digest':record['digest']}
    def run(self):
        while True:
            item=self.queue.get()
            if item is None:self.queue.task_done();break
            key,p,texture=item
            try:
                image,digest=load_element(p,texture)
                if self.engine is None:
                    from rapidocr import RapidOCR
                    self.engine=RapidOCR(params={'Global.log_level':'warning','EngineConfig.onnxruntime.intra_op_num_threads':2,'EngineConfig.onnxruntime.inter_op_num_threads':1})
                lines,retried=read_lines(self.engine,image,float(config('image_settings.json',{}).get('min_confidence',.8)))
                with self.lock:
                    self.stats['contrast_retries']+=retried
                    self.stats['empty_assets']+=int(not lines)
                record={'state':'ready','width':image.width,'height':image.height,'digest':digest,'lines':lines}
                with self.lock:self.stats['recognized_assets']+=1;self.stats['recognized_lines']+=len(lines)
            except Exception as exc:
                record={'state':'error','reason':type(exc).__name__}
                with self.lock:self.stats['errors']+=1
                print('[이미지 번역] '+type(exc).__name__+': 인식할 수 없는 애셋은 원본 표시를 유지합니다.',flush=True)
            with self.lock:
                self.cache[key]=record;self.pending.discard(key)
                if len(self.cache)>2048:self.cache.pop(next(iter(self.cache)))
                try:
                    from learning_control import write_json
                    write_json(self.folder/'cache.json',self.cache)
                except OSError:print('[이미지 번역] 캐시 저장을 다시 시도할 때까지 메모리 결과를 사용합니다.',flush=True)
            self.queue.task_done()
    def health(self):
        with self.lock:return dict(self.stats,reviewed_asset_fallbacks=len(config('image_overrides.json',{})),pending=len(self.pending),enabled=config('image_settings.json',{}).get('enabled',True))
    def close(self):
        self.closed=True
        try:self.queue.put_nowait(None)
        except queue.Full:return
        self.thread.join(timeout=3)
