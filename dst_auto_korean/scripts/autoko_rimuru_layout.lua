-- Native Rimuru guide only: keep the original font and expose every translated word.
return function(G, add_post)
    local type, pairs, ipairs, pcall = G.type, G.pairs, G.ipairs, G.pcall
    local floor, min, max = G.math.floor, G.math.min, G.math.max
    local concat = G.table.concat
    local function split(probe, value, width, height, size)
        local function measure(text)
            if type(probe._autoko_measure)=="function"then return probe:_autoko_measure(text)end
            probe:ResetRegionSize()
            probe.inst.TextWidget:SetString(text)
            return probe:GetRegionSize()
        end
        local chars={}
        for ch in value:gmatch("[%z\1-\127\194-\244][\128-\191]*")do chars[#chars+1]=ch end
        local rows,first={},1
        while first<=#chars do
            local newline=first
            while newline<=#chars and chars[newline]~="\n"do newline=newline+1 end
            local last=newline-1
            if last<first then
                rows[#rows+1]={raw=chars[first],text=""};first=first+1
            else
                local lo,hi,best=first,last,first
                while lo<=hi do
                    local mid=floor((lo+hi)/2)
                    local w=measure(concat(chars,"",first,mid))
                    if w<=width then best=mid;lo=mid+1 else hi=mid-1 end
                end
                -- Prefer a whole word; split a single oversized word only if needed.
                if best<last and chars[best]~=" "and chars[best+1]~=" "then
                    for i=best,first,-1 do
                        if chars[i]==" "or chars[i]=="\t"then best=i;break end
                    end
                end
                -- Consume following spaces into this source line; displayed text trims them.
                while best<last and (chars[best+1]==" "or chars[best+1]=="\t")do best=best+1 end
                local stop=best==last and newline<=#chars and newline or best
                rows[#rows+1]={raw=concat(chars,"",first,stop),text=concat(chars,"",first,best):gsub("[ \t\r]+$","")}
                first=stop+1
            end
        end
        local chunks,displayed,raw_lines,text_lines={},{},{},{}
        local function finish()
            if #raw_lines==0 then return end
            chunks[#chunks+1]=concat(raw_lines);displayed[#displayed+1]=concat(text_lines,"\n")
            raw_lines,text_lines={},{}
        end
        for _,row in ipairs(rows)do
            local candidate=(#text_lines>0 and concat(text_lines,"\n").."\n"or"")..row.text
            local _,h=measure(candidate)
            if #raw_lines>0 and h>height then finish()end
            raw_lines[#raw_lines+1]=row.raw;text_lines[#text_lines+1]=row.text
        end
        finish()
        if #chunks==0 then chunks[1]="";displayed[1]=""end
        return chunks,displayed
    end
    add_post("widgets/rimuru_guidebook",function(guide)
        if guide._autoko_paged_guide then return end
        guide._autoko_paged_guide=true
        local refresh=guide.Refresh
        local function arm(body)
            if body._autoko_reflow or type(body.GetString)~="function" then return end
            local width,height=body:GetRegionSize()
            if width<=0 or height<200 or type(body.font)~="string" then return end
            -- The art has transparent bottom padding; reserve paper space for navigation.
            local original_height=height
            height=min(540,max(160,height-80))
            local original_pos=body:GetPosition()
            body:SetRegionSize(width,height)
            body:SetPosition(original_pos.x,original_pos.y+(original_height-height)/2,original_pos.z)
            local size=body:GetSize()
            local function show(index)
                local pages=body._autoko_pages
                if not pages or not body.inst:IsValid() then return end
                index=max(1,min(#pages,index));body._autoko_page=index
                local setter=body._autoko_base_set or body.SetString
                setter(body,(body._autoko_display_pages or pages)[index]);body._autoko_shown=body:GetString()
                local nav=body._autoko_pager
                if nav then
                    nav.count:SetString(index.." / "..#pages)
                    if index==1 then nav.prev:Disable()else nav.prev:Enable()end
                    if index==#pages then nav.next:Disable()else nav.next:Enable()end
                end
            end
            body._autoko_show_page=show
            body._autoko_reflow=function(value)
                if not value:find("[\234-\237][\128-\191][\128-\191]")then return end
                if body._autoko_full_translation==value then show(body._autoko_page or 1);return end
                local Text=G.require("widgets/text")
                local probe=Text(body.font,size);probe:Hide();probe:EnableWordWrap(false)
                -- GetSize is already scaled for this locale.
                probe.inst.TextWidget:SetSize(size)
                local good,pages,displayed=pcall(split,probe,value,width,height,size)
                probe:Kill()
                if not good then return end
                body._autoko_full_translation=value;body._autoko_pages=pages;body._autoko_display_pages=displayed
                body:EnableWordWrap(false)
                if #pages>1 and not body._autoko_pager then
                    local Widget=G.require("widgets/widget")
                    local TextButton=G.require("widgets/textbutton")
                    local nav=guide.content:AddChild(Widget("AutoKoreanGuidePager"))
                    local pos=body:GetPosition();nav:SetPosition(pos.x,-260)
                    nav.prev=nav:AddChild(TextButton());nav.prev:SetText("◀ 앞부분");nav.prev:SetTextSize(21);nav.prev:SetPosition(-110,0)
                    nav.next=nav:AddChild(TextButton());nav.next:SetText("뒷부분 ▶");nav.next:SetTextSize(21);nav.next:SetPosition(110,0)
                    nav.count=nav:AddChild(Text(G.BODYTEXTFONT,20,""));nav.count:SetColour(.28,.20,.12,1)
                    nav.prev:SetOnClick(function()show((body._autoko_page or 1)-1)end)
                    nav.next:SetOnClick(function()show((body._autoko_page or 1)+1)end)
                    body._autoko_pager=nav
                end
                if body._autoko_pager then
                    if #pages>1 then body._autoko_pager:Show()else body._autoko_pager:Hide()end
                end
                show(1)
            end
            body._autoko_reflow(body:GetString())
        end
        guide.Refresh=function(self,...)
            local result=refresh(self,...)
            -- Copy children first: arming a long body adds its pager to content.
            local children={}
            for key,value in pairs(self.content.children or{})do children[#children+1]=type(key)=="table"and key or value end
            for _,body in ipairs(children)do if type(body)=="table"then arm(body)end end
            return result
        end
        -- Construction already called the original Refresh on some mod versions.
        local children={}
        for key,value in pairs(guide.content and guide.content.children or{})do children[#children+1]=type(key)=="table"and key or value end
        for _,body in ipairs(children)do if type(body)=="table"then arm(body)end end
    end)
    return split -- hidden native measurement is separately regression-tested.
end
