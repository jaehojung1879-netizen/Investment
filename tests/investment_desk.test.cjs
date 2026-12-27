// Quarterly plan, summary, market and research pages. Fixtures are synthetic.
const test = require("node:test"), assert = require("node:assert/strict"), fs = require("node:fs"), path = require("node:path");
const { webcrypto, createHash } = require("node:crypto");
globalThis.crypto = webcrypto;
const root = path.resolve(__dirname, ".."), A = require(path.join(root, "app.js")), F = require("./quarterly_plan_fixtures.cjs");
const SHA = "b".repeat(40), clone = structuredClone, at = (s) => Date.parse(s);
const load = (scene) => A.parsePlan(scene.files, SHA, scene.now);
const see = async (scene) => { const b = await load(scene), view = A.planView(b, null, scene.now); return { b, view, rows: A.planRows(view.record, view.base, b.comparable) }; };
const actions = (rows) => Object.fromEntries(rows.map((r) => [F.letter(r.id), r.action]));

test("last session of a quarter and its close follow the exchange calendar", () => {
  assert.equal(A.quarterSession("2026Q4"), "2026-12-31"); assert.equal(A.quarterSession("2027Q1"), "2027-03-31");
  assert.equal(A.quarterSession("2024Q1"), "2024-03-28"); // Good Friday on the 29th
  assert.equal(A.quarterSession("2023Q3"), "2023-09-29"); // the 30th is a Saturday
  assert.equal(A.sessionClose("2026-12-31"), at("2026-12-31T21:00:00Z")); assert.equal(A.sessionClose("2027-06-30"), at("2027-06-30T20:00:00Z"));
});
test("the engine's own files open, and its local copies never pass for a publication", async () => {
  const at = { WAITING: "2027-01-01T00:00:00Z", PREVIEW: "2027-01-01T00:00:00Z", RECORDED: "2027-01-01T00:00:00Z", BLOCKED: "2027-01-01T00:00:00Z", STALE: "2027-01-01T00:00:00Z", MISSED: "2027-01-04T14:00:00Z", NEXT: "2027-04-01T00:00:00Z" };
  for (const [state, t] of Object.entries(at)) {
    const now = Date.parse(t), kind = state === "NEXT" ? "RECORDED" : state;
    await assert.rejects(A.parsePlan(F.engine(state), SHA, now), (e) => e.code === "SCHEMA" && /시험 자료/.test(e.message), state);
    const { b, view, rows } = await see(F.engineScene(state, now)); assert.equal(view.kind, kind, state);
    const html = A.quarterPage(b, view, rows, null, null); assert.equal(/합계/.test(html), kind === "RECORDED", state); assert.doesNotMatch(html, /undefined|null|NaN/, state);
  }
  const { b, rows } = await see(F.engineScene("NEXT", Date.parse(at.NEXT)));
  assert.equal(b.history.length, 2); assert.equal(rows.filter((r) => r.after).reduce((s, r) => s + r.after, 0), 10000); assert.equal(rows.reduce((s, r) => s + r.delta, 0), 0);
});
test("every contract state is told apart, and only a recorded list shows weights", async () => {
  const kinds = {};
  for (const [name, scene] of Object.entries(F.SCENES)) if (name !== "tampered") {
    const { b, view, rows } = await see(scene), html = A.quarterPage(b, view, rows, null, null);
    kinds[name] = view.kind; assert.equal(Boolean(view.record), view.kind === "RECORDED", name); assert.equal(/합계 · /.test(html), F.HELD.includes(name), name);
    if (view.kind !== "RECORDED") assert.doesNotMatch(view.title, /확정했습니다/, name);
    assert.match(html, /cap70-e30-ops-v1/); assert.match(html, /백테스트 성과를 이 명단의 성과로 옮겨 적지 않습니다/);
  }
  assert.deepEqual(kinds, { waiting: "WAITING", preview: "PREVIEW", firstBlocked: "BLOCKED", overdue: "OVERDUE", recorded: "RECORDED", nextWaiting: "WAITING", nextRecorded: "RECORDED", replaced: "RECORDED", gap: "RECORDED", stale: "STALE", blocked: "BLOCKED", missed: "MISSED" });
  assert.match((await see(F.SCENES.firstBlocked)).view.note, /분기말 시총 자료 없음.*다시 시도/);
});
test("first record: seven issuers after three overlaps, still 100%, nothing to compare", async () => {
  const { b, view, rows } = await see(F.SCENES.recorded);
  assert.equal(rows.length, 7); assert.deepEqual(rows.map((r) => r.after), [2000, 2000, 2000, 1400, 1400, 600, 600]);
  assert.equal(b.comparable, false); assert.equal(A.planChangeText(view, rows), "비교할 직전 명단 없음");
  assert.match(A.planTable(rows, "x"), /합계 · 7개 기업[\s\S]*100%/); assert.doesNotMatch(A.planTable(rows, "x"), />변화</); assert.match(A.planTable(rows, "x"), /두 묶음에 모두 해당/);
});
test("next quarter: 14→20, 20→14, 20→6, 6→0 and new names are read off the numbers", async () => {
  const { view, rows } = await see(F.SCENES.nextRecorded), by = Object.fromEntries(rows.map((r) => [F.letter(r.id), [r.before, r.after, r.delta]]));
  assert.deepEqual(actions(rows), { A: "축소", B: "유지", C: "축소", D: "확대", E: "유지", F: "유지", G: "제외", H: "편입", J: "편입" });
  assert.deepEqual(by.D, [1400, 2000, 600]); assert.deepEqual(by.C, [2000, 600, -1400]); assert.deepEqual(by.G, [600, 0, -600]);
  assert.equal(rows.reduce((s, r) => s + r.delta, 0), 0); assert.equal(A.planChangeText(view, rows), "편입 2 · 제외 1 · 비중 변경 3");
  assert.match(rows.find((r) => r.id === F.issuer("C")).cause, /시총 묶음 이탈/); assert.equal(rows.find((r) => r.id === F.issuer("G")).label, "SYNG");
});
test("a company name comes from the other files, else its SEC number is shown", async () => {
  const { rows } = await see(F.SCENES.recorded), named = A.planTable(A.planNames(rows, { payload: { candidates: [{ ticker: "SYNA", name: "합성 에이" }] } }, null, { names: { SYNB: "합성 비" } }), "x");
  assert.match(named, /합성 에이/); assert.match(named, /합성 비/); assert.match(named, /SEC 등록번호 3</);
});
test("full replacement lists every departure and every arrival", async () => {
  const { rows } = await see(F.SCENES.replaced), count = (a) => rows.filter((r) => r.action === a).length;
  assert.equal(count("편입"), 10); assert.equal(count("제외"), 8); assert.equal(count("유지"), 0);
});
test("a missed quarter in between is not a comparison", async () => {
  const { b, view, rows } = await see(F.SCENES.gap);
  assert.equal(b.comparable, false); assert.ok(rows.every((r) => r.action === null && r.delta === null)); assert.match(A.quarterPage(b, view, rows, null, null), /바로 앞 분기가 아닙니다/);
});
test("waiting or a failure never overwrites the last recorded list", async () => {
  for (const name of ["nextWaiting", "stale", "blocked", "missed"]) {
    const { b, view, rows } = await see(F.SCENES[name]); assert.equal(view.last.quarter, "2026Q4", name); assert.equal(view.recorded, 1);
    const html = A.quarterPage(b, view, rows, null, null); assert.match(html, /지난 확정본 · 2026년 4분기/, name); assert.match(html, /이번 분기 명단이 아닙니다/);
  }
});
test("no record is not a zero return, and a record claims none", async () => {
  const page = async (n) => { const s = await see(F.SCENES[n]); return A.quarterPage(s.b, s.view, s.rows, null, null); };
  assert.match(await page("waiting"), /수익률이 0%라는 뜻이 아니라/); assert.match(await page("nextRecorded"), /확정 기록 2건. 기록 이후 수익률은 아직 계산하지 않습니다/);
});
test("contract violations are refused with their reason", async () => {
  const edit = (fn, base = F.q4) => { const r = clone(base); fn(r); return F.publish(r, base === F.q1 ? [F.q4] : []); }, pos = (fn) => edit((r) => fn(r.positions));
  const forged = F.chain([F.q4, F.q1]); forged[0].payload = clone(F.q4); forged[0].payload.positions[0].score = 1;
  const cases = {
    HASH: [F.SCENES.tampered.files, F.publish(F.q4, [], { tamper: "history" }), { ...F.publish(F.q4), history: null }, { ...F.publish(F.q4), status: null }, F.publish(F.q1, [], { receipts: forged }), F.publish(F.q1, [], { receipts: F.chain([F.q4, F.q1]).slice(1) }),
      F.publish(F.q4, [], { status: { records: 2 } }), F.publish(F.q4, [], { status: { lastDigest: "0".repeat(64) } }), F.publish(F.q4, [], { status: { lastAttempt: { quarter: "2026Q4", generatedAt: F.q4.generatedAt, state: "PREVIEW", warnings: [] } } })],
    WEIGHT: [pos((p) => { p[0].targetBps = 1900; }), pos((p) => { p[0].capBps = 14; }), pos((p) => { p.pop(); }), pos((p) => { p[1].capRank = 1; }), pos((p) => { p.splice(4); })],
    ISSUER: [pos((p) => { Object.assign(p[1], { issuerId: p[0].issuerId, securityId: `US-${p[0].issuerId.slice(3)}-${p[1].label}` }); }), pos((p) => { p[1].securityId = p[0].securityId; }), pos((p) => { p[0].securityId = null; })],
    DATE: [edit((r) => { r.cutoffAt = "2026-12-31T20:59:00Z"; }), edit((r) => { r.asOf = "2026-12-30"; }), pos((p) => { p[0].filingDate = "2026-12-31"; }), edit((r) => { r.generatedAt = "2026-12-31T21:00:00Z"; }), edit((r) => { r.generatedAt = "2027-01-04T13:30:00Z"; }), edit((r) => { r.generatedAt = "2028-01-01T00:00:00Z"; }),
      edit((r) => { r.executionSession = "2027-01-15"; }), edit((r) => { r.nextReview = "2027-06-30"; }), edit((r) => { r.sourceRefs[1].asOf = "2026-11-30"; }), F.publish(F.q4, [], { status: { publishedAt: "2027-01-01T00:00:00Z" } })],
    TEXT: [pos((p) => { p[0].label = "<IMG>"; }), pos((p) => { p[0].label = "가\u202e나"; })],
    FORBIDDEN: [pos((p) => { p[0].order = 1; }), edit((r) => { r.accountValue = 1; })],
    CHANGE: [edit((r) => { r.changes[0].deltaBps += 100; }, F.q1), edit((r) => { r.changes.pop(); }, F.q1), edit((r) => { r.changes[0].action = "KEEP"; }, F.q1), edit((r) => { r.previousQuarter = "2026Q3"; }, F.q1), edit((r) => { r.changes = F.changes(F.positions(["A", "B", "C", "D", "F"], ["A", "B", "C", "E", "G"]), r.positions); }, F.q1),
      F.publish(F.q4, [], { page: { warnings: ["FIRST_RECORD"], positions: F.q1.positions } }), F.publish(F.q4, [], { receipts: F.chain([F.record("RECORDED", "2026Q4", { book: F.BOOKS["2027Q1"] })]) }), F.publish(F.record("RECORDED", "2026Q4", { book: F.BOOKS["2027Q1"] }), [F.q4])],
    SCHEMA: [edit((r) => { r.schema = "top5-site-2"; }), edit((r) => { r.mode = "LIVE"; }), edit((r) => { r.approximate = false; }), edit((r) => { r.ruleVersion = "cap70-e30-v1"; }), edit((r) => { r.capUniverse = "SAT01-352-e950496-Q-v1"; }), edit((r) => { r.currency = "KRW"; }), pos((p) => { p[0].reason = "E"; }), pos((p) => { p[0].signals = 7; }), pos((p) => { p[3].score = 1; }),
      edit((r) => { r.sourceRefs[0].sha256 = "x"; }), edit((r) => { r.sourceRefs.pop(); }), F.publish(F.record("BLOCKED", "2026Q4", { positions: F.q4.positions })), F.publish(F.q4, [], { status: { synthetic: true } }), F.publish(F.q4, [], { status: { status: "LOCAL_ONLY" } })],
  };
  for (const [code, list] of Object.entries(cases)) for (const [i, files] of list.entries())
    await assert.rejects(A.parsePlan(files, SHA, F.NOW.q1), (e) => e.code === code, `${code} ${i}`);
});
test("a failed read never borrows a list, and each failure says which one it is", () => {
  const seen = ["NOT_PUBLISHED", "FETCH_FAILED", "HASH"].map((code) => A.planView(null, { code, message: "게시된 해시와 파일이 다릅니다" }, F.NOW.before));
  assert.deepEqual(seen.map((v) => v.kind), ["NOT_PUBLISHED", "FETCH_FAILED", "INVALID"]); assert.ok(seen.every((v) => v.record === null && v.quarter === "2026Q4" && v.review === "2026-12-31"));
  assert.match(A.planView(null, { code: "NOT_PUBLISHED" }, at("2026-12-27T00:00:00Z")).title, /12월 31일/);
});
test("the quantitative parser still refuses weights", async () => {
  const latest = Buffer.from(JSON.stringify({ schema: "top5-site-2", approximate: true, asOf: "2026-12-24", status: "INSUFFICIENT", candidates: [], weight: 1 }));
  await assert.rejects(A.parseQuant(latest, Buffer.from(JSON.stringify({ latestSha256: F.sha(latest) })), "x"));
});

