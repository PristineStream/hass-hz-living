// Node's built-in test runner uses the same UI and math as the browser.
const {test} = require("node:test")
const assert = require("node:assert/strict")
const fs = require("node:fs")
const vm = require("node:vm")
const path = require("node:path")
const document = {hidden:false,addEventListener(){},removeEventListener(){}}
const src = fs.readFileSync(path.join(__dirname, "../custom_components/hz_living/panel.js"), "utf8")
const {LivingPanel, gridBill, billHistory, monthCard, refreshReport, calendar, dayView} = vm.runInNewContext(
  src + "\n;({LivingPanel, gridBill, billHistory, monthCard, refreshReport, calendar, dayView})",
  {document,setInterval:()=>1,clearInterval(){},FormData:class {*[Symbol.iterator](){}}, HTMLElement:class {}, customElements:{get(){}, define(){}}}
)

test("an open form cannot overwrite another editor after a refresh", async () => {
  const form={querySelector:()=>({})}
  const panel=Object.create(LivingPanel.prototype)
  panel.$=()=>form
  panel.data={rev:1}
  let submitted
  panel.load=async op=>{submitted=op}
  panel.formSubmit(()=>({action:"save",total:10}))
  panel.data={rev:2}
  await form.onsubmit({preventDefault(){}})
  assert.equal(submitted.rev,1)
})

test("history retains this month, current selection, gaps and real zero",()=>{
  const data={today:"2026-05-10",months:{"2026-02":{water:{total:0}},"2026-04":{water:{total:5}}}}
  const html=billHistory(data,"water","2026-04")
  assert.match(html,/本月/)
  assert.match(html,/暂无账单/)
  assert.match(html,/¥0.00/)
  assert.match(html,/2026-04" aria-current="true"/)
  assert.deepEqual([...html.matchAll(/data-do="utility:water:([^"]+)"/g)].map(m=>m[1]),
    ["2026-05","2026-04","2026-03","2026-02"])
})

test("energy quantities are summed before display rounding",()=>{
  const calendar={}
  for(let i=1;i<=30;i++)calendar["2026-04-"+String(i).padStart(2,"0")]={power:{qty:1.001,total:1}}
  const data={today:"2026-05-10",calendar,months:{"2026-04":{power:{total:30,qty:30.03,source:"grid"}}}}
  assert.match(gridBill(data,"2026-04","power").note,/逐日合计 30.03/)
})

test("only an explicit click queries providers, preserving the selected month and filter",async()=>{
  const panel=Object.create(LivingPanel.prototype)
  const messages=[]
  const data={today:"2026-05-10",rev:2}
  panel.h={callWS:async msg=>{messages.push(msg.type);return {...data,refresh:{sources:{}}}}}
  panel.$=()=>({open:false})
  panel.render=()=>{}
  panel.notify=()=>{}
  panel.month="2026-04"
  panel.filter="charger"
  await panel.load()
  await Promise.all([panel.clickAction("reload"),panel.clickAction("reload")])
  assert.deepEqual(messages,["hz_living/ledger","hz_living/refresh"])
  assert.equal(panel.month,"2026-04")
  assert.equal(panel.filter,"charger")
  assert.equal(panel.loading,false)
})

test("a cooldown keeps the last report and the ledger, and releases the button",async()=>{
  const panel=Object.create(LivingPanel.prototype)
  const data={today:"2026-05-10",rev:2}
  const result={at:"07:45",sources:{}}
  let notice
  Object.assign(panel,{data,refreshResult:result,render(){},$:()=>({open:false}),notify:msg=>{notice=msg},
    h:{callWS:async()=>{throw new Error("请在 31 秒后再刷新")}}})
  await panel.clickAction("reload")
  assert.equal(notice,"请在 31 秒后再刷新")
  assert.equal(panel.data,data)
  assert.equal(panel.refreshResult,result)
  assert.equal(panel.refreshing,false)
  assert.equal(panel.loading,false)
})

test("a foreground refresh skips hidden views and open forms",async()=>{
  const panel=Object.create(LivingPanel.prototype)
  let open=false,calls=0
  panel.h={connected:true}
  panel.$=()=>({open})
  panel.load=(change,manual)=>{assert(!change&&!manual);calls++}
  document.hidden=true
  panel.autoRefresh()
  document.hidden=false
  open=true
  panel.autoRefresh()
  assert.equal(calls,0)
  open=false
  panel.autoRefresh()
  assert.equal(calls,1)
})

test("gas cutoff follows readings for the selected month, never a manual day",()=>{
  const data={today:"2026-12-26",calendar:{},manual:{},accounts:{},active_sources:[],
    months:{"2026-12":{gas:{source:"estimate",total:264.31,qty:85.26,last:"2026-12-25"}},
      "2026-11":{gas:{source:"manual",total:13,last:"2026-11-26"}}},
    gas:{"2026-12":{last:"2026-12-24",count:24,expected:25}}}
  assert.match(monthCard(data,"2026-12"),/已同步至 12月24日/)
  assert.doesNotMatch(monthCard(data,"2026-11"),/已同步至/)
  const panel=Object.create(LivingPanel.prototype)
  let details
  Object.assign(panel,{data,open:(title,html)=>{details=html}})
  panel.utility("gas","2026-12","summary")
  assert.match(details,/已同步至 12月24日/)
  assert.doesNotMatch(details,/2026-12-25/)
  panel.utility("gas","2026-11","summary")
  assert.doesNotMatch(details,/已同步至/)
  const result={sources:{gas:{status:"browser",advanced:true,last:"2026-12-24"}}}
  const report=refreshReport(false,result,data.today)
  assert.match(report,/浏览器[^<]*<time[^>]*>[^<]*12\/24/)
  assert.doesNotMatch(report,/查询失败|缓存至/)
})

test("shared views show bills and calendars without requiring account or edit data",async()=>{
  const main={}, dialog={open:false}
  const panel=Object.create(LivingPanel.prototype)
  const data={read_only:true,today:"2026-12-26",calendar:{"2026-12-25":{gas:{qty:1,total:3.1,source:"estimate"}}},
    gas:{},months:{"2026-12":{gas:{source:"manual",status:"paid",total:14,day:"2026-12-25"}}},due:0}
  let sheet
  Object.assign(panel,{data,month:"2026-12",filter:"all",shadowRoot:{},$:s=>s==="main"?main:dialog,
    open:(_title,body)=>{sheet=body}})
  panel.render()
  assert.match(main.innerHTML,/只读/)
  assert.match(main.innerHTML,/¥14\.00/)
  panel.refreshing=true
  panel.render()
  assert.doesNotMatch(main.innerHTML,/正在查询已接入的数据源/)
  assert.match(main.innerHTML,/正在读取账本/)
  panel.refreshing=false
  const restricted=/data-do="(record|edit|export|accounts|daily|settings|rate|provider|water-history)(:|")|\/config\/integrations|\/hangzhou-gas|选择电表|杭水登录/
  assert.doesNotMatch(main.innerHTML,restricted)
  for(const k of ["water","power","charger","gas"]){
    for(const tab of ["summary","history","daily"]){
      panel.utility(k,"2026-12",tab)
      assert.doesNotMatch(sheet,restricted)
      assert.match(sheet,/按日查看/)
    }
  }
  panel.daySheet("2026-12-25","gas","paid")
  assert.match(sheet,/已缴费/)
  assert.match(sheet,/data-do="utility:gas:2026-12"/)
  assert.doesNotMatch(sheet,restricted)
  for(const action of ["bills","due","help"]){
    panel.show(action)
    assert.doesNotMatch(sheet,restricted)
  }
  const calls=[]
  panel.h={callWS:async cmd=>{calls.push(cmd.type);return data}}
  await panel.clickAction("reload")
  await panel.load({action:"remove"})
  assert.deepEqual(calls,["hz_living/ledger"])
})

