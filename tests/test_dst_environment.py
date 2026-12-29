"""Recreate DST's actual exported mod environment without launching the game."""
import os,sys,unittest
from pathlib import Path
from zipfile import ZipFile
BUNDLE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BUNDLE/'companion'))
from runtime_paths import PROJECT
sys.path.insert(0,str(PROJECT/'Testing Tool/codex_lua_validation'))
from lupa import lua51,luajit21
GAME_SCRIPTS=Path(r"D:/Steam/steamapps/common/Don't Starve Together/data/databundles/scripts.zip")
if os.environ.get("DST_CLOUD_CHECK")=="1" or not GAME_SCRIPTS.is_file():
    raise unittest.SkipTest('DST scripts.zip unavailable. Run the native environment tests locally.')
with ZipFile(GAME_SCRIPTS) as z:
    engine_source=z.read('scripts/mods.lua').decode('utf-8-sig')
a=engine_source.index('function CreateEnvironment(')
b=engine_source.index('\nfunction ModWrangler:LoadServerModsFile',a)
CREATE_ENV=engine_source[a:b]

class DSTEnvironmentTests(unittest.TestCase):
    def runtime(self, engine):
        v=engine.LuaRuntime(unpack_returned_tuples=True)
        v.execute('''MODS_ROOT='../mods/'
            function GetActiveCharacterList()return{}end
            function require(name)
                if name=='modutil' then return{InsertPostInitFunctions=function()end}end
                if name=='map/lockandkey' then return{}end
                error('unexpected fixture require: '..tostring(name))
            end''')
        v.execute(CREATE_ENV)
        return v

    def load_in_environment(self,v,source,globals_table,apis):
        env=v.globals().CreateEnvironment('dst_auto_korean',False,False)
        self.assertIsNone(env.pcall)
        self.assertIsNone(env.next)
        self.assertIsNone(env.tonumber)
        self.assertTrue(v.eval('function(e)return getmetatable(e)==nil end')(env))
        env.GLOBAL=globals_table
        for key,value in apis.items():env[key]=value
        return v.eval('function(src,e)local f=assert(loadstring(src,"@dst_auto_korean/modmain.lua"));setfenv(f,e);return f()end')(source,env)

    @unittest.skipUnless((PROJECT/'BackUP/DST_Auto_Korean_v0.2.0.zip').is_file(), 'Private regression archive unavailable')
    def test_old_code_reproduces_reported_crash(self):
        with ZipFile(PROJECT/'BackUP/DST_Auto_Korean_v0.2.0.zip') as z:
            old=z.read('auto_korean_v0_2_0/dst_auto_korean/modmain.lua').decode('utf-8-sig')
        for engine in (lua51,luajit21):
            with self.subTest(engine=engine.__name__):
                v=self.runtime(engine)
                with self.assertRaises(Exception) as caught:
                    self.load_in_environment(v,old,v.globals(),{})
                self.assertIn('pcall',str(caught.exception))
                self.assertIn('nil value',str(caught.exception))

    def test_fixed_queue_and_callbacks_in_actual_environment(self):
        for engine in (lua51,luajit21):
            with self.subTest(engine=engine.__name__):
                v=self.runtime(engine)
                def load(path,glob,apis):
                    return self.load_in_environment(v,(BUNDLE/path).read_text('utf-8-sig'),glob,apis)
                v.globals().AUTO_KOREAN_LOAD_IN_DST=load
                with ZipFile(GAME_SCRIPTS) as z:
                    text=z.read('scripts/widgets/text.lua').decode('utf-8-sig')
                methods=text[text.index('function Text:SetSize('):text.index('function Text:SetVAlign(')]
                fixture=(BUNDLE/'tests/native_label_fixture.lua').read_text('utf8')
                v.execute(fixture.replace('-- INSTALLED_TEXT_METHODS',methods))
                v.execute((BUNDLE/'tests/test_mod.lua').read_text('utf-8-sig'))

    def test_missing_json_keeps_originals_without_crash(self):
        for engine in (lua51,luajit21):
            with self.subTest(engine=engine.__name__):
                v=self.runtime(engine)
                glob=v.eval("setmetatable({STRINGS={NAMES={X='Original name'}},require=function()error('json unavailable')end},{__index=_G})")
                self.load_in_environment(v,(BUNDLE/'dst_auto_korean/modmain.lua').read_text('utf-8-sig'),glob,{})
                self.assertEqual(glob.STRINGS.NAMES.X,'Original name')

    def test_native_korean_locale_keeps_other_settings_and_existing_korean(self):
        for engine in (lua51,luajit21):
            with self.subTest(engine=engine.__name__):
                v=self.runtime(engine)
                glob=v.eval("""function()
                    local data={names={MERCURY='수은검',KEPT='다른 이름'},recipe_desc={MERCURY='검수 설명'},ui={title='Native title'}}
                    local tuning={SUIGINTOU_LANGUAGE='zh',DAMAGE_SENTINEL=51}
                    local old_text={title='旧标题',ranks={'初始'}}
                    local ko_text={title='한국어 제목',ranks={'기본'}}
                    local factory=function()return tuning.SUIGINTOU_LANGUAGE=='ko' and ko_text or old_text end
                    local native={SetConfigReader=function(fn)native_reader=fn end,Table=function(path)return data[path]or{}end}
                    local g=setmetatable({TUNING=tuning,STRINGS={NAMES={MERCURY='Original sword',KEPT='기존 검수 이름'},RECIPE_DESC={MERCURY='Original recipe'},WET_PREFIX={TOOL='Slippery',GENERIC='기존 수식어',FOOD='custom wet food'}},
                        TheWorld={DoTaskInTime=function()end,DoPeriodicTask=function()end},TheNet={IsDedicated=function()return false end},
                        ModManager={GetMod=function(_,name)assert(name=='workshop-3721602498');return{GetModConfigData=function(key)return'sentinel:'..key end}end},
                        require=function(name)
                            if name=='json'then return{encode=function()return''end,decode=function()return{}end}end
                            if name=='suigintou/i18n' then return native end
                            if name=='suigintou/blackwing_text' then return factory end
                            if name=='autoko_suigintou_reviewed'then return{['ui.title']='검수 일기'}end
                            error('Unexpected module')
                        end},{__index=_G})
                    g.native_data=data;g.old_text=old_text
                    return g
                end""")()
                apis=v.eval("{GetModConfigData=function()end,AddSimPostInit=function(fn)stored_post=fn end,AddPrefabPostInit=function()end}")
                self.load_in_environment(v,(BUNDLE/'dst_auto_korean/modmain.lua').read_text('utf-8-sig'),glob,apis)
                v.globals().stored_post()
                self.assertEqual(v.globals().native_reader('language'),'ko')
                self.assertEqual(v.globals().native_reader('damage'),'sentinel:damage')
                self.assertEqual(glob.STRINGS.NAMES.MERCURY,'수은검')
                self.assertEqual(glob.STRINGS.NAMES.KEPT,'기존 검수 이름')
                self.assertEqual(glob.native_data.ui.title,'검수 일기')
                self.assertEqual(glob.STRINGS.WET_PREFIX.TOOL,'미끄러운')
                self.assertEqual(glob.STRINGS.WET_PREFIX.GENERIC,'기존 수식어')
                self.assertEqual(glob.STRINGS.WET_PREFIX.FOOD,'custom wet food')
                self.assertEqual(glob.TUNING.SUIGINTOU_LANGUAGE,'ko')
                self.assertEqual(glob.TUNING.DAMAGE_SENTINEL,51)
                self.assertEqual(glob.old_text.title,'한국어 제목')
                self.assertEqual(glob.old_text.ranks[1],'기본')

    def test_rimuru_hook_waits_until_original_mod_paths_are_registered(self):
        for engine in (lua51,luajit21):
            with self.subTest(engine=engine.__name__):
                v=self.runtime(engine)
                glob=v.eval("""function()
                    local g=setmetatable({TUNING={RIMURU_MODNAME='workshop-rimuru'},STRINGS={},
                        TheWorld={DoTaskInTime=function()end,DoPeriodicTask=function()end},TheNet={IsDedicated=function()return false end},
                        require=function(name)
                            if name=='json'then return{encode=function()return''end,decode=function()return{}end}end
                            if name=='autoko_rimuru_layout' then return function(_,add_post)add_post('widgets/rimuru_guidebook',function()end)end end
                            error('unexpected optional module')
                        end},{__index=_G})
                    return g
                end""")()
                v.execute('paths_ready=false;guide_hooks=0')
                apis=v.eval("""{GetModConfigData=function()end,AddSimPostInit=function(fn)stored_post=fn end,AddPrefabPostInit=function()end,
                    AddClassPostConstruct=function(path,fn)
                        if path=='widgets/rimuru_guidebook'then assert(paths_ready,'Original script paths not available');guide_hooks=guide_hooks+1 end
                    end}""")
                self.load_in_environment(v,(BUNDLE/'dst_auto_korean/modmain.lua').read_text('utf-8-sig'),glob,apis)
                self.assertEqual(v.globals().guide_hooks,0)
                v.globals().paths_ready=True
                v.globals().stored_post()
                self.assertEqual(v.globals().guide_hooks,1)
                v.globals().stored_post()
                self.assertEqual(v.globals().guide_hooks,1)

    def test_dedicated_server_does_not_schedule_client_requests(self):
        for engine in (lua51,luajit21):
            with self.subTest(engine=engine.__name__):
                v=self.runtime(engine)
                glob=v.eval('''setmetatable({STRINGS={},TheNet={IsDedicated=function()return true end},
                  TheWorld={DoTaskInTime=function()error('client task on server')end,
                    DoPeriodicTask=function()error('client request on server')end},
                  require=function()return{encode=function()return''end,decode=function()return{}end}end},{__index=_G})''')
                apis=v.eval('''{GetModConfigData=function()end,
                    AddSimPostInit=function(fn)stored_post=fn end,
                    AddPrefabPostInit=function()end}''')
                self.load_in_environment(v,(BUNDLE/'dst_auto_korean/modmain.lua').read_text('utf-8-sig'),glob,apis)
                v.globals().stored_post()

    def test_ui_schedules_keep_running_when_simulation_pauses(self):
        for engine in (lua51,luajit21):
            with self.subTest(engine=engine.__name__):
                v=self.runtime(engine)
                glob=v.eval("""setmetatable({STRINGS={},TheNet={IsDedicated=function()return false end},
                    TheWorld={DoTaskInTime=function()error('simulation timer used')end,DoPeriodicTask=function()error('simulation timer used')end,
                      DoStaticTaskInTime=function()one_shots=(one_shots or 0)+1 end,DoStaticPeriodicTask=function()repeats=(repeats or 0)+1 end},
                    require=function()return{encode=function()return''end,decode=function()return{}end}end},{__index=_G})""")
                apis=v.eval("""{GetModConfigData=function()end,AddSimPostInit=function(fn)stored_post=fn end,AddPrefabPostInit=function()end}""")
                self.load_in_environment(v,(BUNDLE/'dst_auto_korean/modmain.lua').read_text('utf-8-sig'),glob,apis)
                v.globals().stored_post()
                self.assertEqual(v.globals().one_shots,2)
                self.assertEqual(v.globals().repeats,3)

    def test_absent_optional_tree_mod_is_safe_under_dst_strict_globals(self):
        for engine in (lua51,luajit21):
            with self.subTest(engine=engine.__name__):
                v=self.runtime(engine)
                glob=v.eval("""setmetatable({STRINGS={},TheNet={IsDedicated=function()return false end},
                    TheWorld={DoStaticTaskInTime=function()end,DoStaticPeriodicTask=function()end},
                    require=function()return{encode=function()return''end,decode=function()return{}end}end},
                    {__index=function(_,key)if key=='CONFIGS_TREE'then error('variable CONFIGS_TREE is not declared')end;return _G[key]end})""")
                apis=v.eval("""{GetModConfigData=function()end,AddSimPostInit=function(fn)stored_post=fn end,
                    AddPrefabPostInit=function()end,AddClassPostConstruct=function()end}""")
                self.load_in_environment(v,(BUNDLE/'dst_auto_korean/modmain.lua').read_text('utf-8-sig'),glob,apis)
                v.globals().stored_post()

if __name__=='__main__':unittest.main()
