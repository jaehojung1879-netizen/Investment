// Synthetic quarterly-paper-v1 publications in the shape research/quarterly_paper_v1 writes. Every issuer
// is invented. engine() serves that package's own fixtures, which its Python tests regenerate byte for byte.
const { createHash } = require("node:crypto"), fs = require("node:fs"), path = require("node:path");
const sha = (b) => createHash("sha256").update(b).digest("hex");
const canon = (v) => Array.isArray(v) ? `[${v.map(canon).join(",")}]` : v && typeof v === "object" ? `{${Object.keys(v).sort().map((k) => `${JSON.stringify(k)}:${canon(v[k])}`).join(",")}}` : JSON.stringify(v);
const bytes = (v) => Buffer.from(`${canon(v)}\n`);
const SESSION = { "2026Q4": "2026-12-31", "2027Q1": "2027-03-31", "2027Q2": "2027-06-30", "2027Q3": "2027-09-30" };
const ENTRY = { "2026Q4": "2027-01-04", "2027Q1": "2027-04-01", "2027Q2": "2027-07-01" };
const NEXT = { "2026Q4": "2027Q1", "2027Q1": "2027Q2", "2027Q2": "2027Q3" };
const CLOSE = { "2026Q4": "21:00", "2027Q1": "20:00", "2027Q2": "20:00" };
const label = (id) => id === "J" ? "SYNJ.LONG-NAME1" : `SYN${id}`; // the longest symbol the format allows
const issuer = (id) => `CIK${String(id.charCodeAt(0) - 64).padStart(10, "0")}`, letter = (cik) => String.fromCharCode(64 + Number(cik.slice(3)));
const h = (c) => c.repeat(64);

function positions(cap, e, filing = "2026-11-05") {
  return [...new Set([...cap, ...e])].map((id) => {
    const c = cap.indexOf(id) + 1, s = e.indexOf(id) + 1;
    return { issuerId: issuer(id), securityId: `US-${issuer(id).slice(3)}-${label(id)}`, label: label(id), capRank: c || null, eRank: s || null, capBps: c ? 1400 : 0, eBps: s ? 600 : 0, targetBps: (c ? 1400 : 0) + (s ? 600 : 0),
      signals: s ? 11 : null, score: s ? 82 - s * 2.5 : null, filingDate: s ? filing : null, reason: c && s ? "BOTH" : c ? "CAP" : "E", sourceRefs: [...(c ? ["CAP"] : []), ...(s ? ["E"] : [])] };
  });
}
function changes(before, after) {
  const a = new Map(before.map((p) => [p.issuerId, p.targetBps])), b = new Map(after.map((p) => [p.issuerId, p.targetBps]));
  return [...new Set([...b.keys(), ...a.keys()])].sort().map((issuerId) => {
    const beforeBps = a.get(issuerId) || 0, afterBps = b.get(issuerId) || 0, deltaBps = afterBps - beforeBps;
    return { issuerId, beforeBps, afterBps, deltaBps, action: !beforeBps ? "ADD" : !afterBps ? "REMOVE" : deltaBps > 0 ? "INCREASE" : deltaBps < 0 ? "DECREASE" : "KEEP", reason: "QUARTERLY_TARGET" };
  });
}
// `at` is when the engine ran. A recorded quarter runs right after its last close.
function record(state, quarter, { book, previous = null, at, warnings, ...over } = {}) {
  const done = state === "RECORDED", asOf = SESSION[quarter], rows = done ? positions(book[0], book[1]) : [];
  return { schema: "quarterly-paper-v1", mode: "PAPER", state, quarter, asOf: done ? asOf : null, cutoffAt: done ? `${asOf}T${CLOSE[quarter]}:00Z` : null, generatedAt: at || `${asOf}T22:00:00Z`, publishedAt: null,
    nextReview: done || state === "MISSED" ? SESSION[NEXT[quarter]] : asOf, executionSession: done ? ENTRY[quarter] : null, previousQuarter: previous?.quarter || null, ruleVersion: "cap70-e30-ops-v1", capUniverse: done ? "SP500-ISSUER-CAP-ops-v1" : null, basis: "REPLICA", approximate: true,
    sourceRefs: done ? [{ id: "CAP", asOf, ruleVersion: "SP500-ISSUER-CAP-ops-v1", sha256: h("1"), supportSha256: h("2") }, { id: "E", asOf, ruleVersion: "corrected-E-scalefix-1", commit: "3".repeat(40), sha256: h("4"), ledgerSha256: h("5"), latestSha256: h("6"), statusSha256: h("7"), codeSha256: h("8") }] : [],
    warnings: warnings || (done ? (previous ? [] : ["FIRST_RECORD"]) : ["NO_RECEIPT"]), positions: rows, changes: done && previous ? changes(previous.positions, rows) : [], ...over };
}
function chain(payloads) {
  let previousDigest = null;
  return payloads.map((payload) => { const digest = sha(canon({ payload, previousDigest })), r = { digest, payload, previousDigest }; previousDigest = digest; return r; });
}
// `past` holds the earlier recorded quarters; a RECORDED latest adds its own receipt.
function publish(latest, past = [], { tamper, status = {}, receipts, page = {} } = {}) {
  const publishedAt = new Date(Date.parse(latest.generatedAt) + 6e4).toISOString().replace(".000", "");
  const list = receipts || chain(latest.state === "RECORDED" ? [...past, latest] : past);
  const files = { latest: bytes({ ...latest, publishedAt, ...page }), history: bytes({ schema: "quarterly-history-1", receipts: list }) };
  files.status = bytes({ schema: "quarterly-publication-1", status: "PUBLISHED", synthetic: false, latestSha256: sha(files.latest), historySha256: sha(files.history), records: list.length, lastDigest: list.at(-1)?.digest || null, lastSuccess: list.at(-1)?.payload.quarter || null,
    lastAttempt: { quarter: latest.quarter, generatedAt: latest.generatedAt, state: latest.state, warnings: latest.warnings }, previousSnapshot: null, publishedAt, siteVerifiedAt: null, ...status });
  if (tamper) files[tamper] = Buffer.concat([files[tamper], Buffer.from(" ")]);
  return files;
}
const engine = (state) => { const f = (n) => fs.readFileSync(path.join(__dirname, "../research/quarterly_paper_v1/fixtures", state, n)); return { latest: f("latest.json"), history: f("history.json"), status: f("publication-status.json") }; };
// The same payloads as a published set: only the publication stamps differ from the local fixture.
const engineScene = (state, now) => { const f = engine(state), latest = JSON.parse(f.latest), { receipts } = JSON.parse(f.history); return { now, files: publish(latest, [], { receipts }) }; };

