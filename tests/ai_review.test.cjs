const test = require("node:test");
const assert = require("node:assert/strict");
const { AI_REVIEWS, validReview, activeReview, reviewTable, reviewArchive, reviewSums } = require("../app.js");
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
test("a preview review applies only to the names it argued about, before the close", () => {
  const live = (v = view, f = feed, q = quant, at = now) => activeReview(v, f, q, at, [a]);
  assert.equal(live(), a);
  const html = reviewTable(a); assert.match(html, />18%</); assert.match(html, /AI 검토안/); assert.match(a.risk, /62%에서 70%/);
  assert.deepEqual(reviewSums(a, a.theme.ids), { rule: 6200, to: 7000 }); // the risk sentence quotes these two
  assert.equal(live(view, feed, quant, Date.parse("2026-12-31T21:01Z")), null);
  const other = structuredClone(quant); other.payload.asOf="2026-12-25"; assert.equal(live(view, feed, other), null);
  other.payload.asOf=a.asOf; other.payload.candidates[0].ticker="ZZZ"; assert.equal(live(view, feed, other), null);
  // Prices move daily. The same names keep the review; a new name, an older price date or a failed check ends it.
  const later = structuredClone(feed); later.payload.cap.asOf = "2026-12-29"; assert.equal(live(view, later, quant, Date.parse("2026-12-30T06:00Z")), a);
  later.payload.cap.top[4].ticker = "AVGO"; assert.equal(live(view, later, quant, Date.parse("2026-12-30T06:00Z")), null);
  const early = structuredClone(feed); early.payload.cap.asOf = "2026-12-23"; assert.equal(live(view, early), null);
  for (const state of ["UNVERIFIED", "BLOCKED"]) { const f = structuredClone(feed); f.payload.cap.state = state; assert.equal(live(view, f), null); }
  for (const kind of ["PREVIEW","INVALID","FETCH_FAILED","BLOCKED","STALE","MISSED","OVERDUE","LOADING"])
    assert.equal(live({ ...view, kind }), null, kind);
  assert.equal(live({ ...view, recorded: 1 }), null);
});
test("recorded review requires exact receipt and original allocations", () => {
  const digest="d".repeat(64), later=Date.parse("2027-01-03T00:00Z");
  const review={...a,asOf:"2026-12-31",reviewed:"2027-01-02",receipt:digest};
  const record={asOf:review.asOf,publishedAt:"2027-01-01T00:00:00Z",
    positions:a.rows.map(([label,capBps,eBps])=>({label,capBps,eBps}))};
  const state={kind:"RECORDED",record,aiDigest:digest};
  const live=()=>activeReview(state,null,null,later,[a,review]);
  assert.equal(live(),review);
  assert.match(reviewArchive(live(),new Map(),later,[a,review]),/지금 명단에 적용하지 않습니다[\s\S]*12월 28일 검토/);
  state.aiDigest="e".repeat(64);assert.equal(live(),null);
  state.aiDigest=digest;record.positions[0].capBps=0;assert.equal(live(),null);
});