const candidate = (rank, over = {}) => ({ rank, ticker: `SY${rank}`, score: 90 - rank * 5, filings: { quarterFiled: "2026-11-05" }, eventsAfterScore: [], warnings: [], companyBasis: { rank }, ...over });
const quant = (edit = () => {}) => { const p = { status: "APPROXIMATE", asOf: "2026-12-24", generatedAt: "2026-12-27T06:00:00Z", eventsCheckedAt: "2026-12-27T05:00:00Z", candidates: Array.from({ length: 20 }, (_, i) => candidate(i + 1)), reproduction: { months: 10, top5AverageMatch: 4.1 }, companyBasisLists: { top5: ["SY1", "SY2", "SY3", "SY4", "SY5"] } }; edit(p); return { ref: "x", payload: p }; };
test("headlines: at most three, filings first, silence when nothing changed", () => {
  const view = A.planView(null, { code: "NOT_PUBLISHED" }, F.NOW.before), run = (e) => A.headlineItems(quant(e), view, F.NOW.before);
  const page = (over) => A.reportPage({ view, rows: [], quant: null, site: null, feed: null, ...over }, F.NOW.before, []);
  assert.deepEqual(run(), []); assert.equal(A.riskItems(view, null, quant(), [], F.NOW.before).length, 1); assert.match(page({ quantFailure: { code: "FETCH_FAILED" } }), /확인할 일이 없다는 뜻이 아닙니다/);
  const filed = (filed, level = "RESULTS") => ({ filed, level, label: "실적 발표", form: "8-K", url: "https://www.sec.gov/a" });
  const all = run((p) => { p.candidates[0].eventsAfterScore = [filed("2026-12-09"), filed("2026-12-10", "INFO")]; Object.assign(p.candidates[2], { warnings: [{ code: "SHARE_DENOMINATOR" }], companyBasis: { rank: 25 } }); p.candidates[5].score = p.candidates[4].score - 1; });
  assert.deepEqual(all.map((h) => h.kind), ["공시", "자료", "경계"]); assert.match(all[0].occurred, /12월 9일/);
  for (const h of all) for (const k of ["impact", "counter", "occurred", "published", "check"]) assert.ok(h[k], `${h.kind} ${k}`);
  assert.deepEqual(run((p) => { p.candidates[0].eventsAfterScore = [filed("2027-01-05"), filed("2026-10-01")]; }), []); // not yet filed, already scored
  const old = A.headlineItems(quant((p) => { p.candidates[0].eventsAfterScore = [filed("2026-12-09")]; }), view, F.NOW.q1); assert.equal(old.length, 1); assert.match(old[0].title, /오래됐습니다/);
});
test("market rows name what is missing and never pass an index off as its fund", () => {
  const history = [["2026-11-20", 100], ["2026-12-17", 110], ["2026-12-24", 121]].map(([date, value]) => ({ date, value }));
  const site = { dataMode: "live", indices: [{ symbol: "^GSPC", last: 121, digits: 2, asOf: "2026-12-24", freshnessStatus: "CURRENT", history }], macroRegime: { axes: { r: { indicators: [{ name: "VIX", transformedValue: 14.82, observationDate: "2026-12-24", history: [{ date: "2026-12-16", value: 23.77 }, { date: "2026-12-24", value: 14.82 }] }, { name: "TGA", transformedValue: 849676, observationDate: "2026-12-16", stale: true, history: [{ date: "2026-12-09", value: 962700 }, { date: "2026-12-16", value: 849676 }] }] } } }, macro: { US: { indicators: [["2Y", "4.85%", ""]] } } };
  const rows = Object.fromEntries(A.marketRows(site).flatMap((g) => g[1]).map((r) => [r.label, r]));
  assert.equal(rows["S&P 500 지수"].week, "+10.0%"); assert.equal(rows["S&P 500 지수"].month, "+21.0%"); assert.equal(rows.SPY.value, undefined); assert.match(rows.SPY.why, /미연동/);
  assert.equal(rows["재무부 일반계정"].value, "8,497억 달러"); assert.equal(rows["재무부 일반계정"].week, "−1,130억"); assert.equal(rows["재무부 일반계정"].month, "—"); assert.equal(rows["재무부 일반계정"].late, true);
  assert.equal(rows.VIX.week, "−9.0"); // the decimal place stays when it is zero
  assert.match(rows["미국 2년 금리"].why, /관측일 미기록/); assert.match(rows["이익 전망 수정"].why, /추정해 채우지 않음/);
  assert.equal(A.changeSince(history, 180, true), null); assert.match(A.marketSummary(null, false), /불러오지 못했습니다/);
});

