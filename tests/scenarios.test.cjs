const test = require("node:test");
const assert = require("node:assert/strict");
const A = require("../app.js");
test("verified decisions precede estimates and sample, verification failure hides positions",()=>{
  const example={history:[{asOf:"2026-12-31",executionSession:"2027-01-04",positions:[{label:"ONLYTEST",capBps:1400,eBps:0}]}]};
  const html=A.backtestPage(undefined,example);
  assert.ok(html.includes("ONLYTEST 14%") && html.indexOf("ONLYTEST")<html.indexOf("2026-09-30"));
  assert.match(html,/2027-01-04 미국 종가/);
  assert.equal(html.match(/bridge-card/g).length,4);
  assert.doesNotMatch(A.backtestPage(undefined,example,{}),/ONLYTEST/);
  assert.deepEqual(A.HISTORY_PANEL.drawdowns["5/30"],[202112,202212,202307,8]);
  assert.deepEqual(A.HISTORY_PANEL.drawdowns["5/0"],[202112,202212,202307,11]);
});
test("zero shock, relative PER and exchange rate, interim losses, rebalancing",()=>{
  const r=A.simulate(Array(4).fill([20,-10,0]),10);
  for(const x of r) {
    assert.ok(Math.abs(x.usd-8)<1e-9 && Math.abs(x.krw-18.8)<1e-9);
    assert.equal(x.dd,0);
  }
  const [mix,cap,fin]=A.simulate([[0,0,40],[0,0,0],[0,0,0],[0,0,0]]);
  assert.equal(cap.dd,-40);
  assert.equal(fin.usd,0);
  assert.ok(mix.usd>0);
  for(let j=1;j<=4;j++)assert.ok(Math.abs(mix.path[j]/mix.path[j-1]-(.7*cap.path[j]/cap.path[j-1]+.3))<1e-12);
  assert.throws(()=>A.simulate([]));
});
test("scenario interactions update all five strategies and restore inputs",()=>{
  assert.equal(A.parseRoute("#/scenario").page,"scenario");
  const html=A.scenarioPage();
  assert.equal(html.match(/data-factor=/g).length,13);
  assert.match(html,/다섯 가지 가정 한눈에 보기/);
  const inputs=Array.from({length:13},()=>({parentElement:{querySelector:()=>({})}}));
  const table={},root={querySelectorAll:s=>s==="[data-factor]"?inputs:[],querySelector:()=>table};
  for(const [i,[,,v]] of A.CASES.entries()){
    A.changeCase(root,i);
    assert.equal(table.innerHTML,A.scenarioTable(v,0));
    assert.doesNotMatch(table.innerHTML,/NaN|undefined/);
  }
  const old=table.innerHTML;
  inputs[12].value="10";
  A.changeCase(root);
  assert.notEqual(table.innerHTML,old);
});
