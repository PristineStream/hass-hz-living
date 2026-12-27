// Standalone HA panel. Only numeric readings and validated dates come from the ledger.
const labels={power:"家庭电费",charger:"充电桩电费",water:"水费",gas:"燃气费"}
const brief={...labels,power:"家用电",charger:"充电桩"}
const kinds=Object.keys(labels)
const providers={power:"国家电网",charger:"国家电网",water:"杭州水务",gas:"杭州燃气"}
const units={power:"kWh",charger:"kWh",water:"m³",gas:"m³"}
const provider=(data,k)=>k==="water"&&data.yuhang_water?"余杭水务":k==="gas"&&data.towngas?"港华燃气":providers[k]
const source={towngas:"港华账单",estimate:"估算",daily:"日费合计",grid:"国网账单",water_bill:"杭水账单",water_meter:"用水量",meter:"仅用量",manual:"已录入",entity:"账单实体",live:"月累计"}
const icons={
 down:"m6 9 6 6 6-6",check:"m5 13 5 5 10-12",
 person:"M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM15 9a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM5 19c1-6 13-6 14 0",
 receipt:"M5 3h14v18l-3.5-2-3.5 2-3.5-2L5 21V3Zm4 5h6m-6 4h4",
 menu:"M3 6h18M3 12h18M3 18h18",add:"M12 5v14M5 12h14",left:"m15 6-6 6 6 6",right:"m9 6 6 6-6 6",
 tune:"M3 7h5m4 0h9M3 17h10m4 0h4 M12 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
 water:"M12 2C10 6 5 10 5 14a7 7 0 0 0 14 0c0-4-5-8-7-12ZM8 14q0 3 3 3",
 charger:"M3 21h12M5 21V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v16M10 7 7.5 11h3L8 15M13 11h1.5A1.5 1.5 0 0 1 16 12.5v4a2 2 0 0 0 4 0V10m-2-5v2m4-2v2m-4 0h4v1a2 2 0 1 1-4 0z",
 power:"m14 2-11 12h8l-1 8 11-13h-8z",
 gas:"M12 22a8 8 0 0 0 8-8c0-3-1-5-3-7 0 2-1 3-2 3 0-4-2-6-5-8 1 6-6 7-6 12a8 8 0 0 0 8 8Zm0 0a3.5 3.5 0 0 1-3.5-3.5C8.5 16 11 15 12 13c1 2 3.5 3 3.5 5.5A3.5 3.5 0 0 1 12 22Z",
 export:"M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",close:"M6 6l12 12M18 6 6 18",
 refresh:"M20 10a8 8 0 1 0-1 7M20 4v6h-6",pin:"M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0ZM15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
 edit:"M4 16 16 4q2-2 4 0t0 4L8 20l-5 1zM14 6l4 4",calendar:"M4 5h16v16H4zM4 10h16M8 3v4M16 3v4",
 arrow:"M6 18 18 6M7 6h11v11",info:"M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 11v6m0-10v.4"
}
const icon=(k,n=19)=>`<svg width="${n}" height="${n}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[k]}"/></svg>`
const btn=(id,k,label)=>`<button data-do="${id}" title="${label}" aria-label="${label}">${icon(k)}</button>`
function refreshButton(busy){
 const name=busy?"正在刷新":"手动刷新"
 return `<button data-do="reload" aria-label="${name}" title="${name}" aria-busy="${!!busy}" ${busy?"disabled":""}>${icon("refresh")}<span>${busy?"刷新中":"刷新"}</span></button>`
}
const waterStates={unlinked:"未接入直连",ready:"最近查询成功",expired:"需重新登录",failed:"服务暂不可用",no_bills:"暂无账单",mismatch:"户号未匹配"}
const waterNeedsAttention=state=>["expired","failed","mismatch"].includes(state)
function refreshReport(busy,result,today){
 if(busy)return `<div class="refreshBox pending" role="status">正在查询已接入的数据源…</div>`
 if(!result)return ""
 const notes={synced:"已同步至",browser:"浏览器读数",manual:"手动记账",registered:"户号已登记",water_bill:"已同步至",local:"已读取本地值",entity:"已请求更新实体",cached:"仅读取缓存",unavailable:"数据源不可用",timeout:"查询超时",failed:"查询失败"}
 return `<div class="refreshBox" role="status">
  <div class="spread"><b>刷新结果 <small>${esc(result.at)}</small></b>${btn("dismiss-refresh","close","收起刷新结果")}</div>
  <div class="refreshList">${kinds.map(k=>{
   const {status,last,advanced}=result.sources[k]||{}
   const water=k==="water"&&last?.length===7
   const state=k==="water"&&status?.startsWith("water_")?status.slice(6):null
   const checked=status==="checked",warning=waterNeedsAttention(state)||["failed","timeout","unavailable","cached"].includes(status)
   const fresh=status==="water_bill"||status==="synced"||checked&&advanced
   const note=checked?(last?(advanced?"更新至":"无新读数"):"已查询，暂无读数"):(waterStates[state]||notes[status]||"暂无数据")
   const date=water?periodLabel(last):last&&last.slice(0,4)===today.slice(0,4)?short(last):last
   return `<div data-source="${k}"><b><i class="dot" style="--c:var(--${k})"></i>${labels[k]}</b>
    <small class="${warning?"problem":fresh?"fresh":""}">${note}${last?` <time datetime="${esc(last)}" title="${water?"最近账期":"最近读数"} ${esc(last)}">${warning?"· 缓存至 ":fresh?"":"· 截至 "}${esc(date)}</time>`:""}</small></div>`
  }).join("")}</div></div>`
}
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))
const pad=n=>String(n).padStart(2,"0")
const shift=(m,i)=>new Date(Date.UTC(+m.slice(0,4),+m.slice(5)-1+i,1)).toISOString().slice(0,7)
const at=(m,i)=>m+"-"+pad(i)
const last=m=>new Date(Date.parse(shift(m,1)+"-01")-86400000).getUTCDate()
const fmt=n=>n==null?"—":Number(n).toLocaleString("zh-CN",{minimumFractionDigits:2,maximumFractionDigits:2})
const yuan=n=>n==null?"—":"¥"+fmt(n)
const short=d=>d.slice(5).replace("-","/")
const sum=items=>{let a=Object.values(items).filter(x=>x.total!=null);return a.length?a.reduce((s,x)=>s+Math.round(x.total*100),0)/100:null}