const { story, feedOf } = require("./desk_feed_fixture.cjs");
const parseFeed = (edit, status = {}) => { const b = Buffer.from(JSON.stringify(feedOf(edit))); return A.parseFeed(b, Buffer.from(JSON.stringify({ latestSha256: F.sha(b), ...status })), "x", F.NOW.before); };
test("the desk feed is refused whole when its hash, dates, order or fields are wrong", async () => {
  assert.equal((await parseFeed()).payload.cap.top.length, 5);
  await assert.rejects(parseFeed(undefined, { latestSha256: "0".repeat(64) }), /해시/);
  for (const [name, edit] of Object.entries({
    "비중 필드": (p) => { p.cap.top[0].weight = 0.14; }, "발행사 중복": (p) => { p.cap.top[1].issuerId = p.cap.top[0].issuerId; }, "순서": (p) => { p.cap.top[4].mcap = 9e12; }, "네 곳뿐": (p) => { p.cap.top.pop(); },
    "검산 없는 READY": (p) => { p.cap.top[2].check = null; }, "어긋난 READY": (p) => { p.cap.top[2].check.diffPct = 20; }, "미래 사건": (p) => { p.news[0].eventDate = "2027-02-01"; }, "미래 생성": (p) => { p.generatedAt = "2026-12-29T00:00:00Z"; },
    "모르는 단위": (p) => { p.indicators[0].unit = "EUR"; }, "빈 문장": (p) => { p.news[0].meaning = ""; } })) await assert.rejects(parseFeed(edit), /형식/, name);
});
test("candidates follow the 70/30 rule, merge one issuer to 20% and never pass for a record", async () => {
  const feed = await parseFeed(), q = quant((p) => { p.candidates.forEach((c) => { c.name = `합성 ${c.ticker}`; c.strengths = []; }); p.candidates[0].ticker = "CP2"; }), rows = A.candidateRows(feed, q, F.NOW.before), view = A.planView(null, { code: "NOT_PUBLISHED" }, F.NOW.before);
  assert.equal(rows.length, 9); assert.equal(rows.reduce((s, r) => s + r.cap + r.e, 0), 10000); assert.deepEqual([rows[0].ticker, rows[0].cap + rows[0].e], ["CP2", 2000]);
  const page = (v) => A.reportPage({ view: v, rows: [], quant: q, site: null, feed }, F.NOW.before, []), html = page(view); assert.match(html, /확정이 아닙니다/); assert.match(html, />20%</); assert.match(html, /실제 매매가 아닙니다/);
  for (const kind of ["PREVIEW", "STALE", "BLOCKED", "MISSED", "OVERDUE", "INVALID", "FETCH_FAILED"]) { const held = page({ ...view, kind }); assert.doesNotMatch(held, /class="alloc/, kind); assert.doesNotMatch(held, />20%</, kind); }
  assert.equal(A.candidateRows(await parseFeed((p) => { p.cap = { state: "BLOCKED", asOf: "2026-12-24", reasons: ["SHARE_COUNT_CONFLICT"], top: [], next: [] }; }), q, F.NOW.before), null);
  assert.equal(A.candidateRows(feed, q, F.NOW.q1), null); assert.equal(A.candidateRows(null, q, F.NOW.before), null); // old or absent lists are not combined
  assert.match(A.quarterPage(null, view, [], q, null, await parseFeed((p) => { p.cap = { state: "BLOCKED", asOf: "2026-12-24", reasons: ["SHARE_COUNT_CONFLICT"], top: [], next: [] }; })), /검산을 통과하지 못해/);
});
test("headlines keep fact, reading and rebuttal apart, link only to known hosts and admit their age", async () => {
  const html = A.feedMarkup(await parseFeed((p) => { p.news = [story({ title: "<img src=x>" }), story({ id: "b", source: { label: "모르는 곳", url: "https://evil.example/x" } })]; }), null, F.NOW.before);
  assert.doesNotMatch(html, /<img/); assert.doesNotMatch(html, /href="https:\/\/evil/); for (const t of ["합성 사실", "합성 뜻", "합성 반론", "다음 발표"]) assert.ok(html.includes(t));
  assert.match(A.feedMarkup(await parseFeed(), null, F.NOW.late), /갱신되지 않았습니다/); assert.match(A.feedMarkup(null, { code: "FETCH_FAILED" }), /없었다는 뜻이 아닙니다/); assert.match(A.feedMarkup(null, { code: "NOT_PUBLISHED" }), /첫 게시 전/);
});
test("fund and yield rows come from the feed with their own dates", async () => {
  const rows = Object.fromEntries(A.marketRows({ dataMode: "live" }, await parseFeed()).flatMap((g) => g[1]).map((r) => [r.label, r]));
  assert.deepEqual([rows.SPY.value, rows.SPY.week, rows.SPY.at], ["$740.23", "+2.9%", "2026-12-24"]); assert.deepEqual([rows["미국 2년 금리"].value, rows["미국 2년 금리"].month], ["4.85%", "−0.20%p"]);
  assert.match(rows.SPMO.why, /미연동/); // absent from the feed: still named as missing
});

const indexBytes = fs.readFileSync(path.join(root, A.INDEX_PATH)), index = JSON.parse(indexBytes);
test("the page accepts exactly the committed research index", () => assert.equal(createHash("sha256").update(indexBytes).digest("hex"), A.INDEX_SHA256));
test("the index has unique ids, whole references and no unlabelled value", () => {
  const ids = (l) => new Set(l.map((x) => x.id)), S = ids(index.studies), P = ids(index.papers), I = ids(index.investors);
  assert.equal(S.size, index.studies.length); assert.equal(P.size, index.papers.length);
  for (const s of index.studies) { assert.ok(index.labels.stages[s.stage] && index.labels.adoption[s.adoption], s.id); assert.ok(s.markets.length && s.themes.every((t) => index.labels.themes[t]) && s.sectors.every((t) => index.labels.sectors[t]), s.id); assert.ok(s.papers.every((p) => P.has(p)) && s.investors.every((p) => I.has(p)) && s.refs.length, s.id); }
  for (const p of [...index.papers, ...index.investors]) { assert.ok(p.studies.every((s) => S.has(s)), p.id); assert.match(p.url, /^https:\/\//); }
  assert.ok(index.studies.some((s) => s.adoption === "REJECTED") && index.studies.some((s) => s.adoption === "HOLD"));
});
test("addresses carry the filter both ways", () => {
  const f = A.labFilter(new URLSearchParams("q=모멘텀&market=US&bogus=1")), url = A.labQuery(f);
  assert.deepEqual(A.labFilter(A.parseRoute(url).params), f); assert.doesNotMatch(url, /bogus/);
  const hit = A.searchLab(index, f); assert.ok(hit.length && hit.length < index.studies.length && hit.every((s) => s.markets.includes("US")));
  assert.equal(A.parseRoute("#decision"), null); assert.equal(A.parseRoute("#/").page, "home"); assert.equal(A.parseRoute("#/research/%E0%A4%A").id, "%E0%A4%A"); // a broken escape is not a crash
  assert.ok(A.searchLab(index, A.labFilter(new URLSearchParams("q=%23437"))).length);
});
test("every research page renders, and hostile text stays text", () => {
  for (const s of index.studies) assert.match(A.studyPage(index, s.id, "#/research"), /<h1/); for (const p of index.papers) A.paperPage(index, p.id); for (const p of index.investors) A.investorPage(index, p.id);
  const f = A.labFilter(new URLSearchParams({ q: '"><script>x' })); assert.doesNotMatch(A.labPage(index, f), /<script>/); assert.match(A.labPage(index, f), /조건에 맞는 항목이 없습니다/); assert.match(A.studyPage(index, "none", "#/research"), /없는 연구 주소/);
  assert.match(A.quarterPage(null, A.planView(null, { code: "NOT_PUBLISHED" }, F.NOW.before), [], null, null), /#\/research\/qqq-satellite-quant-v1/);
  for (const id of ["qqq-satellite-quant-v1", "top5-free-data-ops-v1"]) assert.ok(index.studies.some((s) => s.id === id));
});

test("the report leads with a matching review, else with the plan's own state, and links to the basis", async () => {
  const feed = await parseFeed(), q = quant((p) => p.candidates.forEach((c) => { c.name = c.ticker; c.strengths = []; })), view = A.planView(null, { code: "NOT_PUBLISHED" }, F.NOW.before);
  const rows = [...feed.payload.cap.top.map((r, i) => [r.ticker, 1400, 0, [1800, 1700, 1700, 1100, 700][i], 0, "합성 근거", "합성 조건"]), ...q.payload.candidates.slice(0, 5).map((c, i) => [c.ticker, 0, 600, 0, [1000, 700, 600, 500, 200][i], "합성 근거", "합성 조건"])];
  const review = { asOf: "2026-12-24", reviewed: "2026-12-27", receipt: null, title: "합성 결론", thesis: "합성 요지", risk: "합성 위험", theme: { label: "합성 묶음", ids: ["CP1", "SY1"] }, rows };
  const weekly = [["한국", "KODEX 200"], ["미국", "SPY"]].map(([name, bench]) => ({ name, bench, d: { state: "OK", receipt: { asOfDate: "2026-12-24", stockCount: 0 } } }));
  const page = (reviews) => A.reportPage({ view, rows: [], quant: q, site: null, feed, states: weekly }, F.NOW.before, reviews), html = page([review]);
  assert.match(html, /<h1[^>]*>합성 결론/); assert.match(html, /합성 묶음에 28%가 몰립니다/); assert.match(html, /상위 3개사 비중<\/dt><dd>52%/); assert.match(html, /주간 운영 판단은 두 시장 모두 지수 ETF 100%입니다/); assert.match(html, /href="#\/quarter"/);
  const plain = page([]); assert.match(plain, /<h1[^>]*>12월 31일 종가 뒤/); assert.doesNotMatch(plain, /합성 결론/); assert.match(plain, /AI 검토안은 없습니다/);
  assert.doesNotMatch(html + plain, /undefined|NaN/);
});
test("charts say nothing without data, keep the sign in words and escape their labels", async () => {
  assert.equal(A.industryChart(null), ""); assert.equal(A.indexChart(null), ""); assert.equal(A.indexChart({ dataMode: "live", indices: [] }), "");
  const bars = A.industryChart(await parseFeed((p) => { p.industries.push({ id: "KRE", label: "<b>은행", date: "2026-12-24", weekPct: 0, monthPct: 0, weekVsSpyPp: -1, monthVsSpyPp: -8 }); }));
  assert.match(bars, /class="pos" style="width:12.5%/); assert.match(bars, /class="neg" style="width:50.0%/); assert.match(bars, /−8.0%p/); assert.doesNotMatch(bars, /<b>은행/);
  const history = (scale) => Array.from({ length: 40 }, (_, i) => ({ date: new Date(Date.UTC(2026, 10, 1 + i)).toISOString().slice(0, 10), value: scale * (100 + i) }));
  const line = A.indexChart({ dataMode: "live", indices: [{ symbol: "^GSPC", history: history(50) }, { symbol: "^KS11", history: history(20) }] });
  assert.match(line, /2026년 11월 = 100/); assert.equal((line.match(/<polyline/g) || []).length, 2); assert.match(line, /<b>139<\/b> S&amp;P 500/);
});
