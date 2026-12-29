import sys,json,tempfile,zipfile,hashlib,io,unittest,stat
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME
import updater
from updater import Updater,UpdateError,relative_name,repo_name
from versioning import version_tuple
from build_release import build

class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=RUNTIME/'temp');self.project=Path(self.tmp.name)
        self.bundle=self.project/'Upload/dst_auto_korean';self.bundle.mkdir(parents=True)
        self.runtime=self.project/'Testing Tool/runtime'
        self.repo='barudit/auto_korean_v0_2_0'
        self.write('version.json',json.dumps({'version':'0.2.4'}))
        self.write('companion/update_settings.json',json.dumps({'enabled':True,'repository':self.repo}))
        self.write('companion/bridge.py','old bridge')
        self.write('companion/user_notes.txt','my file')
        self.write('.git/config','my Git repository')
        self.write('companion/terminology.json','user dictionary')
        self.userdata=self.project/'Work Materials/memory.sqlite3';self.userdata.parent.mkdir();self.userdata.write_bytes(b'private memory')
        self.weights=self.runtime/'learning/active.pt';self.weights.parent.mkdir(parents=True);self.weights.write_bytes(b'learned weights')
        self.up=Updater(self.bundle,self.project,self.runtime,busy=lambda:None)
    def tearDown(self):self.tmp.cleanup()
    def write(self,name,text):
        p=self.bundle/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text,encoding='utf-8')
    def package(self,version='0.2.5',extra=None):
        files={'version.json':json.dumps({'version':version}).encode(),'start.bat':b'@echo off','companion/start.ps1':b'# new startup','companion/updater.py':b'# updated updater','companion/bridge.py':b'new bridge','companion/terminology.json':b'new default dictionary','companion/update_settings.json':b'{"repository":"different/repo"}','dst_auto_korean/modinfo.lua':('version = "'+version+'"').encode()}
        files.update(extra or {})
        manifest={k:hashlib.sha256(v).hexdigest()for k,v in files.items()}
        files['MANIFEST_SHA256.json']=json.dumps(manifest).encode()
        archive=self.project/'package.zip'
        with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED)as z:
            for name,data in files.items():z.writestr('dst_auto_korean/'+name,data)
        return archive
    def fake_release(self,archive,version='0.2.5',busy=None):
        payload=archive.read_bytes();sha=hashlib.sha256(payload).hexdigest();prefix='https://github.com/'+self.repo+'/releases/download/v'+version+'/'
        release={'tag_name':'v'+version,'draft':False,'prerelease':False,'assets':[{'name':n,'state':'uploaded','size':len(payload)if n.endswith('.zip')else 100,'browser_download_url':prefix+n,'digest':'sha256:'+sha if n.endswith('.zip')else None}for n in ('update.json','dst_auto_korean.zip')]}
        metadata={'schema':1,'version':version,'asset':'dst_auto_korean.zip','sha256':sha}
        mapping={'https://api.github.com/repos/'+self.repo+'/releases/latest':json.dumps(release).encode(),prefix+'update.json':json.dumps(metadata).encode(),prefix+'dst_auto_korean.zip':payload}
        self.calls=[]
        def fetch(url,limit):self.calls.append(url);return mapping[url]
        return Updater(self.bundle,self.project,self.runtime,fetch=fetch,busy=lambda:busy),mapping
    def test_numeric_comparison_not_lexical(self):
        self.assertGreater(version_tuple('0.2.10'),version_tuple('0.2.9'))
        self.assertEqual(version_tuple('1.0.0'),version_tuple('1.0.0.0'))
        for value in ('main','v0.2.5','0.2.5-beta','0.2'):
            with self.assertRaises(ValueError):version_tuple(value)
    def test_repo_url_normalization(self):
        self.assertEqual(repo_name('https://github.com/'+self.repo),self.repo)
        self.assertEqual(repo_name('https://github.com/'+self.repo+'.git'),self.repo)
        with self.assertRaises(UpdateError):repo_name('https://elsewhere.invalid/a/b')
    def test_hostile_archive_paths_rejected(self):
        for name in ('../evil','companion/../../evil','C:/file','companion/x:stream','/file','companion/CON.txt','companion/folder.','companion/.git/config','companion/TERMIN~1.JSON','Work Materials/memory.sqlite3'):
            with self.subTest(name=name),self.assertRaises(UpdateError):relative_name(name)
    def test_apply_keeps_user_data_config_git_and_weights(self):
        result=self.up.apply(self.package(),'0.2.5')
        self.assertEqual(result['status'],'updated')
        self.assertEqual((self.bundle/'companion/bridge.py').read_text(),'new bridge')
        self.assertEqual((self.bundle/'companion/terminology.json').read_text(),'user dictionary')
        self.assertEqual(json.loads((self.bundle/'companion/update_settings.json').read_text())['repository'],self.repo)
        self.assertEqual((self.bundle/'.git/config').read_text(),'my Git repository')
        self.assertEqual(self.userdata.read_bytes(),b'private memory');self.assertEqual(self.weights.read_bytes(),b'learned weights')
        self.assertEqual((self.bundle/'companion/user_notes.txt').read_text(),'my file')
        self.assertTrue(Path(result['backup']).is_file())
    def test_preserved_settings_case_alias_is_not_overwritten(self):
        archive=self.package(extra={'companion/Terminology.json':b'wrong default'})
        with self.assertRaises(UpdateError):self.up.inspect(archive,'0.2.5')
    def test_failure_rolls_back_every_changed_file(self):
        archive=self.package();original=updater.atomic_bytes;failed=[False]
        def fail_once(path,data):
            if Path(path).name=='bridge.py'and not failed[0]:failed[0]=True;raise OSError('simulated file replacement failure')
            return original(path,data)
        with patch.object(updater,'atomic_bytes',side_effect=fail_once):
            with self.assertRaises(OSError):self.up.apply(archive,'0.2.5')
        self.assertEqual((self.bundle/'companion/bridge.py').read_text(),'old bridge')
        self.assertEqual(json.loads((self.bundle/'version.json').read_text())['version'],'0.2.4')
        self.assertFalse((self.bundle/'companion/updater.py').exists())
        self.assertFalse((self.up.work/'journal.json').exists())
    def test_hash_mismatch_does_not_modify_program(self):
        archive=self.package()
        with zipfile.ZipFile(archive,'a')as z:z.writestr('dst_auto_korean/unlisted.bat',b'bad')
        with self.assertRaises(UpdateError):self.up.apply(archive,'0.2.5')
        self.assertEqual((self.bundle/'companion/bridge.py').read_text(),'old bridge')
    def test_package_version_mismatch_is_rejected(self):
        with self.assertRaises(UpdateError):self.up.inspect(self.package(),'0.2.6')
    def test_symlink_and_duplicate_case_are_rejected(self):
        archive=self.package()
        with zipfile.ZipFile(archive,'a')as z:
            i=zipfile.ZipInfo('dst_auto_korean/companion/link');i.create_system=3;i.external_attr=(stat.S_IFLNK|0o777)<<16;z.writestr(i,'../elsewhere')
        with self.assertRaises(UpdateError):self.up.inspect(archive,'0.2.5')
    def test_current_or_older_release_is_not_downloaded(self):
        archive=self.package('0.2.4');up,_=self.fake_release(archive,'0.2.4')
        self.assertEqual(up.run()['status'],'current');self.assertEqual(len(self.calls),1)
    def test_check_only_fetches_metadata_without_archive_or_apply(self):
        up,_=self.fake_release(self.package())
        self.assertEqual(up.run(check_only=True)['status'],'available')
        self.assertEqual(len(self.calls),2);self.assertFalse((up.work/'download.zip').exists())
    def test_download_and_automatic_apply(self):
        up,_=self.fake_release(self.package());result=up.run()
        self.assertEqual(result['status'],'updated');self.assertEqual(result['version'],'0.2.5')
        self.assertFalse((up.work/'download.zip').exists())
    def test_busy_service_downloads_then_applies_on_next_start(self):
        archive=self.package();up,_=self.fake_release(archive,busy='service')
        result=up.run();self.assertEqual(result['status'],'downloaded');self.assertEqual(result['waiting_for'],'service')
        self.assertEqual((self.bundle/'companion/bridge.py').read_text(),'old bridge')
        up.busy_probe=lambda:None
        self.calls.clear();result=up.run()
        self.assertEqual(result['status'],'updated');self.assertEqual(len(self.calls),2)
    def test_cross_repository_asset_is_rejected(self):
        up,mapping=self.fake_release(self.package());url=next(iter(mapping));data=json.loads(mapping[url]);data['assets'][0]['browser_download_url']='https://github.com/wrong/repo/releases/download/v0.2.5/update.json';mapping[url]=json.dumps(data).encode()
        with self.assertRaises(UpdateError):up.run()
    def test_corrupt_download_does_not_replace_files(self):
        up,mapping=self.fake_release(self.package());key=next(k for k in mapping if k.endswith('/dst_auto_korean.zip'));mapping[key]=b'corrupt zip'
        with self.assertRaises(UpdateError):up.run()
        self.assertEqual((self.bundle/'companion/bridge.py').read_text(),'old bridge')
    def test_old_managed_files_removed_but_untracked_files_kept(self):
        self.write('companion/obsolete.py','obsolete')
        self.write('MANIFEST_SHA256.json',json.dumps({'companion/obsolete.py':hashlib.sha256(b'obsolete').hexdigest()}))
        self.up.apply(self.package(),'0.2.5')
        self.assertFalse((self.bundle/'companion/obsolete.py').exists())
        self.assertTrue((self.bundle/'companion/user_notes.txt').exists())
    def test_dependency_change_requests_setup(self):
        self.write('companion/requirements.txt','old dependency')
        result=self.up.apply(self.package(extra={'companion/requirements.txt':b'new dependency'}),'0.2.5')
        self.assertTrue(result['requires_setup'])
    def test_interrupted_update_is_recovered_even_if_updates_disabled(self):
        target=self.bundle/'companion/bridge.py';old=target.read_bytes();new=b'partially replaced'
        backup=self.project/'BackUP/DST_Auto_Korean_autoupdate_previous_v0.2.4.zip';backup.parent.mkdir()
        with zipfile.ZipFile(backup,'w')as z:z.writestr('companion/bridge.py',old)
        target.write_bytes(new)
        updater.atomic_json(self.up.work/'journal.json',{'phase':'applying','backup':str(backup),'operations':[{'name':'companion/bridge.py','old_hash':updater.digest(old),'new_hash':updater.digest(new)}]})
        self.write('companion/update_settings.json',json.dumps({'enabled':False}))
        self.assertEqual(self.up.run()['status'],'disabled');self.assertEqual(target.read_bytes(),old)
    def test_external_edit_after_interruption_is_not_overwritten(self):
        target=self.bundle/'companion/bridge.py';target.write_bytes(b'user edit')
        backup=self.project/'BackUP/DST_Auto_Korean_autoupdate_previous_v0.2.4.zip';backup.parent.mkdir()
        with zipfile.ZipFile(backup,'w')as z:z.writestr('companion/bridge.py',b'old bridge')
        updater.atomic_json(self.up.work/'journal.json',{'phase':'applying','backup':str(backup),'operations':[{'name':'companion/bridge.py','old_hash':updater.digest(b'old bridge'),'new_hash':updater.digest(b'updated')}]})
        with self.assertRaises(UpdateError):self.up.recover()
        self.assertEqual(target.read_bytes(),b'user edit')
    def test_release_builder_and_updater_interoperate(self):
        # Fresh sample source, built without runtime/private data.
        self.write('start.bat','@echo off');self.write('companion/start.ps1','# startup');self.write('companion/updater.py','# updater')
        self.write('dst_auto_korean/modinfo.lua','version = "0.2.4"')
        self.write('dst_auto_korean/modmain.lua','local CLIENT = {version = "0.2.4"}')
        output=self.bundle/'publish';metadata=build(self.bundle,output,'0.2.5')
        self.assertEqual(metadata['version'],'0.2.5')
        data=self.up.inspect(output/'dst_auto_korean.zip','0.2.5')
        self.assertNotIn('.git/config',data);self.assertNotIn('publish/dst_auto_korean.zip',data)
        self.assertIn(b'0.2.5',data['dst_auto_korean/modmain.lua'])

if __name__=='__main__':unittest.main()
