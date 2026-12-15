// Node's built-in test runner uses the same UI and math as the browser.
const {test} = require("node:test")
const assert = require("node:assert/strict")
const fs = require("node:fs")
const vm = require("node:vm")
const path = require("node:path")
const src = fs.readFileSync(path.join(__dirname, "../custom_components/hz_living/panel.js"), "utf8")
const {LivingPanel, gridBill, billHistory} = vm.runInNewContext(
  src + "\n;({LivingPanel, gridBill, billHistory})",
  {FormData:class {*[Symbol.iterator](){}}, HTMLElement:class {}, customElements:{get(){}, define(){}}}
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