test("losing access clears cached bills and open details, even during a pending read",async()=>{
  const {panel,h,subscriptions}=livePanel()
  await new Promise(setImmediate)
  const main={innerHTML:"private"},dialog={open:true,innerHTML:"private",close(){this.open=false}}
  panel.$=s=>s==="main"?main:dialog
  let finish
  h.callWS=()=>new Promise(resolve=>{finish=resolve})
  const request=panel.load()
  await subscriptions[0].callback({kind:"access"})
  finish({today:"2026-12-26",read_only:true,months:{"2026-12":{}}})
  await request
  assert.ok(!panel.data)
  assert.match(main.innerHTML,/查看权限/)
  assert.ok(!dialog.open)
  assert.equal(dialog.innerHTML,"")
})

function livePanel(){
  const panel=Object.create(LivingPanel.prototype),subscriptions=[],messages=[]
  const dialog={open:true,scrollTop:155}
  const h={connected:true,callWS:async msg=>{messages.push(msg.type);return {today:"2026-12-26",gas:{"2026-12":{last:"2026-12-24"}},rev:1}},
    connection:{subscribeMessage:async (callback,msg)=>{
      const record={callback,type:msg.type,closed:false}
      subscriptions.push(record)
      return ()=>{record.closed=true}
    }}}
  const sheets=[]
  Object.assign(panel,{isConnected:true,toggleAttribute(){},render(){},$:()=>dialog,
    page:["utility","gas","2026-12","daily"],shadowRoot:{},
    show(...args){sheets.push(args);dialog.scrollTop=0}})
  panel.hass=h
  return {panel,h,subscriptions,messages,sheets,dialog}
}

