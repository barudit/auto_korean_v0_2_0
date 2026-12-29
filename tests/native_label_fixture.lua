-- Execute installed DST Text methods with deterministic glyph widths.
local Text={}
LOC={GetTextScale=function() return 1.25 end,GetShouldTextFit=function()return true end}
function string.utf8len(s)
 local _,n=s:gsub("[^\128-\191]","")
 return n
end
function string.utf8sub(s,a,b)
 local n=s:utf8len()
 if b<0 then b=n+1+b end
 local out,i={},0
 for ch in s:gmatch("[^\128-\191][\128-\191]*")do
  i=i+1
  if i>=a and i<=b then table.insert(out,ch) end
 end
 return table.concat(out)
end
-- INSTALLED_TEXT_METHODS
function NEW_NATIVE_LABEL()
 local native={text=''}
 function native:SetString(v)self.text=v end
 function native:GetString()return self.text end
 function native:SetSize(sz)self.size=sz end
 function native:ResetRegionSize()end
 function native:GetRegionSize()
  local w,n=0,0
  for line in (self.text..'\n'):gmatch('(.-)\n')do
   local size=0
   for ch in line:gmatch("[^\128-\191][\128-\191]*")do size=size+(#ch>1 and self.size or self.size*.5) end
   w=math.max(w,size);n=n+1
  end
  return w,n*self.size
 end
 local label=setmetatable({inst={TextWidget=native},name='Text',parent={name='ModManual'},shown=true},{__index=Text})
 label:SetSize(20)
 return label
end