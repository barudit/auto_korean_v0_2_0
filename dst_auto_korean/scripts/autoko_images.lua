-- Non-interactive OCR labels over visible mod Image widgets. Original textures stay intact.
return function(G,add_post,encode,decode)
 local type,pairs,ipairs,pcall=G.type,G.pairs,G.ipairs,G.pcall
 local images=G.setmetatable({},{__mode="k"});local api={};local active,busy,generation=nil,false,0
 local function alive(w)return w and w.inst and w.inst:IsValid()end
 local function visible(w)
  for _=1,28 do
   if not w then return true end
   if w.shown==false then return false end
   w=w.parent
  end
  return true
 end
 local function clear(w)
  for _,child in ipairs(w._autoko_ocr_labels or{})do if alive(child)then child:Kill()end end
  w._autoko_ocr_labels={};w._autoko_ocr_result=nil
 end
 local function watch(w)
  if not alive(w)or type(w.atlas)~="string"or type(w.texture)~="string"then return end
  local path=w.atlas:gsub("\\","/")
  if not path:find("/mods/",1,true)and not path:find("mods/",1,true)then return end
  if path:find("dst_auto_korean",1,true)then return end
  images[w]=true
  if w._autoko_ocr_watched then return end
  w._autoko_ocr_watched=true
  local original=w.SetTexture
  w.SetTexture=function(self,...)
   local result=original(self,...);clear(self);self._autoko_ocr_done=nil
   watch(self);return result
  end
 end
 add_post("widgets/image",watch)
 function api.observe(w)if type(w.GetSize)=="function"and type(w.atlas)=="string"then watch(w)end end
 local function render(w,result)
  if not alive(w)then return end
  clear(w);w._autoko_ocr_result=result
  local sw,sh=result.width,result.height
  if type(sw)~="number"or type(sh)~="number"or sw<=0 or sh<=0 then return end
  local width,height=w:GetSize();if width<=0 or height<=0 then return end
  local Text=G.require("widgets/text");local Image=G.require("widgets/image")
  for _,line in ipairs(result.lines or{})do
   if type(line.target)=="string"and type(line.x)=="number"and type(line.y)=="number"and type(line.w)=="number"and type(line.h)=="number"and line.w>0 and line.h>0 then
    local bw,bh=line.w/sw*width,line.h/sh*height
    local size=G.math.min(56,G.math.max(12,bh*.85));local label=Text(G.NEWFONT,size,line.target)
    label:EnableWordWrap(false)
    local lw,lh=label:GetRegionSize()
    while size>10 and(lw>bw+4 or lh>bh+4)do size=size-1;label:SetSize(size);lw,lh=label:GetRegionSize()end
    if lw<=bw+4 and lh<=bh+4 then
     local mask=w:AddChild(Image("images/global.xml","square.tex"))
     mask:SetSize(bw+4,bh+4);mask:SetTint(.06,.06,.07,.94)
     mask:SetPosition((line.x+line.w*.5)/sw*width-width*.5,height*.5-(line.y+line.h*.5)/sh*height)
     if mask.SetClickable then mask:SetClickable(false)end
     mask:AddChild(label);label:SetColour(1,.97,.85,1);if label.SetClickable then label:SetClickable(false)end
     mask._autoko_image_source=line.text;mask._autoko_image_target=line.target;mask._autoko_image_digest=result.digest
     w._autoko_ocr_labels[#w._autoko_ocr_labels+1]=mask
    else label:Kill()end
   end
  end
 end
 function api.invalidate()
  for image in pairs(images)do image._autoko_ocr_done=nil end
 end
 function api.start(world,url,client)
  if active==world then return end
  active=world;busy=false;generation=generation+1
  local token=generation
  local function tick()
   if busy or token~=generation then return end
   local selected,items={},{}
   for w in pairs(images)do
    if not alive(w)then images[w]=nil
    elseif visible(w)and not w._autoko_ocr_done then
     local width,height=w:GetSize()
     if width>=64 and height>=28 and width*height>=4096 then
      selected[#selected+1]={widget=w,atlas=w.atlas,texture=w.texture};items[#items+1]={atlas=w.atlas,texture=w.texture}
      if #selected>=2 then break end
     end
    end
   end
   if #items==0 then return end
   local valid,body=pcall(encode,{items=items,client=client});if not valid then return end
   busy=true;local handled=false
   local ok=pcall(function()G.TheSim:QueryServer(url:gsub("/v1/lookup$","/v1/image_lookup"),function(raw,success,status)
    if handled or token~=generation then return end;handled=true;busy=false
    if not success or G.tonumber(status)~=200 or type(raw)~="string"or #raw>1024*1024 then return end
    local good,data=pcall(decode,raw);if not good or type(data)~="table"or type(data.results)~="table"then return end
    for i,item in ipairs(selected)do
     local w=item.widget;local result=data.results[i]
     if alive(w)and w.atlas==item.atlas and w.texture==item.texture and type(result)=="table"then
      if result.state=="ready"then render(w,result);w._autoko_ocr_done=true
      elseif result.state=="pending"and type(result.lines)=="table"and #result.lines>0 then
       render(w,result)
      elseif result.state=="skip"or result.state=="disabled"or result.state=="unavailable"then w._autoko_ocr_done=true end
     end
    end
   end,"POST",body,10)end)
   if not ok then busy=false;handled=true end
   local later=world.DoStaticTaskInTime or world.DoTaskInTime
   later(world,15,function()if not handled and token==generation then handled=true;busy=false end end)
  end
  local periodic=world.DoStaticPeriodicTask or world.DoPeriodicTask
  periodic(world,3,tick,4)
 end
 api.render=render;api.watch=watch
 return api
end
