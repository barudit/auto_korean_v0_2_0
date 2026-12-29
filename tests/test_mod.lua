-- Mock client communication only, run in Lua 5.1 and LuaJIT.
local queue_messages={}
local original_console_print=print
local captured, callback, response, captured_client, captured_heartbeat
local post_init, prefab_init, text_hook
local scheduled, periodic = {}, {}
local options = {scope='new',ui=true,characters=true}
local world = {}
local hooks,clock={},10
function AddComponentPostInit(name,fn)hooks[name]=fn end
function world:DoTaskInTime(delay,fn) scheduled[#scheduled+1]={delay,fn} end
function world:DoPeriodicTask(period,fn,start) periodic[period]=fn end
function GetModConfigData(n)return options[n]end
function AddSimPostInit(fn)post_init=fn end
function AddPrefabPostInit(n,fn)prefab_init=fn end
function AddClassPostConstruct(path,fn)if path=="widgets/text"then text_hook=fn end end
GLOBAL={GetTime=function()return clock end,
 print=function(message)queue_messages[#queue_messages+1]=message;original_console_print(message)end,
 require=function()return{
  encode=function(p)captured=p.items;captured_client=p.client;captured_heartbeat=p.heartbeat;return 'mock-json-request'end,
  decode=function()return response end,
 }end,
 STRINGS={NAMES={BASE='Base Name',LOCAL='기존 한글'},RECIPE_DESC={},ACTIONS={},UI={},CHARACTERS={MOCK={DESCRIBE={}}}},
 TheWorld=world,TheNet={IsDedicated=function()return false end},
 TheSim={QueryServer=function(self,url,cb,method,body,timeout)
  assert(url=='http://127.0.0.1:18746/v1/lookup'and method=='POST'and body=='mock-json-request'and timeout==10);callback=cb
 end},
}
setmetatable(GLOBAL,{__index=_G})
-- These labels predate the constructor hook and must be found by HUD traversal.
local preexisting_ui={name='Text',shown=true,value='Existing interface label'}
function preexisting_ui:GetString()return self.value end
function preexisting_ui:SetString(v)self.value=v end
local dead_reads=0
local dead_ui={name='Text',shown=true,inst={IsValid=function()return false end}}
function dead_ui:GetString()dead_reads=dead_reads+1;error('destroyed TextWidget must not be read')end
function dead_ui:SetString(v)end
GLOBAL.ThePlayer={HUD={name='HUD',shown=true,children={[preexisting_ui]=true,[dead_ui]=true}}}
preexisting_ui.parent=GLOBAL.ThePlayer.HUD
if AUTO_KOREAN_LOAD_IN_DST then
 AUTO_KOREAN_LOAD_IN_DST('dst_auto_korean/modmain.lua',GLOBAL,{GetModConfigData=GetModConfigData,AddSimPostInit=AddSimPostInit,AddPrefabPostInit=AddPrefabPostInit,AddClassPostConstruct=AddClassPostConstruct,AddComponentPostInit=AddComponentPostInit})
else dofile('dst_auto_korean/modmain.lua')end
assert(type(text_hook)=='function')
local function make_text(value,parent)
 local widget={name='Text',shown=true,parent=parent,value=value}
 function widget:GetString()return self.value end
 function widget:SetString(v)self.value=v end
 text_hook(widget)
 return widget
end
local direct_ui=make_text('术式状态 · 右键拖动',{name='SpellStatusPanel',shown=true})
local chat_ui=make_text('Do not translate this chat',{name='ChatQueue',shown=true})
local input_ui=make_text('Do not translate input',nil)
input_ui.SetEditing=function()end
local s=GLOBAL.STRINGS
s.NAMES.NEW='Crystal Lantern';s.NAMES.DUPLICATE='Crystal Lantern';s.NAMES.FORMAT='Use %s';s.NAMES.CODE='a_key'
s.UI.MOCK_LABEL='Moonlit Workshop';s.CHARACTERS.MOCK.DESCRIBE.X='A lamp for the cold night.'
s.CHARACTERS.MOCK.ANNOUNCE_TEST='A new event begins.';s.CUSTOM_MOD_TEXT={TITLE='Registered custom title'}
-- A currently hovered object must be prioritized over the background scan.
GLOBAL.TheInput={GetWorldEntityUnderMouse=function()return{prefab='new'}end}
post_init();assert(periodic[.1]and periodic[2]and periodic[30])
for _,j in ipairs(scheduled)do if j[1]==1 then j[2]()end end
assert(captured_heartbeat==true and captured_client.name=='dst_auto_korean');callback('connected',true,200)
for _,j in ipairs(scheduled)do if j[1]==.4 then j[2]()end end
periodic[.1]()
assert(#captured==9 and captured_client.version:match('^%d+%.%d+%.%d+'))
assert(captured[1].context=='STRINGS.NAMES.NEW'and captured[1].priority==true)
-- Temporary Korean text must not finish a request; its actual draft arrives next.
response={results={}}
for i,item in ipairs(captured)do response.results[i]={state='pending',text='번역 중…'}end
callback('pending',true,200);assert(s.NAMES.NEW=='번역 중…')
periodic[.1]()
local tr={['Existing interface label']='기존 화면 문구',['术式状态 · 右键拖动']='술식 상태 · 우클릭으로 이동',['Crystal Lantern']='수정 등불',['Use %s']='사용: %s',['Moonlit Workshop']='달빛 작업장',
 ['A lamp for the cold night.']='추운 밤을 위한 등불.',['A new event begins.']='새로운 일이 시작됐어.',
 ['Registered custom title']='등록된 전용 제목'}
response={results={}}
for i,item in ipairs(captured)do assert(tr[item.text]);response.results[i]={state='ready',text=tr[item.text]}end
s.NAMES.DUPLICATE='Changed elsewhere'
callback('draft arrived',true,200)
assert(direct_ui:GetString()=='술식 상태 · 우클릭으로 이동')
assert(preexisting_ui:GetString()=='기존 화면 문구'and dead_reads==0)
assert(chat_ui:GetString()=='Do not translate this chat'and input_ui:GetString()=='Do not translate input')
assert(s.NAMES.NEW=='수정 등불'and s.NAMES.DUPLICATE=='Changed elsewhere')
assert(s.NAMES.FORMAT=='사용: %s'and s.NAMES.CODE=='a_key')
assert(s.NAMES.BASE=='Base Name'and s.NAMES.LOCAL=='기존 한글')
assert(s.UI.MOCK_LABEL=='달빛 작업장'and s.CHARACTERS.MOCK.ANNOUNCE_TEST=='새로운 일이 시작됐어.')
periodic[2]();periodic[.1]();assert(#captured==1 and captured[1].text=='Changed elsewhere')
response={results={{state='ready',text='예전 초벌',refresh_pending=true}}};callback('old draft',true,200)
assert(s.NAMES.DUPLICATE=='예전 초벌')
periodic[.1]();response={results={{state='ready',text='갱신된 초벌'}}};callback('fresh draft',true,200)
assert(s.NAMES.DUPLICATE=='갱신된 초벌')
-- Same Lua environment, new world: restore own source only and request fresh results.
local other={DoTaskInTime=world.DoTaskInTime,DoPeriodicTask=world.DoPeriodicTask}
GLOBAL.TheWorld=other;post_init()
assert(s.NAMES.NEW=='Crystal Lantern'and s.NAMES.LOCAL=='기존 한글')
assert(s.NAMES.DUPLICATE=='Changed elsewhere')
for _,j in ipairs(scheduled)do if j[1]==.4 then j[2]()end end
periodic[.1]();assert(#captured>=1)
for _,item in ipairs(captured)do assert(item.text~='번역 중…')end
print('Lua immediate draft and world refresh integration passed.')

-- Pending visible UI must not wait behind the entire background STRINGS scan.
response={results={}}
for i in ipairs(captured)do response.results[i]={state='ready',text='기존 문구'}end
callback('finish existing',true,200)
for i=1,96 do s.NAMES['BACKGROUND_'..i]='Background label '..i end
local urgent=make_text('Urgent visible screen label',{name='VisibleScreen',shown=true})
periodic[2]();periodic[.1]()
local seen_urgent=false
response={results={}}
for i,item in ipairs(captured)do
 if item.text=='Urgent visible screen label'then seen_urgent=true;response.results[i]={state='pending',text='번역 중…'}
 else response.results[i]={state='ready',text='일반 이름'}end
end
assert(seen_urgent);callback('pending visible',true,200)
periodic[.1]();seen_urgent=false;response={results={}}
for i,item in ipairs(captured)do
 if item.text=='Urgent visible screen label'then seen_urgent=true;response.results[i]={state='ready',text='눈앞의 화면 문구'}
 else response.results[i]={state='ready',text='일반 이름'}end
end
assert(seen_urgent,'Visible pending UI was buried behind background scan')
callback('visible ready',true,200);assert(urgent:GetString()=='눈앞의 화면 문구')
print('Visible UI pending retry priority passed.')

-- Long refinement must preserve the draft and leave the front of the queue free.
local late=make_text('A slowly refined tooltip',{name='VisibleScreen',shown=true})
periodic[2]();periodic[.1]()
local timers=#scheduled
response={results={}}
for i,item in ipairs(captured)do
 if item.text=='A slowly refined tooltip'then
  response.results[i]={state='ready',text='초벌 문구',refresh_pending=true,retry_seconds=2}
 else response.results[i]={state='ready',text='일반 문구'}end
end
callback('draft',true,200)
assert(late:GetString()=='초벌 문구'and #scheduled==timers+1)
local wake=scheduled[#scheduled]
assert(wake[1]==2)
periodic[2]();periodic[.1]()
response={results={}}
for i,item in ipairs(captured)do
 assert(item.text~='A slowly refined tooltip')
 response.results[i]={state='ready',text='다른 문구'}
end
callback('other labels',true,200)
wake[2]();periodic[.1]()
response={results={}}
for i,item in ipairs(captured)do
 response.results[i]={state='ready',text=item.text=='A slowly refined tooltip'and'다듬은 문구'or'다른 문구'}
end
callback('final',true,200)
assert(late:GetString()=='다듬은 문구')
-- A changed review fingerprint is applied on the next scan, not on every heartbeat.
periodic[30]();response={revision=string.rep('a',24)};callback('heartbeat',true,200)
periodic[30]();response={revision=string.rep('b',24)};callback('heartbeat',true,200)
periodic[2]();periodic[.1]();response={results={}}
for i,item in ipairs(captured)do
 response.results[i]={state='ready',text=item.text=='A slowly refined tooltip'and'검수자가 고친 문구'or'다른 문구'}
end
callback('correction',true,200)
assert(late:GetString()=='검수자가 고친 문구')
-- A recent LOOKAT carries no player text or names and preserves all original calls.
do
 local actor={prefab='wendy',components={}}
 local controller={inst=actor}
 local talk={inst=actor}
 actor.components.talker=talk
 function controller:DoAction(act,...)
  assert(self==controller and act.action.id=='LOOKAT')
  return true,nil,...
 end
 function talk:Say(script,...)return script,... end
 hooks.playercontroller(controller);hooks.talker(talk)
 local function examine(id,player)
  local ok,n,x=controller:DoAction({action={id='LOOKAT'},target={prefab=id,HasTag=function()return player end}},42)
  assert(ok and n==nil and x==42)
 end
 examine('archive_centipede_husk',false)
 local a,b,c=talk:Say("It's dead.",nil,7)
 assert(a=="It's dead."and b==nil and c==7)
 local utterance=make_text(a,{name='FollowText',shown=true,target=actor})
 periodic[2]();periodic[.1]()
 local seen=false;response={results={}}
 for i,item in ipairs(captured)do
  if item.text==a then
   assert(item.context=='DIALOGUE.WENDY.DESCRIBE.ARCHIVE_CENTIPEDE_HUSK')
   seen=true
  end
  response.results[i]={state='ready',text='죽었어.'}
 end
 callback('inspect',true,200);assert(seen and utterance:GetString()=='죽었어.')
 talk:Say(a);assert(talk._autoko_examine==nil)
 examine('player_name',true);talk:Say(a);assert(talk._autoko_examine==nil)
 examine('tent',false);clock=14;talk:Say(a);assert(talk._autoko_examine==nil)
 examine('campfire',false);talk:Say(a,nil,nil,nil,nil,nil,nil,'author')
 assert(not talk._autoko_game_speech and talk._autoko_examine==nil)
end
-- Slash in a human sentence is not a file path; shortcut labels are not prose.
local route=make_text('路线：地表 / 四季巨兽',{name='SuigintouDiaryPanel',shown=true})
local shortcut=make_text('Ctrl+V',{name='SkillBar',shown=true})
local filepath=make_text('images/icon.xml',{name='AssetLabel',shown=true})
periodic[2]();periodic[.1]();local route_seen=false;response={results={}}
for i,item in ipairs(captured)do
 assert(item.text~='Ctrl+V'and item.text~='images/icon.xml')
 if item.text=='路线：地表 / 四季巨兽'then route_seen=true end
 response.results[i]={state='ready',text='경로: 지상 / 사계절 거인'}
end
assert(route_seen);callback('route ready',true,200)
assert(route:GetString()=='경로: 지상 / 사계절 거인'and shortcut:GetString()=='Ctrl+V')
print('Human slash text and shortcut exclusion passed.')

local mixed=make_text('기존 한국어 地表 %s 10',{name='SuigintouDiaryPanel',shown=true})
periodic[2]();periodic[.1]();local mixed_seen=false;response={results={}}
for i,item in ipairs(captured)do
 if item.text=='기존 한국어 地表 %s 10'then mixed_seen=true end
 response.results[i]={state='ready',text='기존 한국어 지상 %s 10'}
end
assert(mixed_seen);callback('mixed ready',true,200)
assert(mixed:GetString()=='기존 한국어 지상 %s 10')
print('Mixed Korean and untranslated CJK UI capture passed.')

if NEW_NATIVE_LABEL then
 GLOBAL.LOC=LOC
 local single,multi,small,stale=NEW_NATIVE_LABEL(),NEW_NATIVE_LABEL(),NEW_NATIVE_LABEL(),NEW_NATIVE_LABEL()
 for _,widget in ipairs({single,multi,small,stale})do text_hook(widget)end
 local targets={
  ['Single line full original source']='달빛 작업장',
  ['Extended manual description with another line']='가나다라 마바사아 자차카타',
  ['Tiny label']='이 문구는 너무 길어서 한 줄로 표시할 수 없다',
  ['Reused label']='다른 문구',
 }
 assert(single:SetTruncatedString('Single line full original source',120,nil,true)==false)
 assert(single:GetString()~='Single line full original source')
 assert(multi:SetMultilineTruncatedString('Extended manual description with another line',2,{115,115},nil,true)==2)
 small:SetTruncatedString('Tiny label',55,nil,true)
 stale:SetTruncatedString('Reused label',60)
 stale:SetString('교체됨')
 periodic[2]();periodic[.1]()
 local seen={}
 response={results={}}
 for i,item in ipairs(captured)do
  seen[item.text]=true
  response.results[i]={state='ready',text=targets[item.text] or '기타'}
 end
 for source,_ in pairs(targets)do assert(seen[source],source)end
 callback('native labels ready',true,200)
 assert(single:GetString()=='달빛 작업장' and single.size<25 and single:GetRegionSize()<=120)
 local w,h=multi:GetRegionSize()
 assert(multi:GetString():gsub('%s','')=='가나다라마바사아자차카타',multi:GetString())
 assert(w<=115 and h<=50 and not multi._autoko_overflow,tostring(w)..'/'..tostring(h))
 assert(small._autoko_overflow and small:GetString()==targets['Tiny label'])
 assert(stale:GetString()=='교체됨')
 periodic[30]()
 assert(captured_client.layout.fit>=2 and captured_client.layout.overflow==1)
 local auto=NEW_NATIVE_LABEL()
 text_hook(auto)
 auto:SetAutoSizingString('Single line full original source',220,false)
 assert(auto:GetString()=='달빛 작업장' and auto:GetRegionSize()<=220)
 assert(auto.target_font_size==25)
 single:SetString('복원')
 assert(single.size==25 and not single._autoko_box and not single._autoko_overflow)
 multi:SetSize(24)
 multi:SetString('다른 크기')
 assert(multi.size==30)
 small:SetTruncatedString('Tiny label',900,nil,true)
 assert(small.size==25 and not small._autoko_overflow and small:GetString()==targets['Tiny label'])
 GLOBAL.LOC=nil
end

-- A ticking counter must not keep thousands of completed strings alive.
do
 local counter=make_text('Timer tick 1',{name='ClockPane',shown=true})
 for tick=1,257 do
  local input='Timer tick '..tick
  counter:SetString(input)
  periodic[.1]()
  response={results={}}
  local found=false
  for i,item in ipairs(captured)do
   if item.text==input then found=true end
   response.results[i]={state='ready',text='남은 시간 '..tick,numeric_form=item.text==input}
  end
  assert(found,input)
  callback('numeric sample',true,200)
  assert(counter:GetString()=='남은 시간 '..tick)
 end
 counter:SetString('Timer tick 256')
 assert(counter:GetString()=='남은 시간 256')
 counter:SetString('Timer tick 1')
 assert(counter:GetString()=='Timer tick 1')
 counter:SetString('종료')
end
-- The cap bounds active requests, not the lifetime number translated in a world.
for i=1,21000 do s.NAMES['LARGE_MOD_'..i]='Large mod label '..i end
periodic[2]();periodic[.1]();response={results={}}
for i in ipairs(captured)do response.results[i]={state='ready',text='대규모 모드 이름'}end
callback('completed capped batch',true,200)
local messages_before=#queue_messages
periodic[2]()
assert(#queue_messages>messages_before,'Completed requests did not release capacity for remaining installed mods')
print('Active queue capacity is released after completion.')

local reserved=make_text('New screen while background cap is full',{name='ReservedUI',shown=true})
periodic[2]();periodic[.1]();local reserved_seen=false;response={results={}}
for i,item in ipairs(captured)do
 if item.text=='New screen while background cap is full'then reserved_seen=true end
 response.results[i]={state='ready',text='화면 우선 공간 확인'}
end
assert(reserved_seen,'Background cap prevented a new visible screen from being queued')
callback('reserved UI ready',true,200);assert(reserved:GetString()=='화면 우선 공간 확인')
print('Background scan leaves capacity for newly opened screens.')
