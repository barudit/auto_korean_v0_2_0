"""Stop only the loopback Auto Korean service, never game or unrelated processes."""
import argparse,json,time,urllib.request,urllib.error
URL='http://127.0.0.1:18746'

def health():
    try:
        with urllib.request.urlopen(URL+'/health',timeout=2)as response:result=json.load(response)
        if result.get('name')=='dst_auto_korean'and result.get('protocol')==2:return result
    except (OSError,ValueError):pass
    return None

def stop(background_only=False):
    current=health()
    if not current:return False
    if background_only and current.get('mode')!='background':return False
    request=urllib.request.Request(URL+'/v1/control/stop',json.dumps({'action':'stop'}).encode(),{'Content-Type':'application/json'})
    with urllib.request.urlopen(request,timeout=5)as response:
        if json.load(response).get('status')!='stopping':raise RuntimeError('Unexpected stop response')
    deadline=time.monotonic()+8
    while time.monotonic()<deadline:
        if health()is None:return True
        time.sleep(.2)
    raise RuntimeError('번역 프로그램이 종료 중입니다. 잠시 후 다시 실행하세요.')

def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=['stop','stop-background']);args=p.parse_args()
    try:
        stopped=stop(args.action=='stop-background')
        if stopped:print('[번역 프로그램] 기존 실행을 종료했습니다.',flush=True)
        elif args.action=='stop':print('[번역 프로그램] 실행 중인 프로그램이 없습니다.',flush=True)
    except Exception as e:print('[번역 프로그램] '+str(e),flush=True);return 1
    return 0
if __name__=='__main__':raise SystemExit(main())
