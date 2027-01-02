const test = require("node:test"), assert = require("node:assert/strict");
const A = require("../app.js");
const start = {day:"2027-01-04",official:99.75,cap:99.75,financial:99.75,SPY:99.9,QQQ:99.9,XLK:99.9,SPMO:99.9};
const panel = {schema:"forward-v1",digest:"abc",series:[start]};
const now = Date.parse("2027-01-05T00:00:00Z");
test("same receipt, same close, complete quotes only",()=>{
  assert.equal(A.validatePanel(panel,"abc",now),panel.series);
  assert.equal(A.validatePanel(panel,"abc",now-86400000),null);
  assert.equal(A.validatePanel(panel,"xyz",now),null);
  for(const row of [start,{...start,day:"2027-01-05",SPY:null}])
    assert.equal(A.validatePanel({...panel,series:[start,row]},"abc",now+86400000),null);
  assert.match(A.performanceBlock({recorded:1,forward:[start]},now),/-0.15%p/);
});
test("weekly menu, attribution, dated commentary",()=>{
  assert.match(require("node:fs").readFileSync(require("node:path").join(__dirname,"../index.html"),"utf8"),/href="#decision" data-page="operations"/);
  const feed={payload:{generatedAt:"2027-01-01T10:00:00Z",news:[]}};
  assert.equal(A.briefing(feed,now-2*86400000).length,2);
  assert.equal(A.briefing(feed,now+4*86400000).length,0);
  const b={start:"2026-12-28",end:"2026-12-31",returnPct:-2.51};
  const p={paper:{aiEdge01:"APPROVED",evaluation:{books:{AI_EDGE_01_TOP5:b}}}};
  b.pairedEtf={SPY:{...b,returnPct:-2.15}};
  assert.match(A.aiPair(p),/-0.36%p/);
  b.pairedEtf.SPY.start="2026-12-27";
  assert.equal(A.aiPair(p),"");
});
