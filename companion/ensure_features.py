"""Ensure optional local OCR packages after updates; keep text translation usable offline."""
import importlib.util,subprocess,sys,json
from pathlib import Path
from runtime_paths import RUNTIME
from translation_rules import config

def merge_missing(current,defaults):
    result=dict(current)
    for key,value in defaults.items():
        if key not in result:result[key]=value
        elif isinstance(result[key],dict)and isinstance(value,dict):result[key]=merge_missing(result[key],value)
    return result

def ensure_defaults(folder=None):
    folder=Path(folder)if folder is not None else Path(__file__).resolve().parent
    allowed={'learning_settings.json','speaker_profiles.json','image_settings.json','image_overrides.json'}
    try:defaults=json.loads((folder/'config_defaults.json').read_text('utf-8-sig'))
    except (OSError,ValueError):return []
    updated=[]
    for name,values in defaults.items():
        if name not in allowed or not isinstance(values,dict):continue
        path=folder/name
        if path.resolve().parent!=folder.resolve():continue
        try:current=json.loads(path.read_text('utf-8-sig'))
        except FileNotFoundError:current={}
        except (OSError,ValueError):continue
        if not isinstance(current,dict):continue
        result=merge_missing(current,values)
        if result!=current:
            from learning_control import write_json
            write_json(path,result);updated.append(name)
    return updated

def ensure():
    ensure_defaults()
    if not config('image_settings.json',{}).get('enabled',True):return True
    missing=[name for name in ('rapidocr','PIL','onnxruntime')if importlib.util.find_spec(name)is None]
    if not missing:
        print('[이미지 번역] 로컬 글자 인식 준비 완료.',flush=True);return True
    print('[이미지 번역] 필요한 로컬 인식 기능을 설치합니다. 첫 실행에는 인터넷이 필요합니다.',flush=True)
    result=subprocess.run([sys.executable,'-m','pip','install','--disable-pip-version-check','--timeout','30','--retries','1','--cache-dir',str(RUNTIME/'pip-cache'),'-r',str(__import__('pathlib').Path(__file__).resolve().parent/'ocr_requirements.txt')],check=False)
    ready=result.returncode==0 and all(importlib.util.find_spec(name)is not None for name in ('rapidocr','PIL','onnxruntime'))
    if not ready:print('[이미지 번역] 설치를 마치지 못했습니다. 일반 문구 번역은 계속하며 setup.bat에서 다시 설치할 수 있습니다.',flush=True)
    return ready
if __name__=='__main__':ensure()
