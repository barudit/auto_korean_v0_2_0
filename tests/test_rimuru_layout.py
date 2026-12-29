import sys,unittest
from pathlib import Path
B=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(Path("D:/Don't Starve Mod/Testing Tool/codex_lua_validation")))
from lupa import lua51,luajit21
class RimuruLayoutTests(unittest.TestCase):
 def test_unicode_pagination_preserves_all_content_and_is_native_guide_only(self):
  for engine in [lua51,luajit21]:
   with self.subTest(engine=engine.__name__):
    v=engine.LuaRuntime(unpack_returned_tuples=True)
    v.globals().install_layout=v.execute((B/'dst_auto_korean/scripts/autoko_rimuru_layout.lua').read_text('utf-8-sig'))
    v.execute(r"""
      local registered
      local split=install_layout(_G,function(path,fn)assert(path=='widgets/rimuru_guidebook');registered=fn end)
      assert(type(registered)=='function')
      local probe={SetMultilineTruncatedString_Impl=function()error('Legacy native truncation must not be used')end,
       _autoko_measure=function(_,text)
        local widest,lines=0,0
        for line in(text..'\n'):gmatch('(.-)\n')do
         local n=0;for _ in line:gmatch('[%z\1-\127\194-\244][\128-\191]*')do n=n+1 end
         widest=math.max(widest,n);lines=lines+1
        end
        return widest,lines*10
       end}
      local source=string.rep('한국어 안내와 숫자 25.5, Shift 클릭. ',16)..'\n\n마지막 문단도 남아야 합니다.'
      local raw,shown=split(probe,source,18,33,10)
      assert(#raw>4 and table.concat(raw)==source,'Source content lost or duplicated')
      assert(table.concat(shown):gsub('%s','')==source:gsub('%s',''),'Displayed words lost')
      for i,page in ipairs(shown)do
       local w,h=probe:_autoko_measure(page);assert(w<=18 and h<=33,'Page exceeded measured region')
       if i<#raw then assert(raw[i]:match('%s$'),'A normal word was split across pages')end
      end
      assert(split(probe,'짧은 설명',100,100,10)[1]=='짧은 설명')
      assert(split(probe,'',100,100,10)[1]=='')
      local narrow=split(probe,'한국어',1,10,10)
      assert(#narrow==3 and table.concat(narrow)=='한국어')
    """)
