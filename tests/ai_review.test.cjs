const test = require("node:test");
const assert = require("node:assert/strict");
const { AI_REVIEWS, validReview, aiReviewMarkup } = require("../app.js");
const now = Date.parse("2026-12-28T02:00:00Z");
const a = AI_REVIEWS[0];
const view = { kind: "WAITING", quarter: "2026Q4", recorded: 0 };
const cap = { asOf: a.asOf, state: "READY", top: a.rows.filter(r => r[1]).map(([ticker]) => ({ ticker, mcap: 1e12 })) };
const feed = { payload: {cap} };
const quant = { payload: { asOf:a.asOf, status:"APPROXIMATE", candidates:a.rows.filter(r => r[2]).map(([ticker])=>({ticker,name:ticker,strengths:[]})) } };
test("the two AI sleeves balance independently and exclude duplicates", () => {
  assert.equal(validReview(a, now), true);
  for (const edit of [r=>r[0][3]++,r=>r[1][0]=r[0][0],r=>r[1][4]=1,r=>r[1][3]=-1]) {
    const copy=structuredClone(a); edit(copy.rows); assert.equal(validReview(copy, now),false);
  }
});
test("dated preview only matches same-day candidates before close", () => {
  const show = () => aiReviewMarkup(view,feed,quant,false,now,[a]);
  assert.match(show(), /AI 잠정 검토안/);
  assert.match(show(), /18%/);
  assert.match(show(), /62%에서 70%/);
  assert.doesNotMatch(aiReviewMarkup(view,feed,quant,true,Date.parse("2026-12-31T21:01Z"),[a]), /잠정 검토안/);
  const other = structuredClone(quant); other.payload.asOf="2026-12-25";
  assert.match(aiReviewMarkup(view,feed,other,true,now,[a]),/검토 대기/);
  other.payload.asOf=a.asOf; other.payload.candidates[0].ticker="ZZZ";
  assert.match(aiReviewMarkup(view,feed,other,true,now,[a]),/검토 대기/);
  for (const kind of ["INVALID","FETCH_FAILED","BLOCKED","STALE","MISSED","LOADING"])
    assert.equal(aiReviewMarkup({ ...view, kind },feed,quant,false,now,[a]),"");
});
test("recorded review requires exact receipt and original allocations", () => {
  const digest="d".repeat(64), later=Date.parse("2027-01-03T00:00Z");
  const review={...a,asOf:"2026-12-31",reviewed:"2027-01-02",receipt:digest};
  const record={asOf:review.asOf,publishedAt:"2027-01-01T00:00:00Z",
    positions:a.rows.map(([label,capBps,eBps])=>({label,capBps,eBps}))};
  const state={kind:"RECORDED",record,aiDigest:digest};
  const render=()=>aiReviewMarkup(state,null,null,true,later,[a,review]);
  assert.match(render(),/AI 분기 검토안/);
  state.aiDigest="e".repeat(64);assert.match(render(),/검토 대기/);
  state.aiDigest=digest;record.positions[0].capBps=0;assert.match(render(),/검토 대기/);
});
