import sys,unittest
from pathlib import Path
B=Path(__file__).resolve().parents[1]
sys.path.insert(0,"D:/Don't Starve Mod/Testing Tool/codex_lua_validation")
from lupa import lua51,luajit21
class ImageOverlayTests(unittest.TestCase):
 def test_native_overlay_uses_measured_bounds_leaves_original_asset_and_rejects_stale_callbacks(self):
  for engine in (lua51,luajit21):
   with self.subTest(engine=engine.__name__):
    v=engine.LuaRuntime(unpack_returned_tuples=True)
    v.globals().install=v.execute((B/'dst_auto_korean/scripts/autoko_images.lua').read_text('utf-8'))
    v.execute(r"""
     local function widget()
      local w={children={},shown=true,inst={IsValid=function()return true end}}
      function w:AddChild(c)c.parent=self;self.children[#self.children+1]=c;return c end
      function w:Kill()self.killed=true end
      function w:SetPosition(x,y)self.x=x;self.y=y end
      function w:SetClickable(v)self.clickable=v end
      function w:SetColour()end;function w:SetTint()end
      function w:SetSize(a,b)self.size=a;self.width=a;self.height=b end
      function w:GetSize()return self.width or 256,self.height or 256 end
      function w:EnableWordWrap()end
      function w:GetRegionSize()local n=0;for _ in(self.value or''):gmatch('[%z\1-\127\194-\244][\128-\191]*')do n=n+1 end;return n*(self.size or 20)*.5,self.size or 20 end
      function w:SetTexture(a,t)self.atlas=a;self.texture=t end
      return w
     end
     local g=setmetatable({NEWFONT='native',require=function(name)
      if name=='widgets/text'then return function(font,size,text)local w=widget();w.value=text;w.size=size;return w end end
      if name=='widgets/image'then return function()return widget()end end
      error('unexpected module')end,TheSim={QueryServer=function(_,url,fn,method,body)
       assert(url=='http://127.0.0.1:18746/v1/image_lookup'and method=='POST');reply=fn
      end}},{__index=_G})
     local api=install(g,function(path,fn)assert(path=='widgets/image');image_hook=fn end,function(body)request=body;return'json'end,function()return response end)
     local image=widget();image.atlas='../mods/workshop-1/images/a.xml';image.texture='a.tex';image_hook(image)
     local row={text='拟态',target='의태',x=20,y=10,w=180,h=70};local result={state='ready',width=256,height=256,digest='guard',lines={row}}
     api.render(image,result);assert(#image._autoko_ocr_labels==1)
     local mask=image._autoko_ocr_labels[1];assert(mask.clickable==false and mask.children[1].clickable==false)
     assert(mask._autoko_image_source=='拟态'and mask._autoko_image_target=='의태')
     assert(image.texture=='a.tex'and mask.children[1]:GetRegionSize()<=184)
     local world={DoStaticPeriodicTask=function(_,_,fn)tick=fn end,DoStaticTaskInTime=function()end}
     api.start(world,'http://127.0.0.1:18746/v1/lookup',{name='dst_auto_korean'});tick()
     assert(request.items[1].texture=='a.tex')
     image:SetTexture('../mods/workshop-1/images/b.xml','b.tex')
     response={results={result}};reply('json',true,200)
     assert(#image._autoko_ocr_labels==0,'Stale OCR covered a different image')
     tick();assert(request.items[1].texture=='b.tex')
     result.state='pending';reply('json',true,200);assert(#image._autoko_ocr_labels==1 and not image._autoko_ocr_done)
     tick();result.state='ready';row.target='다듬음';reply('json',true,200)
     assert(#image._autoko_ocr_labels==1 and image._autoko_ocr_done and image._autoko_ocr_labels[1]._autoko_image_target=='다듬음')
     api.invalidate();assert(not image._autoko_ocr_done)
     image:SetTexture('../mods/workshop-1/images/c.xml','c.tex');api.render(image,{width=256,height=256,lines={{text='a',target=string.rep('아주 긴 문장',100),x=0,y=0,w=20,h=10}}})
     assert(#image._autoko_ocr_labels==0,'Clipped translation must leave original image visible')
    """)
if __name__=='__main__':unittest.main()
