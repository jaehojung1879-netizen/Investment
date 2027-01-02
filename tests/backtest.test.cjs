const test = require("node:test");
const assert = require("node:assert/strict");
const A = require("../app.js");
const {quarters, perf, tests} = A.HISTORY_PANEL;
test("47 decisions cover 140 months and compound to all five displayed results",()=>{
  assert.equal(quarters.length,47);
  for(const [i,q] of quarters.entries()){
    assert.equal(q.date.slice(0,7),new Date(Date.UTC(2014,2+3*i,1)).toISOString().slice(0,7));
    assert.equal(new Set(q.cap).size,5);
    assert.equal(new Set(q.fin.map(x=>x[2])).size,5);
    assert.ok(q.returns.every(Number.isFinite));
  }
  assert.equal(quarters.at(-1).end,202511);
  ["5/30","5/0","E","SPY","QQQ"].forEach((k,j)=>{
    const end=quarters.reduce((v,q)=>v*(1+q.returns[j]/100),1);
    assert.ok(Math.abs(100*(end**(12/140)-1)-perf[k][0])<0.0001);
  });
});
test("family is complete and corrected p-values dominate raw",()=>{
  assert.equal(new Set(tests.map(x=>x.slice(0,2).join(":"))).size,163);
  for(const [, ,raw,h,m,lo,hi] of tests){
    assert.ok(0<raw && raw<=h && raw<=m && m<=1 && h<=1 && lo<hi);
    assert.equal(m<.05,lo>0||hi<0);
  }
  const spy=tests.find(([a,b])=>a==="5/30"&&b==="SPY");
  assert.ok(spy[3]>.05 && spy[4]<.05 && spy[7]>.05);
});
test("archive link, filters and partial quarter remain distinct from actual records",()=>{
  const route=A.parseRoute("#/backtest?year=2021");
  assert.equal(route.page,"backtest");
  const body=A.backtestPage(route.params);
  assert.equal(body.match(/class="hist-quarter"/g).length,4);
  assert.match(body,/구글 C주의 1개/);
  assert.match(A.backtestPage(),/11월까지/);
  assert.doesNotMatch(A.backtestPage(new URLSearchParams("year=<script>")),/NaN|undefined|<script>/);
  assert.match(A.methodPage(),/#\/backtest/);
});
