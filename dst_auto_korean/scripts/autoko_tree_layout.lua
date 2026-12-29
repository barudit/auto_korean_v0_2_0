-- Guarded reuse of the user's reviewed Tree and Flowers news. Display only.
return function(G,register)
 local type,ipairs,pairs=G.type,G.ipairs,G.pairs
 local articles=G.require("autoko_tree_news")
 local labels={["《Forest Morning Post》"]="《숲속 아침신문》",["《森林早报》"]="《숲속 아침신문》",["New Version"]="새 소식",["Previous Version"]="지난 소식",["上一页"]="새 소식",["下一页"]="지난 소식"}
 local function same(a,b)
  if type(a)~="table"or type(b)~="table"or #a~=#b then return false end
  for i,v in ipairs(a)do if v~=b[i]then return false end end
  return true
 end
 local function translate(w)
  if w.GetString and w.SetString then local text=labels[w._autoko_source or w:GetString()];if text then w:SetString(text)end end
  for k,v in pairs(w.children or{})do translate(type(k)=="table"and k or v)end
 end
 local function lines(probe,text,width)
  local chars={};for ch in text:gmatch("[%z\1-\127\194-\244][\128-\191]*")do chars[#chars+1]=ch end
  local out,first={},1
  while first<=#chars do
   local last=first;while last<=#chars and chars[last]~="\n"do last=last+1 end;last=last-1
   if last<first then out[#out+1]="";first=first+1
   else
    local lo,hi,best=first,last,first
    while lo<=hi do
     local mid=G.math.floor((lo+hi)/2)
     probe:ResetRegionSize();probe.inst.TextWidget:SetString(G.table.concat(chars,"",first,mid))
     local w=probe:GetRegionSize()
     if w<=width then best=mid;lo=mid+1 else hi=mid-1 end
    end
    if best<last and chars[best]~=" "and chars[best+1]~=" "then
     for i=best,first,-1 do if chars[i]==" "then best=i;break end end
    end
    while best<last and chars[best+1]==" "do best=best+1 end
    out[#out+1]=G.table.concat(chars,"",first,best):gsub("[ \t\r]+$","")
    first=(best==last and chars[last+1]=="\n")and last+2 or best+1
   end
  end
  return out
 end
 register("screens/suki_birdmailbox",function(screen)
  local original=G.require(G.CONFIGS_TREE.LANGUAGES=="english"and"languages/strings_version_eng"or"languages/strings_version_cn")
  local language=G.CONFIGS_TREE.LANGUAGES=="english"and"en"or"cn"
  translate(screen.destspanel)
  local Widget=G.require("widgets/widget");local Text=G.require("widgets/text");local ScrollableList=G.require("widgets/scrollablelist")
  local probe=Text(G.NEWFONT,19,"");probe:Hide();probe:EnableWordWrap(false)
  local applied=0
  for i,items in ipairs(screen.list or{})do
   local a=articles[i];local source=original[i]
   local has_korean=false
   for _,item in ipairs(items)do
    local value=item.text and(item.text._autoko_source or item.text:GetString())or""
    if value:find("[\234-\237][\128-\191][\128-\191]")then has_korean=true;break end
   end
   if a and source and source.version==a.heading and same(source.str,a[language])and not has_korean then
    local rows={}
    local function row(value,font,size)
     local w=Widget("news_row");local label=w:AddChild(Text(font,size,value));local width=label:GetRegionSize()
     label:SetHAlign(G.ANCHOR_LEFT);label:SetPosition(15+width*.5,0,0);w.text=label;rows[#rows+1]=w
    end
    row(a.heading,G.TITLEFONT,27)
    for _,line in ipairs(lines(probe,a.text,293))do row(line,G.NEWFONT,19)end
    screen.scrollablelist[i]:Kill();screen.list[i]=rows
    local list=screen.root:AddChild(ScrollableList(rows,360,399,24,1,nil,nil,nil,nil,nil,8,nil,nil,"GOLD"))
    list:SetPosition(0,40);screen.scrollablelist[i]=list
    if screen.current~=i then list:Hide()end
    applied=applied+1
   end
  end
  probe:Kill();screen._autoko_reviewed_articles=applied
  G.print("[Auto Korean] Existing reviewed Tree articles:",applied)
 end)
 return same,lines
end
