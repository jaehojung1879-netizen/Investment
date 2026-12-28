const test = require("node:test");
const assert = require("node:assert/strict");
const {filingReview, AI_REVIEWS} = require("../app.js");
const a = AI_REVIEWS[0], now = Date.parse("2026-12-28T03:00Z");
const q = {payload:{asOf:"2026-12-24",status:"APPROXIMATE"},ref:"signal-history",
  status:{latestSha256:"f58f5255ac1feb612d8c5147afd9f2b165001ef3c99c5de88145d00dd5f90c5c"}};
test("only the reviewed publication can clear pending checks",()=>{
  const rows = filingReview(a,q,now);
  assert.equal(rows.length,4);
  for (const [, , link] of rows) assert.match(link,/href="https:\/\/www.sec.gov/);
  assert.match(rows[0][1],/CRUS 65.25/);
  for (const args of [[null,q,now],[a,null,now],[a,{...q,status:{}},now],
    [a,q,now-86400000],[a,q,Date.parse("2026-12-31T21:00Z")]]) {
    assert.deepEqual(filingReview(...args),[]);
  }
});
