"""GitHub release updater. Stdlib only; program files and user data stay separate."""
from __future__ import annotations
import argparse,contextlib,hashlib,io,json,os,re,shutil,socket,stat,sys,time,urllib.error,urllib.parse,urllib.request,zipfile
from pathlib import Path,PurePosixPath
from runtime_paths import BUNDLE,PROJECT,RUNTIME
from versioning import current_version,version_tuple
MAX_DOWNLOAD=512*1024*1024;MAX_UNPACKED=1024*1024*1024;MAX_FILES=4096
PRESERVE={'companion/update_settings.json','companion/terminology.json','companion/speaker_profiles.json','companion/learning_settings.json','companion/display_settings.json','companion/glossary.json','companion/image_settings.json','companion/image_overrides.json'}
TREES={'companion','dst_auto_korean','tests','dev','installers','.github'}
GITHUB_HOSTS={'github.com','api.github.com','release-assets.githubusercontent.com','objects.githubusercontent.com','github-releases.githubusercontent.com'}
class UpdateError(Exception):pass

def load_json(path,default=None):
    try:return json.loads(Path(path).read_text('utf-8-sig'))
    except (OSError,ValueError):return {}if default is None else default

def atomic_bytes(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.autoupdate.tmp')
    try:tmp.write_bytes(data);os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def atomic_json(path,value):atomic_bytes(path,(json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode())
def digest(data):return hashlib.sha256(data).hexdigest()

def relative_name(value):
    if not isinstance(value,str)or not value:raise UpdateError('Empty package path')
    value=value.replace('\\','/')
    parts=value.split('/')
    if value.startswith('/')or re.search(r'~[0-9]',value)or any(not p or p in ('.','..')or ':'in p or p.endswith((' ','.'))or re.search(r'[\x00-\x1f]',p)for p in parts):raise UpdateError('Unsafe package path')
    if any(p.split('.')[0].upper()in {'CON','PRN','AUX','NUL',*(f'COM{i}'for i in range(1,10)),*(f'LPT{i}'for i in range(1,10))}for p in parts):raise UpdateError('Reserved file name')
    if any(p.casefold()in {'.git','.venv','venv','__pycache__','.codex','.agents'}for p in parts):raise UpdateError('Protected package path')
    if len(parts)>1:
        if parts[0]not in TREES:raise UpdateError('Unexpected package folder')
    elif not(value.endswith(('.bat','.md','.txt'))or value in ('version.json','MANIFEST_SHA256.json','.gitattributes','.gitignore')or re.fullmatch(r'QA_REPORT_[0-9.]+\.json',value)):
        raise UpdateError('Unexpected root file')
    return '/'.join(parts)

def inside(base,relative):
    relative=relative_name(relative);base=Path(base).resolve();target=base.joinpath(*relative.split('/'))
    if not target.resolve().is_relative_to(base):raise UpdateError('Target leaves the selected program folder')
    return target

def repo_name(value):
    value=str(value).strip().removesuffix('.git').rstrip('/')
    if value.startswith('https://github.com/'):value=value[len('https://github.com/'):]
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',value):raise UpdateError('Invalid GitHub repository')
    return value

class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        verify_url(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def verify_url(url):
    u=urllib.parse.urlsplit(url)
    if u.scheme!='https'or u.hostname not in GITHUB_HOSTS or u.username or u.password or u.port not in (None,443):raise UpdateError('Download address is not a GitHub HTTPS address')

class Updater:
    def __init__(self,bundle=BUNDLE,project=PROJECT,runtime=RUNTIME,fetch=None,busy=None):
        self.bundle=Path(bundle).resolve();self.project=Path(project).resolve();self.work=Path(runtime).resolve()/'updater'
        self.work.mkdir(parents=True,exist_ok=True);self.fetcher=fetch;self.busy_probe=busy
    @contextlib.contextmanager
    def lock(self):
        f=(self.work/'update.lock').open('a+b');locked=False
        try:
            if f.tell()==0:f.write(b'0');f.flush()
            f.seek(0)
            if os.name=='nt':
                import msvcrt
                try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1);locked=True
                except OSError:raise UpdateError('Another update check is active')
            else:
                import fcntl
                try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);locked=True
                except OSError:raise UpdateError('Another update check is active')
            yield
        finally:
            if locked:
                f.seek(0)
                if os.name=='nt':
                    import msvcrt;msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
                else:
                    import fcntl;fcntl.flock(f,fcntl.LOCK_UN)
            f.close()
    def fetch(self,url,limit=1024*1024):
        verify_url(url)
        if self.fetcher:return self.fetcher(url,limit)
        req=urllib.request.Request(url,headers={'Accept':'application/vnd.github+json','User-Agent':'DST-Auto-Korean-Updater','X-GitHub-Api-Version':'2026-03-10'})
        opener=urllib.request.build_opener(SafeRedirect())
        deadline=time.monotonic()+120
        with opener.open(req,timeout=8)as response:
            verify_url(response.geturl());chunks=[];total=0
            while True:
                if time.monotonic()>deadline:raise TimeoutError('Download time limit exceeded')
                chunk=response.read(min(1024*1024,limit-total+1))
                if not chunk:break
                total+=len(chunk)
                if total>limit:raise UpdateError('Download exceeds size limit')
                chunks.append(chunk)
        return b''.join(chunks)
    def release(self,repository,local):
        repository=repo_name(repository)
        release=json.loads(self.fetch('https://api.github.com/repos/'+repository+'/releases/latest'))
        if release.get('draft')or release.get('prerelease'):return None
        version=release.get('tag_name','').removeprefix('v');version_tuple(version)
        if version_tuple(version)<=version_tuple(local):return None
        assets={a.get('name'):a for a in release.get('assets',[])if a.get('state')=='uploaded'}
        def asset_url(name):
            a=assets.get(name)
            if not a:raise UpdateError('Required release asset missing: '+name)
            url=a.get('browser_download_url','');verify_url(url)
            if not url.startswith('https://github.com/'+repository+'/releases/download/'):raise UpdateError('Asset belongs to a different repository')
            return url
        metadata=json.loads(self.fetch(asset_url('update.json'),64*1024))
        if metadata.get('schema')!=1 or metadata.get('version')!=version:raise UpdateError('Release version mismatch')
        if metadata.get('asset')!='dst_auto_korean.zip'or not re.fullmatch('[0-9a-f]{64}',metadata.get('sha256','')):raise UpdateError('Invalid update metadata')
        asset=assets['dst_auto_korean.zip']if 'dst_auto_korean.zip'in assets else None
        url=asset_url('dst_auto_korean.zip')
        if int(asset.get('size',0))>MAX_DOWNLOAD:raise UpdateError('Release is too large')
        remote_digest=asset.get('digest')
        if remote_digest and remote_digest!='sha256:'+metadata['sha256']:raise UpdateError('GitHub asset hash mismatch')
        return dict(metadata,url=url,repository=repository)
    def inspect(self,archive,version):
        contents={};seen=set();total=0
        with zipfile.ZipFile(archive)as z:
            if len(z.infolist())>MAX_FILES:raise UpdateError('Too many package entries')
            for item in z.infolist():
                if item.is_dir():continue
                raw=item.filename.replace('\\','/')
                if not raw.startswith('dst_auto_korean/'):raise UpdateError('Wrong package root')
                relative=relative_name(raw[len('dst_auto_korean/'):]);fold=relative.casefold()
                if fold in seen:raise UpdateError('Duplicate package path')
                seen.add(fold);mode=item.external_attr>>16
                if stat.S_ISLNK(mode)or(stat.S_IFMT(mode)not in (0,stat.S_IFREG)):raise UpdateError('Nonregular archive entry')
                total+=item.file_size
                if total>MAX_UNPACKED or item.file_size>256*1024*1024:raise UpdateError('Unpacked size limit exceeded')
                contents[relative]=z.read(item)
        if 'MANIFEST_SHA256.json'not in contents or 'version.json'not in contents:raise UpdateError('Package manifest missing')
        manifest=json.loads(contents['MANIFEST_SHA256.json']);normalized={}
        for name,value in manifest.items():
            name=relative_name(name)
            if name in normalized:raise UpdateError('Duplicate manifest key')
            normalized[name]=value
        if set(contents)-{'MANIFEST_SHA256.json'}!=set(normalized):raise UpdateError('Manifest does not list all package files')
        for name,expected in normalized.items():
            if not isinstance(expected,str)or digest(contents[name])!=expected:raise UpdateError('Package file hash mismatch: '+name)
        package_version=json.loads(contents['version.json']).get('version')
        if package_version!=version:raise UpdateError('Downloaded program version mismatch')
        for required in ('start.bat','companion/start.ps1','companion/updater.py','companion/bridge.py','dst_auto_korean/modinfo.lua'):
            if required not in contents:raise UpdateError('Incomplete program package')
        info=contents['dst_auto_korean/modinfo.lua'].decode('utf-8-sig')
        match=re.search(r'\bversion\s*=\s*[\x27"]([^\x27"]+)',info)
        if not match or match[1]!=version:raise UpdateError('Game module version mismatch')
        return contents
    def busy(self):
        if self.busy_probe:return self.busy_probe()
        try:
            with socket.socket()as connection:
                connection.settimeout(1)
                if connection.connect_ex(('127.0.0.1',18746))==0:return 'service'
        except OSError:pass
        state=load_json(self.work.parent/'learning/state.json')
        if state.get('status')=='training'and time.time()-state.get('started',0)<900:return 'training'
        return None
    def recover(self):
        journal=load_json(self.work/'journal.json')
        if not journal:return False
        if journal.get('phase')=='committed':(self.work/'journal.json').unlink(missing_ok=True);return False
        backup=Path(journal['backup']).resolve()
        if backup.parent!=(self.project/'BackUP').resolve()or not backup.name.startswith('DST_Auto_Korean_autoupdate_previous_v'):raise UpdateError('Invalid recovery location')
        with zipfile.ZipFile(backup)as z:
            for op in reversed(journal['operations']):
                target=inside(self.bundle,op['name']);current=digest(target.read_bytes())if target.is_file()else None
                if current==op['old_hash']:continue
                if current!=op['new_hash']:raise UpdateError('File changed outside updater; manual recovery required: '+op['name'])
                if op['old_hash']is None:target.unlink(missing_ok=True)
                else:
                    original=z.read(op['name'])
                    if digest(original)!=op['old_hash']:raise UpdateError('Recovery backup hash mismatch')
                    atomic_bytes(target,original)
        (self.work/'journal.json').unlink(missing_ok=True)
        return True
    def apply(self,archive,version):
        data=self.inspect(archive,version);local=current_version(self.bundle)
        if version_tuple(version)<=version_tuple(local):return {'status':'current','version':local}
        managed=load_json(self.bundle/'MANIFEST_SHA256.json')
        names=set(data)
        # Only files tracked by the previous manifest may become obsolete.
        obsolete={relative_name(n)for n in managed if relative_name(n)not in data and relative_name(n).casefold()not in {p.casefold()for p in PRESERVE}}
        operations=[]
        for name in sorted(names|obsolete,key=lambda n:(n=='version.json',n)):
            if name.casefold()in {p.casefold()for p in PRESERVE} and inside(self.bundle,name).exists():continue
            target=inside(self.bundle,name)
            if target.exists()and not target.is_file():raise UpdateError('Target is not a regular file: '+name)
            old=target.read_bytes()if target.is_file()else None;new=data.get(name)
            if old==new:continue
            operations.append({'name':name,'old_hash':digest(old)if old is not None else None,'new_hash':digest(new)if new is not None else None})
        backups=self.project/'BackUP';backups.mkdir(parents=True,exist_ok=True)
        backup=backups/('DST_Auto_Korean_autoupdate_previous_v'+local+'.zip');temp=backup.with_suffix('.zip.tmp')
        with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED)as z:
            for op in operations:
                target=inside(self.bundle,op['name'])
                if target.is_file():z.writestr(op['name'],target.read_bytes())
        os.replace(temp,backup)
        journal={'phase':'applying','backup':str(backup),'from':local,'to':version,'operations':operations}
        atomic_json(self.work/'journal.json',journal)
        try:
            for op in operations:
                target=inside(self.bundle,op['name']);current=digest(target.read_bytes())if target.is_file()else None
                if current!=op['old_hash']:raise UpdateError('Local file changed during update: '+op['name'])
                if op['new_hash']is None:target.unlink(missing_ok=True)
                else:atomic_bytes(target,data[op['name']])
            journal['phase']='committed';atomic_json(self.work/'journal.json',journal)
        except BaseException:
            self.recover();raise
        previous=load_json(self.work/'last_update.json').get('backup')
        atomic_json(self.work/'last_update.json',{'version':version,'previous_version':local,'backup':str(backup),'time':time.time(),'managed_files_changed':len(operations)})
        (self.work/'journal.json').unlink(missing_ok=True)
        if previous:
            old=Path(previous).resolve()
            if old!=backup.resolve()and old.parent==backups.resolve()and re.fullmatch(r'DST_Auto_Korean_autoupdate_previous_v[0-9.]+\.zip',old.name):old.unlink(missing_ok=True)
        req='companion/requirements.txt';changed=any(o['name']==req for o in operations)
        return {'status':'updated','version':version,'previous':local,'backup':str(backup),'requires_setup':changed}
    def run(self,check_only=False):
        settings=load_json(self.bundle/'companion/update_settings.json')
        with self.lock():
            self.recover()
            if not settings.get('enabled',True):return {'status':'disabled'}
            local=current_version(self.bundle)
            metadata=self.release(settings.get('repository',''),local)
            if not metadata:return {'status':'current','version':local}
            if check_only:return {'status':'available','current':local,'version':metadata['version']}
            archive=self.work/'download.zip'
            if not archive.exists()or digest(archive.read_bytes())!=metadata['sha256']:
                payload=self.fetch(metadata['url'],MAX_DOWNLOAD)
                if digest(payload)!=metadata['sha256']:raise UpdateError('Downloaded archive hash mismatch')
                atomic_bytes(archive,payload)
            self.inspect(archive,metadata['version'])
            atomic_json(self.work/'pending.json',metadata)
            busy=self.busy()
            if busy:return {'status':'downloaded','version':metadata['version'],'waiting_for':busy}
            result=self.apply(archive,metadata['version'])
            archive.unlink(missing_ok=True);(self.work/'pending.json').unlink(missing_ok=True)
            return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--check',action='store_true');p.add_argument('--startup',action='store_true');args=p.parse_args()
    try:
        result=Updater().run(check_only=args.check)
        labels={'disabled':'자동 업데이트가 꺼져 있습니다.','current':'현재 최신 버전입니다.','available':'새 버전이 있습니다.','downloaded':'다운로드 완료. 실행 중인 프로그램 또는 학습이 끝난 뒤 다음 시작에 적용합니다.','updated':'새 버전 적용 완료. 갱신된 프로그램을 시작합니다.'}
        print('[자동 업데이트] '+labels.get(result['status'],result['status'])+' '+str(result.get('version','')),flush=True)
        if args.check:print(json.dumps(result,ensure_ascii=False))
        if result.get('status')=='updated':return 11 if result.get('requires_setup')else 10
        if result.get('status')=='downloaded'and result.get('waiting_for')=='service':return 21
        return 0
    except urllib.error.HTTPError as e:
        message='공개된 정식 Release 또는 업데이트 파일이 아직 없습니다.'if e.code==404 else 'GitHub 확인을 완료하지 못했습니다.'
        print('[자동 업데이트] '+message+' 현재 버전으로 실행합니다.',flush=True);return 0
    except Exception as e:
        print('[자동 업데이트] '+type(e).__name__+': '+str(e)+' — 현재 버전을 유지합니다.',flush=True)
        return 30 if (RUNTIME/'updater/journal.json').exists()else 0
if __name__=='__main__':raise SystemExit(main())