test("push reloads the ledger and live sheets, preserving page, scroll and form drafts",async()=>{
  const {panel,h,subscriptions,messages,sheets,dialog}=livePanel()
  await new Promise(setImmediate)
  assert.equal(subscriptions[0]?.type,"hz_living/subscribe_gas")
  panel.hass={...h}
  assert.equal(subscriptions.length,1)
  const pushed=subscriptions[0].callback
  for(const page of [panel.page,["day","2026-12-24","gas","cost"],["utility","gas","2026-11","history"],["bills","all"],["composition"]]){
    panel.page=page
    sheets.length=0
    await pushed({})
    assert.deepEqual(sheets,[page])
    assert.equal(dialog.scrollTop,155)
  }
  sheets.length=0
  for(const name of ["edit","record","daily","settings","accounts","provider"]){
    panel.page=[name]
    await pushed({})
    assert.equal(sheets.length,0)
  }
  assert.deepEqual(messages,Array(12).fill("hz_living/ledger"))
  panel.disconnectedCallback()
  await new Promise(setImmediate)
  assert.equal(subscriptions[0].closed,true)
  await pushed({})
  assert.equal(messages.length,12)
  panel.connectedCallback()
  await new Promise(setImmediate)
  assert.equal(subscriptions.length,2)
  panel.disconnectedCallback()
})

test("multiple gas notices during manual refresh cause one follow-up local read",async()=>{
  const {panel,h,subscriptions,messages}=livePanel()
  await new Promise(setImmediate)
  const first=h.callWS
  let finish
  h.callWS=msg=>msg.type==="hz_living/refresh"?new Promise(resolve=>{finish=resolve}):first(msg)
  const click=panel.clickAction("reload")
  assert.equal(subscriptions.length,1)
  subscriptions[0].callback({})
  subscriptions[0].callback({})
  assert.equal(messages.length,1)
  finish({today:"2026-12-26",refresh:{at:"07:45",sources:{power:{status:"checked"}}}})
  await click
  assert.equal(messages.length,2)
  assert.equal(panel.refreshResult?.sources.power.status,"checked")
  assert.equal(panel.refreshResult?.sources.gas?.last,"2026-12-24")
  assert.match(refreshReport(false,panel.refreshResult,"2026-12-26"),/已同步至[^<]*<time[^>]*>12\/24/)
  assert.equal(panel.loading,false)
  panel.disconnectedCallback()
})

test("a replaced HA connection releases delayed subscriptions and ignores stale notices",async()=>{
  const {panel,h,subscriptions,messages}=livePanel()
  await new Promise(setImmediate)
  let delayed,oldPush,released=0
  const connection={subscribeMessage:cb=>new Promise(resolve=>{oldPush=cb;delayed=resolve})}
  panel.hass={...h,connection}
  await new Promise(setImmediate)
  assert.equal(subscriptions[0].closed,true)
  panel.hass=h
  await new Promise(setImmediate)
  delayed(()=>{released++})
  await new Promise(setImmediate)
  assert.equal(released,1)
  const count=messages.length
  await oldPush({})
  assert.equal(messages.length,count)
  await subscriptions[1].callback({})
  assert.equal(messages.length,count+1)
  panel.disconnectedCallback()
})

test("reconnecting while the previous ledger request is pending reads the new ledger",async()=>{
  const {panel,h,subscriptions}=livePanel()
  await new Promise(setImmediate)
  let finish
  h.callWS=()=>new Promise(resolve=>{finish=resolve})
  const pending=subscriptions[0].callback({})
  panel.hass={...h,connection:{...h.connection},callWS:async msg=>{
    assert.equal(msg.type,"hz_living/ledger")
    return {today:"2026-12-26",rev:8}
  }}
  finish({today:"2026-12-26",rev:7})
  await pending
  assert.equal(panel.data.rev,8)
  panel.disconnectedCallback()
})

test("water uses supplier periods and a separate receipt time, including gaps and payment status",()=>{
  const data={today:"2026-12-26",calendar:{},manual:{},accounts:{water:"已登记"},active_sources:[],gas:{},
    water_state:"ready",water_latest:"2026-11",water_received:"2026-12-26T10:02:00+08:00",due:34.2,
    months:{"2026-11":{water:{source:"water_bill",status:"due",total:34.2,qty:12}},
      "2026-09":{water:{source:"water_bill",status:"paid",total:0,qty:0}},
      "2026-08":{water:{source:"manual",status:"paid",total:10}}}}
  const latest=monthCard(data,"2026-11")
  assert.match(latest,/已同步至 2026年11月/)
  assert.match(latest,/待缴账单 <b>¥34.20/)
  assert.match(latest,/12.00 m³/)
  assert.match(monthCard(data,"2026-12"),/暂无账单/)
  assert.match(monthCard(data,"2026-12"),/已同步至 2026年11月/)
  assert.doesNotMatch(monthCard(data,"2026-09"),/已同步至 2026年11月/)
  assert.doesNotMatch(monthCard(data,"2026-08"),/已同步至/)
  let html
  const panel=Object.create(LivingPanel.prototype)
  Object.assign(panel,{data,open:(title,body)=>{html=body}})
  panel.utility("water","2026-11","summary")
  assert.match(html,/已同步至 2026年11月/)
  assert.match(html,/杭水账单/)
  assert.match(html,/待缴/)
  assert.match(html,/月费用不分摊到每日/)
  panel.utility("water","2026-12","summary")
  assert.match(html,/暂无账单/)
  assert.match(html,/data-do="utility:water:2026-11"/)
  assert.doesNotMatch(html,/¥34.20<\/div>/)
  panel.accounts()
  assert.match(html,/已同步至 2026年11月/)
  assert.match(html,/12月26日 10:02/)
  assert.match(html,/设置 → 设备与服务 → 杭州生活缴费 → 配置 → 杭水登录/)
  assert.match(html,/href="\/config\/integrations\/integration\/hz_living"/)
  assert.doesNotMatch(html,/连接当前账单|Docker|浏览器|<input/)
  const result={sources:{water:{status:"water_bill",last:"2026-11"}}}
  assert.match(refreshReport(false,result,data.today),/已同步至[^<]*<time[^>]*>2026年11月/)
  assert.doesNotMatch(refreshReport(false,{sources:{water:{status:"registered"}}},data.today),/需手动记账/)
})

