"""Make two GitHub Release assets; never upload or include local training/runtime data."""
from pathlib import Path
import argparse,hashlib,json,re,zipfile
from runtime_paths import BUNDLE
from versioning import current_version,version_tuple
TREES={'companion','dst_auto_korean','tests','dev','installers','.github'}

def package_files(bundle,version):
    bundle=Path(bundle);version_tuple(version);data={}
    for p in sorted(bundle.rglob('*')):
        rel=p.relative_to(bundle)
        if not p.is_file()or p.is_symlink():continue
        if any(s in ('.git','__pycache__','.pytest_cache','publish','Testing Tool','Work Materials','BackUP')for s in rel.parts):continue
        if len(rel.parts)>1 and rel.parts[0]not in TREES:continue
        if len(rel.parts)==1 and not(p.suffix in ('.bat','.md','.txt')or p.name in ('version.json','.gitattributes','.gitignore')or re.fullmatch(r'QA_REPORT_[0-9.]+\.json',p.name)):continue
        data[rel.as_posix()]=p.read_bytes()
    data['version.json']=(json.dumps({'version':version,'update_schema':1},indent=2)+'\n').encode()
    for name in ('dst_auto_korean/modinfo.lua','dst_auto_korean/modmain.lua'):
        text=data[name].decode('utf-8-sig')
        text,n=re.subn(r'\bversion\s*=\s*"[0-9.]+"','version = "'+version+'"',text,count=1)
        if n!=1:raise ValueError('Version field missing: '+name)
        data[name]=text.encode()
    manifest={name:hashlib.sha256(body).hexdigest()for name,body in data.items()}
    data['MANIFEST_SHA256.json']=(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode()
    return data

def build(bundle,output,version):
    bundle=Path(bundle);output=Path(output);version_tuple(version);output.mkdir(parents=True,exist_ok=True)
    data=package_files(bundle,version);archive=output/'dst_auto_korean.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED)as z:
        for name,body in data.items():z.writestr('dst_auto_korean/'+name,body)
    with zipfile.ZipFile(archive)as z:
        if z.testzip()is not None:raise ValueError('Archive verification failed')
    metadata={'schema':1,'version':version,'asset':archive.name,'sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'file_count':len(data)}
    (output/'update.json').write_text(json.dumps(metadata,indent=2)+'\n',encoding='utf-8')
    return metadata

def main():
    p=argparse.ArgumentParser();p.add_argument('--version',default=current_version());p.add_argument('--output',type=Path,default=BUNDLE/'publish');args=p.parse_args()
    print(json.dumps(build(BUNDLE,args.output,args.version.removeprefix('v')),ensure_ascii=False))
if __name__=='__main__':main()
