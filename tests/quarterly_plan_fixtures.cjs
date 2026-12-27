// Synthetic quarterly-paper-v1 publications. Every issuer is invented; no real
// company, price or filing appears here. The research owner's own fixtures under
// research/quarterly_paper_v1/ replace these when they land.
const { createHash } = require("node:crypto");
const sha = (b) => createHash("sha256").update(b).digest("hex");
const bytes = (v) => Buffer.from(typeof v === "string" ? v : JSON.stringify(v));
const NAMES = { A: "합성 에이", B: "합성 비", C: "합성 씨", D: "합성 디", E: "합성 이", F: "합성 에프", G: "합성 지", H: "합성 에이치", I: "합성 아이", J: "합성 제이 인터내셔널 홀딩스 앤드 매니지먼트 코퍼레이션", K: "합성 케이", L: "합성 엘", M: "합성 엠", N: "합성 엔", O: "합성 오", P: "합성 피", Q: "합성 큐", R: "합성 알", S: "합성 에스", T: "합성 티" };
const SESSION = { "2026Q3": "2026-09-30", "2026Q4": "2026-12-31", "2027Q1": "2027-03-31", "2027Q2": "2027-06-30", "2027Q3": "2027-09-30" };
const REVIEW = { "2026Q3": "2026-12-31", "2026Q4": "2027-03-31", "2027Q1": "2027-06-30", "2027Q2": "2027-09-30", "2027Q3": "2027-12-31" };
const nextDay = (d, h) => `${new Date(Date.parse(`${d}T00:00:00Z`) + 864e5).toISOString().slice(0, 10)}T${h}:00:00Z`;