const css=`:host{
 --bg:#f5f5f7;--card:#fff;--text:#1c1c1e;--sub:#696971;--faint:#8d8d95;
 --hair:#e9e9ed;--soft:#f3f3f6;--chip:#eeeef1;--on:#fff;--active:#eaf3ff;
 --blue:#0066d6;--tint:#007aff;--green:#12764c;--red:#c13831;--orange:#ad4c04;
 --power:#3978fa;--charger:#22b36c;--water:#0eb6bb;--gas:#ff8c32;
 --shadow:0 2px 9px rgb(22 25 42 / 3%),0 1px 2px rgb(22 25 42 / 2%);
 --round:24px;--pad:26px;
 font:15px/1.45 -apple-system,BlinkMacSystemFont,"SF Pro Text","Helvetica Neue",Arial,"PingFang SC","Microsoft YaHei",sans-serif;
 font-variant-numeric:tabular-nums;-webkit-font-smoothing:antialiased;
 background:var(--bg);display:block;color:var(--text);height:100%;overflow:auto;container-type:inline-size;color-scheme:light;
}
:host([dark]){
 color-scheme:dark;--bg:#070708;--text:#f7f7f9;--card:#1c1c1e;--sub:#b7b7be;--faint:#9b9baa;
 --hair:#38383b;--soft:#29292c;--chip:#303034;--on:#535358;--active:#142f4d;
 --blue:#69afff;--green:#4dd997;--red:#ff766c;--orange:#ffb16c;
 --power:#5e93ff;--charger:#43cb85;--gas:#ffa24d;--water:#33ced0
}
*{box-sizing:border-box}button,input,select,a{font:inherit;color:inherit;min-width:0}
button,a{padding:0;display:inline-flex;flex-shrink:0;align-items:center;justify-content:center;gap:6px;min-height:44px;min-width:44px;
 border:0;border-radius:13px;background:none;text-decoration:none;cursor:pointer;-webkit-tap-highlight-color:transparent;
 touch-action:manipulation;transition:background-color .15s ease,opacity .12s ease,box-shadow .15s ease}
button:active,a:active{opacity:.55}button:disabled{opacity:.4;cursor:default}
:focus-visible{outline:3px solid var(--blue);outline-offset:1px;z-index:1}
h1,h2,h3,p{margin:0}h1{font-size:31px;line-height:1.2;letter-spacing:-.03em;font-weight:720}
h2{font-size:20px;letter-spacing:-.025em;line-height:1.35}h3{font-size:16px}
b,strong{font-weight:620}small,.muted{font-size:13px;color:var(--sub);font-weight:400}small{display:block}
svg{display:block;flex:none}a,.link,.iconBtn{color:var(--blue);font-weight:500}i{font-style:normal}
main{max-width:1210px;margin:auto;padding:32px 32px calc(30px + env(safe-area-inset-bottom))}
.flex,.spread,.name,.tools,.monthNav,.entry,.legend,.chip,.pill,.tagline{display:flex;align-items:center;gap:10px}
.spread,.entry{justify-content:space-between}.name,.flex>div,.spread>div{min-width:0}
header{display:grid;grid-template-columns:minmax(0,1fr) max-content minmax(0,1fr);align-items:center;gap:12px;margin-bottom:26px}
header .flex{gap:12px}header .flex small{margin-top:5px;display:flex;align-items:center;gap:4px}
.tools [data-do=reload]{padding:0 9px}
.tools [aria-busy=true] svg{animation:turn 1s linear infinite}
@keyframes turn{to{transform:rotate(360deg)}}
.refreshBox{margin-bottom:16px;padding:4px 20px 17px;background:var(--card);border-radius:19px;box-shadow:var(--shadow);font-size:15px}
.refreshBox.pending{padding-block:14px;color:var(--blue)}
.refreshBox .spread small{display:inline;margin-left:5px}.refreshBox button{color:var(--sub);margin-right:-12px}
.refreshList{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:13px 12px;padding-top:7px}
.refreshList b{display:flex;gap:7px;align-items:center;font-size:14px}.refreshList small{margin-top:4px}
.refreshList .problem{color:var(--orange)}.refreshList .fresh{color:var(--green)}.refreshList time{white-space:nowrap}
@container(max-width:1060px){.tools [data-do=reload] span{display:none}.tools [data-do=reload]{padding:0}}
@container(max-width:850px){.refreshList{grid-template-columns:1fr 1fr}.refreshBox{padding-inline:15px;margin-bottom:12px}}
@container(max-width:365px){header .tools button.primary{padding-inline:8px;gap:2px}.refreshList small{font-size:12px}}
header [data-do=menu]{margin-left:-10px;color:var(--text)}.tools{justify-content:end;gap:5px}.tools button{color:var(--blue);border-radius:26px;font-weight:500}
.tools button[data-do=accounts]{padding:0 12px}.tools button.primary,.primary{background:#066ce0;color:white;font-weight:600;padding:0 17px;border-radius:24px;min-height:44px}
.monthNav{background:var(--card);border-radius:30px;box-shadow:var(--shadow);padding:1px;gap:0;color:var(--blue)}
.monthNav button{border-radius:100%}.monthNav label{position:relative;color:var(--text);font-size:16px;display:flex;align-items:center;gap:6px;justify-content:center;width:max-content;min-width:148px;white-space:nowrap;flex:none;padding:0 10px;line-height:1.25}
.monthNav label b{flex:none;white-space:nowrap;word-break:keep-all}.monthNav{white-space:nowrap}.sheetNav b{white-space:nowrap}
.monthNav label svg{color:var(--sub)}.monthNav select,.selectMask{position:absolute;inset:0;width:100%;opacity:0;cursor:pointer}
.monthNav label:focus-within{outline:2px solid var(--blue)}.monthNav label{min-height:42px}
.grid{display:grid;grid-template-columns:minmax(340px,.84fr) minmax(0,1.46fr);gap:20px;align-items:stretch}
section{background:var(--card);border-radius:var(--round);padding:var(--pad);box-shadow:var(--shadow);min-width:0}
.overview{padding-bottom:6px}.overviewTop{gap:14px;padding-bottom:16px}
.totalLabel{font-size:16px;color:var(--sub);font-weight:500}
.amount{font-size:clamp(35px,4cqw,51px);letter-spacing:-.045em;line-height:1.2;font-weight:650;margin:7px 0 8px;overflow-wrap:anywhere}
.amount span{font-size:.62em;margin-right:4px;font-weight:590}
.tagline{font-size:13px;gap:6px;color:var(--sub);flex-wrap:wrap}.ring{width:clamp(92px,9.2cqw,111px);height:auto;position:relative;border-radius:50%}
.ring>svg{width:100%;height:auto;transform:rotate(-90deg)}.centerIcon{position:absolute;inset:0;display:grid;place-content:center;text-align:center}.centerIcon b{font-size:21px;letter-spacing:-.03em}.centerIcon small{font-size:12px}
.utility,.eventRow{display:flex;width:100%;justify-content:start;gap:13px;text-align:left;min-height:69px;padding:1px 0;border-radius:0}
.utility .rowBody,.eventRow .rowBody{display:flex;align-items:center;gap:10px;flex:1;min-width:0;padding:11px 0}
.utility+.utility .rowBody,.eventRow+.eventRow .rowBody{border-top:1px solid var(--hair)}
.utility[data-do="utility:water"] .rowBody{gap:6px}
.rowBody b{font-size:16px}.rowBody .num b{font-size:18px;letter-spacing:-.025em}.num{margin-left:auto;text-align:right;min-width:0;overflow-wrap:anywhere}
.rowBody small{margin-top:2px}.utility .itemStatus{display:inline;margin-left:6px;font-size:12px}.utility .through{white-space:nowrap}
@container(max-width:365px){.utility .rowBody{gap:6px}.utility .through{font-size:12px}}.rowBody>svg,.chev{color:var(--faint)}.badge{display:grid;place-items:center;flex:none;width:43px;height:43px;border-radius:13px;color:white;box-shadow:inset 0 1px 1px #ffffff30}
.badge.power{background:linear-gradient(155deg,#579bff,#2664f6)}.badge.water{background:linear-gradient(155deg,#43ded6,#00a1af)}.badge.gas{background:linear-gradient(150deg,#ffb337,#ff6826)}
.badge.charger{background:linear-gradient(145deg,#39ce83,#0aa35e)}.badge.charger svg{fill:none;stroke-width:1.9}
.badge svg{fill:white;stroke-width:1;fill-rule:evenodd}
.dueRow{display:flex;align-items:center;width:100%;border-top:1px solid var(--hair);border-radius:0;margin-top:9px;min-height:56px;gap:9px;font-size:14px}
.dueRow>svg:first-child{color:var(--sub)}.dueRow small,.dueRow b{margin-left:auto}.dueRow b{color:var(--orange)}
.calendar{grid-column:2;grid-row:1 / 3;display:flex;flex-direction:column;gap:19px;padding-bottom:22px}
.calContent{display:contents}.calPeriod{display:none}
.calTop{min-height:32px}.calTop h2{display:flex;align-items:baseline;gap:8px}.calTop h2 small{letter-spacing:0;font-size:13px}.calTop .flex{gap:4px}.calTop button,.chart .spread button{font-size:14px;min-height:44px;margin-block:-6px}.calTop .flex button:last-child,.chart .spread button{margin-right:-8px}
.segment{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;border-radius:13px;gap:2px;background:var(--chip);padding:3px}
.segment button{border-radius:10px;font-size:14px;line-height:1.25;min-height:38px;font-weight:480;position:relative}.segment button[aria-pressed=true]{background:var(--on);font-weight:600;box-shadow:0 2px 5px #0001,0 0 1px 1px #00000008}
.dot{width:9px;height:9px;border-radius:50%;background:var(--c);flex:none;display:inline-block}
.legend{gap:10px;flex-wrap:wrap;color:var(--sub);font-size:12px}.legend>span{display:inline-flex;align-items:center;gap:5px}
.calBody{flex:1;display:flex;flex-direction:column;min-height:0}
.weekdays,.week{display:grid;grid-template-columns:repeat(7,minmax(0,1fr))}
.weekdays span{text-align:center;color:var(--sub);font-size:13px;padding:1px 0 12px}
.week{border-top:1px solid var(--hair);flex:1;min-height:77px}
.cell{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;min-width:0;position:relative;padding:6px 1px 8px;border-radius:14px;margin:3px 1px}
.cell .date{font-size:16px;line-height:28px;min-width:28px;height:28px;font-weight:500;border-radius:50%;display:inline-block;position:relative}
.cell.today .date{color:var(--card);background:var(--blue);font-weight:600}
.cell.future{color:var(--faint)}.cell[data-selected]{background:var(--active)}
.cell .cost{font-size:clamp(13px,1.25cqw,16px);line-height:1.25;letter-spacing:-.015em;font-weight:590;max-width:100%;overflow-wrap:anywhere}
.cell .cost.big{font-size:12px}.cell .cost.missing{color:var(--faint);font-weight:400}.cell .cost.zero{color:var(--sub);font-weight:400}
.mix{height:5px;display:flex;gap:1px;border-radius:9px;overflow:hidden;max-width:85%;margin-top:1px}.mix i{min-width:3px;background:var(--c)}
.eventDot{display:flex;gap:3px;position:absolute;top:3px;left:calc(100% + 1px)}.eventDot i{width:6px;height:6px;border-radius:50%;background:var(--orange)}.eventDot i.paid{background:var(--green)}.eventDot i.statement{background:var(--blue)}.statementMark{font-size:11px;color:var(--blue);font-weight:600}
.calInfo{border-top:1px solid var(--hair);padding-top:19px;display:grid;grid-template-columns:repeat(3,minmax(0,1fr))}
.calInfo>div{text-align:center;min-width:0}.calInfo>div+div{border-left:1px solid var(--hair)}
.calInfo b{display:block;font-size:21px;letter-spacing:-.025em;margin-top:4px;overflow-wrap:anywhere}.calInfo small{white-space:normal}
.calFoot{color:var(--sub);text-align:center;font-size:12px}.calFoot button{font-size:12px;color:var(--blue);min-height:30px;margin:-8px auto}
.chart{grid-row:2;display:flex;flex-direction:column;gap:17px}.chart .spread h2{display:flex;gap:7px;align-items:baseline}
.bars{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:2px;flex:1}
.bar{flex-direction:column;gap:8px;border-radius:10px;justify-content:end;font-size:12px;min-width:0;letter-spacing:-.025em;overflow-wrap:anywhere;padding-block:3px}
.bar b{font-weight:510;max-width:100%}.bar .track{height:90px;border-radius:6px;width:56%;max-width:34px;display:flex;flex-direction:column-reverse;position:relative;background:var(--soft);overflow:hidden}
.bar .track i{background:var(--c);width:100%}.bar small{font-size:12px}.bar.current b,.bar.current small{font-weight:650;color:var(--blue)}
footer{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:13px 4px;color:var(--sub);font-size:13px}footer .flex{gap:4px}
dialog{padding:0;max-width:none;max-height:90dvh;width:min(494px,calc(100% - 24px));border:0;border-radius:25px;color:var(--text);background:var(--bg);box-shadow:0 20px 90px #0002;overscroll-behavior:contain}
dialog::backdrop{background:#15151c55;backdrop-filter:blur(4px);-webkit-backdrop-filter:blur(4px)}
dialog[open]{animation:appear .18s ease-out}@keyframes appear{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:none}}
.sheetHead{display:grid;grid-template-columns:44px minmax(0,1fr) 44px;align-items:center;position:sticky;top:0;padding:10px 12px;z-index:4;background:color-mix(in srgb,var(--bg) 91%,transparent);backdrop-filter:blur(22px);-webkit-backdrop-filter:blur(22px)}
.sheetHead h2{font-size:18px;text-align:center;letter-spacing:-.01em}.sheetHead [data-do=close] svg{background:var(--chip);border-radius:50%;padding:6px;width:30px;height:30px}.sheetHead [data-do=back]{color:var(--blue)}
.sheetBody{padding:0 19px calc(18px + env(safe-area-inset-bottom))}.sheetBody>p{margin:12px 4px}.sheetBody .primary{width:100%;margin-top:12px}.sheetBody .entry{width:100%;text-align:left;padding:8px 13px;min-height:54px;gap:9px;background:var(--card)}
.sheetBody .entry+.entry{margin-top:4px}.sheetBody .segment{margin-block:16px}
.group{border-radius:18px;background:var(--card);margin:12px 0;padding:0 16px;overflow:hidden}.group h3{padding:15px 0 4px}
.group .entry{padding:9px 0;border-radius:0;margin:0!important;font-size:14px}.group .entry+.entry{border-top:1px solid var(--hair)}
.group .entry span{min-width:0}.group .entry>b{margin-left:auto}.group .entry b small{font-size:12px}
.group .entry .dateLabel{color:var(--sub);min-width:62px}.group .entry b{font-size:15px}.group .entry .num{max-width:50%}
.group .entry small{font-size:12px}.entry>svg:last-child{color:var(--faint)}.group .eventRow{min-height:64px}
.historyList .entry[aria-current=true] .billMonth{color:var(--blue);font-weight:600}
.historyList .billMonth{display:flex;align-items:center;gap:6px;white-space:nowrap}
.historyList .thisMonth{background:var(--active);color:var(--blue);font-size:11px;font-weight:500;border-radius:7px;padding:2px 6px}
.historyList small{margin-top:3px}
.group .rowBody{padding:10px 0}.group .rowBody b,.group .rowBody .num b{font-size:15px}
.group .badge{width:36px;height:36px;border-radius:11px}.group .badge svg{width:21px;height:21px}
.headAmount{text-align:center;padding:6px 0 12px}.headAmount .amount{font-size:40px;margin:4px 0}.headAmount .badge{margin:2px auto 10px}
.sheetNav{display:flex;align-items:center;justify-content:space-between;gap:8px}.sheetNav button{color:var(--blue);font-size:14px}.sheetNav b{font-size:15px}
.groupTitle{margin:23px 4px 8px;font-size:14px;color:var(--sub);font-weight:500}
.sheetBody .actions{display:flex;gap:10px;margin:12px 0}.actions button,.alt{background:var(--card);font-weight:550;color:var(--blue);flex:1;padding:0 10px;border-radius:15px;font-size:14px}
.note{font-size:13px;color:var(--sub);margin:10px 3px;line-height:1.6}.note a{min-height:26px}
.stats{display:flex;flex-wrap:wrap;justify-content:space-between;padding:12px 0;gap:9px}.stats>div{flex:1;text-align:center}.stats b{font-size:17px;line-height:1.8;font-weight:600}
.tier{padding:15px 16px}.meterTrack{display:flex;width:100%;height:9px;background:var(--soft);border-radius:5px;overflow:hidden;margin:12px 0 9px}.meterTrack div{background:var(--c);border-radius:5px}
dl{margin:0}dl>div{display:flex;justify-content:space-between;align-items:center;text-align:right;gap:10px;min-height:47px;padding:9px 0;font-size:14px}dl>div+div{border-top:1px solid var(--hair)}dt{text-align:left;color:var(--sub)}dd{margin:0;max-width:64%;overflow-wrap:anywhere}
.noData{text-align:center;color:var(--sub);padding:22px 6px;font-size:14px}
form label{font-size:14px;display:grid;gap:6px;min-width:0;margin:13px 0}
form .spread label{flex:1}input,form select{width:100%;background:var(--card);font-size:16px;border-radius:13px;min-height:46px;border:1px solid var(--hair);padding:9px 11px}
details summary{padding:10px 0;color:var(--blue);cursor:pointer}
.danger,[role=alert]{color:var(--red);font-size:14px}.danger{margin-top:10px}[role=alert]:not(:empty){padding:12px 18px}
.warn{margin:0 0 16px;border-radius:15px;background:var(--card);color:var(--orange);font-size:14px;padding:12px 16px}.notice{background:var(--text);color:var(--card);position:fixed;bottom:30px;left:50%;transform:translateX(-50%);border-radius:24px;z-index:5;box-shadow:var(--shadow);padding:12px 18px}.notice:empty{display:none}
@media(hover:hover){.bar:hover,.cell:hover,.segment button:not([aria-pressed=true]):hover,.monthNav button:hover{background:var(--active)}.utility:hover .rowBody b,.eventRow:hover .rowBody b,.entry:hover,.dueRow:hover,.link:hover{color:var(--blue)}.tools button:hover{background:var(--active)}.tools button.primary:hover,.primary:hover{background:#005ac1}.ring:hover{opacity:.82}}
@media(prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
@container(max-width:1060px){main{padding:24px 20px}.grid{gap:15px;grid-template-columns:minmax(322px,.87fr) minmax(0,1.38fr)}section{--pad:20px;--round:21px}.tools{gap:2px}.tools button[data-do=accounts]{padding:0 7px}.calendar{gap:17px}.cell .cost{font-size:13px}.bar b{font-size:11px}.cell .date{font-size:15px}.utility{gap:11px}.badge{width:40px;height:40px}}
@container(max-width:850px){main{max-width:700px;margin:auto;padding:20px 17px calc(26px + env(safe-area-inset-bottom))}header{display:flex;flex-wrap:wrap;justify-content:space-between;gap:12px;margin-bottom:15px}header .flex small{margin-top:3px}h1{font-size:26px}.tools{gap:5px}.tools button[data-do=accounts]{padding:0 10px}.monthNav{order:3;width:100%;justify-content:space-between}.monthNav label{flex:1}.grid{grid-template-columns:minmax(0,1fr);gap:15px}.calendar,.chart{grid-column:1;grid-row:auto}.utility{min-height:65px}.utility .rowBody{padding:10px 0}.overviewTop{padding-bottom:8px}.ring{width:95px}.amount{font-size:43px}.week{min-height:75px}.cell .cost{font-size:14px}.chart{gap:15px}.bar b{font-size:12px}.bar .track{height:86px}.dueRow{margin-top:6px;min-height:50px}.overview{padding-bottom:4px}}
@container(max-width:540px){main{padding:16px 12px calc(20px + env(safe-area-inset-bottom))}section{--pad:18px;--round:21px}header{gap:12px;margin-bottom:12px}.tools button[data-do=accounts]{padding:0 2px}.tools .primary{padding:0 13px}.tools{gap:1px}header .flex{gap:5px}header [data-do=menu]{margin-left:-8px}header h1{font-size:24px}header .flex small{font-size:12px}header .tools .accountText{display:none}
.grid{gap:12px}.overviewTop{padding-bottom:8px}.overviewTop .amount{font-size:39px}.ring{width:89px}.ring .centerIcon b{font-size:18px}
.calendar{padding:18px 10px;gap:14px}.calTop{padding:0 7px}.calTop h2{font-size:19px}.calTop .flex{gap:0}.calendar .segment{margin:0 3px}.segment button{gap:5px;font-size:13px}.segment .dot{width:7px;height:7px}
.week{min-height:68px}.weekdays span{font-size:12px;padding-bottom:7px}.cell{gap:5px;padding:4px 0 7px;margin:1px 0;border-radius:10px}.cell .date{font-size:15px;min-width:25px;height:25px;line-height:25px}.cell .cost{font-size:12px;letter-spacing:-.025em}.cell .cost.big{font-size:11px}.eventDot{left:100%;top:1px}.eventDot i{width:5px;height:5px}.calInfo{padding-top:14px}.calInfo b{font-size:18px}.calInfo small{font-size:12px}.mix{height:4px}.calFoot{font-size:12px}.sheetBody{padding-inline:14px}
dialog{width:100%;border-radius:25px 25px 0 0;margin:auto auto 0;max-height:93dvh}.sheetHead{padding-top:16px}.sheetHead:before{content:"";height:5px;background:var(--hair);border-radius:3px;position:absolute;left:calc(50% - 18px);width:36px;top:7px}.group{padding-inline:13px}.group .entry .dateLabel{min-width:52px}.group .rowBody small{font-size:12px}.notice{min-width:60%;text-align:center}footer{font-size:12px;margin:8px 2px;gap:5px}footer .flex{gap:0}.sheetBody .entry{font-size:14px}}
@container(max-width:365px){main{padding-inline:7px}.calendar{padding-inline:3px}.segment .dot{display:none}.overview{padding-inline:13px}.ring{width:76px}.overviewTop .amount{font-size:33px}.calInfo b{font-size:16px}.cell .cost{font-size:11px}.calTop h2 small{display:none}.tagline{font-size:12px}.tools .primary{padding-inline:11px}.chart{padding-inline:10px}.bar b{font-size:11px}.cell .cost.big{font-size:10px}header h1{font-size:22px}.group .rowBody b,.group .rowBody .num b{font-size:14px}}
.chart .legend{justify-content:space-between;column-gap:4px}.chart .legend>span{white-space:nowrap}
.sheetBody .segment.bills button,.calendar .segment button{white-space:nowrap}
.sheetBody .segment.bills button{font-size:13px}
.cell .cost.meter{color:color-mix(in srgb,var(--water),var(--text) 45%);font-size:clamp(11px,3.05cqw,14px)}
.cell .dailyUsage{font-size:clamp(11px,2.8cqw,13px);line-height:1.15;max-width:100%;overflow-wrap:anywhere;margin-top:-2px;color:var(--sub)}
.withReadings .week{min-height:96px}
.withReadings .cell{gap:3px;padding-block:4px 6px}
.withReadings .mix{flex:none}
@container(max-width:540px){.withReadings .week{min-height:78px}.withReadings .cell{gap:2px;padding-block:3px 5px}}
.calFoot .monthlyLink{min-height:36px;gap:3px}
.billRows{border-radius:16px;background:var(--soft);padding-inline:14px}
.billRows button{display:flex;align-items:center;width:100%;gap:10px;padding:10px 0;text-align:left;border-radius:0;font-size:14px}
.billRows button+button{border-top:1px solid var(--hair)}
.billRows button>span{min-width:0;flex:1}.billRows button>svg{color:var(--faint)}
.billRows small{margin-top:3px;font-size:12px}.billRows .spread{flex-wrap:wrap;gap:2px 8px}
.billRows .name{gap:6px;font-weight:600}.billRows .name,.billRows b{white-space:nowrap}
.billNote{padding:11px 12px;background:var(--soft);border-radius:12px;color:var(--sub);font-size:13px;line-height:1.6;margin-bottom:7px}
.billNote strong{color:var(--text)}
@container(max-width:420px){.billRows{padding-inline:10px}.billRows button{gap:5px;font-size:13px}.billRows small{font-size:11px}}
@container(max-width:420px){.calendar .segment button{font-size:12px;gap:3px}}
@container(max-width:365px){.sheetNav b{font-size:14px}.chart .legend{font-size:11px}.sheetBody .segment.bills button{font-size:12px}}
@container(min-width:851px) and (max-width:920px){.tools .accountText{display:none}}.sheetBody .segment{position:sticky;top:64px;z-index:3}
.segment button:after{content:"";position:absolute;inset:-3px 0}
.sheetBody .actions{gap:8px}.sheetBody .actions button{min-height:44px}
.stats b{font-size:16px}.group .rowBody>span.num{flex-shrink:0}
.group .rowBody>span:first-child{min-width:0}
@container(max-width:850px){
 .calTop{gap:6px;flex-wrap:wrap}.calTop h2 small{display:none}
 .calPeriod{position:relative;display:flex;align-items:center;gap:3px;min-height:44px;margin-block:-6px;color:var(--blue);font-size:14px;font-weight:500;white-space:nowrap}
 .calPeriod:focus-within{outline:2px solid var(--blue);border-radius:8px}
 .calPeriod select{font-size:16px;padding:0;border:0;appearance:none}
 .utility .rowBody>span:first-child{min-width:0}.utility .through{white-space:normal;text-wrap:balance}
 .calFoot{display:grid;grid-template-columns:1fr 44px;align-items:center}
 .calFoot>span{text-wrap:balance}
 .calFoot .legend{grid-column:1/-1}
 .calFoot [data-do=help]{min-height:44px;margin:0}
 .calFoot .monthlyLink{min-height:44px;margin:0}
 .calendar .segment button,.sheetBody .segment button{min-height:44px}
 .segment button:after{inset:0}
 .calTop .flex button:last-child,.chart .spread button{margin-right:0}
 .monthNav label{min-height:44px}
}
@container(max-width:420px){.calTop [data-do=now]{display:none}}
@container(max-width:365px){.calTop h2{font-size:17px}.calTop .link,.calPeriod{font-size:13px;gap:2px}}
@container(max-width:540px){.sheetBody .segment{top:70px}.chapter{margin-top:12px}.calFoot{font-size:12px}.group .rowBody{gap:7px}.group .eventRow{gap:9px}.sheetBody .group .entry{gap:5px}}
`
const flowText={"step": {"init": {"title": "生活缴费 · 账号接入", "menu_options": {"power": "家庭用电 · 国家电网", "charger": "充电桩 · 独立电表", "water": "水费 · 缴费户号", "gas": "燃气 · 杭州燃气或港华燃气"}}, "power": {"title": "登录国家电网", "description": "使用网上国网的登录手机号和密码。由本机 state_grid 社区集成验证并保存登录摘要。请在可信网络中操作，电表同步后可设置家庭和充电桩电表。", "data": {"phone": "网上国网手机号", "password": "网上国网密码"}}, "sms": {"title": "国网新设备验证", "description": "请输入国网发送的短信验证码。", "data": {"verification_code": "6 位验证码"}}, "meter": {"title": "分配国网电表", "description": "按户号尾号和本月用量核对。共用家庭电表时，充电桩选「不使用国网电表」。未选用的旧表自动快照会清除，手工记录保留。选择电表会替代该项自选实体。", "data": {"meter": "家庭用电", "charger_meter": "充电桩"}}, "gas": {"title": "燃气账户", "description": "选择已有的杭州燃气或港华燃气账户。新增港华账户请先在设备与服务中配置港华燃气。", "data": {"gas_id": "燃气账户"}}, "new_gas": {"title": "添加杭州燃气账户", "description": "将通过本机杭州燃气集成核验户号和地址，并在 HA 中添加该账户。", "data": {"user_number": "燃气用户编号", "address": "燃气账单上的用气地址"}}, "water": {"title": "水费户号", "description": "当前{status}。请填写完整缴费户号。余杭用户请先配置余杭水务集成，户号一致时自动读取月账单。杭州水务用户保存后可在集成配置中选择「杭水登录」。也可绑定水费实体或手工记账。", "data": {"water_number": "水费缴费户号", "clear": "取消本地户号登记"}}}, "error": {"invalid_phone": "请填写 11 位手机号", "invalid_auth": "账户信息验证失败，请核对输入", "cannot_connect": "暂时无法连接服务商", "invalid_water": "请输入 5 至 32 位的水费户号，可包含字母、数字和连字符", "invalid_verification_code": "验证码未通过，请重新登录", "rk001_rate_limit": "国网登录次数受限，请稍后再试", "grid_login": "国网未能完成登录，请先在网上国网核对账户和安全验证", "duplicate_meter": "两项不能选同一块电表。共表时只选家庭用电即可。"}, "abort": {"not_ready": "请等生活缴费启动完成再打开", "syncing": "国网电表尚未同步。同步完成后请重新打开账号接入，分配家庭与充电桩电表。", "conflict": "账本已更新，请重新打开配置", "provider_busy": "已有该账户或登录流程失效，请重新打开配置", "missing_provider": "请先安装对应的国家电网或杭州燃气集成", "duplicate_source": "已有自选实体使用了同一电表。请先在「自选水电实体」中调整。"}}
const colors=k=>`--c:var(--${k})`
const dot=k=>`<i class="dot" style="${colors(k)}" aria-hidden="true"></i>`
const badge=k=>`<span class="badge ${k}">${icon(k,24)}</span>`
const waterQty=v=>Number(v).toLocaleString("zh-CN",{minimumFractionDigits:2,maximumFractionDigits:6})
const quantityValue=(k,v)=>k==="water"?waterQty(v):fmt(v)
const quantity=(k,v)=>v==null?"—":quantityValue(k,v)+" "+units[k]
const bigAmount=v=>`<div class="amount">${v==null?"—":"<span>¥</span>"+fmt(v)}</div>`
const periodLabel=m=>m.slice(0,4)+"年"+Number(m.slice(5))+"月"
const dateLabel=d=>Number(d.slice(5,7))+"月"+Number(d.slice(8))+"日"
const stepDay=(d,n)=>new Date(Date.parse(d)+86400000*n).toISOString().slice(0,10)
const filterKeys=k=>kinds.includes(k)?[k]:kinds
const centsSum=arr=>arr.length?arr.reduce((n,x)=>n+Math.round(x*100),0)/100:null
const round=n=>Math.round(n*100)/100
const status=(it,today)=>it?.status==="paid"?"已缴":it?.status==="due"?(it.day&&it.day<today?"逾期":"待缴"):it?.source==="water_bill"?"已出账":it?.source==="water_settled"?`已计入 ${Number(it.settled_in.slice(5))} 月账单`:it?.qty!=null&&it.total==null?"仅用量":source[it?.source]||"暂无账单"
const pairs=rows=>`<dl>${rows.filter(([,v])=>v!=null).map(([k,v])=>`<div><dt>${k}</dt><dd>${v}</dd></div>`).join("")}</dl>`
// A reading is evidence for a statement, never for a transfer of funds.
function statementInfo(it){
 if(!it||it.source==="manual"||it.total==null)return null
 if(it.issued_day)return {day:it.issued_day,label:"出账"}
 const day=it.reading_day||it.read_at
 return day?{day,label:"抄表"}:null
}
function paymentRows(data,m,filter){
 const rows=filterKeys(filter).map(k=>{
  const it=data.months[m]?.[k]
  if(it?.source==="estimate"&&it.total!=null){
   return `<button data-do="utility:${k}:${m}"><span><span class="spread"><span class="name">${dot(k)}${labels[k]} · 仅有估算</span></span>
    <small>暂无正式账单，不计入实缴</small></span>${icon("right",15)}</button>`
  }
  if(it?.total==null||!["water_bill","grid","towngas","manual","entity"].includes(it.source))return ""
  const info=statementInfo(it)
  const state=it.status==="paid"?"已缴":it.status==="due"?"待缴":"缴费状态未知"
  const when=it.day?(it.status==="due"?"到期日 ":"缴费日 ")+it.day:
   (info?info.label+"日 "+info.day+" · ":"")+"未提供缴费日"
  return `<button data-do="utility:${k}:${m}"><span><span class="spread"><span class="name">${dot(k)}${labels[k]} · ${state}</span><b>${yuan(it.total)}</b></span>
   <small>${esc(when)}</small></span>${icon("right",15)}</button>`
 }).join("")
 return rows?`<div class="billRows"><small>本期费用 · 按账期列示</small>${rows}</div>`:""
}
function dayView(data,d,filter,paidOnly=false){
 const keys=filterKeys(filter)
 const readings=data.calendar[d]||{}
 const events=[],statements=[]
 for(const [m,items] of Object.entries(data.months)){
  for(const k of keys){
   const it=items[k]
   if(it?.day===d)events.push({...it,m,k})
   if(it&&!it.day){
    const info=statementInfo(it)
    if(info?.day===d)statements.push({...it,m,k,label:info.label})
   }
  }
 }
 const fees={}
 for(const k of keys){
  const amount=paidOnly?centsSum(events.filter(e=>e.k===k&&e.status==="paid").map(e=>e.total)):readings[k]?.total
  if(amount!=null)fees[k]=amount
 }
 return {d,readings,events,statements,fees,total:centsSum(Object.values(fees)),estimate:!paidOnly&&keys.some(k=>readings[k]?.source==="estimate")}
}
const datesIn=(m)=>Array.from({length:last(m)},(_,i)=>at(m,i+1))
// Compare a closed grid statement to its own dated amounts only. A missing
// day or a disabled estimate is never a zero or a settlement adjustment.
function gridBill(data,m,k){
 const item=data.months[m]?.[k]
 if(item?.source!=="grid"||item.total==null||m>=data.today.slice(0,7))return null
 const rows=datesIn(m).map(d=>data.calendar[d]?.[k])
 const priced=rows.filter(row=>row?.total!=null)
 const total=centsSum(priced.map(r=>r.total))
 const missing=rows.length-priced.length
 const label=priced.some(r=>r.source==="manual")?"日费小计":"逐日估算"
 const diff=missing?null:centsSum([item.total,-total])
 const off=data[k+"_mode"]==="off"&&!priced.length
 const comparison=off?"本机估算已关闭":missing?`缺 ${missing} 天日费`
   :diff===0?"与账单一致":`账单差额 ${diff>0?"+":"−"}${yuan(Math.abs(diff))}`
 const qty=rows.every(r=>r?.qty!=null)?rows.reduce((sum,row)=>sum+row.qty,0):null
 const usage=item.qty!=null&&qty!=null?`账单用量 ${fmt(item.qty)} 度，逐日合计 ${fmt(qty)} 度。`:""
 const note=missing?"只合计有金额的日期，月费用以国网账单为准。":"月费用采用国网账单，差额不分摊到每天。"
 return {count:priced.length,days:rows.length,label,
  summary:`${label} ${yuan(total)} · ${comparison}`,
  note:`<strong>${comparison}</strong><br>${usage}${note}`,bill:item.total}
}
function gridBillRows(data,m,filter){
 const rows=filterKeys(filter).map(k=>{
  const check=gridBill(data,m,k)
  if(!check)return ""
  return `<button data-do="utility:${k}:${m}:daily">
   <span><span class="spread"><span class="name">${dot(k)}${labels[k]}</span><b>国网账单 ${yuan(check.bill)}</b></span>
   <small>${check.summary} · ${check.count}/${check.days} 天</small></span>${icon("right",15)}</button>`
 }).join("")
 return rows?`<div class="billRows">${rows}</div>`:""
}
function composition(items){
 const total=sum(items)
 const count=Object.values(items).filter(x=>x.total!=null).length
 let cursor=0,segments=""
 if(total>0)for(const k of kinds){
   const v=items[k]?.total
   if(!v)continue
   const length=v*100/total, gap=length>=99.999?0:Math.min(1.15,length*.18)
   segments+=`<circle cx="56" cy="56" r="47" stroke="var(--${k})" pathLength="100" stroke-dasharray="${length-gap} ${100-length+gap}" stroke-dashoffset="${-cursor}"/>`
   cursor+=length
 }
 return `<button class="ring" data-do="composition" aria-label="查看费用构成，${count} 项有金额"><svg aria-hidden="true" viewBox="0 0 112 112" fill="none" stroke-width="13"><circle cx="56" cy="56" r="47" stroke="var(--soft)"/>${segments}</svg><span class="centerIcon"><b>${count} 项</b><small>已统计</small></span></button>`
}
function gasThrough(data,m){
 const last=data.gas?.[m]?.last
 return last?.slice(0,7)===m?"已同步至 "+dateLabel(last):""
}
function waterUsage(data,m){
 const days=datesIn(m).filter(d=>{
  const row=data.calendar?.[d]?.water
  return (row?.source==="water_meter"||row?.source==="estimate")&&row.qty!=null
 })
 if(!days.length)return null
 const total=days.reduce((sum,d)=>sum+Math.round(data.calendar[d].water.qty*1e6),0)/1e6
 const rates=new Set(days.map(d=>data.calendar[d].water).filter(r=>r.source==="estimate").map(r=>r.water_rate))
 const rate=rates.size?waterRate(rates.size===1?[...rates][0]:null):null
 return {count:days.length,qty:quantity("water",total),last:dateLabel(days.at(-1)),rate}
}
const waterRate=rate=>rate==null?"分档计价":fmt(rate)+" 元/m³"
// Only a complete meter-reading interval can be compared to a statement.
// With gaps the two endpoint readings can still supply a separate estimate.
function waterComparison(c){
 const known=c.start&&c.expected!=null
 const missing=known?Math.max(0,c.expected-c.days):null
 const fromDays=known&&missing===0&&c.estimate!=null&&c.meter_estimate==null
 const estimate=fromDays?c.estimate:known?c.meter_estimate:null
 const label=fromDays?"日估算":"表底估算"
 const delta=estimate!=null&&c.bill_total!=null?centsSum([c.bill_total,-estimate]):null
 const diff=delta==null?null:(delta>0?"+":delta<0?"−":"")+yuan(Math.abs(delta))
 const coverage=known?`${c.days}/${c.expected} 天${missing?" · 缺 "+missing+" 天":""}`:"缺上次抄表日"
 const summary=diff==null?coverage:`${label} ${yuan(estimate)} · 差额 ${diff}`
 return {estimate,label,diff,coverage,summary}
}
function waterCheck(c){
 const {estimate,label,diff,coverage}=waterComparison(c)
 const interval=c.start?esc(c.start)+" 至 "+esc(c.end):"截至 "+esc(c.end)
 const verified=c.verified===true?"表底吻合":c.verified===false?"表底待核对":""
 const volume=qty=>quantity("water",qty)
 const endpoints=c.previous!=null&&c.current!=null?`${Number(c.previous)} → ${Number(c.current)} m³`:null
 return `<div class="group">
   <div class="spread"><h3>抄表周期对账</h3><small>${verified}</small></div>
   <p class="note">${interval} · ${coverage}</p>
   <div class="stats"><div><small>杭水账单</small><b>${yuan(c.bill_total)}</b></div>
    <div><small>${diff==null?"日费小计":label}</small><b>${yuan(diff==null?c.estimate:estimate)}</b></div>
    <div><small>账单 − 估算</small><b>${diff||"—"}</b></div></div>
   ${pairs([
    ["日读数合计",c.qty!=null?volume(c.qty)+(label!=="日估算"&&diff!=null&&c.estimate!=null?" · "+yuan(c.estimate):""):null],
    ["小数表底差",c.meter_qty!=null?volume(c.meter_qty):null],
    ["账单表底",endpoints],["整方计费",c.bill_qty!=null?volume(c.bill_qty):null]
   ])}
   <p class="note">${diff==null?"周期读数不全，暂不计算差额。":""}${c.verified===true?"本期计费用量等于两次表底整数部分之差。":""}${c.days===c.expected&&c.meter_estimate!=null&&c.estimate!==c.meter_estimate&&c.qty===c.meter_qty?"日费按自然月舍入到分，表底估算按整个抄表周期舍入。":"按相邻账单的抄表日核对，日用量保留小数。"}</p>
  </div>`
}
function waterThrough(data,m,card=false){
 const latest=data.water_latest
 if(!latest||!/^20[0-9]{2}-(0[1-9]|1[0-2])$/.test(latest))return ""
 // A newer statement does not describe an older month or a manually entered amount.
 const item=data.months[m]?.water
 if(m&&(m<latest||item&&item.source!=="water_bill"))return ""
 const cached=waterNeedsAttention(data.water_state)
 return (card?"":"账单")+(cached?"缓存至 ":"已同步至 ")+periodLabel(latest)
}
function waterConnection(data,busy=false,result=""){
 const latest=waterThrough(data)
 const received=Date.parse(data.water_received)
 const time=Number.isFinite(received)?new Date(received+8*3600000).toISOString():""
 const stamp=time?dateLabel(time.slice(0,10))+" "+time.slice(11,16):""
 const state=waterStates[data.water_state]||waterStates.unlinked
 if(data.yuhang_water)return `<div class="group tier">
   <div class="spread"><h3>余杭水务</h3><small>${state}</small></div>
   <p class="note">${[latest,stamp&&"最近查询 "+stamp].filter(Boolean).join(" · ")}</p>
   <p class="note">从本机余杭水务读取最近一期账单，逐月留存。暂无每日用量。</p>
   <div class="spread"><a class="link" href="/config/integrations/integration/yuhang_water">余杭水务设置 ${icon("arrow",16)}</a>
   <button class="link" data-do="water-history" aria-busy="${busy}" ${busy?"disabled":""}>${busy?"正在补查…":"补查历史账单"}</button></div>
   ${result&&!busy?`<p role="status" class="note">${esc(result)}</p>`:""}</div>`
 return `<div class="group tier">
   <div class="spread"><h3>杭水直连</h3><small class="${waterNeedsAttention(data.water_state)?"danger":""}">${state}</small></div>
   ${latest||stamp?`<p class="note">${[latest,stamp&&"最近接收 "+stamp].filter(Boolean).join(" · ")}</p>`:""}
   ${data.water_state==="mismatch"?'<p class="note">请核对已登记的水费户号和营业厅绑定的户号。</p>':""}
   <p class="note">设置 → 设备与服务 → 杭州生活缴费 → 配置 → 杭水登录</p>
   <div class="spread"><a class="link" href="/config/integrations/integration/hz_living">打开集成设置 ${icon("arrow",16)}</a>
   ${busy||["ready","no_bills","failed"].includes(data.water_state)?`<button class="link" data-do="water-history" aria-busy="${busy}" ${busy?"disabled":""}>${busy?"正在补查…":"补查今年用量"}</button>`:""}</div>
   ${result&&!busy?`<p role="status" class="note">${esc(result)}</p>`:""}</div>`
}
function monthCard(data,m){
 const items=data.months[m]||{}
 const estimated=Object.values(items).filter(x=>x.source==="estimate").length
 const missing=kinds.filter(k=>items[k]?.total==null&&items[k]?.source!=="water_settled")
 const hints=[estimated?estimated+" 项估算":null, missing.length===1?labels[missing[0]]+"暂缺":missing.length?missing.length+" 项暂缺":null].filter(Boolean)
 return `<section class="overview">
   <div class="overviewTop spread">
    <div><h2 class="totalLabel">${+m.slice(5)} 月费用合计</h2>${bigAmount(sum(items))}
    <span class="tagline">${hints.join(" · ")||"按账期汇总"}</span></div>
    ${composition(items)}
   </div>
   ${kinds.map(k=>{
    const item=items[k]
    const s=item?status(item,data.today):
     k==="water"&&waterNeedsAttention(data.water_state)?waterStates[data.water_state]:
     k==="water"&&data.water_state==="no_bills"?"暂无账单":
     k==="water"&&!data.water_latest&&data.accounts?.water?.includes("已登记")?"已登记户号":
     !data.read_only&&k==="charger"&&!data.active_sources.includes(k)?"选择电表":"暂无账单"
    const waterEstimate=k==="water"&&item?.source==="estimate"
    const usage=k==="water"&&(item?.qty==null||waterEstimate)?waterUsage(data,m):null
    const through=waterEstimate&&usage?"截至 "+usage.last:k==="gas"?gasThrough(data,m):k==="water"?waterThrough(data,m,true):""
    const note=usage&&through?through.replace("已同步至 ","账单至 "):through||s
    const detail=usage?usage.count+" 天 · "+usage.qty:item?.qty!=null?quantity(k,item.qty):through&&k==="water"?s:provider(data,k)
    return `<button class="utility" data-do="utility:${k}" aria-label="查看${labels[k]}明细${through?"，"+through:""}">
     ${badge(k)}<span class="rowBody"><span><b>${labels[k]}</b>${through&&(k!=="water"||item?.qty!=null)?`<small class="itemStatus">${s}</small>`:""}<small>${detail}</small></span>
     <span class="num"><b>${yuan(item?.total)}</b><small class="through">${note}</small></span>${icon("right",17)}</span></button>`
   }).join("")}
   <button class="dueRow" data-do="due">${icon("receipt",18)} 待缴账单 ${Object.values(data.months).some(items=>Object.values(items).some(x=>x.status==="due"))?"<b>"+yuan(data.due)+"</b>":"<small>暂无待缴</small>"}<span class="chev">${icon("right",17)}</span></button>
 </section>`
}
function billHistory(data,k,selected){
 const current=data.today.slice(0,7)
 const months=new Set(Object.keys(data.months).filter(m=>data.months[m][k]))
 // Keep the timeline continuous without writing placeholder bills to the ledger.
 const first=[...months].sort()[0]||current
 for(let m=first;m<current;m=shift(m,1))months.add(m)
 months.add(current)
 months.add(selected)
 return `<div class="spread groupTitle"><b>全部月份</b><span>${months.size} 个月</span></div>
  <div class="group historyList">${[...months].sort().reverse().map(m=>{
   const item=data.months[m]?.[k]
   const usage=k==="water"&&item?.source==="estimate"?waterUsage(data,m):null
   const check=k==="water"&&item?.source==="water_bill"?data.water_checks?.[m]:null
   return `<button class="entry" data-do="utility:${k}:${m}" ${m===selected?'aria-current="true"':""}>
    <span><span class="billMonth">${periodLabel(m)}${m===current?'<span class="thisMonth">本月</span>':""}</span>
    <small>${item?.qty!=null?quantity(k,item.qty):item?"暂无用量":"暂无账单"}</small>
    ${check?`<small>${waterComparison(check).summary}</small>`:""}</span>
    <b class="num">${yuan(item?.total)}${item?`<small>${status(item,data.today)}${usage?" · "+usage.count+" 天":""}</small>`:""}</b>${icon("right",16)}
   </button>`
  }).join("")}</div>`
}
function history(data,m){
 const list=Array.from({length:6},(_,i)=>shift(m,i-5))
 const peak=Math.max(.01,...list.map(x=>sum(data.months[x]||{})))
 return `<section class="chart"><div class="spread"><h2>近半年费用 <small>元</small></h2><button class="link" data-do="bills">全部账单 ${icon("right",16)}</button></div><div class="bars">${list.map(x=>{
 const items=data.months[x]||{},t=sum(items)
 return `<button data-do="month:${x}" class="bar ${x===m?"current":""}" aria-label="${x} 费用 ${yuan(t)}"><b>${fmt(t)}</b><span class="track">${kinds.map(k=>items[k]?.total?`<i style="height:${Math.max(1,100*items[k].total/peak)}%;${colors(k)}"></i>`:"").join("")}</span><small>${+x.slice(5)} 月</small></button>`
 }).join("")}</div><div class="legend">${kinds.map(k=>`<span>${dot(k)}${brief[k]}</span>`).join("")}</div></section>`
}
function calendarParts(data,m,filter,paid,selected){
 const list=datesIn(m).map(d=>dayView(data,d,filter,paid))
 const known=list.filter(x=>x.total!=null)
 const peak=known.reduce((x,y)=>!x||x.total<y.total?y:x,null)
 const total=centsSum(known.map(x=>x.total))
 const waterDays=list.filter(x=>x.readings.water?.qty!=null)
 const waterMonthly=!paid&&!list.some(x=>x.readings.water?.total!=null)
 const waterOnly=filter==="water"&&waterMonthly
 const showUsage=waterOnly&&waterDays.length>0
 const withReadings=!paid&&!showUsage&&kinds.includes(filter)&&list.some(x=>x.readings[filter]?.qty!=null)
 const usageHint=withReadings?`上行费用（元），下行用量（${units[filter]}）`:""
 const barPeak=showUsage?Math.max(...waterDays.map(x=>x.readings.water.qty)):peak?.total
 const offset=(new Date(m+"-01").getUTCDay()+6)%7
 const weeks=[]
 const items=Array(offset).fill("<div></div>")
 for(const {d,total:t,events,statements,fees,readings} of list){
   const mark=statements.length===1?statements[0].label:statements.length+"笔账单"
   const markTitle=statements.map(e=>labels[e.k]+e.label+" "+yuan(e.total)).join("、")
   const today=d===data.today,future=d>data.today
   const qty=showUsage?readings.water?.qty:null
   const value=qty!=null?waterQty(qty):t!=null?fmt(t):future?" ":"—"
   const reading=withReadings?readings[filter]:null
   const measured=reading?.qty
   const feeLabel=t==null?"暂无金额":(reading?.source==="estimate"?"估算 ":"")+yuan(t)
   const label=showUsage?(qty==null?"暂无用量":quantity("water",qty)):feeLabel+(measured!=null?" "+quantity(filter,measured):"")
   const icons=`<span class="eventDot">${statements.length?'<i class="statement"></i>':""}${events.some(x=>x.status==="due")?"<i></i>":""}${events.some(x=>x.status==="paid")?'<i class="paid"></i>':""}</span>`
   const barValue=showUsage?qty:t
   const width=barValue>0&&barPeak>0?14+63*Math.sqrt(barValue/barPeak):0
   // Fractions of a yuan must still fill the full scaled bar.
   const bar=width?Object.entries(showUsage?{water:qty}:fees).filter(([,v])=>v>0).map(([k,v])=>`<i style="flex:${v/barValue};${colors(k)}"></i>`).join(""):""
   items.push(`<button data-do="day:${d}" aria-label="${d} ${label} ${markTitle}${events.length?events.length+"项缴费事件":""}" ${today?'aria-current="date"':""} ${d===selected?"data-selected":""} class="cell ${today?"today":future?"future":""}">
    <span class="date">${+d.slice(-2)}${icons}</span>
    ${paid&&statements.length&&t==null?`<span class="statementMark">${mark}</span>`:`<span class="cost ${qty!=null?"meter":t==null?"missing":t===0?"zero":value.length>5?"big":""}">${value}</span>`}
    ${withReadings?`<span class="dailyUsage">${measured!=null?quantityValue(filter,measured):" "}</span>`:""}
    <span class="mix" style="width:${width}%">${bar}</span>
   </button>`)
 }
 for(let i=0;i<items.length;i+=7)weeks.push(`<div class="week">${items.slice(i,i+7).join("")}</div>`)
 const anyEvents=list.some(x=>x.events.length)
 const water=data.months[m]?.water
 const monthlyHint=filter==="all"&&waterMonthly
  ?`<button class="monthlyLink" data-do="utility:water">水费${water?.total!=null?" "+yuan(water.total)+" 按账期计":waterDays.length?"仅用量":"暂无日明细"}${icon("right",12)}</button>`
  :"仅统计有日明细的费用"
 const title=showUsage?"用水日历":paid?"缴费日历":kinds.includes(filter)?
   {power:"电费日历",charger:"充电日历",water:"水费日历",gas:"燃气日历"}[filter]:"费用日历"
 const note=paid?(known.length?"仅统计有缴费日期的付款":"本月暂无可核实日期的付款")
   :showUsage?"显示实际用水量，水费按营业厅账期记录"
   :waterOnly?"水费按月核对，缴费与到期日期会标在日历中"
   :!known.length?(withReadings?"暂无日费用，下行用量（"+units[filter]+"）":"暂无日费用记录")
   :`已记录 ${known.length} 天${known.some(x=>x.estimate)?" · 含估算":""} · ${usageHint||monthlyHint}`
 return {
  heading:`${title}<small>${showUsage?"m³":"元"} / 日</small>`,
  mode:paid?"实际缴费":"每日费用",
  content:`<div class="calBody${withReadings?" withReadings":""}">
   <div class="weekdays">${[..."一二三四五六日"].map(w=>`<span>周${w}</span>`).join("")}</div>${weeks.join("")}</div>
   ${waterOnly?"":`<div class="calInfo" aria-live="polite">
    <div><small>${paid?"已缴金额":"日费小计"}</small><b>${yuan(total)}</b></div><div><small>${paid?"缴费天数":"日均费用"}</small><b>${paid?known.length+" 天":yuan(known.length?total/known.length:null)}</b></div>
    <div><small>单日最高${peak&&peak.total>0?" · "+Number(peak.d.slice(8))+" 日":""}</small><b>${yuan(peak?.total)}</b></div></div>`}
   ${paid?paymentRows(data,m,filter):gridBillRows(data,m,filter)}
   <div class="calFoot">${anyEvents?'<div class="legend" style="justify-content:center;margin-bottom:5px"><span><i class="dot" style="--c:var(--green)"></i>已缴</span><span><i class="dot" style="--c:var(--orange)"></i>到期</span></div>':""}
   <span>${list.some(x=>x.statements.length)?"蓝点标记抄表或出账，不计入实缴。":""}${note}</span>
    <button data-do="help" aria-label="查看日历说明">${icon("info",15)}</button>
   </div>`
 }
}
function calendar(data,m,filter,paid,selected,options){
 const {heading,mode,content}=calendarParts(data,m,filter,paid,selected)
 return `<section class="calendar"><div class="spread calTop"><h2>${heading}</h2>
   <label class="calPeriod">${periodLabel(m)}${icon("down",14)}<select class="selectMask" id="calendar-month" aria-label="日历月份">${options||""}</select></label>
   <div class="flex">${m!==data.today.slice(0,7)?'<button class="link" data-do="now">本月</button>':""}
    <button class="link" data-do="mode" aria-haspopup="dialog"><span>${mode}</span>${icon("down",14)}</button></div></div>
   <div class="segment" role="group" aria-label="日历费用筛选">${["all",...kinds].map(k=>`<button data-do="filter:${k}" aria-pressed="${k===filter}">${k==="all"?"全部":dot(k)+brief[k]}</button>`).join("")}</div>
   <div class="calContent">${content}</div></section>`
}
class LivingPanel extends HTMLElement{
 constructor(){
  super()
  this.filter='all';this.paid=false;this.stack=[]
  this.autoRefresh=this.autoRefresh.bind(this)
  const root=this.attachShadow({mode:"open"})
  root.innerHTML=`<style>${css}</style><main>正在读取账本…</main><dialog></dialog><div class="notice" role="status"></div>`
  this.$=s=>root.querySelector(s)
  this.$("dialog").addEventListener("close",()=>{if(!this.$("dialog").open)this.cancelFlow()})
  this.$("dialog").addEventListener("cancel",event=>{
   if(this.stack.length){event.preventDefault();this.clickAction("back")}
  })
  root.addEventListener("click",e=>{
   const el=e.target.closest("[data-do]")
   if(el){e.preventDefault();this.clickAction(...el.dataset.do.split(":"))}
  })
  root.addEventListener("change",e=>{
    if(e.target.id==="period"||e.target.id==="calendar-month")this.select(e.target.value)
  })
 }
 set hass(h){
  const switched=this.h?.user?.id&&this.h.user.id!==h.user?.id
  const first=switched||!this.h||this.h.connection!==h.connection||(!this.h.connected&&h.connected)
  if(switched)this.clearAccess()
  this.h=h
  this.toggleAttribute("dark",!!h.themes?.darkMode)
  if(first&&this.isConnected)this.connectLedger()
 }
 connectLedger(){
  if(!this.h||this.h.connected===false)return
  const connection=this.h.connection
  if(this.gasWatch?.connection!==connection)this.stopGasWatch()
  if(connection?.subscribeMessage&&!this.gasWatch){
   const watch=this.gasWatch={connection}
   watch.ready=connection.subscribeMessage(notice=>{
    if(this.gasWatch!==watch)return
    if(notice?.kind==="access")return this.clearAccess()
    return this.load(undefined,false,[notice?.kind==="water"?"water":"gas"])
   },{type:"hz_living/subscribe_gas"}).catch(()=>{
    // Keep periodic reads working on servers without the subscription.
    if(this.gasWatch===watch)this.gasWatch=null
   })
  }
  if(this.loading)this.pendingSources??=new Set()
  else this.load()
 }
 stopGasWatch(){
  const watch=this.gasWatch
  this.gasWatch=null
  this.pendingSources=null
  watch?.ready.then(stop=>stop?.()).catch(()=>{})
 }
 clearAccess(){
  this.accessEpoch=(this.accessEpoch||0)+1
  this.stopGasWatch()
  this.cancelFlow()
  this.data=this.refreshResult=this.month=this.day=this.page=null
  this.stack=[]
  const dialog=this.$("dialog")
  if(dialog.open)dialog.close()
  dialog.innerHTML=""
  this.$("main").innerHTML=`<div class="group tier"><h2>生活缴费</h2><p>当前账户没有查看权限。</p><button class="link" data-do="retry">重试</button></div>`
 }
 connectedCallback(){
  this.connectLedger()
  this.timer=setInterval(this.autoRefresh,300000)
  document.addEventListener("visibilitychange",this.autoRefresh)
 }
 autoRefresh(){
  if(this.h&&this.h.connected!==false&&!document.hidden&&!this.$("dialog").open)this.load()
 }
 disconnectedCallback(){
  this.stopGasWatch()
  clearInterval(this.timer)
  document.removeEventListener("visibilitychange",this.autoRefresh)
  this.cancelFlow()
 }
 notify(message){
  this.$(".notice").textContent=message
  clearTimeout(this.hide)
  this.hide=setTimeout(()=>this.$(".notice").textContent="",3600)
 }
 async load(change,manual=false,pushed=null){
  if(change&&this.data?.read_only)return
  const epoch=this.accessEpoch
  if(this.loading){
   if(pushed)for(const kind of pushed)(this.pendingSources??=new Set()).add(kind)
   if(change||manual)this.notify("正在刷新，请稍候")
   return
  }
  this.loading=true
  try{
   if(manual){this.refreshing=true;this.render()}
   const next=await this.h.callWS({type:manual&&!this.data?.read_only?"hz_living/refresh":"hz_living/ledger",...(change?{change}:{})})
   if(epoch!==this.accessEpoch)return
   if(!pushed)this.refreshResult=next.refresh
   else if(this.refreshResult){
    if(pushed.includes("gas")){
     const last=Object.values(next.gas||{}).map(row=>row.last).filter(Boolean).sort().pop()
     this.refreshResult.sources.gas=last?{status:"synced",last}:{}
    }
    if(pushed.includes("water")){
     const last=next.water_latest,state=next.water_state
     const status=waterNeedsAttention(state)||state==="no_bills"?"water_"+state:
      state==="unlinked"?"registered":last?"water_bill":"water_no_bills"
     this.refreshResult.sources.water={status,last}
    }
   }
   if(!this.month||(!change&&this.month===this.data?.today.slice(0,7)&&this.month!==next.today.slice(0,7))){
    this.month=next.today.slice(0,7);this.day=null
   }
   this.data=next
   if(change){
    this.$("dialog").close()
    if(change.month||change.date){this.month=change.month||change.date.slice(0,7);this.day=change.date||null}
    this.notify("已更新本地账本")
   }
   if(!manual)this.render()
   if(!manual&&!change)this.refreshSheet(pushed)
   return true
  }catch(e){
   if(epoch!==this.accessEpoch)return
   if(e.code==="unauthorized")return this.clearAccess()
   const msg=e.message||"读取失败，请稍后重试"
   if(this.$("dialog").open&&this.$("dialog [role=alert]"))this.$("dialog [role=alert]").textContent=msg
   else if(!this.data)this.$("main").innerHTML=esc(msg)+btn("retry","refresh","重试")
   else this.notify(msg)
  }finally{
   this.loading=false
   if(manual){this.refreshing=false;if(this.data)this.render()}
   if(this.pendingSources){
    const pending=[...this.pendingSources]
    this.pendingSources=null
    await this.load(undefined,false,pending)
   }
  }
 }
 refreshSheet(pushed){
  const dialog=this.$("dialog")
  if(dialog.open&&this.page?.[0]==="accounts"&&pushed?.includes("water")){
   const note=dialog.querySelector?.("[data-water-connection]")
   if(note)note.innerHTML=waterConnection(this.data,this.waterHistoryBusy,this.waterHistoryMessage)
  }
  if(!dialog.open||!["utility","day","composition","bills","due"].includes(this.page?.[0]))return
  const scroll=dialog.scrollTop,focus=this.shadowRoot.activeElement?.dataset.do
  this.show(...this.page)
  if(focus)dialog.querySelector(`[data-do="${focus}"]`)?.focus({preventScroll:true})
  dialog.scrollTop=scroll
 }
 select(m){
   if(!/^20[0-9]{2}-(0[1-9]|1[0-2])$/.test(m)||m<"2000-01"||m>"2099-12")return
   this.month=m;this.day=null;this.render()
 }
 updateCalendar(){
  // Keep the tapped control in the DOM. Replacing it can move focus to the host.
  const {heading,mode,content}=calendarParts(this.data,this.month,this.filter,this.paid,this.day)
  const scroll=this.scrollTop
  this.$(".calTop h2").innerHTML=heading
  this.$(".calTop [data-do=mode] span").textContent=mode
  for(const button of this.$(".calendar .segment").children){
   button.setAttribute("aria-pressed",String(button.dataset.do==="filter:"+this.filter))
  }
  this.$(".calContent").innerHTML=content
  this.scrollTop=scroll
 }
 rememberPosition(){
  // A sync message or a different month's overview can change height above the reader.
  const scroll=this.scrollTop
  if(!scroll)return
  const frame=this.getBoundingClientRect()
  for(const selector of [".chart",".calendar",".overview"]){
   const section=this.$(selector)
   if(!section)continue
   const {top,bottom}=section.getBoundingClientRect()
   if(top<frame.top+frame.height/2&&bottom>frame.top){
    return ()=>{this.scrollTop+=this.$(selector).getBoundingClientRect().top-top}
   }
  }
  return ()=>{this.scrollTop=scroll}
 }
 render(){
  const data=this.data,m=this.month,current=data.today.slice(0,7)
  const choices=new Set([...Object.keys(data.months),m,current,...Array.from({length:38},(_,i)=>shift(current,1-i))])
  Object.values(data.manual||{}).forEach(x=>{if(x.day)choices.add(x.day.slice(0,7))})
  const options=[...choices].sort().reverse().map(x=>`<option value="${x}" ${x===m?"selected":""}>${periodLabel(x)}${x===current?" · 本月":""}</option>`).join("")
  const restore=this.rememberPosition()
  const active=this.shadowRoot.activeElement
  const focus=active?.dataset.do
  this.$("main").innerHTML=`<header><div class="flex">${btn("menu","menu","打开侧栏")}<div><h1>生活缴费</h1><small>${icon("pin",14)}浙江 · 杭州</small></div></div>
   <div class="monthNav">${btn("prev","left","上个月")}<label><b>${periodLabel(m)}</b>${icon("down",14)}
    <select aria-label="选择月份" id="period">${options}</select>
   </label>${btn("next","right","下个月")}</div>
   <div class="tools">${refreshButton(this.refreshing)}
    ${data.read_only?'<small>只读</small>':`
    <button data-do="accounts" aria-label="账号接入">${icon("person",22)}<span class="accountText">账号接入</span></button>
    <button class="primary" data-do="record">${icon("add",18)}记账</button>
    `}
   </div></header>
   ${data.read_only&&this.refreshing?'<div class="refreshBox pending" role="status">正在读取账本…</div>':refreshReport(this.refreshing,this.refreshResult,data.today)}
   ${(data.warnings||[]).map(s=>`<p class="warn">${esc(s)}</p>`).join("")}
   <div class="grid">${monthCard(data,m)}${calendar(data,m,this.filter,this.paid,this.day,options)}${history(data,m)}</div>
   <footer><button class="link" data-do="help">${icon("info",16)}统计说明</button>
    ${data.read_only?"":`<button class="link" data-do="export">${icon("export",16)}导出账单</button>`}</footer>`
  if(!this.$("dialog").open){
   if(focus)this.$(`[data-do="${focus}"]`)?.focus({preventScroll:true})
   else if(active?.id==="period"||active?.id==="calendar-month")this.$("#"+active.id).focus({preventScroll:true})
  }
  restore?.()
 }
 clickAction(action,k,p,q){
  const dlg=this.$("dialog")
  if(this.data?.read_only&&["export","water-history","accounts","record","edit","daily","rate","provider","settings"].includes(action))return
  switch(action){
   case "menu":return this.dispatchEvent(new CustomEvent("hass-toggle-menu",{bubbles:true,composed:true}))
   case "retry":return this.connectLedger()
   case "reload":return this.load(undefined,true)
   case "water-history":return this.waterHistory()
   case "dismiss-refresh":this.refreshResult=null;this.render();return
   case "month":return this.select(k)
   case "now":return this.select(this.data.today.slice(0,7))
   case "prev":case "next":return this.select(shift(this.month,action==="prev"?-1:1))
   case "export":return this.exportCSV()
   case "close":return dlg.close()
   case "filter":
    if(this.filter!==k){this.filter=k;this.updateCalendar()}
    return
   case "view":this.paid=k==="paid";dlg.close();this.updateCalendar();return
   case "back":{
     this.cancelFlow()
     const prev=this.stack.pop()
     if(!prev)return dlg.close()
     this.page=prev.page
     this.show(...this.page)
     dlg.scrollTop=prev.scroll
     return
   }
   case "goto":{
    dlg.close();this.filter=k;this.paid=false
    this.select(p)
    const target=this.$(".calendar").getBoundingClientRect()
    const frame=this.getBoundingClientRect()
    if(target.top>this.$(".overview").getBoundingClientRect().top||target.top<frame.top){
     this.scrollTop+=target.top-frame.top-12
    }
    return
   }
  }
  let tabOffset
  if(!dlg.open)this.stack=[]
  else if(this.page){
   const before=this.page[0]
   const samePage=action===before&&["utility","day","settings","bills","record","daily","edit","rate"].includes(before)
   const historyDetail=before==="utility"&&this.page[3]==="history"&&action==="utility"&&!q
   if(samePage&&action==="utility"&&q&&q!==this.page[3]){
    tabOffset=this.$(".sheetBody .segment").getBoundingClientRect().top-dlg.getBoundingClientRect().top
   }
   if(!samePage||historyDetail)this.stack.push({page:this.page,scroll:dlg.scrollTop})
  }
  this.page=[action,k,p,q]
  this.show(action,k,p,q)
  if(tabOffset!=null){
   // A sticky tab strip should stay under the finger when changing lists.
   dlg.scrollTop=this.$(".sheetBody .segment").getBoundingClientRect().top-dlg.getBoundingClientRect().top-tabOffset
  }
 }
 show(action,k,p,q){
  switch(action){
   case "record":return this.edit(k||"water",p||this.month)
   case "edit":return this.edit(k,p||this.month,q)
   case "daily":return this.dailyForm(k,p)
   case "utility":return this.utility(k,p||this.month,q||"summary")
   case "day":return this.daySheet(k,p||this.filter,q|| (this.paid?"paid":"cost"))
   case "bills":return this.bills(k||"all")
   case "due":return this.bills("due")
   case "composition":return this.composition()
   case "help":return this.help()
   case "rate":return this.rate(k||"power")
   case "accounts":return this.accounts()
   case "provider":return this.provider(k)
   case "settings":return this.bind(k||"power")
   case "mode":return this.open("日历统计方式",`<div class="group">
    <button data-do="view:cost" class="entry"><span><b>每日费用</b><small>当日用量产生的费用，含估算</small></span>${!this.paid?icon("check"):""}</button>
    <button data-do="view:paid" class="entry"><span><b>实际缴费</b><small>按账单中登记的付款日期统计</small></span>${this.paid?icon("check"):""}</button></div>
    <p class="note">「全部」包含家庭电费、充电桩电费、水费和燃气费。只有月账单的项目会标记缴费和到期日期，金额不会均摊到每天。</p>`)
  }
 }
 open(title,html){
  const dlg=this.$("dialog")
  dlg.innerHTML=`<div class="sheetHead">${this.stack?.length?btn("back","left","返回"):"<span></span>"}<h2 id="sheet-title">${title}</h2>${btn("close","close","关闭")}</div><div class="sheetBody">${html}<div role="alert"></div></div>`
  dlg.setAttribute("aria-labelledby","sheet-title")
  if(!dlg.open)dlg.showModal()
  else this.$("[data-do=close]").focus({preventScroll:true})
  dlg.scrollTop=0
 }
 composition(){
  const items=this.data.months[this.month]||{},t=sum(items)
  this.open("费用构成",`<div class="headAmount"><small>${periodLabel(this.month)}</small>${bigAmount(t)}</div>
   <div class="group">${kinds.map(k=>{
     const v=items[k]?.total
     return `<button class="eventRow" data-do="utility:${k}">${badge(k)}<span class="rowBody"><span>${labels[k]}<small>${v!=null&&t>0?(v*100/t).toFixed(1)+"%":status(items[k],this.data.today)}</small></span><span class="num"><b>${yuan(v)}</b></span>${icon("right",16)}</span></button>`
   }).join("")}</div>
   ${items.power?.total!=null&&items.charger?.total!=null?`<div class="group">${pairs([["电费合计",yuan(centsSum([items.power.total,items.charger.total]))],["用电合计",items.power.qty!=null&&items.charger.qty!=null?quantity("power",Number(items.power.qty)+Number(items.charger.qty)):null]])}</div>`:""}
   <p class="note">按账单所属月汇总。已知的零元会计入项目数，缺少金额的项目不参与占比计算。</p>`)
 }
 bills(k){
  const data=this.data,due=k==="due"
  const rows=Object.entries(data.months).flatMap(([m,items])=>kinds.filter(x=>items[x]&&(due?items[x].status==="due":k==="all"||k===x)).map(x=>({m,x,...items[x]})))
  rows.sort((a,b)=>due?(a.day||"9999").localeCompare(b.day||"9999"):b.m.localeCompare(a.m))
  this.open(due?"待缴账单":"全部账单",`${due?`<div class="headAmount"><small>全部账期 · 待缴合计</small>${bigAmount(data.due)}</div>`:`<div class="segment bills">${["all",...kinds].map(x=>`<button data-do="bills:${x}" aria-pressed="${x===k}">${brief[x]||"全部"}</button>`).join("")}</div>`}
   <div class="group">${rows.map(v=>`<button class="eventRow" data-do="utility:${v.x}:${v.m}">${badge(v.x)}
    <span class="rowBody"><span>${v.m} · ${labels[v.x]}<small>${v.day?(v.status==="paid"?"缴费日 ":"到期日 ")+v.day:quantity(v.x,v.qty)}</small></span>
    <span class="num"><b>${yuan(v.total)}</b><small>${status(v,data.today)}</small></span>${icon("right",16)}</span></button>`).join("")||'<div class="noData">暂无账单</div>'}</div>
   ${due?'<p class="note">只汇总标记为待缴的账单。未出账费用和供应商欠费需单独核对。</p>':""}
   ${data.read_only?"":`<button class="primary" data-do="edit:${kinds.includes(k)?k:"water"}">${icon("add")} 记录账单</button>`}`)
 }
 help(){
  this.open("统计说明",`<div class="group tier">
   <h3>月总额</h3><p class="note">同一月份、同一项目只算一次。手工月账单优先，其次采用供应商账单或本月累计，缺少金额时才使用估算或日费用小计。缺失项显示「—」。</p>
   <h3>每日费用</h3><p class="note">选择单项后，上行显示当天费用，下行显示用量。家庭用电和充电桩用 kWh，水和燃气用 m³。彩条长度表示金额，选择「全部」时颜色表示各项占比。只有月账单的费用不分摊到每天，缺少的日金额以「—」表示。</p>
   <h3>水费估算</h3><p class="note">按已取得的日用水量和杭州居民阶梯水价估算，含污水处理费。全年前 216 m³ 每方 2.90 元，超过 216 至 300 m³ 的部分每方 3.85 元，超过 300 m³ 的部分每方 6.70 元。缺报天数不补算，出账后月费用采用杭水账单。</p>
   <h3>电费核对</h3><p class="note">日历按每日用量和电价估算。国网出账后，月费用采用账单金额。日费齐全时，账单差额为国网账单减去日费小计。读数精度或计费方式可能造成差异。日费不全时只显示覆盖天数，不把缺报记成零元。</p>
   <h3>实际缴费</h3><p class="note">按已登记的缴费日期显示各项付款，账期仍归原月。绿点表示已缴，橙点表示到期。蓝点表示抄表或出账，不计入实缴。没有日期的账单列在对应账期下方。日均只计算有金额的日期，含零元。</p>
   <h3>价格</h3><p class="note">家庭用电与独立报装的充电桩分别估算。港华燃气使用每日用量和对应单价估算，出账后采用港华账单。杭州燃气按杭州居民阶梯价计算，年度前 276 m³ 每方 3.10 元，之后到 1280 m³ 每方 3.72 元，超出部分每方 4.65 元。历史缺报、特殊户型或优惠会影响结果，以供应商结算为准。</p>
   ${this.data?.read_only?"":`<button class="link" data-do="rate">电价设置 ${icon("right",16)}</button>`}</div>`)
 }
 rate(k){
  const ev=k==="charger", val=this.data[k+"_mode"]
  const prices=ev?[["高峰 / 低谷","0.588 / 0.308 元"],["非分时","0.558 元"],["计价方式","合表电价，无阶梯"]]:
   [["第一档 · 高峰 / 低谷","0.568 / 0.288 元"],["第一档 · 非分时","0.538 元"],["超过 2,760 度的部分","+0.05 元 / 度"],["超过 4,800 度的部分","+0.30 元 / 度"]]
  this.open("电价设置",`<div class="segment">${["power","charger"].map(x=>`<button data-do="rate:${x}" aria-pressed="${x===k}">${x==="power"?"家庭用电":"充电桩"}</button>`).join("")}</div>
   <form><label>${labels[k]}估算<select name="mode">
   ${[["tou","峰谷分时"],["flat","非分时"],["off","关闭本机估算"]].map(([v,n])=>`<option value="${v}" ${val===v?"selected":""}>${n}</option>`).join("")}</select></label>
   <div class="group">${pairs(prices)}</div>
   <p class="note">${ev?"适用于浙江不满 1 千伏、独立报装的居民充电桩。按实际合约选择，充电量不占用家庭阶梯额度。":"适用于浙江不满 1 千伏的一户一表居民。按自然年累计家庭用电量分档。"}单价按每度计算，分时以总量和谷电量为准。保存后只重算此项目的本机估算，不改变国网合约和已出账金额。</p>
   <button class="primary">保存设置</button></form>`)
  this.formSubmit(v=>({action:"rate",kind:k,mode:v.mode}))
 }
 utility(k,m,tab){
  const data=this.data,it=data.months[m]?.[k],g=data.gas[m],manual=it?.source==="manual"||data.manual?.[m+"/"+k]
  const ev=k==="charger",electric=ev||k==="power"
  const balance=ev?data.charger_balance:data.balance,arrears=ev?data.charger_arrears:data.arrears
  const mode=data[k+"_mode"]
  const tabs={summary:"概览",daily:"每日明细",history:"历史账单"}
  const daily=datesIn(m).map(d=>({d,...data.calendar[d]?.[k]})).filter(row=>row.qty!=null||row.total!=null).reverse()
  const totals=daily.map(v=>v.total).filter(v=>v!=null),t=centsSum(totals)
  const metered=k==="water"&&daily.length>0&&!totals.length
  const usage=k==="water"?waterUsage(data,m):null
  const waterEstimate=k==="water"&&it?.source==="estimate"
  const settled=k==="water"&&it?.source==="water_settled"?it.settled_in:null
  const cycle=k==="water"&&it?.source==="water_bill"?data.water_checks?.[m]:null
  const check=gridBill(data,m,k)
  const prev=data.months[shift(m,-1)]?.[k]?.total
  const reading=k==="gas"?daily.find(r=>r.reading!=null)?.reading:null
  const annual=k==="water"?null:it?.annual,limit=k==="power"?[2760,4800]:[276,1280],stage=annual<limit[0]?0:annual<limit[1]?1:2
  const unit=units[k],threshold=limit[stage]
  const facts=[
   [k==="water"&&(waterEstimate||it?.total==null)?"已记录用量":"账单用量",it?.qty==null||(waterEstimate||settled)&&usage?null:quantity(k,it.qty)],
   [data.yuhang_water?"余杭水务":"杭水直连",k==="water"?waterStates[data.water_state]:null],
   ["金额来源",it?.total!=null?data.yuhang_water&&it.source==="water_bill"?"余杭水务账单":source[it.source]:null],
   ...(usage?[[usage.count+" 天用量小计",usage.qty]]:[]),
   ["用量截至",k==="gas"?null:usage?.last||it?.last||null],
   ["日费估算单价",usage?.rate],
   ["估算依据",it?.source==="estimate"?electric?(ev?"居民合表":"居民阶梯")+(mode==="tou"?"峰谷价":"非分时价"):k==="gas"?(data.towngas?"港华每日用量与单价":"杭州居民阶梯价"):null:null],
   ["缴费状态",manual||["grid","water_bill","towngas"].includes(it?.source)&&it.status!=="unknown"?status(it,data.today):null],
   [it?.status==="due"?"到期日":"缴费日",it?.day],
   ["抄表日",it?.source!=="manual"?it?.reading_day:null],
   ["出账日",it?.source!=="manual"?it?.issued_day:null],
   ["上月费用",prev!=null?yuan(prev):null],
   ["年度充电量",ev&&annual!=null?quantity(k,annual):null],
   ["低谷占比",ev&&it?.valley!=null&&it?.peak!=null&&it.valley+it.peak>0?(it.valley*100/(it.valley+it.peak)).toFixed(1)+"%":null],
   ["高峰用电",it?.peak!=null?quantity(k,it.peak):null],
   ["低谷用电",it?.valley!=null?quantity(k,it.valley):null],
   ["最近表读数",reading!=null?quantity(k,reading):null],
   ["用气记录",g&&k==="gas"?g.count+" / "+g.expected+" 天":null],
   ["当前电费余额",electric&&balance!=null?yuan(balance):null],
   ["国网历史欠费",electric&&arrears!=null?yuan(arrears):null],
  ]
  const emptyText=k==="water"&&data.yuhang_water?"余杭水务尚未同步该月账单。":k==="water"?"本账期尚未收到水费账单。可在集成设置中选择「配置 → 杭水登录」，也可绑定 HA 实体或手工记账。":ev&&!data.active_sources?.includes(k)?"可选择独立报装的国网充电桩电表。充电桩接在家庭电表下时，只计家庭电费即可。":"本月未收到这一项目的账单或读数。"
  this.open(labels[k]+"明细",`<div class="sheetNav">${btn("utility:"+k+":"+shift(m,-1)+":"+tab,"left","上一月")}<b>${periodLabel(m)}</b>${btn("utility:"+k+":"+shift(m,1)+":"+tab,"right","下一月")}</div>
   <div class="headAmount">${badge(k)}${bigAmount(it?.total)}<small>${[provider(data,k),status(it,data.today),k==="gas"&&gasThrough(data,m),k==="water"&&waterThrough(data,m)].filter(Boolean).join(" · ")}</small></div>
   <div class="segment" role="group" aria-label="明细分类">${Object.entries(tabs).map(([value,name])=>`<button aria-pressed="${tab===value}" data-do="utility:${k}:${m}:${value}">${name}</button>`).join("")}</div>
   <div ${tab==="summary"?"":"hidden"}>
   <div class="actions">${data.read_only?"":`<button data-do="edit:${k}:${m}">${icon("edit",16)} ${manual?"编辑账单":"记录账单"}</button>`}
   <button data-do="goto:${k}:${m}">${icon("calendar",17)} 按日查看</button></div>
   ${cycle?waterCheck(cycle):""}
   ${settled?`<div class="group tier"><button class="link" data-do="utility:water:${esc(settled)}">已计入 ${esc(periodLabel(settled))}账单 ${icon("right",15)}</button>
    <p class="note">保留每日用量和估算，月总额不重复计费。</p></div>`:""}
   ${it||facts.some(([,v])=>v!=null)?`<div class="group">${pairs(facts)}</div>`:""}
   ${waterEstimate?`<p class="note">仅估算有读数的日期，按杭州居民阶梯水价计费，含污水处理费。杭水出账后自动采用当月账单金额。</p>`:""}
   ${!it&&k==="water"&&data.water_latest&&m!==data.water_latest?`<div class="group tier">
    <p class="note">该账期暂无账单。水费按营业厅账期记录，金额不分摊到其他月份。</p>
    <button class="link" data-do="utility:water:${esc(data.water_latest)}">查看 ${esc(periodLabel(data.water_latest))} 账单 ${icon("right",15)}</button></div>`:
    !it&&data.read_only?'<p class="note">本月暂无账单。</p>':
    !it?`<div class="group tier"><h3>暂时没有${labels[k]}数据</h3><p class="note">${emptyText}</p><button class="link" data-do="accounts">管理账号 ${icon("right",15)}</button></div>`:""}
   ${annual!=null&&!ev?`<div class="group tier"><div class="spread"><b>年度用量 · 第${"一二三"[stage]}档</b><small>${quantity(k,annual)}</small></div>
    <div class="meterTrack" style="${colors(k)}"><div style="width:${threshold?Math.min(100,annual/threshold*100):100}%"></div></div>
    <small>${threshold?"距下一档 "+fmt(threshold-annual)+" "+unit:"已到最高档"} · 按已采集数据</small></div>`:""}
   ${data.read_only?"":`<div class="group"><button class="entry" data-do="${electric?"provider:"+k:"accounts"}"><span>${provider(data,k)}<small>${esc(data.accounts[k])}</small></span><b>管理</b>${icon("right",16)}</button>
    ${electric?`<button class="entry" data-do="rate:${k}"><span>电费估算</span><b>${{tou:ev?"合表峰谷":"居民峰谷",flat:ev?"合表非分时":"居民非分时",off:"已关闭"}[mode]}</b>${icon("right",16)}</button>`:
    k==="gas"?(data.gas_panel?`<a class="entry" href="/hangzhou-gas">杭州燃气原始记录 ${icon("arrow",17)}</a>`:""):
    data.yuhang_water?`<a class="entry" href="/config/integrations/integration/yuhang_water">余杭水务设置 ${icon("arrow",17)}</a>`:
    `<a class="entry" href="/config/integrations/integration/hz_living">集成设置 · 杭水登录 ${icon("arrow",17)}</a>`}</div>`}
   </div>
   <div ${tab==="daily"?"":"hidden"}>
   <div class="spread groupTitle"><b>${check?`日费覆盖 · ${check.count}/${check.days} 天`:`每日明细 · ${daily.length} 天`}</b>${data.read_only?"":`<button class="link" data-do="daily:${k}:${this.defaultDate(m)}">${icon("add",15)} 日费用</button>`}</div>
   ${daily.length?`<div class="group">
     ${metered?`<p class="billNote">已记录 ${daily.length} 天用水量。水费按营业厅账期记录，不分摊到每日。</p>`:`<div class="stats"><div><small>${check?.label||"日费小计"}</small><b>${yuan(t)}</b></div><div><small>日均费用</small><b>${yuan(totals.length?t/totals.length:null)}</b></div><div><small>最高日费</small><b>${yuan(totals.length?Math.max(...totals):null)}</b></div></div>`}
     ${check?`<p class="billNote">${check.note}</p>`:""}
     ${usage?.rate?`<p class="billNote">杭州居民阶梯水价 · ${usage.rate}（含污水处理费）。${waterEstimate?"":"这里按自然月汇总，账单按抄表周期核对。"}</p>`:""}
     ${daily.map(r=>`<button class="entry" data-do="day:${r.d}:${k}:cost"><span class="dateLabel">${short(r.d)}</span><span>${quantity(k,r.qty)}</span><b class="num">${yuan(r.total)}<small>${source[r.source]}</small></b>${icon("right",16)}</button>`).join("")}</div>
     ${!usage?.rate&&!metered&&!check&&t!==it?.total?'<p class="note">仅列有记录的日期。月费用按账期汇总，可能与日费用小计不同。</p>':""}`:'<p class="note">没有逐日记录，月费用不分摊到每日。</p>'}
   </div>
   ${tab==="history"?billHistory(data,k,m):""}`)
 }
 daySheet(d,filter,mode){
  const data=this.data,m=d.slice(0,7),paid=mode==="paid",keys=filterKeys(filter)
  const {events,statements,readings,total,fees,estimate}=dayView(data,d,filter,paid)
  const dateside=dir=>"day:"+stepDay(d,dir)+":"+filter+":"+mode
  const count=Object.keys(fees).length
  const detail=k=>{
    const val=readings[k]
    const extra=val?[
     val.qty!=null?quantity(k,val.qty):null,
     k==="water"&&val.source==="estimate"?waterRate(val.water_rate):null,
     val.reading!=null?"表读数 "+fmt(val.reading)+" m³":null,
     val.peak!=null?"峰 "+fmt(val.peak)+" 度":null,
     val.valley!=null?"谷 "+fmt(val.valley)+" 度":null
    ].filter(Boolean).join(" · "):""
    return `<button class="eventRow" data-do="utility:${k}:${m}">${badge(k)}<span class="rowBody"><span><b>${labels[k]}</b><small>${extra||(d>data.today?"尚未发生":k==="water"?"暂无逐日用水量":"无逐日用量")}</small></span><span class="num"><b>${yuan(val?.total)}</b><small>${val?source[val.source]:"暂无记录"}</small></span>${icon("right",16)}</span></button>`
  }
  const statementList=statements.length?`<h3 class="groupTitle">账单记录 · 不计入实缴</h3><div class="group">${statements.map(e=>`<button class="entry" data-do="utility:${e.k}:${e.m}"><span>${labels[e.k]}${e.label}<small>${e.m} · ${status(e,data.today)} · 未提供缴费日</small></span><b>${yuan(e.total)}</b>${icon("right",16)}</button>`).join("")}</div>`:""
  const eventList=`<h3 class="groupTitle">缴费与到期</h3><div class="group">${events.map(e=>`<button class="entry" data-do="${data.read_only?"utility":"edit"}:${e.k}:${e.m}"><span>${e.m} · ${labels[e.k]}<small>${e.status==="paid"?"已缴费":"到期日"}</small></span><b>${yuan(e.total)}</b>${icon("right",16)}</button>`).join("")||'<div class="noData">当天没有缴费或到期记录</div>'}</div>`
  if(d!==this.day&&this.filter===filter&&this.month===m){
   this.day=d
   this.$(".cell[data-selected]")?.removeAttribute("data-selected")
   this.$(`.cell[data-do="day:${d}"]`)?.setAttribute("data-selected","")
  }
  this.open(filter==="all"?"当日明细":labels[filter]+" · 当日明细",`<div class="sheetNav">${btn(dateside(-1),"left","前一天")}<b>${d.slice(0,4)}年${dateLabel(d)} 周${"日一二三四五六"[new Date(d).getUTCDay()]}</b>${btn(dateside(1),"right","后一天")}</div>
   <div class="headAmount"><small>${paid?"实际缴费":"当日费用"}</small>${bigAmount(total)}
   <small>${count?count+" 项已统计"+(estimate?" · 含估算":""):paid?"没有可核实日期的付款":d>data.today?"未来日期":"暂无当日费用"}</small></div>
   ${statementList}
   ${paid?eventList:""}
   <h3 class="groupTitle">每日用量与费用</h3><div class="group">${keys.map(detail).join("")}</div>
   ${!paid?eventList:""}
   <p class="note">缴费记录不计入当天的消费金额。</p>
   ${data.read_only?"":`<div class="actions">${d<=data.today?`<button data-do="daily:${filter==="all"?"power":filter}:${d}">${icon("edit",16)} 记录日费</button>`:""}
    <button data-do="edit:${filter==="all"?"power":filter}:${m}:${d}">${icon("add",17)} ${d>data.today?"登记到期":"记录缴费"}</button></div>`}`)
 }
 defaultDate(m){
  return m===this.data.today.slice(0,7)?this.data.today:at(m,1)
 }
 dailyForm(k,d){
  const rev=this.data.rev,row=this.data.daily[d+"/"+k]
  this.open("记录日费用",`<form>
   <label>日期<input name="date" type="date" required value="${d}" min="2000-01-01" max="${this.data.today}"></label>
   <label>项目<select name="kind">${kinds.map(x=>`<option value="${x}" ${x===k?"selected":""}>${labels[x]}</option>`).join("")}</select></label>
   <label>当日费用（元）<input name="total" type="number" required step=".01" min="0" inputmode="decimal" value="${row?.total??""}"></label>
   <label>当日用量（${units[k]}，可选）<input name="qty" type="number" min="0" step="any" inputmode="decimal" value="${row?.qty??""}"></label>
   <p class="note">这里只记录当日产生的费用。保存后将替代该日自动金额，已出月账单仍按原额显示。</p>
   <button class="primary">保存日费用</button>${row?'<button type="button" class="danger">删除日记录</button>':""}</form>`)
  const f=this.$("form").elements
  f.kind.onchange=f.date.onchange=()=>{if(f.date.value&&f.date.validity.valid)this.dailyForm(f.kind.value,f.date.value)}
  if(row)this.$("button.danger").onclick=()=>{if(confirm("删除这条手工日记录？"))this.load({action:"day_remove",kind:k,date:d,rev})}
  this.formSubmit(v=>({...v,action:"day_save",qty:v.qty||null}))
 }