test("water pushes update the right report and never replace a draft",async()=>{
  const {panel,h,subscriptions,sheets}=livePanel()
  await new Promise(setImmediate)
  const gas={status:"failed",last:"2026-12-20"}
  panel.refreshResult={sources:{gas}}
  h.callWS=async()=>({today:"2026-12-26",water_latest:"2026-11",gas:{}})
  panel.page=["utility","water","2026-11","history"]
  sheets.length=0
  await subscriptions[0].callback({kind:"water"})
  assert.deepEqual(sheets,[panel.page])
  assert.equal(panel.refreshResult.sources.gas,gas)
  assert.equal(panel.refreshResult.sources.water?.last,"2026-11")
  assert.equal(panel.refreshResult.sources.water?.status,"water_bill")
  panel.page=["edit","water"]
  sheets.length=0
  await subscriptions[0].callback({kind:"water"})
  assert.equal(sheets.length,0)
  panel.disconnectedCallback()
})

test("simultaneous gas and water pushes queue a single read preserving both updates",async()=>{
  const {panel,h,subscriptions,messages}=livePanel()
  await new Promise(setImmediate)
  let finish
  const first=h.callWS
  h.callWS=msg=>msg.type==="hz_living/refresh"?new Promise(resolve=>{finish=resolve}):
    first(msg).then(s=>({...s,water_latest:"2026-11"}))
  const click=panel.clickAction("reload")
  subscriptions[0].callback({kind:"water"})
  subscriptions[0].callback({})
  subscriptions[0].callback({kind:"water"})
  finish({today:"2026-12-26",refresh:{sources:{power:{status:"checked"}}}})
  await click
  assert.equal(messages.length,2)
  assert.equal(panel.refreshResult.sources.water?.last,"2026-11")
  assert.equal(panel.refreshResult.sources.gas?.last,"2026-12-24")
  assert.equal(panel.refreshResult.sources.power.status,"checked")
  panel.disconnectedCallback()
})

test("water connection uses only native HA options, with status and cache dates",()=>{
  assert.doesNotMatch(src,/listenWater|removeWaterListener|water_sync|连接当前账单/)
  const panel=Object.create(LivingPanel.prototype)
  let html
  const data={months:{},accounts:{water:"已登记"},water_latest:"2026-11",today:"2026-12-26"}
  Object.assign(panel,{data,open:(title,body)=>{html=body}})
  for(const [state,label] of Object.entries({unlinked:"未接入直连",ready:"最近查询成功",expired:"需重新登录",
    failed:"服务暂不可用",no_bills:"暂无账单",mismatch:"户号未匹配"})){
    data.water_state=state
    panel.accounts()
    assert.ok(html.includes(label),label)
    assert.match(html,/data-do="provider:water"/)
    if(["unlinked","ready"].includes(state))continue
    const result={sources:{water:{status:"water_"+state,last:"2026-11"}}}
    const report=refreshReport(false,result,data.today)
    assert.ok(report.includes(label),label)
    assert.match(report,/2026年11月/)
    assert.doesNotMatch(report,/已同步至/)
  }
})

test("real daily water readings never count as zero cost or replace a full statement",()=>{
  const data={today:"2026-12-26",calendar:{"2026-12-01":{water:{source:"water_meter",qty:0.123,total:null}},
    "2026-12-02":{water:{source:"water_meter",qty:0,total:null},power:{source:"estimate",qty:5,total:2.3}}},
    manual:{},accounts:{water:"已登记"},active_sources:[],gas:{},water_state:"ready",water_latest:"2026-12",
    months:{"2026-12":{water:{source:"water_bill",status:"paid",total:34.2,qty:12}}}}
  assert.equal(dayView(data,"2026-12-01","water").total,null)
  assert.equal(dayView(data,"2026-12-02","all").total,2.3)
  const water=calendar(data,"2026-12","water",false)
  assert.match(water,/m³ \/ 日/)
  assert.match(water,/0\.123/)
  assert.match(water,/0\.00 m³/)
  assert.doesNotMatch(water,/waterBill|月水费|¥34\.20|¥0\.00|暂无逐日用水量|日均费用/)
  assert.match(monthCard(data,"2026-12"),/¥34\.20/)
  assert.doesNotMatch(calendar(data,"2026-12","water",true),/m³ \/ 日/)
  const empty=calendar({...data,calendar:{}},"2026-12","water",false)
  assert.doesNotMatch(empty,/waterBill|月水费|¥34\.20/)
  assert.match(empty,/水费按月核对/)
  let html
  const panel=Object.create(LivingPanel.prototype)
  Object.assign(panel,{data,open:(title,body)=>{html=body}})
  panel.utility("water","2026-12","daily")
  assert.match(html,/0\.123 m³/)
  assert.match(html,/0\.00 m³/)
  assert.match(html,/12\.00 m³/)
  assert.doesNotMatch(html,/undefined|¥0\.00|日均费用|暂无逐日用水量/)
  panel.daySheet("2026-12-01","water","cost")
  assert.match(html,/0\.123 m³/)
  assert.match(html,/用水量/)
  assert.doesNotMatch(html,/undefined|¥0\.00|暂无逐日用水量/)
})