function positions(cap, e, filing = "2026-11-05") {
  return [...new Set([...cap, ...e])].map((id) => {
    const c = cap.indexOf(id) + 1, s = e.indexOf(id) + 1;
    return { issuerId: `SYN-${id}`, securityId: `XTST:SYN${id}`, label: NAMES[id], capRank: c || null, eRank: s || null, capBps: c ? 1400 : 0, eBps: s ? 600 : 0, targetBps: (c ? 1400 : 0) + (s ? 600 : 0),
      signals: s ? 11 : null, score: s ? 82 - s * 2.5 : null, filingDate: s ? filing : null, reason: c && s ? "합성 예제: 두 묶음 모두 해당" : c ? "합성 예제: 시총 5위 안" : "합성 예제: 재무점수 5위 안", sourceRefs: ["fixtures/synthetic.json"] };
  });
}
function changes(before, after) {
  const a = new Map(before.map((p) => [p.issuerId, p.targetBps])), b = new Map(after.map((p) => [p.issuerId, p.targetBps]));
  return [...new Set([...b.keys(), ...a.keys()])].map((issuerId) => {
    const beforeBps = a.get(issuerId) || 0, afterBps = b.get(issuerId) || 0, deltaBps = afterBps - beforeBps;
    return { issuerId, beforeBps, afterBps, deltaBps, action: !beforeBps ? "ADD" : !afterBps ? "REMOVE" : deltaBps > 0 ? "INCREASE" : deltaBps < 0 ? "DECREASE" : "KEEP", reason: "" };
  });
}
function record(state, quarter, book, previous = null, over = {}) {
  const held = ["PREVIEW", "RECORDED", "STALE"].includes(state) && book, asOf = held ? over.asOf || (state === "RECORDED" ? SESSION[quarter] : null) : null;
  const rows = held ? positions(book[0], book[1]) : [];
  return { schema: "quarterly-paper-v1", mode: "PAPER", state, quarter, asOf, cutoffAt: asOf && nextDay(asOf, "02"), generatedAt: asOf && nextDay(asOf, "03"), publishedAt: asOf && nextDay(asOf, "04"),
    nextReview: state === "RECORDED" ? REVIEW[quarter] : SESSION[quarter], previousQuarter: previous?.quarter || null, ruleVersion: "cap70-e30-v1", capUniverse: held ? "SYNTHETIC" : null, basis: "REPLICA", approximate: true,
    sourceRefs: [], warnings: held ? [] : ["NO_RECEIPT"], positions: rows, changes: held && previous ? changes(previous.positions, rows) : [], ...over };
}
function publish(latest, quarters = [], { performance, tamper } = {}) {
  const files = { latest: bytes(latest), history: bytes({ schema: "quarterly-paper-history-v1", quarters, ...(performance ? { performance } : {}) }), ledger: bytes([...quarters, latest].filter((r) => r.state === "RECORDED").map((r) => JSON.stringify({ quarter: r.quarter, asOf: r.asOf })).join("\n") + "\n") };
  files.status = bytes({ schema: "quarterly-publication-1", status: "PUBLISHED", latestSha256: sha(files.latest), historySha256: sha(files.history), ledgerSha256: sha(files.ledger), ledgerRecords: quarters.length });
  if (tamper) files[tamper] = Buffer.concat([files[tamper], Buffer.from(" ")]);
  return files;
}
// First quarter has three issuers in both sleeves: seven issuers, still 10,000 bp.
const BOOKS = { "2026Q4": [["A", "B", "C", "D", "E"], ["A", "B", "C", "F", "G"]], "2027Q1": [["A", "B", "D", "E", "J"], ["B", "C", "H", "F", "D"]], "2027Q2": [["K", "L", "M", "N", "O"], ["P", "Q", "R", "S", "T"]] };
const q4 = record("RECORDED", "2026Q4", BOOKS["2026Q4"]);
const q1 = record("RECORDED", "2027Q1", BOOKS["2027Q1"], q4);
const q2 = record("RECORDED", "2027Q2", BOOKS["2027Q2"], q1);
const NOW = { before: Date.parse("2026-12-27T14:00:00Z"), late: Date.parse("2027-01-08T00:00:00Z"), q4: Date.parse("2027-01-02T00:00:00Z"), q1preview: Date.parse("2027-03-01T00:00:00Z"), q1: Date.parse("2027-04-02T00:00:00Z"), q2: Date.parse("2027-07-02T00:00:00Z") };
const SCENES = {
  waiting: { now: NOW.before, files: publish(record("WAITING", "2026Q4")) },
  preview: { now: NOW.before, files: publish(record("PREVIEW", "2026Q4", BOOKS["2026Q4"], null, { asOf: "2026-12-24" })) },
  overdue: { now: NOW.late, files: publish(record("PREVIEW", "2026Q4", BOOKS["2026Q4"], null, { asOf: "2026-12-24" })) },
  recorded: { now: NOW.q4, files: publish(q4, [q4]) },
  nextPreview: { now: NOW.q1preview, files: publish(record("PREVIEW", "2027Q1", BOOKS["2027Q1"], q4, { asOf: "2027-02-26" }), [q4]) },
  nextRecorded: { now: NOW.q1, files: publish(q1, [q4, q1], { performance: { start: "2027-01-04", asOf: "2027-03-31", paperPct: 1.2, spyPct: 2.1, qqqPct: -0.4 } }) },
  replaced: { now: NOW.q2, files: publish(q2, [q4, q1, q2]) },
  gap: { now: NOW.q2, files: publish(record("RECORDED", "2027Q2", BOOKS["2027Q2"], q4), [q4]) },
  stale: { now: NOW.q1, files: publish(record("STALE", "2026Q4", BOOKS["2026Q4"], null, { asOf: "2026-12-24" })) },
  blocked: { now: NOW.q1, files: publish(record("BLOCKED", "2027Q1"), [q4]) },
  missed: { now: NOW.q1, files: publish(record("MISSED", "2027Q1"), [q4]) },
  tampered: { now: NOW.q4, files: publish(q4, [q4], { tamper: "latest" }) },
};
module.exports = { SCENES, BOOKS, NOW, record, publish, positions, changes, q4, q1, q2, sha };