 formSubmit(getChange){
  const form=this.$("form"),rev=this.data.rev
  form.onsubmit=async e=>{
   e.preventDefault()
   const change=getChange(Object.fromEntries(new FormData(form)))
   if(!change)return
   form.querySelector("button.primary").disabled=true
   await this.load({...change,rev})
   form.querySelector("button.primary").disabled=false
  }
 }
 accounts(){
  const info=this.data.accounts||{}
  const title={power:"家庭用电",charger:"充电桩",water:"水费户号",gas:"燃气账户"}
  this.open("账号接入",`<p class="muted">家庭用电和充电桩分别选择国网电表。点「水费户号」登记或更换户号。余杭水务按完整户号自动匹配。</p>
   ${kinds.map(k=>`<button data-do="provider:${k}" class="entry" style="min-height:66px">
    <span class="name">${badge(k)}<b>${title[k]}</b></span>
    <span class="flex"><small>${esc(info[k])}</small>${icon("right",16)}</span></button>`).join("")}
   <div data-water-connection>${waterConnection(this.data,this.waterHistoryBusy,this.waterHistoryMessage)}</div>
   <div class="group">
   <button class="entry" data-do="settings:water">自选水电实体 ${icon("right",17)}</button>
   <button class="entry" data-do="rate">电价设置 ${icon("right",17)}</button>
   </div>`)
 }
 async waterHistory(){
  if(this.waterHistoryBusy)return
  this.waterHistoryBusy=true
  this.waterHistoryMessage=""
  this.refreshSheet(["water"])
  try{
   const {added,months,missing,partial,provider,records,first,latest,updated,payments,readings,date_columns}=await this.h.callWS({type:"hz_living/water_history"})
   const count=`查询 ${months} 个月，新增 ${added} 天`
   this.waterHistoryMessage=provider==="yuhang"?
    `返回 ${records} 条，有效 ${months} 个月${first?"（"+first+" 至 "+latest+"）":""}，新增 ${added} 个月。`+
    (updated!=null?`补齐 ${updated} 期日期。缴费日 ${payments} 期，抄表日 ${readings} 期。`:"")+
    (date_columns?.length?"日期字段："+date_columns.join("、"):""):
    `${partial?"部分完成。":""}${count}，${missing?"仍缺 "+missing+" 天":partial?"请稍后重试":"今年用量已齐全"}。`
   await this.load(undefined,false,["water"])
  }catch{
   this.waterHistoryMessage=this.data.yuhang_water?"补查失败，请核对余杭水务登录状态，至少间隔一分钟再试。":"补查失败，请核对杭水登录状态后稍后重试。"
  }finally{
   this.waterHistoryBusy=false
   if(this.page?.[0]==="accounts"&&this.$("dialog").open)this.refreshSheet(["water"])
   else if(!this.$("dialog").open)this.notify(this.waterHistoryMessage)
  }
 }
 cancelFlow(){
  this.flowSeq=(this.flowSeq||0)+1
  if(this.flowPath)this.h.callApi("DELETE",this.flowPath).catch(()=>{})
  this.flowPath=null
 }
 async provider(k,values){
  if(!kinds.includes(k))return
  const base="config/config_entries/options/flow"
  if(!values)this.cancelFlow()
  const seq=this.flowSeq
  this.open("账号接入","<p>正在连接 Home Assistant…</p>")
  try{
   if(!values){
    const result=await this.h.callApi("POST",base,{handler:this.data.entry_id})
    if(result.type!=="menu")throw Error("not_ready")
    const path=base+"/"+result.flow_id
    if(seq!==this.flowSeq){this.h.callApi("DELETE",path).catch(()=>{});return}
    this.flowPath=path
    values={next_step_id:k}
   }
   const step=await this.h.callApi("POST",this.flowPath,values)
   if(seq!==this.flowSeq)return
   if(step.type==="create_entry"){
    this.flowPath=null
    this.$("dialog").close()
    await this.load()
    this.notify(k==="water"?"本地户号设置已保存":"账户设置已保存")
    return
   }
   if(step.type==="abort"){
    this.flowPath=null
    this.open("账号接入",`<p>${esc(flowText.abort[step.reason]||"请重新打开配置")}</p>`)
    await this.load()
    return
   }
   // The panel only edits the water account. HA owns the separate login flow.
   if(k==="water"&&(step.step_id!=="water"||step.data_schema.some(f=>!["water_number","clear"].includes(f.name)))){
    throw Error("native_water_login_required")
   }
   const spec=flowText.step[step.step_id]
   const fields=step.data_schema.map(field=>{
    const key=field.name,required=field.required?"required":""
    if(field.options){
     return `<label>${spec.data[key]}<select name="${key}" ${required}>${field.default?"":'<option value="">请选择</option>'}${field.options.map(([id,label])=>`<option value="${esc(id)}" ${field.default===id?"selected":""}>${esc(label)}</option>`).join("")}</select></label>`
    }
    if(key==="clear")return `<label class="flex"><input style="width:20px" type="checkbox" name="clear">${spec.data[key]}</label>`
    return `<label>${spec.data[key]}<input name="${key}" type="${key==="password"?"password":"text"}" autocomplete="${key==="password"?"current-password":key==="verification_code"?"one-time-code":"off"}" ${["phone","verification_code"].includes(key)?'inputmode="numeric"':""} ${required}></label>`
   }).join("")
   const err=step.errors?.base
   this.open(spec.title,`<p class="muted">${esc(spec.description.replace("{status}",step.description_placeholders?.status||"未登记"))}</p>
    <form>${fields}<p class="danger">${err?esc(flowText.error[err]||"请检查输入"):""}</p>
    <button class="primary">${step.step_id==="power"?"登录并接入":step.step_id==="new_gas"?"核验并添加":step.step_id==="water"?"保存户号":"确认"}</button></form>`)
   this.$("form").onsubmit=e=>{
    e.preventDefault()
    const data=Object.fromEntries(new FormData(e.target))
    if(data.clear)data.clear=true
    this.provider(k,data)
   }
  }catch{
   if(seq===this.flowSeq){
    this.cancelFlow()
    this.open("接入未完成",'<p>请检查输入或在 HA 集成详情页打开「配置」重试。</p><a href="/config/integrations/integration/hz_living">前往集成设置</a>')
   }
  }
 }
 edit(k,m,eventDay=null){
  const rev=this.data.rev,item=this.data.manual[m+"/"+k],qty=item?.qty
  this.open(item?"编辑账单":"记录账单",`<form><div class="spread"><label>账期<input name="month" type="month" required min="2000-01" max="2099-12" value="${m}"></label><label>缴费项目<select name="kind">${kinds.map(x=>`<option value="${x}" ${x===k?"selected":""}>${labels[x]}</option>`).join("")}</select></label></div>
  <label>正式账单金额（元）<input inputmode="decimal" name="total" type="number" min="0" step=".01" required value="${item?.total??""}"></label>
  <label>账单用量（${units[k]}，可选）<input inputmode="decimal" name="qty" type="number" min="0" step="any" placeholder="留空沿用已有用量" value="${qty??""}"></label>
  <label>缴费状态<select name="status"><option value="unknown">未确认</option><option value="due">待缴</option><option value="paid">已缴</option></select></label>
  <label id="dayfield"><span></span><input name="day" type="date" value="${item?.day??""}"></label>
  <p class="muted">每月每项保留一张账单，优先于自动数据。仅做本地记录，不会发起支付。</p>
  <button class="primary">保存账单</button>${item?'<button type="button" class="danger">删除手工记录</button>':""}</form>`)
  const f=this.$("form").elements
  const update=()=>{
    this.$("#dayfield").style.display=f.status.value==="unknown"?"none":"grid"
    this.$("#dayfield span").textContent=(f.status.value==="paid"?"缴费日":"到期日")+"（可选）"
    f.day.max=f.status.value==="paid"?this.data.today:"2099-12-31"
  }
  f.status.value=item?.status||(eventDay?(eventDay>this.data.today?"due":"paid"):"unknown")
  if(eventDay&&!item)f.day.value=eventDay
  update()
  f.status.onchange=()=>{f.day.value=f.status.value==="paid"?eventDay&&eventDay<=this.data.today?eventDay:this.data.today:f.status.value==="due"?eventDay||"":"";update()}
  f.kind.onchange=f.month.onchange=()=>{if(f.month.value&&f.month.validity.valid)this.edit(f.kind.value,f.month.value,eventDay)}
  if(item)this.$("button.danger").onclick=()=>{if(confirm("删除这张手工账单并恢复自动数据？"))this.load({action:"remove",kind:k,month:m,rev})}
  this.formSubmit(v=>({...v,kind:k,action:"save",qty:v.qty||null,day:v.status==="unknown"?null:v.day}))
 }
 bind(k){
  const b=this.data.bindings[k]||{}
  const fields=[["total","月金额实体（元）"],["qty","月用量实体（"+units[k]+"）"],["period","账期实体（可选，YYYY-MM）"]]
  fields.push(["daily_total","日费用实体（元）"],["daily_date","对应日期实体（YYYY-MM-DD）"],["daily_qty","日用量实体（"+units[k]+"，可选）"])
  this.open("水电数据源",`<div class="segment">${["power","charger","water"].map(x=>`<button aria-pressed="${x===k}" data-do="settings:${x}">${brief[x]}</button>`).join("")}</div>
  <p class="muted">绑定已有的 HA 传感器，每 5 分钟读取一次。月数据和日数据可分别配置，日费用需搭配日期。</p>
  <form>${fields.map(([name,label])=>`<label>${label}<input list="entities" name="${name}" value="${esc(b[name])}" placeholder="搜索实体名称或 ID" autocomplete="off"></label>`).join("")}
  <datalist id="entities">${Object.entries(this.h.states).filter(([id])=>/^(sensor|input_number|input_datetime)[.]/.test(id)&&!id.startsWith("sensor.hz_living")).map(([id,s])=>`<option value="${esc(id)}">${esc(s.attributes.friendly_name)}</option>`).join("")}</datalist>
  <p class="muted">无账期时只选本月累计值，不能选余额、上月费用或总表读数。历史账单需搭配对应账期。全部留空可解绑，变更会清除该项目的自动快照，手工记录保留。</p>
  <button class="primary">保存数据源</button></form>`)
  this.formSubmit(v=>{
    if(Object.keys(v).every(key=>v[key]===(b[key]||""))){this.$("dialog").close();return}
    if((Object.keys(b).length||this.data.active_sources.includes(k))&&!confirm("更换数据源将清除该项目的自动快照，是否继续？"))return
    return {action:"bind",kind:k,...v}
  })
 }
 exportCSV(){
  const rows=[["账期","项目","用量","单位","费用(元)","来源","状态","缴费或到期日"]]
  for(const m of Object.keys(this.data.months).sort().reverse())for(const k of kinds){
   const it=this.data.months[m][k]
   if(it)rows.push([m,labels[k],it.qty,units[k],it.total,it.source==="water_settled"?"已计入 "+it.settled_in+" 账单":this.data.yuhang_water&&it.source==="water_bill"?"余杭水务账单":source[it.source],{due:"待缴",paid:"已缴",unknown:"未确认"}[it.status],it.day])
  }
  const a=document.createElement("a")
  a.href=URL.createObjectURL(new Blob(["\uFEFF",rows.map(r=>r.join(",")).join("\r\n")],{type:"text/csv;charset=utf-8"}))
  a.download="生活缴费-"+this.data.today+".csv";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)
 }
}
if(!customElements.get("hz-living-panel-v230b9"))customElements.define("hz-living-panel-v230b9",LivingPanel)
