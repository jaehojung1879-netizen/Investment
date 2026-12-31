const test = require("node:test");
const assert = require("node:assert/strict");
const A = require("../app.js");
test("method is navigable and links to existing studies", () => {
  assert.equal(A.parseRoute("#/method").page,"method");
  const html = A.methodPage();
  const index = require("../docs/research-index/research-index.json");
  for (const [,id] of html.matchAll(/href="#\/research\/([^"]+)"/g))
    assert.ok(index.studies.some(s=>s.id === id),id);
  assert.match(html,/미측정/);
  assert.match(html,/KODEX 200/);
  assert.match(html,/사후 비교/);
});
test("sensitivity is tied to the dated review, not a forecast", () => {
  const a = A.AI_REVIEWS.find(r=>r.reviewed==="2026-12-28" && !r.receipt);
  const transfer = a.rows.reduce((s,[,c,e,x,y])=>s+Math.abs(x+y-c-e),0)/2;
  assert.equal(transfer,1500);
  for (const n of [-30,-10,0,10,30]) assert.ok(A.impactExample(n).endsWith((n*transfer/10000).toFixed(2)+"%p"));
});
