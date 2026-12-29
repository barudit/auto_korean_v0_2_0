import sys,unittest
from pathlib import Path
B=Path(__file__).resolve().parents[1]
sys.path.insert(0,"D:/Don't Starve Mod/Testing Tool/codex_lua_validation")
from lupa import lua51,luajit21
class TreeLayoutTests(unittest.TestCase):
 def test_guarded_reviewed_articles_and_complete_native_width_wrapping(self):
  for engine in (lua51,luajit21):
   with self.subTest(engine=engine.__name__):
    v=engine.LuaRuntime(unpack_returned_tuples=True)
    v.globals().data=v.execute((B/'dst_auto_korean/scripts/autoko_tree_news.lua').read_text('utf-8'))
    v.globals().install=v.execute((B/'dst_auto_korean/scripts/autoko_tree_layout.lua').read_text('utf-8'))
    v.execute(r"""
     local g=setmetatable({require=function(name)assert(name=='autoko_tree_news');return data end},{__index=_G})
     local guard,wrap=install(g,function(path,fn)assert(path=='screens/suki_birdmailbox'and type(fn)=='function')end)
     assert(#data==19)
     assert(guard({'same','text'},{'same','text'}))
     assert(not guard({'changed'},{'old'}))
     assert(not guard({'same','extra'},{'same'}))
     assert(not guard(nil,{}))
     local probe={inst={TextWidget={SetString=function(_,value)probe_value=value end}},ResetRegionSize=function()end,
      GetRegionSize=function()local n=0;for _ in probe_value:gmatch('[%z\1-\127\194-\244][\128-\191]*')do n=n+1 end;return n,19 end}
     for _,a in ipairs(data)do
      assert(guard(a.cn,a.cn)and guard(a.en,a.en))
      local rows=wrap(probe,a.text,33)
      assert(table.concat(rows):gsub('%s','')==a.text:gsub('%s',''),'Article words lost')
      for _,line in ipairs(rows)do probe.inst.TextWidget:SetString(line);assert(probe:GetRegionSize()<=33,'Wrapped line exceeds width')end
     end
     assert(#wrap(probe,'한국어',1)==3)
    """)
if __name__=='__main__':unittest.main()