// First quarter has three issuers in both sleeves: seven issuers, still 10,000 bp.
const BOOKS = { "2026Q4": [["A", "B", "C", "D", "E"], ["A", "B", "C", "F", "G"]], "2027Q1": [["A", "B", "D", "E", "J"], ["B", "C", "H", "F", "D"]], "2027Q2": [["K", "L", "M", "N", "O"], ["P", "Q", "R", "S", "T"]] };
const q4 = record("RECORDED", "2026Q4", { book: BOOKS["2026Q4"] });
const q1 = record("RECORDED", "2027Q1", { book: BOOKS["2027Q1"], previous: q4 });
const q2 = record("RECORDED", "2027Q2", { book: BOOKS["2027Q2"], previous: q1 });
const NOW = { before: Date.parse("2026-12-27T14:00:00Z"), window: Date.parse("2027-01-01T08:00:00Z"), late: Date.parse("2027-01-08T00:00:00Z"), q4: Date.parse("2027-01-02T00:00:00Z"), mid: Date.parse("2027-03-01T00:00:00Z"), q1: Date.parse("2027-04-02T00:00:00Z"), q2: Date.parse("2027-07-02T00:00:00Z") };
const first = "2027-01-01T06:00:00Z", spring = "2027-04-01T06:00:00Z";
const SCENES = {
  waiting: { now: NOW.before, files: publish(record("WAITING", "2026Q4", { at: "2026-12-27T06:00:00Z" })) },
  preview: { now: NOW.window, files: publish(record("PREVIEW", "2026Q4", { at: first, asOf: "2026-12-31" })) },
  firstBlocked: { now: NOW.window, files: publish(record("BLOCKED", "2026Q4", { at: first, warnings: ["CAP_NOT_READY"] })) },
  overdue: { now: NOW.late, files: publish(record("PREVIEW", "2026Q4", { at: first, asOf: "2026-12-31" })) },
  recorded: { now: NOW.q4, files: publish(q4) },
  nextWaiting: { now: NOW.mid, files: publish(record("WAITING", "2027Q1", { previous: q4, at: "2027-03-01T00:00:00Z" }), [q4]) },
  nextRecorded: { now: NOW.q1, files: publish(q1, [q4]) },
  replaced: { now: NOW.q2, files: publish(q2, [q4, q1]) },
  gap: { now: NOW.q2, files: publish(record("RECORDED", "2027Q2", { book: BOOKS["2027Q2"], warnings: ["PREVIOUS_MISSING"] }), [q4]) },
  stale: { now: NOW.q1, files: publish(record("STALE", "2027Q1", { previous: q4, at: spring, warnings: ["STALE_MONTH"] }), [q4]) },
  blocked: { now: NOW.q1, files: publish(record("BLOCKED", "2027Q1", { previous: q4, at: spring, warnings: ["CAP_CONFLICT"] }), [q4]) },
  missed: { now: NOW.q1, files: publish(record("MISSED", "2027Q1", { previous: q4, at: "2027-04-01T14:00:00Z", warnings: ["WINDOW_CLOSED"] }), [q4]) },
  tampered: { now: NOW.q4, files: publish(q4, [], { tamper: "latest" }) },
};
const HELD = ["recorded", "nextRecorded", "replaced", "gap", "nextWaiting", "stale", "blocked", "missed"]; // scenes with any recorded list on the page
module.exports = { SCENES, HELD, BOOKS, NOW, SESSION, record, publish, chain, positions, changes, engine, engineScene, issuer, letter, q4, q1, q2, sha, canon };