test("water reports the selected month's measured days separately from the last bill",()=>{
  const reading=qty=>({water:{source:"water_meter",qty,total:null}})
  const data={today:"2026-12-26",calendar:{"2026-11-30":reading(10),"2026-12-20":reading(0.025),
    "2026-12-24":reading(0),"2026-12-25":reading(0.17)},manual:{},gas:{},accounts:{water:"已登记"},
    active_sources:[],water_state:"ready",water_latest:"2026-11",
    months:{"2026-11":{water:{source:"water_bill",status:"paid",total:22,qty:8}}}}
  const card=monthCard(data,"2026-12")
  assert.match(card,/3 天 · 0\.195 m³/)
  assert.doesNotMatch(card,/¥0\.00|10\.195/)
  const panel=Object.create(LivingPanel.prototype)
  let html
  Object.assign(panel,{data,open:(title,body)=>{html=body}})
  panel.utility("water","2026-12","summary")
  assert.match(html,/3 天用量小计<\/dt><dd>0\.195 m³/)
  assert.match(html,/用量截至<\/dt><dd>12月25日/)
  assert.match(html,/账单已同步至 2026年11月/)
  assert.doesNotMatch(html,/¥0\.00|10\.195/)
  assert.match(monthCard(data,"2026-11"),/8\.00 m³/)
})

test("an unexpected credential field is never embedded in water registration",async()=>{
  const panel=Object.create(LivingPanel.prototype)
  let html
  const field={name:"password",required:true}
  Object.assign(panel,{data:{entry_id:"native"},open:(title,body)=>{html=body},$:()=>({}),
    h:{callApi:async(method,path,body)=>method==="DELETE"?{}:body.handler?{type:"menu",flow_id:"test"}:
      {type:"form",step_id:"water",data_schema:[field]}}})
  await panel.provider("water")
  assert.doesNotMatch(html,/<input|type="password"/)
  assert.match(html,/集成设置/)
  field.name="water_number"
  await panel.provider("water")
  assert.match(html,/name="water_number"/)
})

test("water estimates use reported daily costs and keep the payment calendar separate",()=>{
  const reading=(qty,total,water_rate=2.90)=>({water:{source:"estimate",qty,total,water_rate}})
  const data={today:"2026-12-26",calendar:{"2026-12-19":reading(0.287,0.83),
    "2026-12-23":reading(0,0),"2026-12-25":{...reading(0.235,0.68),power:{source:"estimate",total:1.20}}},
    manual:{},gas:{},accounts:{water:"已登记"},active_sources:[],water_state:"ready",water_latest:"2026-11",
    months:{"2026-12":{water:{source:"estimate",total:1.51,qty:0.522,last:"2026-12-25"}}}}
  const card=monthCard(data,"2026-12")
  assert.match(card,/3 天 · 0\.522 m³/)
  assert.match(card,/¥1\.51/)
  assert.match(card,/估算/)
  assert.match(card,/截至 12月25日/)
  const history=billHistory(data,"water","2026-12")
  assert.match(history,/¥1\.51/)
  assert.match(history,/估算 · 3 天/)
  assert.equal(dayView(data,"2026-12-25","all").total,1.88)
  assert.equal(dayView(data,"2026-12-25","water").total,0.68)
  assert.equal(dayView(data,"2026-12-20","water").total,null)
  assert.equal(dayView(data,"2026-12-23","water").total,0)
  assert.equal(dayView(data,"2026-12-25","water",true).total,null)
  const water=calendar(data,"2026-12","water",false)
  assert.doesNotMatch(water,/waterBill|月水费|3 天 · 0\.522 m³/)
  assert.match(water,/data-do="filter:gas"[^<]*>.*?<\/button><\/div>\s*<div class="calContent"><div class="calBody withReadings">/)
  assert.match(water,/日费小计<\/small><b>¥1\.51/)
  assert.match(water,/0\.235/)
  assert.match(water,/0\.68/)
  assert.match(water,/含估算/)
  assert.doesNotMatch(water,/暂无逐日用水量|仅用量/)
  assert.doesNotMatch(calendar(data,"2026-12","water",true),/¥1\.51|0\.235|含估算/)
  let html
  const panel=Object.create(LivingPanel.prototype)
  Object.assign(panel,{data,open:(title,body)=>{html=body}})
  panel.utility("water","2026-12","summary")
  assert.match(html,/3 天用量小计<\/dt><dd>0\.522 m³/)
  assert.match(html,/2\.90 元\/m³/)
  assert.match(html,/用量截至<\/dt><dd>12月25日/)
  assert.doesNotMatch(html,/账单用量|燃气|undefined|暂无账单/)
  panel.utility("water","2026-12","daily")
  assert.match(html,/¥0\.83<small>估算/)
  panel.daySheet("2026-12-25","water","cost")
  assert.match(html,/0\.235 m³/)
  assert.match(html,/2\.90 元\/m³/)
  assert.match(html,/¥0\.68/)
  data.calendar["2026-12-25"]=reading(0.235,0.85,null)
  data.months["2026-12"].water={source:"water_bill",total:5.8,qty:2,status:"paid",day:"2026-12-26"}
  panel.utility("water","2026-12","daily")
  assert.match(html,/分档计价/)
  assert.match(html,/¥<\/span>5\.80/)
  assert.match(html,/¥1\.68/)
  assert.match(html,/杭水账单/)
  assert.doesNotMatch(html,/2\.90 元\/m³/)
  assert.equal(dayView(data,"2026-12-26","water",true).total,5.80)
  assert.equal(dayView(data,"2026-12-26","water").total,null)
  assert.doesNotMatch(calendar(data,"2026-12","water",false),/waterBill|月水费|¥5\.80/)
  assert.match(calendar(data,"2026-12","water",true),/¥5\.80/)
  assert.match(monthCard(data,"2026-12"),/2\.00 m³/)
})

test("single-utility calendars share the cost, daily quantity and fee bar layout",()=>{
  const units={power:"kWh",charger:"kWh",gas:"m³",water:"m³"}
  const values={power:6.12,charger:23.43,gas:1.21,water:0.123}
  const rows=fn=>Object.fromEntries(Object.keys(values).map(k=>[k,fn(k)]))
  const data={today:"2026-12-06",months:{"2026-12":rows(()=>({status:"paid",day:"2026-12-05",total:19}))},
    calendar:{
      "2026-12-01":rows(k=>({source:"estimate",total:1,qty:values[k],reading:999,peak:0.1})),
      "2026-12-02":rows(()=>({source:"manual",total:4,qty:0})),
      "2026-12-03":rows(()=>({source:"meter",total:null,qty:1.75})),
      "2026-12-04":rows(()=>({source:"manual",total:0.3,qty:null}))
    }}
  const cell=(html,d)=>html.split('data-do="day:2026-12-0'+d+'"')[1].split("</button>")[0]
  for(const [kind,unit] of Object.entries(units)){
    const html=calendar(data,"2026-12",kind,false)
    assert.match(html,/class="calBody withReadings"/)
    assert.ok(html.includes("上行费用（元），下行用量（"+unit+"）"))
    assert.ok(cell(html,1).includes(values[kind]+" "+unit))
    assert.ok(cell(html,1).includes('class="dailyUsage">'+values[kind]+'</span>'))
    assert.match(cell(html,1),/1\.00<\/span>\s*<span class="dailyUsage">[^<]+<\/span>\s*<span class="mix" style="width:45\.5%"/)
    assert.ok(cell(html,1).includes("--c:var(--"+kind+")"))
    assert.match(cell(html,2),/dailyUsage">0\.00<\/span>\s*<span class="mix" style="width:77%"/)
    assert.match(cell(html,3),/missing">—<\/span>\s*<span class="dailyUsage">1\.75<\/span>\s*<span class="mix" style="width:0%"/)
    assert.doesNotMatch(cell(html,4),/dailyUsage">0|0\.00 (kWh|m³)/)
    assert.doesNotMatch(calendar(data,"2026-12",kind,true),/dailyUsage|withReadings|下行用量/)
  }
  assert.doesNotMatch(calendar(data,"2026-12","all",false),/dailyUsage|withReadings|下行用量/)
})

test("water calendar keeps the usage line and scales bars by the selected daily amount",()=>{
  const data={today:"2026-12-05",months:{"2026-12":{water:{total:5,source:"water_bill",status:"paid",day:"2026-12-02"}}},
    calendar:{
      "2026-12-01":{water:{total:1,qty:2,source:"manual"},power:{total:8,source:"estimate"}},
      "2026-12-02":{water:{total:4,qty:1,source:"estimate"}},
      "2026-12-03":{water:{total:0,qty:0,source:"estimate"}},
      "2026-12-05":{water:{total:0.01,qty:0.003,source:"estimate"}}
    }}
  const cell=(html,day)=>html.split('data-do="day:2026-12-0'+day+'"')[1].split("</button>")[0]
  const width=html=>Number(html.match(/class="mix" style="width:([\d.]+)%"/)?.[1])
  const water=calendar(data,"2026-12","water",false)
  assert.match(cell(water,1),/class="dailyUsage">2\.00</)
  assert.match(cell(water,1),/--c:var\(--water\)/)
  assert.equal(width(cell(water,1)),45.5)
  assert.equal(width(cell(water,2)),77)
  assert.match(cell(water,5),/flex:1;--c:var\(--water\)/)
  assert.ok(width(cell(water,5))>0&&width(cell(water,5))<width(cell(water,1)))
  for(const day of [3,4,6]){
    assert.equal(width(cell(water,day)),0)
    assert.doesNotMatch(cell(water,day),/--c:var\(--water\)/)
  }
  const all=cell(calendar(data,"2026-12","all",false),1)
  assert.match(all,/--c:var\(--water\)/)
  assert.match(all,/--c:var\(--power\)/)
  const paid=calendar(data,"2026-12","water",true)
  assert.equal(width(cell(paid,1)),0)
  assert.equal(width(cell(paid,2)),77)
  assert.doesNotMatch(paid,/dailyUsage/)
  for(const row of Object.values(data.calendar))row.water.total=null
  const usage=calendar(data,"2026-12","water",false)
  assert.equal(width(cell(usage,1)),77)
  assert.ok(width(cell(usage,2))<77)
  for(const row of Object.values(data.calendar))row.water.qty=0
  assert.doesNotMatch(calendar(data,"2026-12","water",false),/NaN|Infinity/)
})

test("water compares through actual meter dates and keeps calendar rounding separate",()=>{
  const check={start:"2026-09-03",end:"2026-11-02",days:61,expected:61,qty:1.72,estimate:4.99,
    meter_qty:1.72,meter_estimate:4.99,previous:4,current:6,bill_qty:2,bill_total:5.8,verified:true}
  const data={today:"2026-12-01",calendar:{"2026-11-01":{water:{source:"estimate",qty:.287,total:.83,water_rate:2.90}}},
    manual:{},gas:{},accounts:{water:"已登记"},active_sources:[],water_checks:{"2026-11":check},
    months:{"2026-11":{water:{source:"water_bill",total:5.8,qty:2,status:"paid",day:"2026-11-02"}}}}
  const panel=Object.create(LivingPanel.prototype)
  let html
  Object.assign(panel,{data,open:(title,body)=>{html=body}})
  const summary=()=>panel.utility("water","2026-11","summary")
  summary()
  assert.match(html,/抄表周期对账/)
  assert.match(html,/2026-09-03 至 2026-11-02/)
  assert.match(html,/61\/61 天/)
  assert.match(html,/¥4\.99/)
  assert.match(html,/账单 − 估算/)
  assert.match(html,/\+¥0\.81/)
  assert.match(html,/4 → 6 m³/)
  assert.match(html,/整方计费/)
  assert.match(html,/表底吻合/)
  assert.doesNotMatch(html,/\+¥4\.97|undefined/)
  assert.match(billHistory(data,"water","2026-11"),/表底估算 ¥4\.99 · 差额 \+¥0\.81/)
  Object.assign(check,{estimate:4.98})
  summary()
  assert.match(html,/按整个抄表周期舍入/)
  assert.match(html,/¥4\.98/)
  assert.match(html,/\+¥0\.81/)
  Object.assign(check,{days:60,estimate:4.35,qty:1.5})
  summary()
  assert.match(html,/缺 1 天/)
  assert.match(html,/表底估算/)
  assert.match(html,/\+¥0\.81/)
  assert.match(html,/¥4\.35/)
  assert.doesNotMatch(html,/\+¥1\.45/)
  Object.assign(check,{meter_qty:null,meter_estimate:null,verified:false})
  summary()
  assert.match(html,/表底待核对/)
  assert.match(html,/暂不计算差额/)
  assert.doesNotMatch(html,/\+¥1\.45/)
  Object.assign(check,{start:null,expected:null,verified:null})
  summary()
  assert.match(html,/缺上次抄表日/)
  assert.doesNotMatch(html,/NaN|null|undefined|\+¥1\.45/)
})

test("covered water months navigate to the actual statement and keep daily estimates",()=>{
  const data={today:"2026-12-01",calendar:{"2026-10-02":{water:{source:"estimate",qty:.287,total:.83,water_rate:2.90}}},
    manual:{},gas:{},accounts:{water:"已登记"},active_sources:[],months:{"2026-10":{water:{
      source:"water_settled",total:null,qty:.287,settled_in:"2026-11"}}}}
  const panel=Object.create(LivingPanel.prototype)
  let html
  Object.assign(panel,{data,open:(title,body)=>{html=body}})
  panel.utility("water","2026-10","summary")
  assert.match(html,/已计入 2026年11月账单/)
  assert.match(html,/data-do="utility:water:2026-11"/)
  assert.doesNotMatch(html,/暂无账单|暂无逐日用水量|¥0\.00|暂无水费数据/)
  const card=monthCard(data,"2026-10")
  assert.match(card,/已计入 11 月账单/)
  assert.doesNotMatch(card,/水费暂缺/)
  assert.match(billHistory(data,"water","2026-10"),/已计入 11 月账单/)
  assert.match(calendar(data,"2026-10","water",false),/¥0\.83/)
})

test("water history suppresses duplicate actions, reports gaps and resets after errors",async()=>{
  let finish,calls=0,loads=0
  const panel=Object.create(LivingPanel.prototype),box={}
  const dlg={open:true,querySelector:()=>box}
  const data={today:"2026-12-26",months:{},accounts:{water:"已登记"},water_state:"ready"}
  Object.assign(panel,{data,page:["accounts"],$:()=>dlg,h:{callWS:msg=>{
    assert.equal(msg.type,"hz_living/water_history")
    calls++
    return new Promise(resolve=>{finish=resolve})
  }},load:async()=>{loads++}})
  const pending=panel.clickAction("water-history")
  assert.match(box.innerHTML,/正在补查/)
  assert.match(box.innerHTML,/disabled/)
  await panel.clickAction("water-history")
  assert.equal(calls,1)
  finish({added:5,months:8,missing:7,partial:true})
  await pending
  assert.equal(loads,1)
  assert.match(box.innerHTML,/8 个月.*新增 5 天.*仍缺 7 天/)
  assert.doesNotMatch(box.innerHTML,/disabled/)
  panel.h.callWS=async()=>{throw Error("private detail")}
  await panel.clickAction("water-history")
  assert.match(box.innerHTML,/补查失败/)
  assert.doesNotMatch(box.innerHTML,/disabled|private detail/)
  panel.h.callWS=async()=>({added:0,months:0,missing:0,partial:false})
  await panel.clickAction("water-history")
  assert.match(box.innerHTML,/已齐全/)
})

test("TownGas detail uses provider bills and keeps daily estimates separate",()=>{
  const panel=Object.create(LivingPanel.prototype)
  panel.data={today:"2026-04-02",towngas:true,gas:{},manual:{},accounts:{gas:"港华燃气"},
    calendar:{},months:{"2026-04":{gas:{total:6.5,qty:1.8,source:"towngas",status:"paid"}}}}
  let html
  panel.open=(_,body)=>{html=body}
  panel.utility("gas","2026-04","summary")
  assert.match(html,/港华燃气 · 已缴/)
  assert.match(html,/港华账单/)
  assert.doesNotMatch(html,/杭州居民阶梯价/)
})

test("Yuhang statement shows the matching utility without Hangzhou login",()=>{
  const data={today:"2026-11-20",calendar:{},manual:{},accounts:{water:"已登记"},active_sources:[],gas:{},
    yuhang_water:true,water_state:"ready",water_latest:"2026-11",due:0,
    months:{"2026-11":{water:{source:"water_bill",status:"paid",total:14.25,qty:5}}}}
  let html
  const panel=Object.create(LivingPanel.prototype)
  Object.assign(panel,{data,open:(title,body)=>{html=body}})
  panel.utility("water","2026-11","summary")
  assert.match(html,/余杭水务账单/)
  assert.match(html,/已缴/)
  assert.doesNotMatch(html,/杭水登录|杭水直连|补查今年/)
})

test("Yuhang backfill reports records and months separately from daily water",async()=>{
  const panel=Object.create(LivingPanel.prototype)
  let note
  Object.assign(panel,{data:{yuhang_water:true},refreshSheet(){},load:async()=>{},
    $:()=>({open:false}),notify:s=>{note=s},h:{callWS:async msg=>{
      assert.equal(msg.type,"hz_living/water_history")
      return {provider:"yuhang",records:4,months:3,added:2,first:"2026-06",latest:"2026-08"}
    }}})
  await panel.waterHistory()
  assert.match(note,/返回 4 条，有效 3 个月（2026-06 至 2026-08），新增 2 个月/)
})

test("payment calendar separates dated payments, readings and undated statements",()=>{
 const data={today:"2026-12-27",calendar:{},months:{
  "2026-11":{gas:{total:7,status:"paid",source:"towngas",day:"2026-12-02"}},
  "2026-12":{water:{source:"water_bill",status:"paid",reading_day:"2026-12-02",total:0},
    power:{source:"grid",status:"unknown",total:50},
    gas:{source:"estimate",total:4}}}}
 const day=dayView(data,"2026-12-02","all",true)
 assert.equal(day.total,7)
 assert.equal(day.statements.length,1)
 assert.equal(dayView(data,"2026-12-02","water",true).total,null)
 const html=calendar(data,"2026-12","all",true)
 assert.match(html,/水费抄表 ¥0.00/)
 assert.match(html,/家庭电费 · 缴费状态未知/)
 assert.match(html,/暂无正式账单，不计入实缴/)
 const panel=Object.create(LivingPanel.prototype)
 let sheet
 Object.assign(panel,{data,open:(_,body)=>{sheet=body}})
 panel.daySheet("2026-12-02","water","paid")
 assert.match(sheet,/水费抄表/)
 assert.match(sheet,/不计入实缴/)
 assert.match(sheet,/utility:water:2026-12/)
})
