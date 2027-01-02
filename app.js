"use strict";

// Presentation only: committed observations and append-only paper receipts.
// No selection engine, model, price download, or portfolio return calculation.
const REPO = "jaehojung1879-netizen/Investment";
const SOURCE_COMMIT = "8a1256f74a541d684100979cefb6dbc1759a620b";
const POLICY = "weekly-passive-first-v1";
const BENCHMARKS = {
  KR: ["069500.KS", "KODEX 200"],
  US: ["SPY", "SPDR S&P 500 ETF"],
};
const SOURCES = Object.freeze({
  weekly: {
    path: "docs/weekly-decision/weekly-passive-first-v1-weekly-replay-corrected-benchmark.json",
    sha256: "598161a74cafb459daefbcdd8404b6ca02804098d7f22a51b2531f077012bbc5",
  },
  anchors: {
    path: "docs/weekly-decision/weekly-passive-first-v1-replay-corrected-benchmark.json",
    sha256: "901b3aee7d3bc06eed3fd2bd14b07a0d4ca4da23745b861a877203c48772b8d2",
  },
  usd: {
    path: "docs/us-readiness/weekly-passive-first-v1-weekly-us-local-currency.json",
    sha256: "047236cfc4f5669727917c4a2adf3b0c2870faf9f1a6d08973821cd7c254022c",
  },
  qqq: {
    path: "docs/us-readiness/us-spy-qqq-comparison-v1.json",
    sha256: "18a2e1b1038c1d1c094c6b58b4fffb6e7be60310d093a6d35a938e34718eb98d",
  },
  institutionalCache: {
    path: "data/institutional_13f_cache.json",
    sha256: "746e03ce9c7270b94b56b89ddd37541c4722cc42075a39f809b9d20375d417ca",
  },
  npsCache: {
    path: "data/national_pension_cache.json",
    sha256: "445e6e42f9484a3abf35aab749085210b39cd92a7067a3d7a0635ca0a426e728",
  },
});
const RAW = (sha, path) =>
  `https://raw.githubusercontent.com/${REPO}/${sha}/${path}`;
const LINK = (path, sha = SOURCE_COMMIT) =>
  `https://github.com/${REPO}/blob/${sha}/${path}`;
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const finite = (v) => typeof v === "number" && Number.isFinite(v);
const fmt = (v, digits = 2, suffix = "") =>
  finite(v) ? `${v.toFixed(digits)}${suffix}` : "—";
const signed = (v, digits = 3, suffix = "%p") =>
  finite(v) ? `${v > 0 ? "+" : ""}${fmt(v, digits, suffix)}` : "—";
const pct = (v, digits = 1) => fmt(v, digits, "%");
const day = (s) => {
  if (typeof s !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(s)) return false;
  const stamp = Date.parse(`${s}T00:00:00Z`);
  return (
    Number.isFinite(stamp) && new Date(stamp).toISOString().slice(0, 10) === s
  );
};
const time = (s) => (typeof s === "string" ? Date.parse(s) : NaN);
const MAX_AGE_MS = 3 * 86400000; // Existing daily publication freshness bound.
const FINAL_STATUSES = new Set([
  "PASSIVE_NO_DEFENSIBLE_EDGE",
  "NO_CANDIDATES",
  "STOCKS_SELECTED",
]);
const REASONS = {
  ORDERING_NOT_ESTABLISHED:
    "종목 순위가 수익을 정렬했다는 통계적 근거가 확인되지 않았습니다.",
  NO_CANDIDATES: "규칙에 사용할 리서치 후보가 없었습니다.",
  NO_POSITIVE_NET_ADVANTAGE: "비용을 넘는 순우위를 확인한 후보가 없었습니다.",
};
// Display translations only. Never mutate source objects or canonical bytes.
const displayText = (value) => String(value ?? "")
  .replace(/영수증/g, "투자 판단").replace(/원장/g, "판단 이력")
  .replace(/production/g, "운영").replace(/artifact|payload/g, "자료")
  .replace(/digest|다이제스트/g, "기록 무결성 검증값")
  .replace(/conviction/g, "종목 평가 점수");
const EXCLUSION_LABELS = {
  ORDERING_NOT_ESTABLISHED: "종목 순위의 수익 정렬 근거 부족",
  ENTRY_OR_RESEARCH_STATE_BLOCKS_SIZING: "진입 또는 연구 상태가 편입 조건 미충족",
  NO_POSITIVE_NET_ADVANTAGE: "비용을 넘는 순우위 미확인",
  BELOW_TARGET_COUNT_CUTOFF: "선정 가능한 종목 수 한도",
  SECTOR_NAME_LIMIT: "같은 업종의 종목 수 한도",
  REGION_NAME_LIMIT: "같은 시장의 종목 수 한도",
  MISSING_DOWNSIDE_RISK: "하방 위험 자료 부족",
  NON_POSITIVE_CONVICTION: "종목 평가 점수 조건 미충족",
  ALPHA_BELOW_SELECTION_FLOOR: "알파 순위가 편입 기준 미달",
  NO_FACTOR_EVIDENCE: "팩터 근거 부족",
};
const exclusionText = codes => (codes || []).map(c => EXCLUSION_LABELS[c] || "세부 편입 조건 미충족").join(" · ");
const statusText = status => ({
  STOCKS_SELECTED: "개별 종목 선정", NO_CANDIDATES: "선정 후보 없음",
  PASSIVE_NO_DEFENSIBLE_EDGE: "종목 선택 근거 부족 · 지수 보유",
  AVAILABLE: "공식 공시", CACHED_OFFICIAL: "저장된 공식 공시", UNAVAILABLE: "자료 확인 불가",
  CURRENT: "최신 관측", FRESH: "게시 기준 충족", STALE: "자료 지연", DELAYED: "자료 지연",
  live: "실제 수집 자료", SYNTHETIC_OR_SEED: "합성 검증 자료", UNVERIFIED: "검증 미확인",
}[status] || "상태 확인 필요");
const utcStamp = value => finite(time(value)) ? new Date(time(value)).toISOString().slice(0,16).replace("T"," ")+" UTC" : "미확인";
function decisionDatesMarkup(date, observedAt, publishedAt, verification = "게시·무결성 확인", emptyDate = "미확인") {
  return `<dl class="decision-status"><div><dt>판단 기준일</dt><dd>${esc(date || emptyDate)}</dd></div><div><dt>검증 상태</dt><dd>${esc(verification)}</dd></div><div><dt>자료 관측</dt><dd>${esc(utcStamp(observedAt))}</dd></div><div><dt>게시 시도</dt><dd>${esc(utcStamp(publishedAt))}</dd></div></dl>`;
}
const DIGEST_EXCLUDED = new Set([
  "generatedAt",
  "digest",
  "previousWeekChange",
  "freshness",
  "publishedFrom",
  "laterRecomputationDigest",
]);

// Python json canonical bytes preserve 100.0 versus 100. JSON.parse alone loses
// that distinction. Parse the ORIGINAL line, sort object keys and retain number
// tokens exactly as the Python publisher wrote them. Never digest JS re-encoding.
function canonicalReceiptLine(raw, excluded = DIGEST_EXCLUDED) {
  JSON.parse(raw); // Reject invalid JSON before the lexical canonicalizer.
  let i = 0;
  const ws = () => {
    while (/\s/.test(raw[i] || "") && i < raw.length) i++;
  };
  const string = () => {
    const start = i++;
    while (i < raw.length) {
      if (raw[i] === "\\") {
        i += 2;
        continue;
      }
      if (raw[i++] === '"') return raw.slice(start, i);
    }
    throw new Error("Incomplete JSON string");
  };
  const value = (root = false) => {
    ws();
    if (raw[i] === '"') return string();
    if (raw[i] === "{") {
      i++;
      ws();
      const pairs = [];
      const seen = new Set();
      while (raw[i] !== "}") {
        const token = string();
        const key = JSON.parse(token);
        if (seen.has(key)) throw new Error("Duplicate JSON key");
        seen.add(key);
        ws();
        i++;
        const v = value();
        if (!root || !excluded.has(key))
          pairs.push([key, `${token}:${v}`]);
        ws();
        if (raw[i] !== ",") break;
        i++;
        ws();
      }
      i++;
      return `{${pairs
        .sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0))
        .map((p) => p[1])
        .join(",")}}`;
    }
    if (raw[i] === "[") {
      i++;
      ws();
      const items = [];
      while (raw[i] !== "]") {
        items.push(value());
        ws();
        if (raw[i] !== ",") break;
        i++;
      }
      i++;
      return `[${items.join(",")}]`;
    }
    const start = i;
    while (i < raw.length && !/[\s,\]}]/.test(raw[i])) i++;
    return raw.slice(start, i);
  };
  return value(true);
}
async function sha256(bytes) {
  const raw =
    typeof bytes === "string" ? new TextEncoder().encode(bytes) : bytes;
  return Array.from(
    new Uint8Array(await crypto.subtle.digest("SHA-256", raw)),
    (b) => b.toString(16).padStart(2, "0"),
  ).join("");
}
async function parseReceipts(text) {
  const out = [];
  const ids = new Map();
  for (const line of text.split(/\r?\n/).filter((x) => x.trim())) {
    const r = JSON.parse(line);
    if (
      !/^[a-f0-9]{64}$/.test(r.digest || "") ||
      (await sha256(canonicalReceiptLine(line))) !== r.digest
    )
      throw new Error("투자 판단 데이터 검증 실패: 기록 무결성 검증값 불일치");
    if (ids.has(r.receiptId)) throw new Error("중복 투자 판단 식별자");
    ids.set(r.receiptId, r.digest);
    out.push(r);
  }
  return out;
}
function validReceipt(r, market) {
  if (
    !r ||
    r.schema !== "WEEKLY_DECISION_RECEIPT_V1" ||
    r.region !== market ||
    r.policyVersion !== POLICY ||
    r.weekStatus !== "FINAL_WEEKLY" ||
    r.liveValidated !== false ||
    !day(r.asOfDate)
  )
    return false;
  if (
    r.receiptId !== `${POLICY}|${market}|${r.asOfDate}` ||
    !/^[a-f0-9]{64}$/.test(r.digest || "") ||
    !FINAL_STATUSES.has(r.status) ||
    r.benchmark !== BENCHMARKS[market][0]
  )
    return false;
  if (
    r.evidenceStatus?.verifiedLive !== "NOT_VERIFIED" ||
    !Array.isArray(r.holdings) ||
    !r.weights ||
    typeof r.weights !== "object" ||
    Array.isArray(r.weights)
  )
    return false;
  const holdings = r.holdings;
  const weights = Object.entries(r.weights);
  if (
    holdings.length > 5 ||
    r.stockCount !== holdings.length ||
    !weights.length ||
    weights.some(([, w]) => !finite(w) || w < 0 || w > 1)
  )
    return false;
  if (Math.abs(weights.reduce((s, [, w]) => s + w, 0) - 1) > 1e-6) return false;
  if (
    !finite(r.stockWeightPct) ||
    !finite(r.benchmarkWeightPct) ||
    Math.abs(r.stockWeightPct + r.benchmarkWeightPct - 100) > 1e-5
  )
    return false;
  if (
    !finite(r.weights[r.benchmark]) ||
    Math.abs(r.weights[r.benchmark] * 100 - r.benchmarkWeightPct) > 1e-5
  )
    return false;
  const ticks = holdings.map((h) => h.ticker);
  if (new Set(ticks).size !== ticks.length || ticks.includes(r.benchmark))
    return false;
  if (weights.filter(([t]) => t !== r.benchmark).length !== ticks.length)
    return false;
  if (
    holdings.some(
      (h) =>
        typeof h.ticker !== "string" ||
        !Object.hasOwn(r.weights, h.ticker) ||
        !finite(h.weightPct) ||
        h.weightPct <= 0 ||
        Math.abs(r.weights[h.ticker] * 100 - h.weightPct) > 1e-5,
    )
  )
    return false;
  if (
    Math.abs(holdings.reduce((s, h) => s + h.weightPct, 0) - r.stockWeightPct) >
    1e-5
  )
    return false;
  return holdings.length
    ? r.status === "STOCKS_SELECTED"
    : r.status !== "STOCKS_SELECTED" &&
        r.benchmarkWeightPct === 100 &&
        r.stockWeightPct === 0;
}
// The week's decision is final only on its last session. Before that a fresh preview
// next to a recent final receipt is the normal state, not a data fault.
const midweekPreview = (b, last, now) =>
  Boolean(b && last) && FINAL_STATUSES.has(b.status) && b.weekStatus === "INTRA_WEEK_PREVIEW" &&
  b.freshness?.status === "FRESH" && b.freshness.observedSession === b.asOfDate && b.freshness.expectedSession === b.asOfDate &&
  last.asOfDate < b.asOfDate && now - time(`${last.asOfDate}T00:00:00Z`) <= 10 * 864e5;
function decisionState(bundle, market, now = Date.now()) {
  const blocked = (reason, last = null) => ({
    state: "UNAVAILABLE_OR_BLOCKED",
    reason,
    last,
  });
  if (!bundle)
    return blocked(
      "게시된 판단을 확인하지 못했습니다. 현재 비중을 표시하지 않습니다.",
    );
  const { latest, publication, receipts } = bundle;
  const finals = receipts
    .filter((r) => validReceipt(r, market))
    .sort((a, b) => b.asOfDate.localeCompare(a.asOfDate));
  const last = finals[0] || null;
  if (
    latest?.schema !== "WEEKLY_DECISION_ARTIFACT_V1" ||
    publication?.schema !== "WEEKLY_PUBLICATION_STATUS_V1"
  )
    return blocked("게시 자료의 형식을 확인할 수 없습니다.", last);
  if (
    latest.blocked !== false ||
    latest.unsafeReason ||
    latest.liveValidated !== false
  )
    return blocked("게시 자료가 안전 기준에서 차단되었습니다.", last);
  if (
    publication.status !== "PUBLISHED" ||
    publication.siteGeneratedAt !== latest.generatedAt ||
    !finite(time(publication.attemptedAt)) ||
    time(publication.attemptedAt) < time(latest.generatedAt)
  )
    return blocked(
      "최신 게시가 거부되었거나 게시 상태가 일치하지 않습니다.",
      last,
    );
  const age = now - time(latest.generatedAt);
  if (!finite(age) || age > MAX_AGE_MS || age < -600000)
    return blocked(
      "게시 자료가 지연되었거나 생성 시각을 확인할 수 없습니다.",
      last,
    );
  const b = latest.regions?.[market];
  if (!b || !FINAL_STATUSES.has(b.status) || b.weekStatus !== "FINAL_WEEKLY")
    return {
      ...blocked(
        "현재 확정 주간 판단이 없습니다. 미리보기와 과거 기록을 현재 비중으로 사용하지 않습니다.",
        last,
      ),
      midweek: midweekPreview(b, last, now),
    };
  if (
    b.freshness?.status !== "FRESH" ||
    b.freshness.observedSession !== b.asOfDate ||
    b.freshness.expectedSession !== b.asOfDate
  )
    return blocked("지역 시세가 현재 게시 기준을 충족하지 못했습니다.", last);
  const r = finals.find(
    (x) => x.receiptId === b.receiptId && x.digest === b.digest,
  );
  if (!r || r.asOfDate > new Date(now).toISOString().slice(0, 10))
    return blocked("게시된 판단과 판단 이력이 일치하지 않습니다.", last);
  return {
    state: r.stockCount === 0 ? "BENCHMARK_ONLY" : "STOCKS_PLUS_BENCHMARK",
    receipt: r,
    freshness: b.freshness,
    last,
  };
}

function studyData(report, market, kind) {
  if (
    !report ||
    report.benchmarkBasis !== "phase-c-corrected" ||
    report.liveValidated !== false ||
    report.promotionEligible !== false ||
    report.evidenceClass !== "POST_OUTCOME_EXPOSED_EXPLORATORY_PORTFOLIO_REPLAY"
  )
    return null;
  const cadence =
    kind === "weekly"
      ? "WEEKLY_SIGNAL_NEXT_COMMON_SESSION_EXECUTION"
      : "21_SESSION_ANCHORS_NOT_WEEKLY";
  if (
    report.calendar?.cadence !== cadence ||
    (market === "US" && kind !== "weekly")
  )
    return null;
  const b = report.regions?.[market];
  if (
    !b ||
    b.baseCurrency !== "KRW" ||
    b.benchmark !== BENCHMARKS[market][0] ||
    !Array.isArray(b.decisions)
  )
    return null;
  if (
    market === "KR" &&
    b.benchmarkDefinition !== "PHASE_C_RECONCILED_GROSS_ETF_TOTAL_RETURN"
  )
    return null;
  const keys = kind === "weekly" ? ["P0", "P1"] : ["P0", "P1", "C1", "C2"];
  const p0 = b.paths?.P0;
  if (!p0 || !day(p0.startDate) || !day(p0.endDate)) return null;
  for (const k of keys) {
    const p = b.paths?.[k];
    const nav = b.weeklyNav?.[k];
    if (
      p?.available !== true ||
      p.blocks !== b.decisions.length ||
      p.startDate !== p0.startDate ||
      p.endDate !== p0.endDate ||
      !finite(p.cagrPct) ||
      !Array.isArray(nav) ||
      nav.length < 2
    )
      return null;
    if (
      nav.some(
        (v, i) =>
          !Array.isArray(v) ||
          !day(v[0]) ||
          !finite(v[1]) ||
          v[1] <= 0 ||
          v[0] < p0.startDate ||
          v[0] > p0.endDate ||
          (i && nav[i - 1][0] >= v[0]),
      )
    )
      return null;
  }
  if (
    b.decisions.some(
      (d) =>
        !day(d.date) ||
        !day(d.signalDate) ||
        d.signalDate >= d.date ||
        !Array.isArray(d.holdings) ||
        d.stockCount !== d.holdings.length ||
        d.stockCount > 5 ||
        d.stockCount < 0,
    )
  )
    return null;
  if (
    market === "US" &&
    (b.decisions.some((d) => d.stockCount !== 0) ||
      JSON.stringify(b.weeklyNav.P0) !== JSON.stringify(b.weeklyNav.P1))
  )
    return null;
  return {
    ...b,
    kind,
    keys,
    source: SOURCES[kind].path,
    evidenceClass: report.evidenceClass,
    candidatePool: report.candidatePool,
    stockDecisions: b.decisions.filter((d) => d.stockCount > 0),
    period: `${p0.startDate} — ${p0.endDate}`,
  };
}

const LABELS = {
  P0: ["지수 단순 보유", "Passive ETF"],
  P1: ["규칙 + 잔여 지수", "Weekly stock selection + residual ETF"],
  C1: ["CHAMPION + 잔여 현금", "Legacy stock selection + residual cash"],
  C2: ["CHAMPION + 잔여 지수", "Legacy stock selection + residual ETF"],
};
const COLORS = { P0: "#8a9d96", P1: "#166d5e", C1: "#ad7756", C2: "#455a8c" };
const link = (path, label, sha = SOURCE_COMMIT) =>
  `<a class="source-link" href="${LINK(path, sha)}" target="_blank" rel="noopener noreferrer">${esc(label)} ↗</a>`;
const unavailableMarkup = (d) =>
  `<div class="unavailable" data-portfolio-state="UNAVAILABLE_OR_BLOCKED"><span class="pill warn">현재 판단 확인 불가</span><h2>확정 비중을 표시할 수 없습니다</h2><p>${esc(d.reason)}</p>${d.last ? `<small>마지막 확정 기록: ${esc(d.last.asOfDate)} · 과거 투자 판단으로만 보존</small>` : ""}</div>`;
function decisionMarkup(d, market, commit, publication) {
  if (d.state === "UNAVAILABLE_OR_BLOCKED") return unavailableMarkup(d);
  const r = d.receipt;
  const zero = d.state === "BENCHMARK_ONLY";
  const reason =
    REASONS[r.noTradeReason] ||
    r.statusKo ||
    "자세한 판단 근거는 투자 판단 원문을 확인하세요.";
  return `<article class="decision-card" data-portfolio-state="${d.state}">
    <div class="card-meta"><span class="pill">P1 · 주간 비교 판단</span><span>${esc(r.asOfDate)} · ${market === "KR" ? "KRX" : "NYSE/Nasdaq"}</span></div>
    <h2>${zero ? `${esc(r.benchmarkName || BENCHMARKS[market][1])} ${pct(r.benchmarkWeightPct, 0)}` : `개별 종목 ${r.stockCount}개 + ${esc(r.benchmark)}`}</h2>
    <p class="strategy-description">지수를 우선 보유하고, 비용을 넘는 근거가 있을 때 종목을 선정합니다.</p>
    <p class="reason">${zero ? esc(displayText(reason)) : "투자 판단에 확정된 종목과 비중입니다. 남은 자금은 지역 지수 ETF에 배분했습니다."}</p>
    ${decisionDatesMarkup(r.asOfDate, r.inputs?.siteGeneratedAt || r.generatedAt, publication?.attemptedAt)}
    <div class="allocation-bar" aria-hidden="true"><span class="stocks" style="width:${r.stockWeightPct}%"></span><span class="benchmark" style="width:${r.benchmarkWeightPct}%"></span></div>
    <dl class="allocation-metrics"><div><dt>개별 종목</dt><dd>${r.stockCount}<small>개</small></dd></div><div><dt>종목 비중</dt><dd>${pct(r.stockWeightPct, 0)}</dd></div><div><dt>잔여 지수</dt><dd>${pct(r.benchmarkWeightPct, 0)}</dd></div></dl>
    ${zero ? "" : `<div class="holdings">${r.holdings.map((h) => `<div class="holding"><span>${esc(h.name || h.ticker)}<small>${esc(h.ticker)}</small></span><b>${pct(h.weightPct, 2)}</b></div>`).join("")}<div class="holding"><span>${esc(r.benchmarkName)}<small>${esc(r.benchmark)} · 잔여 지수</small></span><b>${pct(r.benchmarkWeightPct, 2)}</b></div></div>`}
    <div class="decision-foot"><span>시세 ${esc(d.freshness.observedSession)} · 게시 기준 충족</span><span>전향 기록 · 성과 관측 전</span>${link("ledger/weekly-decisions/receipts.jsonl", "투자 판단 원문", commit)}</div>
    <details><summary>데이터 근거 · 선정·미선정 이유</summary><p>${esc(displayText(r.statusKo || reason))}</p>${!zero ? r.holdings.map((h) => `<p><b>${esc(h.name || h.ticker)}</b> · ${esc(displayText(h.reasonKo || "추가 설명 미기록"))}</p>`).join("") : `<p>미편입 사유: ${esc(REASONS[r.noTradeReason] || "세부 사유 미기록")}</p>`}
      <dl class="method-grid"><div><dt>규칙·주기</dt><dd>${esc(r.policyVersion)} · FINAL_WEEKLY</dd></div><div><dt>기준지수·통화</dt><dd>${esc(r.benchmark)} · ${market === "KR" ? "KRW" : "USD"}</dd></div><div><dt>전환 비용 문턱(기록값)</dt><dd>${pct(r.costs?.switchCostPct, 3)} · 126거래일 보정</dd></div><div><dt>증거</dt><dd>탐색적 정책 · 실전 검증 없음</dd></div><div><dt>판단 기록 식별자</dt><dd>${esc(r.receiptId)}</dd></div><div><dt>기록 무결성 검증값 · SHA-256</dt><dd class="digest">${esc(r.digest)}</dd></div></dl></details></article>`;
}
function answerMarkup(study, market) {
  if (!study)
    return `<aside class="answer-card"><div><p class="eyebrow">종목 선택의 근거</p><h3>검증된 우위는 아직 확인되지 않았습니다</h3><p>과거 자료 조회 상태는 아래에서 확인하세요.</p></div><a href="#performance">연구 기록 확인 ↓</a></aside>`;
  const gap = study.paths.P1.excessCagrPp;
  return `<aside class="answer-card"><div><p class="eyebrow">지수 대신 종목을 고를 근거는?</p><h3>${market === "KR" ? "과거 주간 규칙은 지수에 뒤졌습니다" : "미국 규칙은 종목을 선택한 적이 없습니다"}</h3><p>종목 선택 ${study.stockDecisions.length} / ${study.decisions.length}회 · 과거 탐색</p></div><div><div class="answer-number ${gap < 0 ? "negative" : ""}">${signed(gap)}<small> / 년</small></div><p>${market === "KR" ? "P1 − P0 CAGR · 같은 KRW·주간 평가" : "개별 종목 선택 실적 없음 · SPY와 동일"}</p></div><a href="#performance">비교 근거 보기 ↓</a></aside>`;
}
function strategyCards(s) {
  return `<div class="metric-cards ${s.keys.length > 2 ? "four" : ""}">${s.keys
    .map((k) => {
      const p = s.paths[k];
      const title = k === "P0" ? `${s.benchmark} 단순 보유` : LABELS[k][0];
      const type =
        k === "P1" && s.kind === "anchors"
          ? "21-session stock selection + residual ETF"
          : LABELS[k][1];
      return `<article class="strategy-card" data-strategy="${k}"><div class="strategy-head"><span>${esc(title)}</span><span class="strategy-id">${k}</span></div><div class="strategy-type">${esc(type)}</div><div class="strategy-return">${pct(p.cagrPct, 3)}<small>CAGR · KRW · 비용 후</small></div><dl class="mini-metrics"><div><dt>최대 낙폭</dt><dd>${pct(p.maxDrawdownPct, 2)}</dd></div><div><dt>연 변동성</dt><dd>${pct(p.annualizedVolatilityPct, 2)}</dd></div><div><dt>연 비용 영향</dt><dd>${fmt(p.annualizedCostDragPct, 3, "%p")}</dd></div><div><dt>누적 거래 비용*</dt><dd>${pct(p.totalCostPctOfNav, 3)}</dd></div></dl></article>`;
    })
    .join("")}</div>`;
}
function chartMarkup(s, visible) {
  const keys = s.keys.filter((k) => visible[k]);
  if (!keys.length) return '<p class="empty">비교할 전략을 선택하세요.</p>';
  const all = keys.flatMap((k) => s.weeklyNav[k]);
  const W = 900,
    H = 300,
    L = 48,
    R = 18,
    T = 18,
    B = 35;
  const t0 = time(s.paths.P0.startDate),
    t1 = time(s.paths.P0.endDate);
  const low = Math.min(1, ...all.map((p) => p[1]));
  const high = Math.max(...all.map((p) => p[1])) * 1.06;
  const x = (date) => L + ((time(date) - t0) / (t1 - t0)) * (W - L - R);
  const y = (v) => T + ((high - v) / (high - low)) * (H - T - B);
  const grids = Array.from(
    { length: 5 },
    (_, i) => low + ((high - low) * i) / 4,
  )
    .map(
      (v) =>
        `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" class="chart-grid"/><text x="${L - 10}" y="${y(v) + 4}" text-anchor="end" class="chart-label">${v.toFixed(1)}×</text>`,
    )
    .join("");
  const years = [
    s.paths.P0.startDate,
    "2016-01-01",
    "2019-01-01",
    "2022-01-01",
    s.paths.P0.endDate,
  ].filter((d) => time(d) >= t0 && time(d) <= t1);
  const lines = keys
    .map(
      (k) =>
        `<polyline data-chart-line="${k}" points="${s.weeklyNav[k].map((p) => `${x(p[0]).toFixed(2)},${y(p[1]).toFixed(2)}`).join(" ")}" fill="none" stroke="${COLORS[k]}" stroke-width="2.4" ${k === "P1" ? 'stroke-dasharray="6 4"' : ""}><title>${k} ${esc(LABELS[k][0])}</title></polyline>`,
    )
    .join("");
  return `<svg class="wealth-chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(s.benchmark)} 대비 ${s.kind === "weekly" ? "주간" : "21세션"} 전략의 기록된 누적 자산 경로 · KRW">${grids}${lines}${years.map((d, i) => `<text x="${x(d)}" y="${H - 8}" text-anchor="${i === 0 ? "start" : i === years.length - 1 ? "end" : "middle"}" class="chart-label">${d.slice(0, 4)}</text>`).join("")}</svg>`;
}
function timelineMarkup(s, market) {
  const n = s.decisions.length;
  const selected = s.stockDecisions;
  return `<div class="timeline"><h3>언제 실제로 종목을 골랐나</h3><p class="timeline-summary">${n}회 중 종목 선택 ${selected.length}회 · 지수만 보유 ${n - selected.length}회 (${pct(((n - selected.length) / n) * 100, 2)})</p>${market === "US" ? '<p class="study-reading">개별 종목 선택 실적 없음 — 미국 주간 규칙은 과거 재현에서 SPY만 보유</p>' : `<div class="timeline-weeks">${selected.map((d) => `<button class="week-button" type="button" data-week="${esc(d.date)}" aria-expanded="false" aria-controls="weekDetail">${esc(d.date)}<small>종목 ${d.stockCount}개 · 기록 보기</small></button>`).join("")}</div><div id="weekDetail" class="week-detail" hidden></div>`}<p class="chart-note">${s.kind === "weekly" ? "주간" : "21세션"} 과거 재현의 실행일입니다. 전향 투자 판단 이력과 별개입니다.</p></div>`;
}
function yearsMarkup(s) {
  const years = Object.keys(s.paths.P0.calendarYearReturnPct || {});
  if (!years.length) return "";
  return `<details><summary>연도별 수익률 비교</summary><div class="table-scroll" role="region" aria-label="연간 수익률" tabindex="0"><table><caption>KRW · 비용 후 · 첫해/마지막 해는 관측 구간만</caption><thead><tr><th>연도</th>${s.keys.map((k) => `<th scope="col">${k}</th>`).join("")}</tr></thead><tbody>${years.map((y) => `<tr><th scope="row">${esc(y)}</th>${s.keys.map((k) => `<td>${pct(s.paths[k].calendarYearReturnPct?.[y], 2)}</td>`).join("")}</tr>`).join("")}</tbody></table></div></details>`;
}
function methodMarkup(s, market) {
  return `<details><summary>방법론 · 비용 · 출처</summary><dl class="method-grid"><div><dt>기간·주기·판단 수</dt><dd>${s.period} · ${s.kind === "weekly" ? "주간 신호 / 다음 공통 세션 실행" : "21거래일 앵커 실행"} · ${s.decisions.length}회</dd></div><div><dt>평가 통화·기준지수</dt><dd>KRW · ${esc(s.benchmark)}${market === "US" ? " · 환율 포함" : " · 공식 분배금 단일 재투자"}</dd></div><div><dt>유니버스</dt><dd>replay-v16 당시 리서치 후보 풀 · 가격 팩터 대용(PRICE_SLEEVES_ONLY_AUDIT_PROXY). 현재 후보 목록을 과거로 소급하지 않음</dd></div><div><dt>비용</dt><dd>각 거래에 당시 수수료·스프레드·매도세 적용. KR 국내 주식형 ETF 거래세 면제. ETF 보수는 시세에 내재. 투자자 배당세 전</dd></div><div><dt>누적 비용* 정의</dt><dd>각 거래의 비용/NAV 비율을 합한 원문 totalCostPctOfNav. 초기자본 대비 총 지급액이 아님. 연 비용 영향은 gross − net CAGR</dd></div><div><dt>종목 선택 빈도</dt><dd>P1 ${s.stockDecisions.length}/${s.decisions.length}회${s.kind === "anchors" ? " · C1/C2는 원문 zeroNameBlockSharePct 기준 모두 종목 보유" : ""}</dd></div><div><dt>증거 분류</dt><dd>과거 탐색 · 결과 노출 · 독립 검증 미완료. 전향 가상 기록과 합산하지 않음</dd></div><div><dt>주요 한계</dt><dd>${market === "KR" ? "종목 가격은 6종목 표본 감사만 통과. 기대초과 보정 자료은 구형 지수 기준. 완전한 네 팩터 생산 전략 재현이 아님" : "생존편향·퇴출 종목 가격 결손. SPY 외부 가격/분배 대조 미완료. 개별 종목 전략 경로는 표시하지 않음"}</dd></div></dl><p>${link(s.source, "성과 지표·기록 NAV 원문")} · ${link("docs/weekly-decision/weekly-passive-first-v1.json", "규칙과 비용")} · ${link("docs/weekly-decision/kodex200-benchmark-audit.md", "KODEX 200 원천 감사")}</p><p class="digest">${esc(s.evidenceClass)} · 자료 commit ${SOURCE_COMMIT} · SHA-256 ${SOURCES[s.kind].sha256}</p></details>`;
}
function usdMarkup(local) {
  if (
    local?.basis !== "USD" ||
    local.cadence !== "WEEKLY_SIGNAL_NEXT_COMMON_SESSION_EXECUTION" ||
    local.replaySource !==
      "docs/weekly-decision/weekly-passive-first-v1-weekly-replay.json" ||
    !finite(local.paths?.P0?.cagrPct) ||
    JSON.stringify(local.paths.P0) !== JSON.stringify(local.paths.P1)
  )
    return "";
  return `<div class="usd-context"><div><span class="eyebrow">SPY · USD CAGR</span><br><b>${pct(local.paths.P0.cagrPct, 3)}</b></div><p>같은 주간 문맥의 달러 요약입니다. 아래 원화 경로의 수익률 차이는 환율 효과이며 종목 선택의 우위가 아닙니다.<br>${link(SOURCES.usd.path, "USD 요약 원문")}</p></div>`;
}
function performanceMarkup(s, market, visible, usd, c2Archive = "") {
  if (!s)
    return '<p class="empty">원본 연구 자료를 확인하지 못했습니다. 수익률과 그래프를 표시하지 않습니다.</p>';
  const weekly = s.kind === "weekly";
  return `<div class="study-basis" data-study-basis="${s.kind}"><span>${s.period} · ${s.decisions.length}회 · ${weekly ? "주간 신호" : "21거래일 앵커"}</span><span>KRW · 비용 후 · ${market === "KR" ? "KODEX 200 교정 기준" : "SPY 원화 평가 / 데이터 부분 확보"}</span></div>${market === "US" ? `<p class="notice">개별 종목 선택 실적 없음 — 미국 주간 규칙은 과거 재현에서 SPY만 보유. 생존편향·퇴출 시세 결손 때문에 개별 종목 전략 성과는 표시하지 않습니다.</p>${usdMarkup(usd)}` : ""}${strategyCards(s)}
    <div class="chart-card"><div class="chart-head"><h3>기록된 누적 자산 경로</h3><span>시작자본 1 · 주말 관측값 · KRW</span></div><div class="line-toggles" role="group" aria-label="차트 전략 표시">${s.keys.map((k) => `<label><input type="checkbox" data-line="${k}" ${visible[k] ? "checked" : ""}/><i class="line-dot" style="--line-color:${COLORS[k]}" aria-hidden="true"></i>${k} ${esc(LABELS[k][0])}</label>`).join("")}</div><div id="chartPlot">${chartMarkup(s, visible)}</div><p class="chart-note">커밋된 NAV만 표시합니다. 선은 기록값을 연결하며 새로운 수익률·초기점·개별 주 기여도를 생성하지 않습니다.</p></div>
    ${market === "KR" && weekly ? `<p class="study-reading">P1 − P0 CAGR <b class="negative">${signed(s.paths.P1.excessCagrPp)} / 년</b>. ${s.decisions.length - s.stockDecisions.length}회는 지수만 보유했습니다. 대부분의 성과는 종목 선택보다 지수 보유에서 나왔습니다.</p>` : ""}
    ${market === "KR" && !weekly ? `<div class="exploration-callout"><p class="eyebrow">C2 − P0 · 과거 관측</p><div class="answer-number">${signed(s.paths.C2.excessCagrPp)}<small> / 년</small></div><h3>과거 지수 초과수익 관측 · 사후 탐색 · 독립 검증 미완료</h3><p>동일한 종목을 선택했지만, 남은 자금을 현금으로 보유하는지 지수에 투자하는지에 따라 결과가 달라졌습니다. C2는 결과를 본 뒤 만든 조합입니다. 검증된 알파나 생산 전략 승격의 근거가 아닙니다.</p></div>` : ""}
    ${market === "KR" && !weekly ? c2Archive : ""}
    ${timelineMarkup(s, market)}${yearsMarkup(s)}${methodMarkup(s, market)}`;
}
function watchlistMarkup(d) {
  if (!d.receipt)
    return '<p class="empty">현재 확정된 투자 판단의 관찰 후보를 확인할 수 없습니다.</p>';
  const rows = Array.isArray(d.receipt.watchlist)
    ? d.receipt.watchlist
        .slice(0, 5)
        .filter((w) => w.region === d.receipt.region)
    : [];
  if (!rows.length)
    return '<p class="empty">이 투자 판단에는 관찰 후보가 기록되지 않았습니다.</p>';
  return `<p class="watch-note">${esc(d.receipt.asOfDate)} 기준 관찰 후보입니다. 리서치 순위를 설명하며 매수 추천·보유 비중을 뜻하지 않습니다.</p><div class="watch-grid">${rows.map((w) => `<article class="watch-card"><span class="watch-rank">관찰 ${esc(w.rank)}</span><h3>${esc(w.name || w.ticker)}</h3><span class="ticker">${esc(w.ticker)} · ${esc(w.sectorKo || w.sector || "미분류")}</span><p>${esc(w.thesisKo || "추가 설명 미기록")}</p><details><summary>관찰 근거</summary><p>강점: ${esc((w.strengthsKo || []).join(" · ") || "미기록")}</p><p>주의: ${esc((w.weaknessesKo || []).join(" · ") || "추가 경고 미기록")}</p><p>편입 여부는 위 확정 판단에서 확인하세요. ${esc((w.exclusionReasonsKo || []).join(" · "))}</p><p>재무 기준: ${esc(w.valuationProfitability?.basisKo || "미기록")}</p></details></article>`).join("")}</div>`;
}

// No local preview override: a generated site-data/weekly-decision file cannot
// impersonate the immutable ledger. Browser tests intercept the actual URLs.
async function getBytes(url) {
  const response = await fetch(url, {
    cache: "no-store",
    signal: AbortSignal.timeout(20000),
  });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return new Uint8Array(await response.arrayBuffer());
}
const decode = (bytes) =>
  new TextDecoder("utf-8", { fatal: true }).decode(bytes);
async function loadSource(key) {
  const source = SOURCES[key];
  const bytes = await getBytes(RAW(SOURCE_COMMIT, source.path));
  if ((await sha256(bytes)) !== source.sha256)
    throw new Error("원본 연구 자료 해시 불일치");
  return JSON.parse(decode(bytes));
}
async function loadPublication() {
  const ref = JSON.parse(
    decode(
      await getBytes(
        `https://api.github.com/repos/${REPO}/git/ref/heads/signal-history`,
      ),
    ),
  );
  const commit = ref.object?.sha;
  if (!/^[a-f0-9]{40}$/.test(commit || "") || ref.object.type !== "commit")
    throw new Error("판단 이력의 저장 버전 확인 불가");
  const path = "ledger/weekly-decisions/";
  const files = await Promise.all([
    getBytes(RAW(commit, `${path}latest.json`)),
    getBytes(RAW(commit, `${path}publication-status.json`)),
    getBytes(RAW(commit, `${path}receipts.jsonl`)),
  ]);
  const receipts = await parseReceipts(decode(files[2]));
  return {
    commit,
    latest: JSON.parse(decode(files[0])),
    publication: JSON.parse(decode(files[1])),
    receipts,
  };
}

// Selectively restored v1 chart/indicator/disclosure logic. Each view consumes
// dated source observations; policies execute only in Python on the publisher.
const CHAMPION_VERSION = "current-champion-decisions-v1";
const CHAMPION_PATH = `ledger/research-strategies/${CHAMPION_VERSION}/`;
const CHAMPION_EVIDENCE = "PROSPECTIVE_RESEARCH_ONLY_CURRENT_CHAMPION_VARIANT";
const RESEARCH_EXCLUDED = new Set(["digest", "previousObservationChange"]);
const number = (v, digits = 0) => finite(v) ? v.toLocaleString("ko-KR", { maximumFractionDigits: digits }) : "—";
function safeSourceLink(url, label, hosts = []) {
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== "https:" || parsed.username || parsed.password ||
        (hosts.length && !hosts.includes(parsed.hostname))) return `<span>${esc(label)} · URL 확인 불가</span>`;
    return `<a class="source-link" href="${esc(parsed.href)}" target="_blank" rel="noopener noreferrer">${esc(label)} ↗</a>`;
  } catch (_) { return `<span>${esc(label)} · 원문 주소 없음</span>`; }
}
function sourceMode(site) {
  if (site?.seed || site?.synthetic || site?.meta?.syntheticData) return "SYNTHETIC_OR_SEED";
  return site?.provenance?.dataMode || site?.dataMode || "UNVERIFIED";
}
function siteIsCurrent(site, now = Date.now()) {
  const age = now - time(site?.generatedAt);
  return sourceMode(site) === "live" && !site.seed && !site.synthetic && !site.stale &&
    finite(age) && age >= -600000 && age <= MAX_AGE_MS;
}
async function parseChampionReceipts(text) {
  const records = [], ids = new Set();
  for (const line of text.split(/\r?\n/).filter(s => s.trim())) {
    const r = JSON.parse(line);
    if (r.schema !== "CURRENT_CHAMPION_RECEIPT_V1" || r.version !== CHAMPION_VERSION ||
        r.digest !== await sha256(new TextEncoder().encode(canonicalReceiptLine(line, RESEARCH_EXCLUDED))) ||
        ids.has(r.receiptId)) throw new Error("투자 판단 데이터 검증 실패: 연구 기록 식별자/무결성 불일치");
    ids.add(r.receiptId); records.push(r);
  }
  return records;
}
function validChampionPair(r, market) {
  if (!r || r.version !== CHAMPION_VERSION || r.schema !== "CURRENT_CHAMPION_RECEIPT_V1" ||
      r.region !== market || !day(r.asOfDate) || r.liveValidated !== false ||
      r.evidenceClass !== CHAMPION_EVIDENCE || r.receiptId !== `${CHAMPION_VERSION}|${market}|${r.asOfDate}` ||
      r.cadence !== "CURRENT_SESSION_OBSERVATION_NOT_21_SESSION_EXECUTION_SEQUENCE" ||
      ["regionalSha256","sourceArtifactSha256","configurationSha256","engineSha256"].some(k=>
        !/^[a-f0-9]{64}$/.test(r.inputs?.[k] || ""))) return false;
  const a = r.decisions?.C1, b = r.decisions?.C2;
  if (!a || !b || a.strategy !== "C1" || b.strategy !== "C2" || a.residualAsset !== "CASH" ||
      b.residualAsset !== BENCHMARKS[market][0] || !Array.isArray(a.holdings) ||
      JSON.stringify(a.holdings) !== JSON.stringify(b.holdings) ||
      JSON.stringify(a.stockWeights) !== JSON.stringify(b.stockWeights)) return false;
  for (const d of [a, b]) {
    if (!["STOCKS_SELECTED", "NO_ELIGIBLE_STOCKS"].includes(d.status) || d.stockCount !== d.holdings.length ||
        d.stockCount > 5 || !d.stockWeights || !d.weights || !finite(d.residualWeightPct) || !finite(d.stockWeightPct) ||
        Math.abs(d.stockWeightPct + d.residualWeightPct - 100) > 1e-5 || d.totalWeightPct !== 100) return false;
    const held = new Set(d.holdings.map(h => h.ticker));
    if (held.size !== d.stockCount || Object.keys(d.stockWeights).length !== held.size ||
        Object.keys(d.weights).length !== held.size + 1 || held.has(d.residualAsset)) return false;
    if (!Object.hasOwn(d.weights,d.residualAsset) || (d.stockCount>0 ? d.status!=="STOCKS_SELECTED" : d.status!=="NO_ELIGIBLE_STOCKS")) return false;
    if (Object.values(d.weights).some(w => !finite(w) || w < 0 || w > 1) ||
        Math.abs(Object.values(d.weights).reduce((s,w)=>s+w,0)-1) > 1e-6 ||
        Math.abs(d.weights[d.residualAsset]*100-d.residualWeightPct) > 1e-5 ||
        d.holdings.some(h => !finite(h.weightPct) || h.weightPct <= 0 || !finite(d.stockWeights[h.ticker]) ||
          Math.abs(d.weights[h.ticker]-d.stockWeights[h.ticker]) > 1e-10 ||
          Math.abs(d.stockWeights[h.ticker]*100-h.weightPct)>1e-5)) return false;
  }
  return a.residualWeightPct === b.residualWeightPct;
}
function championState(bundle, market, site, now = Date.now(), failure = null) {
  const blocked = (reason, publicationState = "VERIFICATION_BLOCKED", reasonCodes = []) => ({state:"BLOCKED", reason, publicationState, reasonCodes});
  if (!bundle) {
    if (failure?.code === "NOT_PUBLISHED") return blocked("현재 C1/C2 연구 판단이 공개 저장소에 등록되지 않았습니다. 첫 정상 게시가 필요합니다.", "NOT_PUBLISHED");
    if (failure?.code === "INCOMPLETE_PUBLICATION") return blocked("연구 판단의 게시 파일 일부가 누락되었습니다. 완전한 기록을 확인할 수 없습니다.", "INCOMPLETE_PUBLICATION");
    return blocked(failure?.code === "INTEGRITY_FAILED" ? "투자 판단 데이터 검증 실패: 연구 기록의 무결성을 확인할 수 없습니다." : "C1/C2 연구 판단의 게시 여부를 확인할 수 없습니다. 다시 조회해 주세요.", failure?.code === "INTEGRITY_FAILED" ? "INTEGRITY_FAILED" : "FETCH_FAILED");
  }
  if (bundle.publication?.status === "REFUSED")
    return blocked("연구 판단 게시가 안전 기준에서 거부되었습니다. 운영 점검이 필요합니다.", "PUBLICATION_REFUSED");
  if (!siteIsCurrent(site, now) || site.recommendationsBlocked || site.longTerm?.weightsWithheld !== false)
    return blocked("현재 운영 자료의 최신 여부·안전 상태를 확인할 수 없습니다.", "INPUT_UNVERIFIED");
  const {latest, publication, receipts} = bundle;
  if (latest?.schema !== "CURRENT_CHAMPION_ARTIFACT_V1" || latest.version !== CHAMPION_VERSION ||
      latest.liveValidated !== false || latest.evidenceClass !== CHAMPION_EVIDENCE ||
      publication?.schema !== "CURRENT_CHAMPION_PUBLICATION_V1" || publication.status !== "PUBLISHED" ||
      publication.generatedAt !== latest.generatedAt || !siteIsCurrent({...latest,dataMode:"live"}, now))
    return blocked("연구 게시 상태·생성 시각·버전을 확인할 수 없습니다.");
  const b = latest.regions?.[market];
  if (b?.status !== "READY") return blocked("지역별 연구 판단이 안전 조건에서 차단되었습니다. 세부 사유는 데이터 근거에서 확인하세요.", "REGIONAL_BLOCKED", b?.reasonCodes || ["REGIONAL_RECORD_MISSING"]);
  const symbol = market === "KR" ? "^KS11" : "^GSPC";
  const tape = site.indices?.find(x=>x.symbol===symbol);
  if (!tape || tape.freshnessStatus !== "CURRENT" || b.sourceObservedDate !== tape.asOf ||
      b.freshness?.status !== "FRESH" || b.freshness.expectedSession !== b.asOfDate ||
      b.freshness.observedSession !== b.asOfDate) return blocked("현재 지역 시장 세션과 연구 투자 판단이 일치하지 않습니다.");
  const candidates=site.longTerm?.regions?.[market]?.picks;
  if (!Array.isArray(candidates) || !candidates.length || candidates.some(c=>
    !c || c.region!==market || !c.ticker || !finite(c.alphaPercentile) || !finite(c.evidenceCoverage) ||
    !finite(c.risk?.downsideVolPct) || c.risk.downsideVolPct<=0 || site.details?.[c.ticker]?.asOf!==tape.asOf))
    return blocked("현재 지역 후보 풀·하방 위험·시세 기준일이 불완전합니다.");
  const r = receipts.find(r=>r.receiptId===b.receiptId && r.digest===b.digest);
  if (!validChampionPair(r, market) || r.asOfDate !== b.asOfDate ||
      r.asOfDate > new Date(now).toISOString().slice(0,10) || time(r.generatedAt)>now+600000)
    return blocked("C1/C2 판단 이력·종목 비중·잔여 자산의 일치 검증에 실패했습니다.");
  return {state:"READY", receipt:r, freshness:b.freshness, commit:bundle.commit, publishedAt:publication.attemptedAt};
}
// A dated C2 receipt is independent of the blocked CURRENT research gate.
// The receipt log must have passed parseChampionReceipts' SHA256 check at load.
// Never relabel a prior receipt as the current model allocation.
function archivedChampionSnapshot(bundle, market, now = Date.now()) {
  if (!bundle || !/^[a-f0-9]{40}$/.test(bundle.commit || "") ||
      bundle.latest?.schema !== "CURRENT_CHAMPION_ARTIFACT_V1" ||
      bundle.latest.version !== CHAMPION_VERSION ||
      bundle.latest.liveValidated !== false || bundle.latest.evidenceClass !== CHAMPION_EVIDENCE ||
      bundle.publication?.schema !== "CURRENT_CHAMPION_PUBLICATION_V1" ||
      bundle.publication.status !== "PUBLISHED" ||
      bundle.latest.generatedAt !== bundle.publication.generatedAt ||
      !Array.isArray(bundle.receipts) || !Number.isFinite(now)) return null;
  const rows = bundle.receipts.filter(r => r?.region === market);
  if (!rows.length || rows.some(r =>
      !validChampionPair(r, market) ||
      !Number.isFinite(time(r.generatedAt)) || time(r.generatedAt) > now + 600000 ||
      r.asOfDate > new Date(now).toISOString().slice(0, 10))) return null;
  const receipt = rows.reduce((best, r) =>
    !best || r.asOfDate > best.asOfDate ? r : best, null);
  return {state: "PAST_RESEARCH_RECEIPT", receipt, commit: bundle.commit};
}
// Explain ONLY the pinned paper receipt's own eligible ranking and static
// sizing. The 2013-2026 replay has a different candidate population.
function archivedChampionReasonMarkup(receipt) {
  const d = receipt.decisions.C2, m = d.selection || {};
  const ranks = Array.isArray(m.ranking) ? m.ranking : [];
  const selected = d.holdings.map(h => {
    const rank = ranks.find(x => x.ticker === h.ticker && x.selected === true);
    const factors = h.factorPercentiles || {};
    const factorText = [["momentum","모멘텀"],["value","가치"],["quality","품질"],["lowvol","저변동"]]
      .filter(([key]) => finite(factors[key]))
      .map(([key,label]) => label + " " + fmt(factors[key],0))
      .join(" · ") || "팩터 백분위 세부값 미기록";
    const evidence = rank && finite(rank.evidenceCoverage) ? pct(rank.evidenceCoverage*100,1) : "미기록";
    const mul = rank && finite(rank.entryStateMultiplier) ? fmt(rank.entryStateMultiplier,2) : "미기록";
    return `<p><b>${esc(h.name || h.ticker)} (${esc(h.ticker)}) — ${pct(h.weightPct,2)}</b>
      <small>알파 순위 백분위 ${fmt(h.alphaPercentile,0)} · 하방변동성 ${pct(h.downsideVolPct,1)} · 근거 커버리지 ${evidence} · 진입상태 ${esc(h.entryState || "미기록")} (배율 ${mul})</small>
      <small>순위 점수 ${rank ? fmt(rank.convictionScore,4) : "미기록"} · ${esc(factorText)}</small></p>`;
  }).join("");
  const nearest = ranks.filter(x => x && x.selected === false).slice(0,4).map(row =>
    `<p>${esc(row.ticker)} · 점수 ${fmt(row.convictionScore,4)} · ${esc(exclusionText(row.exclusionCodes) || "선정 조건 미충족")}</p>`
  ).join("");
  return `<details class="research-archive-rationale"><summary>왜 이 종목을 골랐나? · 실제 기록된 선정 점수와 비중 산식</summary>
    <p>입력된 후보 ${number(m.consideredCount)}개 중 편입 조건 통과 ${number(m.eligibleCount)}개. 목표 최대 ${number(m.targetNames)}개지만 시장당 상한 ${number(m.maxNamesPerRegion)}개, 업종당 상한 ${number(m.maxNamesPerSector)}개를 먼저 적용했습니다.</p>
    <p><b>선정 점수:</b> ${esc(m.scoreFormulaKo || "산식 미기록")}. 알파 백분위는 실제 미래 수익률 예측이 아닌 종목간 순위이고, 하방변동성과 진입상태를 반영해 선정 순서를 정합니다. 이 점수 자체는 매수 허가나 통계적으로 입증된 수익률이 아닙니다.</p>
    ${selected}
    <p><b>비중:</b> 선택된 종목의 하방변동성 역수에 순위 가중치(선정 3개 기준 1.5 : 1.0 : 0.5)를 곱한 뒤, 허용된 종목 예산 안에서 정규화합니다. 종목/업종 상한을 적용하며 남는 자금은 C1에서는 현금, C2에서는 ${esc(d.residualAsset)}로 대체합니다. 당시 거시 위험예산으로 직접 선택한 개별주 예산은 ${pct(d.stockWeightPct,2)}로 제한됐습니다. 이 제한은 C1의 현금 비중을 정하는 규칙이며, <b>C2에서는 잔여 ${pct(d.residualWeightPct,2)}를 주식형 지수 ETF로 치환하므로 총 주식시장 노출은 100%이고 현금은 0%입니다.</b> 지수 편입 종목과 개별주 간 중복 보유·시장 하락 동조 위험이 있습니다.</p>
    ${nearest ? `<p><b>다음 후보의 미선정 근거</b></p>${nearest}` : ""}
    <p class="notice">기록 출처: ${esc(receipt.asOfDate)} 시점 연구 결과. 2013~2026년 C2 재현의 종목별 수익 기여를 검증한 설명이 아니며, 현재 목표 비중도 아닙니다.</p></details>`;
}
function archivedChampionMarkup(snapshot, market) {
  if (!snapshot) return '<p class="notice">C2의 마지막 유효 연구 비중을 확인할 수 없습니다. 수치를 추정하지 않습니다.</p>';
  const r = snapshot.receipt, d = r.decisions.C2;
  return `<details class="research-archive-observation" data-research-role="PAST_RECORD_ONLY" open>
    <summary>C2 마지막 기록 비중 · ${esc(r.asOfDate)} · 종목 ${d.stockCount}개 + 잔여 지수</summary>
    <p class="notice">과거에 기록된 CHAMPION 연구 변형의 비중입니다. <b>현재 판단이나 매수 추천이 아닙니다.</b> 위 C2의 2013–2026년 수익률에 사용된 21거래일 전략과 후보·시장 위험예산·관측 시점이 다릅니다. 새 기록이 충돌하거나 지연되면 과거 비중을 갱신하지 않습니다.</p>
    <div class="holdings" aria-label="과거 C2 연구 비중 · 현재 매매 대상 아님">${d.holdings.map(h => `<div class="holding"><span>${esc(h.name || h.ticker)}<small>${esc(h.ticker)} · 과거 연구 기록</small></span><b>${pct(h.weightPct,2)}</b></div>`).join("")}<div class="holding residual"><span>${esc(BENCHMARKS[market][1])}<small>${esc(BENCHMARKS[market][0])} · 과거 잔여 지수</small></span><b>${pct(d.residualWeightPct,2)}</b></div></div>
    ${archivedChampionReasonMarkup(r)}
    <p class="source-caption">종목 합계 ${pct(d.stockWeightPct,2)} · 잔여 지수 ${pct(d.residualWeightPct,2)} · 전체 100% · 기록 생성 ${esc(utcStamp(r.generatedAt))}. 이후 가격 변동을 반영해 비중을 재계산하지 않았습니다.</p>
    <p class="digest">커밋 ${esc(snapshot.commit)} · 기록 해시 ${esc(r.digest)} · ${esc(r.evidenceClass)} · ${link(CHAMPION_PATH+"receipts.jsonl","과거 연구 원문",snapshot.commit)}</p></details>`;
}
function championMarkup(state, strategy, market) {
  const description = strategy === "C1" ? "CHAMPION 종목 + 현금" : "C1 동일 종목 + 지수 ETF";
  const explanation = strategy === "C1" ? "기존 CHAMPION 규칙으로 종목과 비중을 정하고, 남은 자금은 현금으로 둡니다." : `C1의 종목·종목 비중을 그대로 유지하고, 남은 현금만 ${BENCHMARKS[market][1]}에 배분합니다.`;
  const publicationState = state.publicationState || "VERIFICATION_BLOCKED";
  const blockedLabel = ({NOT_PUBLISHED:"투자 판단 미등록", FETCH_FAILED:"게시 조회 실패", INTEGRITY_FAILED:"데이터 검증 실패", PUBLICATION_REFUSED:"게시 차단", INPUT_UNVERIFIED:"자료 확인 필요", INCOMPLETE_PUBLICATION:"게시 자료 누락", REGIONAL_BLOCKED:"판단 생성 차단"})[publicationState] || "검증 차단";
  if (state.state !== "READY") return `<article class="decision-card strategy-current blocked" data-current-strategy="${strategy}" data-current-state="BLOCKED" data-publication-state="${esc(publicationState)}"><div class="card-meta"><b>${strategy} · ${description}</b><span class="pill warn">${blockedLabel}</span></div><p class="strategy-description">${esc(explanation)}</p><h2>현재 비중 확인 불가</h2><p class="reason">${esc(displayText(state.reason))}</p>${decisionDatesMarkup(null,null,null,blockedLabel,publicationState === "NOT_PUBLISHED" ? "미등록" : "미확인")}<p class="notice">연구 전용 · 선정·미선정 이유와 잔여 자산 비중도 현재 기록을 확인한 뒤 표시합니다.</p><details><summary>데이터 근거 · 확인 조건</summary><p>지역별 최신 완료 거래일, 운영 후보·하방 위험·거시 위험예산, 별도 연구 판단의 SHA-256과 C1/C2 종목·비중 일치를 확인합니다.</p><p>원래 CHAMPION 함수로 계산하는 전향적 연구 변형이며, 과거 21세션 투자 순서의 검증된 재현은 아닙니다.</p>${state.reasonCodes?.length ? `<p>원문 차단 사유: ${esc(state.reasonCodes.join(" · "))}</p>` : ""}<p>검증 상태 코드: ${esc(publicationState)}</p></details></article>`;
  const r=state.receipt, d=r.decisions[strategy];
  const excluded=d.selection?.ranking?.filter(x=>!x.selected) || [];
  return `<article class="decision-card strategy-current" data-current-strategy="${strategy}" data-current-state="READY" data-publication-state="PUBLISHED"><div class="card-meta"><b>${strategy} · ${description}</b><span class="pill">연구 전용 · 가상 판단</span></div><p class="strategy-description">${esc(explanation)}</p><h2>개별 종목 ${d.stockCount}개</h2><p class="reason">${d.stockCount ? (strategy === "C2" ? "C1과 종목·종목 비중이 정확히 같습니다. 잔여 자산만 다릅니다." : "종목 평가 점수와 하방 위험을 바탕으로 현금·집중도 제약 안에서 선정했습니다.") : "이번 기록에서 편입 조건을 충족한 개별 종목이 없습니다."}</p>${decisionDatesMarkup(r.asOfDate,r.generatedAt,state.publishedAt,"게시·동일 비중 검증 완료")}<dl class="allocation-metrics"><div><dt>종목 비중</dt><dd>${pct(d.stockWeightPct,1)}</dd></div><div><dt>${strategy === "C1" ? "잔여 현금" : esc(BENCHMARKS[market][0])}</dt><dd>${pct(d.residualWeightPct,1)}</dd></div><div><dt>총 비중</dt><dd>100<small>%</small></dd></div></dl><div class="holdings" aria-label="선정 종목과 잔여 자산">${d.holdings.map(h=>`<div class="holding"><span>${esc(h.name)}<small>${esc(h.ticker)} · ${esc(h.sector)}</small></span><b>${pct(h.weightPct,2)}</b></div>`).join("")}<div class="holding residual"><span>${strategy === "C1" ? "현금" : esc(BENCHMARKS[market][1])}<small>${esc(d.residualAsset)} · 잔여 자산</small></span><b>${pct(d.residualWeightPct,2)}</b></div></div><p class="decision-freshness">시세 기준일 ${esc(state.freshness.observedSession)} · 게시 기준 충족</p><p class="selection-summary">미선정: ${excluded.length ? `기록된 미선정 후보 ${excluded.length}개가 편입 조건 또는 종목 수 한도를 충족하지 못했습니다.` : "기록된 미선정 후보 없음"}</p><details><summary>데이터 근거 · 선정·미선정 이유</summary><p>${esc(displayText(d.scoreMeaningKo))}</p>${d.holdings.map(h=>`<p><b>${esc(h.name)}</b> · 종목 평가 점수 ${fmt(h.convictionScore,4)} · 알파 백분위 ${fmt(h.alphaPercentile,0)} · 하방 변동성 ${pct(h.downsideVolPct)} · 근거 ${pct(h.evidenceCoverage*100)}<br>${esc(displayText(h.reasonKo))}</p>`).join("")}<p>현금 하한 ${pct(d.appliedMinCashPct)} · 시장당 최대 ${esc(d.selection?.maxNamesPerRegion)}종목 · 업종당 ${esc(d.selection?.maxNamesPerSector)}종목</p>${excluded.map(x=>`<p>${esc(x.ticker)}: ${esc(exclusionText(x.exclusionCodes))}<small> (${esc((x.exclusionCodes || []).join(", "))})</small></p>`).join("")}<p>${esc(displayText(r.limitations?.join(" ")))}</p>${r.previousObservationChange ? `<p>이전 판단 ${esc(r.previousObservationChange.priorAsOfDate)} · 추가 ${esc(r.previousObservationChange.added.join(", ") || "없음")} · 제외 ${esc(r.previousObservationChange.removed.join(", ") || "없음")}</p>` : "<p>이전 판단과의 차이: 최초 기록 또는 미기록</p>"}<p class="digest">지역 입력 검증값 ${esc(r.inputs.regionalSha256)}<br>원천 자료 검증값 ${esc(r.inputs.sourceArtifactSha256)}<br>기록 무결성 검증값 ${esc(r.digest)}<br>${esc(r.evidenceClass)}</p>${link(CHAMPION_PATH+"receipts.jsonl","연구 판단 이력 원문",state.commit)}</details></article>`;
}
function observations(points) {
  if (!Array.isArray(points)) return [];
  return points.filter(p=>p && day(p.date) && finite(p.value)).sort((a,b)=>a.date.localeCompare(b.date));
}
function cachedInstitutions(cache) {
  if (!cache?.managers) return null;
  return {managers:Object.values(cache.managers).map(m=>({...m,
    status:["AVAILABLE","CACHED_OFFICIAL"].includes(m.status) && day(m.reportDate) && day(m.filingDate) &&
      finite(m.totalValueUsd) && finite(m.positionCount) ? "CACHED_OFFICIAL" : "UNAVAILABLE",
    sourceMode:"CACHED_SEC",cacheFetchedAt:m.cacheFetchedAt || m.retrievedAt || cache.fetchedAt})),fetchedAt:cache.fetchedAt,
    sourceIdentity:SOURCES.institutionalCache};
}
function cachedNps(cache) {
  return cache?.asOf ? {...cache,status:["AVAILABLE","CACHED_OFFICIAL"].includes(cache.status) &&
    finite(cache.totalFundTrillionKrw) ? "CACHED_OFFICIAL" : "UNAVAILABLE",
    sourceMode:"CACHED_NPS",sourceIdentity:SOURCES.npsCache} : null;
}
function qqqMarkup(report) {
  if (report?.evidenceClass !== "DESCRIPTIVE_ETF_COMPARISON_NOT_ALPHA" || report.officialUsBenchmark !== "SPY" ||
      report.growthAlternative !== "QQQ" || !finite(report.headline?.usd?.QQQ?.cagrPct)) return "";
  const h=report.headline;
  return `<details class="etf-context"><summary>SPY / QQQ · 합병된 연구 소스의 수동 ETF 대안 비교</summary><p>공식 기준과 현재 잔여 ETF는 SPY입니다. 아래는 별도 원천 빈티지의 기술적 ETF 비교이며 종목 선택 알파·미래 비중·지속 우위를 뜻하지 않습니다. 외부 총수익 대조와 SPY 분배금 단일 반영 검증의 한계가 남습니다.</p><div class="metric-cards">${["SPY","QQQ"].map(k=>`<article class="strategy-card"><b>${k} · USD 원천 기록</b><div class="strategy-return">${pct(h.usd[k].cagrPct,3)}<small>기록된 CAGR</small></div><p>최대 낙폭 ${pct(h.usd[k].maxDrawdownPct,3)}</p></article>`).join("")}</div>${trendSvg([ {label:"SPY USD",points:(h.weekly || []).map(r=>({date:r.date,value:r.spyNavUsd}))},{label:"QQQ USD",points:(h.weekly || []).map(r=>({date:r.date,value:r.qqqNavUsd}))}],"기록된 SPY/QQQ 수동 ETF NAV")}<p class="chart-note">과거 원천에 기록된 주간 NAV만 표시합니다. 이 비교를 P1/C1/C2의 현재 정책에 적용하지 않습니다.</p>${link(SOURCES.qqq.path,"병합된 비교 원본")}<p class="digest">비교 SHA-256 ${esc(SOURCES.qqq.sha256)} · 입력 snapshot ${esc(report.snapshot?.sha256)}</p></details>`;
}
function rangePoints(points, range, macro = false) {
  const rows=observations(points);
  if (!rows.length) return rows;
  const months=macro ? {"1Y":12,"3Y":36,"5Y":60,"10Y":120}[range] : {"1M":1,"3M":3,"6M":6,"1Y":12}[range];
  if (!months) return rows;
  const end=new Date(rows.at(-1).date+"T00:00:00Z"), cut=new Date(end);
  cut.setUTCDate(1); cut.setUTCMonth(cut.getUTCMonth()-months);
  cut.setUTCDate(Math.min(end.getUTCDate(),new Date(Date.UTC(cut.getUTCFullYear(),cut.getUTCMonth()+1,0)).getUTCDate()));
  return rows.filter(p=>time(p.date+"T00:00:00Z")>=cut.getTime());
}
function trendSvg(lines, label, mini = false) {
  const clean=lines.map(l=>({...l,points:observations(l.points)})).filter(l=>l.points.length);
  if (!clean.length) return '<p class="chart-note">시계열 미보고 · 관측값을 생성하지 않습니다.</p>';
  const all=clean.flatMap(l=>l.points), times=all.map(p=>time(p.date+"T00:00:00Z")), values=all.map(p=>p.value);
  const width=mini?360:820, height=mini?100:300, left=mini?4:64, right=12, bottom=mini?4:34, top=12;
  const lo=Math.min(...values), hi=Math.max(...values), span=hi-lo || Math.max(Math.abs(lo)*.1,1);
  const min=lo-span*.1,max=hi+span*.1,t0=Math.min(...times),t1=Math.max(...times);
  const x=p=>left+(time(p.date+"T00:00:00Z")-t0)/(t1-t0||1)*(width-left-right);
  const y=p=>top+(max-p.value)/(max-min)*(height-top-bottom);
  const grid=mini?"" : [0,.5,1].map(f=>`<line class="chart-grid" x1="${left}" x2="${width-right}" y1="${top+f*(height-top-bottom)}" y2="${top+f*(height-top-bottom)}"/><text class="chart-label" x="${left-8}" y="${top+f*(height-top-bottom)+4}" text-anchor="end">${number(max-f*(max-min),2)}</text>`).join("");
  return `<svg class="observation-chart ${mini?"mini":""}" viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(label)}" data-observations="${all.length}">${grid}${clean.map((l,i)=>`<polyline fill="none" stroke="${["#166d5e","#ad7756"][i%2]}" stroke-width="${mini?2:2.2}" vector-effect="non-scaling-stroke" points="${l.points.map(p=>`${x(p).toFixed(2)},${y(p).toFixed(2)}`).join(" ")}"><title>${esc(l.label)} · 원천 관측 ${l.points.length}개</title></polyline>${l.points.length===1?`<circle cx="${x(l.points[0])}" cy="${y(l.points[0])}" r="3"/>`:""}`).join("")}${mini?"":`<text class="chart-label" x="${left}" y="${height-7}">${esc(all.reduce((a,b)=>a.date<b.date?a:b).date)}</text><text class="chart-label" x="${width-right}" y="${height-7}" text-anchor="end">${esc(all.reduce((a,b)=>a.date>b.date?a:b).date)}</text>`}</svg>`;
}
function unit(x) {
  return x.unit || x.currency || (x.symbol === "KRW=X" ? "KRW/USD" : x.symbol?.startsWith("^") ? "지수 수준" : "원천 수준 · 단위 미기록");
}
function marketMarkup(site, market) {
  if (!site) return '<p class="empty">시장 원천을 불러오지 못했습니다. 현재 지표를 대체하지 않습니다.</p>';
  if (sourceMode(site)!=="live") return '<p class="empty">합성·시드·미검증 시장 자료는 실제 관측값으로 표시하지 않습니다.</p>';
  const rows=(site.indices || []).filter(x=>x.region===market || ["FX","CMDTY","CRYPTO"].includes(x.region));
  if (!rows.length) return '<p class="empty">이 시장의 지수·자산 관측이 미보고입니다.</p>';
  return `<div class="context-grid">${rows.map(x=>`<button type="button" class="asset-card" data-context-kind="index" data-context-id="${esc(x.symbol)}"><div class="asset-head"><b>${esc(x.name || x.symbol)}</b><small>${esc(x.symbol)}</small></div><div class="asset-quote">${number(x.last,x.digits ?? 2)}<small>${esc(unit(x))}</small></div><div class="asset-change">1일 ${signed(x.chg1dPct,2,"%")} · 3M 관측</div>${trendSvg([{label:x.name,points:rangePoints(x.history,"3M")}],x.name+" 원천 관측",true)}<div class="source-caption">${esc(x.asOf || "기준일 미기록")} · ${esc(statusText(x.freshnessStatus))}<br>${esc(x.source || "원천 미기록")}</div><span class="open-detail">1M · 3M · 6M · 1Y 상세 →</span></button>`).join("")}</div><p class="chart-note">표시는 원천의 마지막 관측값입니다. 지연/누락된 현재 가격을 앞선 가격으로 채우지 않습니다. FX·금·가상자산은 시장 공통 참고 자산입니다.</p>`;
}
function macroIndicators(site) {
  const axes=site?.macroRegime?.axes || {};
  return Object.entries(axes).flatMap(([key,a])=>(a.indicators || []).map(i=>({...i,axisName:a.ko || key})));
}
function macroMarkup(site, market) {
  if (!site) return '<p class="empty">거시 원천을 확인할 수 없습니다.</p>';
  if (sourceMode(site)!=="live") return '<p class="empty">합성·시드·미검증 거시 시계열은 실제 관측값으로 표시하지 않습니다.</p>';
  const regime=site.macroRegime || {}, budget=regime.riskBudget?.equityRangePct;
  const groups=Object.entries(regime.axes || {});
  return `<div class="regime-card"><div><span class="pill">시장 연구 맥락</span><h3>${esc(regime.regime || "국면 미보고")}</h3><p>신뢰도 ${pct(finite(regime.confidence)?regime.confidence*100:null)} · 위험자산 예산 ${Array.isArray(budget)?budget.map(v=>pct(v,0)).join(" — "):"미보고"}</p></div><p>거시 국면은 검증된 종목 선택 알파가 아닙니다. 최초 발표 시점과 이후 개정 자료의 구분에 한계가 남습니다.</p></div>${groups.map(([key,a])=>`<details class="macro-group" ${key==="growth" || key==="inflation"?"open":""}><summary>${esc(a.ko || key)} · ${esc(a.directionKo || a.direction || "관측 맥락")}</summary><div class="context-grid macro-grid">${(a.indicators || []).map(i=>`<button type="button" class="indicator-card" data-context-kind="macro" data-context-id="${esc(i.name)}"><div class="asset-head"><b>${esc(i.displayNameKo || i.name)}</b><span class="pill ${i.stale?"warn":""}">${i.stale?"자료 지연":"원천 관측"}</span></div><div class="asset-quote">${fmt(i.transformedValue,2)}<small>${esc(i.valueUnit || "단위 미기록")}</small></div><p>${esc(i.transformationKo || i.transformation || "변환 미기록")}</p>${trendSvg([{label:i.historyLabelKo || i.name,points:rangePoints(i.history,"3M")}],i.name+" 거시 관측",true)}<div class="source-caption">관측 ${esc(i.observationDate || "미기록")} · 발표시차 ${finite(i.releaseLagBdays)?i.releaseLagBdays:"미기록"}영업일<br>${esc(i.contextOnly?"판정 보조 · 점수 미반영":i.signalSummaryKo || "")}</div><span class="open-detail">1Y · 3Y · 5Y · 10Y 상세 →</span></button>`).join("") || '<p class="empty">지표 미보고</p>'}</div></details>`).join("")}<details class="macro-raw"><summary>${market} 원지표 값과 출처</summary><div class="raw-indicators">${(site.macro?.[market]?.indicators || []).map(r=>`<div><b>${esc(r[0])}</b><span>${esc(r[1])}</span><small>${esc(r[2])}</small></div>`).join("") || "원지표 미보고"}</div></details><p class="chart-note">세부 차트는 원천에 제공된 변환 시계열을 표시합니다. 빈 시계열은 현재값 카드로만 남기며, 관측 빈도는 원천에 기록된 경우에만 표기합니다.</p>`;
}
function chartDetail(x, kind, range) {
  const macro=kind==="macro", points=rangePoints(x.history,range,macro), trend=rangePoints(x.trendHistory,range,macro);
  const ranges=macro?["1Y","3Y","5Y","10Y"]:["1M","3M","6M","1Y"];
  return `<p class="eyebrow">${macro?"MACRO OBSERVATION":"MARKET OBSERVATION"} · ${esc(x.name || x.symbol)}</p><h2 id="contextDialogTitle">${esc(x.displayNameKo || x.name || x.symbol)} · ${range}</h2><p>${macro?esc(x.transformationKo || x.transformation || "변환 미기록"):esc(unit(x))} · 기준 ${esc(macro?x.observationDate:x.asOf)}</p><div class="range-controls" role="group" aria-label="차트 표시 기간">${ranges.map(r=>`<button type="button" data-context-range="${r}" aria-pressed="${r===range}">${r}</button>`).join("")}</div><div class="detail-chart">${trendSvg([{label:x.historyLabelKo || x.name,points},...(trend.length?[{label:x.trendLabelKo || "원천 추세",points:trend}]:[])],(x.displayNameKo || x.name)+" "+range)}</div><p class="chart-note">실제 제공 구간 ${esc(points[0]?.date || "미보고")} — ${esc(points.at(-1)?.date || "미보고")} · 원천 관측 ${points.length}개. 요청 기간보다 원천이 짧으면 가용 관측만 표시합니다.</p>${macro?`<p>${esc(x.guide?.meaningKo || "")}</p><p>${esc(x.guide?.readKo || x.signalSummaryKo || "")}</p><p class="notice">${esc(x.guide?.cautionKo || "개정된 과거 시계열은 최초 발표 빈티지와 다를 수 있습니다.")}</p><dl class="method-grid"><div><dt>단위·변환</dt><dd>${esc(x.valueUnit || "미기록")} · ${esc(x.transformation || "미기록")}</dd></div><div><dt>관측 빈도</dt><dd>${esc(x.frequency || "원천 미기록 · 제공 날짜를 그대로 표시")}</dd></div><div><dt>발표시차</dt><dd>${finite(x.releaseLagBdays)?x.releaseLagBdays:"미보고"}영업일</dd></div></dl>`:`<p>1일 변화 ${signed(x.chg1dPct,2,"%")} · ${esc(statusText(x.freshnessStatus))} · 영업일 지연 ${esc(x.freshnessBdays ?? "미기록")}</p>`}<p>${safeSourceLink(macro?x.source:x.sourceUrl,"원자료",["fred.stlouisfed.org","ecos.bok.or.kr","www.bok.or.kr","finance.yahoo.com","stooq.com"])}${!macro?` · ${esc(x.source || "원천 미기록")}`:""}</p><details><summary>표시된 실제 관측값</summary><div class="table-scroll" tabindex="0" role="region" aria-label="시계열 관측 표"><table><thead><tr><th>관측일</th><th>${esc(macro?x.valueUnit || "원천 단위":unit(x))}</th></tr></thead><tbody>${points.map(p=>`<tr><th>${esc(p.date)}</th><td>${number(p.value,4)}</td></tr>`).join("")}</tbody></table></div></details>`;
}
function institutionalMarkup(block) {
  const managers=block?.managers || [];
  if (!managers.length) return '<p class="empty">기관별 공식 공시 자료가 미보고입니다. 기관 보유를 추정하지 않습니다.</p>';
  const expected=block.expectedReportDate;
  const refresh=block.refreshStatus;
  return `${refresh==="NO_LIVE_DATA" || refresh==="PARTIAL"?`<p class="notice">SEC 원문 갱신 ${refresh==="NO_LIVE_DATA"?"실패":"일부 실패"} · 마지막 확인된 공식 자료만 표시합니다.</p>`:""}<p class="source-caption">표시 가능한 기관 ${managers.filter(m=>["AVAILABLE","CACHED_OFFICIAL"].includes(m.status)).length}/${managers.length} · 수집 시도 ${esc(block.fetchedAt || "미기록")}${expected?` · 갱신 대상 분기 ${esc(expected)} · 이전 분기/미공시 ${esc(block.overdueOrMissingCount)}개`:""}</p><div class="manager-grid">${managers.map(m=>{const available=["AVAILABLE","CACHED_OFFICIAL"].includes(m.status);return `<article class="manager-card"><div class="asset-head"><b>${esc(m.name)}</b><span class="pill ${m.status==="CACHED_OFFICIAL" || !available?"warn":""}">${esc(statusText(m.status))}</span></div><small>${esc(m.managerKo)}</small><p>공시 기준 ${esc(m.reportDate || "미보고")}<br>실제 제출 ${esc(m.filingDate || "미보고")}</p>${expected && (!m.reportDate || m.reportDate<expected)?'<p class="notice">갱신 대상 분기 미확인 · 미제출 또는 수집 지연</p>':""}${available?`<dl class="mini-metrics"><div><dt>보고대상 13F 평가액</dt><dd>USD ${number(m.totalValueUsd)}</dd></div><div><dt>공시 포지션 수</dt><dd>${number(m.positionCount)}</dd></div></dl><div class="manager-top">${(m.topHoldings || []).slice(0,3).map(h=>`<p>${esc(h.issuer)} <b>${pct(h.portfolioWeightPct,2)}</b></p>`).join("")}</div><button class="detail-button" type="button" data-context-kind="manager" data-context-id="${esc(m.id)}">보유·주식 수 변화 상세 →</button>`:`<p>${esc(m.noteKo || "공식 원문과 검증된 캐시를 확인할 수 없습니다.")}</p>`}<p class="source-caption">${m.status==="CACHED_OFFICIAL"?"저장된 공식 공시 · 수집 ":"원문 수집 "}${esc(m.cacheFetchedAt || m.retrievedAt || "원천 미기록")}</p><details><summary>공시 검증 상태</summary><p>${esc(m.status)} · SEC CIK ${esc(m.cik || "미기록")}</p></details></article>`;}).join("")}</div>`;
}
function managerDetail(m) {
  const changes=m.changes || {};
  return `<p class="eyebrow">SEC FORM 13F · ${esc(m.status)}</p><h2 id="contextDialogTitle">${esc(m.name)} 공시 보유</h2><p>SEC CIK ${esc(m.cik)} · 분기말 ${esc(m.reportDate)} · 실제 제출 ${esc(m.filingDate)}<br>${m.status==="CACHED_OFFICIAL"?"공식 캐시 수집":"원문 수집"} ${esc(m.cacheFetchedAt || m.retrievedAt || "미기록")}</p><p class="notice">지연 분기 공시이며 오늘의 보유내역이 아닙니다. 공시 평가액 증가는 매수 증거가 아니며, 주식 수 변화에도 실제 거래일은 알려져 있지 않습니다. 현금·숏·비보고 자산은 제외됩니다.</p><p>보고대상 총 평가액 USD ${number(m.totalValueUsd)} · ${number(m.positionCount)}포지션 · 표시는 저장된 상위 ${(m.topHoldings || []).length}개입니다.</p><div class="disclosed-holdings">${(m.topHoldings || []).map(h=>`<div class="holding"><span>${esc(h.issuer)}<small>${esc(h.titleClass)} · CUSIP ${esc(h.cusip)} · ${number(h.shares)} ${esc(h.shareType || "SH")}</small></span><div><b>${pct(h.portfolioWeightPct,2)}</b><small>USD ${number(h.valueUsd)}</small></div></div>`).join("")}</div><h3 class="macro-heading">직전 분기 ${esc(m.previousReportDate || "미기록")} 대비 주식 수 변화</h3>${Object.entries({new:"새로 공시된 보유",increased:"주식 수 증가",decreased:"주식 수 감소",exited:"보고 목록에서 제외"}).map(([key,label])=>`<details class="change-group"><summary>${label} · ${(changes[key] || []).length}건</summary>${(changes[key] || []).map(c=>`<div class="holding"><span>${esc(c.issuer)}<small>이전 ${number(c.previousShares)} → 현재 ${number(c.currentShares)}주</small></span><b>${signed(c.shareChangePct,1,"%")}</b></div>`).join("") || '<p>비교 가능한 공시 변화 미보고</p>'}</details>`).join("")}<p>${safeSourceLink(m.filingUrl,"원본 SEC filing",["www.sec.gov","sec.gov"])}</p>`;
}
function npsMarkup(nps) {
  if (!nps || !["AVAILABLE","CACHED_OFFICIAL"].includes(nps.status)) return '<p class="empty">국민연금 전체 기금 자산배분은 미보고입니다. NPS 13F로 대신하지 않습니다.</p>';
  return `<article class="nps-card"><div class="asset-head"><h3>국민연금 전체 기금 자산배분</h3><span class="pill ${nps.status==="CACHED_OFFICIAL"?"warn":""}">${esc(statusText(nps.status))}</span></div><p>${esc(nps.scopeKo)} · 기준 ${esc(nps.asOfLabelKo || nps.asOf)}<br>총 기금 ${number(nps.totalFundTrillionKrw,1)}조 원 · ${nps.provisional?"잠정치":"원천 공시값"}</p><div class="nps-allocations">${(nps.allocations || []).map(a=>`<div class="nps-allocation"><span>${esc(a.labelKo)}<small>${number(a.valueTrillionKrw,1)}조 원</small></span><div class="nps-track"><i style="width:${finite(a.weightPct)?Math.max(0,Math.min(100,a.weightPct)):0}%"></i></div><b>${pct(a.weightPct,1)}</b></div>`).join("")}</div><p class="notice">NPS의 미국 13F 보고대상 증권과 전체 연금 기금의 자산배분은 범위·기준일이 다릅니다. 원천의 반올림 비중을 재정규화하지 않습니다.</p><p class="source-caption">수집 ${esc(nps.retrievedAt || "미기록")} · ${nps.status==="CACHED_OFFICIAL"?"저장된 공식 공시":"공식 수집 자료"}</p><p>${safeSourceLink(nps.sourceUrl,"국민연금 공식 원문",["fund.nps.or.kr","www.nps.or.kr"])}</p><details><summary>공시 검증 상태</summary><p>${esc(nps.status)} · ${esc(nps.sourceMode || "미기록")}</p></details></article>`;
}
async function loadResearchPublication(commit) {
  // A new namespace can legitimately be absent before the first ledger run.
  // Inspect metadata first, avoiding three predictable missing-file requests.
  const tree=JSON.parse(decode(await getBytes(`https://api.github.com/repos/jaehojung1879-netizen/Investment/git/trees/${commit}?recursive=1`)));
  if (tree.truncated || !Array.isArray(tree.tree)) throw new Error("공개 저장소 조회가 불완전합니다.");
  const present = n => tree.tree.some(x=>x.type==="blob" && x.path===CHAMPION_PATH+n);
  if (!["latest.json","publication-status.json","receipts.jsonl"].every(present)) {
    if (present("publication-status.json")) {
      const publication=JSON.parse(decode(await getBytes(RAW(commit,CHAMPION_PATH+"publication-status.json"))));
      if (publication.status === "REFUSED") return {commit,publication,latest:null,receipts:[]};
    }
    const error=new Error("투자 판단 미등록: C1/C2 공개 기록이 없습니다.");
    error.code=["latest.json","publication-status.json","receipts.jsonl"].some(present) ? "INCOMPLETE_PUBLICATION" : "NOT_PUBLISHED"; throw error;
  }
  const files=await Promise.all(["latest.json","publication-status.json","receipts.jsonl"].map(n=>getBytes(RAW(commit,CHAMPION_PATH+n))));
  return {commit,latest:JSON.parse(decode(files[0])),publication:JSON.parse(decode(files[1])),receipts:await parseChampionReceipts(decode(files[2]))};
}

// Quantitative candidates (approximate list) and the forward paper ledger.
// The payload is written by research/top5_free_data_ops_v1/ops/site_payload.py;
// nothing is scored or valued here. First readable source wins.
const QUANT_PATH = "ledger/research-strategies/top5-free-data-v1/site/";
const QUANT_REFS = ["signal-history"];
const QUANT_FORBIDDEN = /^(weight|targetPrice|order|recommendation|positionSize|buyPrice|sellPrice)$/;
const QUANT_REASON = {
  NOT_STARTED: "시작 전", RECEIPT_MISSING: "월 기록 누락", BLOCKED_RECEIPT: "자료 부족으로 막힌 달 포함",
  SESSION_MISSING: "거래일 가격 누락", INVALID_PRICE: "가격 이상·결측", SEE_PHASES: "일부 시작월 미확정",
  CANDIDATE_AWAITING_USER_APPROVAL: "후보 상태 · 확정 승인 전",
};
async function parseQuant(latestBytes, statusBytes, ref) {
  const status = JSON.parse(decode(statusBytes)), p = JSON.parse(decode(latestBytes));
  if ((await sha256(latestBytes)) !== status.latestSha256) throw new Error("정량 후보 자료 해시 불일치");
  const bad = (o) => o && typeof o === "object" && Object.entries(o).some(([k, v]) => (!Array.isArray(o) && QUANT_FORBIDDEN.test(k)) || bad(v));
  const c = p.candidates;
  if (p.schema !== "top5-site-2" || p.approximate !== true || !day(p.asOf) || !Array.isArray(c) || bad(p)
    || (p.status === "APPROXIMATE" ? c.length !== 20 || c.some((x, i) => x.rank !== i + 1 || !finite(x.score)) || new Set(c.map((x) => x.ticker)).size !== 20 : c.length)
    || (p.extensions || []).some((e) => e.affectsScore !== false)) throw new Error("정량 후보 자료 형식 오류");
  return { ref, payload: p, status };
}
async function loadQuant() {
  let failure = null;
  for (const ref of QUANT_REFS) {
    let files;
    try { files = await Promise.all(["latest.json", "publication-status.json"].map((n) => getBytes(RAW(ref, QUANT_PATH + n)))); }
    catch (error) { failure = error; continue; }
    return parseQuant(files[0], files[1], ref); // a published but broken payload is an error, never skipped
  }
  const error = new Error(failure?.message || "정량 후보 자료 없음");
  error.code = /HTTP 404/.test(error.message) ? "NOT_PUBLISHED" : "FETCH_FAILED"; throw error;
}
function quantCandidate(x) {
  const sig = (s) => `${esc(s.label)} <b class="${s.points > 0 ? "positive" : "negative"}">${signed(s.points, 1, "점")}</b>`;
  const top = x.warnings.some((w) => w.level === "HIGH") ? "warn" : "", f = x.filings, ev = x.eventsAfterScore || [];
  return `<details class="quant-row" data-quant-rank="${x.rank}"><summary><span class="quant-rank">${x.rank}</span><span class="quant-name"><b>${esc(x.ticker)}</b><small>${esc(x.name)}</small></span><span class="quant-score">${fmt(x.score, 1)}<small>점</small></span><span class="quant-why">${x.strengths.slice(0, 2).map(sig).join(" · ") || "강점 신호 없음"}</span><span class="pill ${top}">${top ? "확인 필요" : `점검 ${x.dataConfidence.passed}/${x.dataConfidence.total}`}</span></summary>
    <div class="quant-body">${x.warnings.length ? `<ul class="quant-warnings">${x.warnings.map((w) => `<li data-level="${esc(w.level)}">${esc(w.text)}</li>`).join("")}</ul>` : ""}
    <p><b>점수 구성</b> 50점에서 신호별 점수를 더한 값입니다(신호 ${x.signals}/13개).<br>${x.allSignals.map(sig).join(" · ")}</p>
    ${x.missingSignals.length ? `<p><b>계산하지 못한 신호</b> ${x.missingSignals.map(esc).join(", ")}</p>` : ""}
    <p><b>사용한 재무자료</b> 연간 ${esc(f.fiscalYearEnd || "없음")} (공시 ${esc(f.annualFiled || "없음")})${f.quarterFiled ? ` · 분기 ${esc(f.quarterEnd)} (공시 ${esc(f.quarterFiled)})` : " · 분기 자료 없음"}<br><b>가격</b> ${esc(x.price.date)} 종가 $${fmt(x.price.close, 2)} · 시가총액 ${number(x.marketCapBn, 1)}십억 달러 · 업종 ${esc(x.industry || "미확인")}</p>
    <p><b>점수 이후 공시</b> ${ev.length ? "" : "확인된 공시 없음"}</p>${ev.length ? `<ul>${ev.slice(0, 6).map((e) => `<li>${esc(e.filed)} · ${safeSourceLink(e.url, `${e.label} (${e.form})`, ["www.sec.gov"])}</li>`).join("")}${ev.length > 6 ? `<li>외 ${ev.length - 6}건</li>` : ""}</ul>` : ""}</div></details>`;
}
function quantPaperMarkup(p) {
  const books = p.paper.evaluation?.books, names = p.paper.bookNames;
  const value = (b) => {
    if (!b) return ["—", "—", "첫 월말 기록 전"];
    if (b.phases) return [b.averageReturnPct === null ? "—" : signed(b.averageReturnPct, 2, "%"), Object.values(b.phases).filter((x) => finite(x.maxDrawdownPct)).map((x) => pct(x.maxDrawdownPct)).join(" / ") || "—", b.incomplete ? QUANT_REASON[Object.values(b.phases).find((x) => x.incomplete)?.incomplete] || QUANT_REASON[b.incomplete] || b.incomplete : `시작월 ${b.startedPhases}개 평균`];
    return b.incomplete ? ["—", "—", QUANT_REASON[b.incomplete] || b.incomplete] : [signed(b.returnPct, 2, "%"), pct(b.maxDrawdownPct), `${b.start}~${b.end}`];
  };
  return `<div class="evidence-box"><h3>모의투자 기록과 시장 ETF</h3><p>${p.paper.monthlyReceipts ? `월말 기록 ${p.paper.monthlyReceipts}건 · 첫 기록 ${esc(p.paper.firstReceipt)}` : "아직 월말 기록이 없습니다. 지난 날짜로 소급해 채우지 않습니다."} 비용 차감 후 누적수익률이며, 가격이나 기록이 하나라도 빠지면 수치 대신 사유를 표시합니다.</p><div class="table-scroll" tabindex="0" role="region" aria-label="모의투자 장부별 성과"><table class="quant-table"><thead><tr><th>장부</th><th>누적수익률</th><th>최대낙폭</th><th>상태</th></tr></thead><tbody>${Object.entries(names).map(([k, n]) => { const v = value(k === "AI_EDGE_01_TOP5" && p.paper.aiEdge01 !== "APPROVED" ? { incomplete: "CANDIDATE_AWAITING_USER_APPROVAL" } : books?.[k]); return `<tr data-book="${esc(k)}"><td>${esc(n)}</td><td>${esc(v[0])}</td><td>${esc(v[1])}</td><td>${esc(v[2])}</td></tr>`; }).join("")}</tbody></table></div></div>`;
}
function quantMarkup(bundle, failure, market, now = Date.now()) {
  if (market !== "US") return '<div class="empty"><p>미국 종목만 다루는 연구입니다. 위에서 US를 선택하면 표시합니다.</p></div>';
  if (failure) return `<div class="empty"><p>${failure.code === "NOT_PUBLISHED" ? "아직 게시된 정량 후보 자료가 없습니다." : failure.code === "FETCH_FAILED" ? "정량 후보 자료를 불러오지 못했습니다. 잠시 뒤 다시 확인해 주세요." : "정량 후보 자료의 무결성을 확인하지 못해 표시하지 않습니다."}</p></div>`;
  if (!bundle) return '<p class="loading">정량 후보 자료를 확인하고 있습니다.</p>';
  const p = bundle.payload, old = (now - Date.parse(`${p.asOf}T00:00:00Z`)) / 864e5, r = p.reproduction, c = p.companyBasisLists, diff = c ? c.top5.filter((t) => !p.candidates.slice(0, 5).some((x) => x.ticker === t)) : [];
  const head = `<p class="notice"><b>${esc(p.label)}</b><br>원본 유료 자료의 명단과 완전히 같지 않습니다. 과거 ${r.months}개 월에서 Top 5는 평균 ${r.top5AverageMatch}개, Top 20은 ${r.top20AverageMatch}개가 겹쳤습니다.</p>
    <p class="watch-note">기준일 ${esc(p.asOf)} · ${p.recordState === "RECORDED" ? "전향 원장에 기록된 명단" : "원장에 기록되지 않은 미리보기"} · 신호 8개 이상 확보 ${number(p.coverage.eightSignals)}/${number(p.coverage.universe)}종목 · 공시 확인 ${esc(p.eventsCheckedAt || "미확인")}</p>${old > 45 ? '<p class="notice">기준일이 45일을 넘었습니다. 현재 명단이 아니라 과거 관측입니다.</p>' : ""}`;
  if (p.status !== "APPROXIMATE") return `${head}<div class="empty"><p>재무자료 확보율이 기준(90%)에 못 미쳐 이번 명단을 만들지 않았습니다.</p></div>${quantPaperMarkup(p)}`;
  const group = (a, b, t) => `<h3 class="quant-group">${t}</h3>${p.candidates.slice(a, b).map(quantCandidate).join("")}`, d = p.changes;
  const basis = c ? `<div class="evidence-box"><h3>시가총액 기준에 따른 차이</h3><p>${diff.length ? `회사 전체 주식 수로 시가총액을 다시 계산하면 Top 5에 <b>${diff.map(esc).join(", ")}</b>이(가) 들어오고 <b>${p.candidates.slice(0, 5).filter((x) => !c.top5.includes(x.ticker)).map((x) => esc(x.ticker)).join(", ")}</b>이(가) 빠집니다.` : "회사 전체 주식 수로 다시 계산해도 Top 5 구성은 같습니다."} 규칙을 바꾸지 않기 위해 원전 방식 명단을 기본으로 두고 두 결과를 함께 기록합니다.</p><p>회사 전체 기준 Top 5: ${c.top5.map(esc).join(", ")}</p></div>` : "";
  const change = d ? `<div class="evidence-box"><h3>이전 명단 대비 변화</h3><p>비교 대상: ${d.against.kind === "PREVIOUS_RECEIPT" ? `${esc(d.against.signalMonth)} 월말 기록` : "교정 전 정량 근사 명단"}</p>${["top5", "top10", "top20"].filter((k) => d[k]).map((k) => `<p><b>${k.replace("top", "Top ")}</b> 들어옴 ${d[k].added.map(esc).join(", ") || "없음"} / 빠짐 ${d[k].removed.map(esc).join(", ") || "없음"}</p>`).join("")}</div>` : "";
  const ext = `<div class="evidence-box"><h3>추가 연구 연결</h3>${p.extensions.map((e) => `<p><b>${esc(e.title)}</b> · ${e.status === "NOT_CONNECTED" ? "아직 연결되지 않음" : esc(e.status)} · 점수에 반영하지 않음</p>${(e.items || []).slice(0, 20).map((i) => `<p>${esc(i.ticker || "")} ${esc(i.text || "")}</p>`).join("")}`).join("")}</div>`;
  return `${head}${group(0, 5, "Top 5")}${group(5, 10, "6~10위")}${group(10, 20, "11~20위")}<div class="evidence-grid quant-extra">${basis}${change}${quantPaperMarkup(p)}${ext}</div><p class="source-caption">${link(QUANT_PATH + "latest.json", "자료 원문", bundle.ref)} · ${link(QUANT_PATH.replace("site/", "ledger.jsonl"), "모의투자 원장", bundle.ref)}</p>`;
}

// ---------------------------------------------------------------------------
// Quarterly paper plan (quarterly-paper-v1). A separate model and a separate
// validator: the top5-site-2 parser above keeps refusing weights, and nothing
// here reaches the weekly production decisions. The rule is the contract's:
// five issuers at 14%, five at 6%, the same issuer in both added to 20%.
// Written by research/quarterly_paper_v1 as three files: the current page, the
// receipt chain, and the status file that carries both hashes.
// ---------------------------------------------------------------------------
const PLAN_PATH = "ledger/research-strategies/quarterly-paper-v1/site/";
const PLAN_RULE = "cap70-e30-ops-v1", PLAN_CAP = "SP500-ISSUER-CAP-ops-v1";
const PLAN_STATES = ["WAITING", "PREVIEW", "RECORDED", "STALE", "BLOCKED", "MISSED"];
const PLAN_FIELDS = ["schema", "mode", "state", "quarter", "asOf", "cutoffAt", "generatedAt", "publishedAt", "nextReview", "executionSession", "previousQuarter", "ruleVersion", "capUniverse", "basis", "approximate", "sourceRefs", "warnings", "positions", "changes"];
const POSITION_FIELDS = ["issuerId", "securityId", "label", "capRank", "eRank", "capBps", "eBps", "targetBps", "signals", "score", "filingDate", "reason", "sourceRefs"];
const CHANGE_FIELDS = ["issuerId", "beforeBps", "afterBps", "deltaBps", "action", "reason"];
const STATUS_FIELDS = ["schema", "status", "synthetic", "latestSha256", "historySha256", "records", "lastDigest", "lastSuccess", "lastAttempt", "previousSnapshot", "publishedAt", "siteVerifiedAt"];
const PLAN_REASON = { CAP: "시총 상위 5개사", E: "재무점수 상위 5개사", BOTH: "두 묶음에 모두 해당" };
const PLAN_WARNING = {
  NO_RECEIPT: "월말 재무점수 기록을 기다리는 중", WINDOW_CLOSED: "기록 시한이 지남", FIRST_RECORD: "첫 기록", PREVIOUS_MISSING: "직전 분기 기록 없음",
  CAP_NOT_READY: "분기말 시총 자료 없음", CAP_UNVERIFIED: "시총이 SEC 신고 주식 수와 아직 대조되지 않음", CAP_TIME: "시총 기록 시각 오류", CAP_RANK: "시총 순위 오류",
  CAP_CONFLICT: "시총과 신고 주식 수가 5% 넘게 다름", CAP_FILING: "주식 수 신고가 오래됨", CAP_HISTORY: "시총 기록이 바뀜", STALE_MONTH: "재무점수 기록이 지난달 것",
  CLASS_AMBIGUOUS: "두 묶음의 주식 종류가 다름", FILING_TIME_UNPROVEN: "공시 시각을 확인하지 못함", MONTHLY_STATUS: "월말 기록 상태 불일치", SOURCE_MISSING: "월말 기록 파일 누락",
};
const PLAN_FORBIDDEN = /^(order|orders|recommendation|targetPrice|buyPrice|sellPrice|positionSize|shares|quantity|accountValue|notional|broker|account)$/i;
const PLAN_ERROR = {
  HASH: "게시된 해시와 파일이 다릅니다", SCHEMA: "약속한 형식이 아닙니다", DATE: "날짜 순서가 맞지 않거나 미래 시점이 있습니다",
  WEIGHT: "비중 합계나 묶음 구성이 규칙과 다릅니다", ISSUER: "같은 기업이나 증권이 중복됐습니다", CHANGE: "직전 목표와 변경 내역이 맞지 않습니다",
  TEXT: "허용하지 않은 문자나 링크가 들어 있습니다", FORBIDDEN: "주문·계좌 항목이 들어 있습니다", CURRENCY: "통화나 단위가 USD·bp가 아닙니다",
};
const planFail = (code, detail) => { throw Object.assign(new Error(`${PLAN_ERROR[code]}${detail ? ` (${detail})` : ""}`), { code }); };
const isoDate = (t) => new Date(t).toISOString().slice(0, 10);
const addDays = (date, n) => isoDate(time(`${date}T00:00:00Z`) + n * 864e5);
const quarterParts = (q) => { const m = /^(\d{4})Q([1-4])$/.exec(q || ""); return m ? [Number(m[1]), Number(m[2])] : null; };
const quarterLabel = (q) => { const p = quarterParts(q); return p ? `${p[0]}년 ${p[1]}분기` : "분기 미기록"; };
const previousQuarterOf = (q) => { const [y, n] = quarterParts(q); return n === 1 ? `${y - 1}Q4` : `${y}Q${n - 1}`; };
const nextQuarterOf = (q) => { const [y, n] = quarterParts(q); return n === 4 ? `${y + 1}Q1` : `${y}Q${n + 1}`; };
const quarterOf = (date) => `${date.slice(0, 4)}Q${Math.ceil(Number(date.slice(5, 7)) / 3)}`;
function goodFriday(year) {
  const a = year % 19, b = Math.floor(year / 100), c = year % 100, d = Math.floor(b / 4), e = b % 4;
  const g = Math.floor((8 * b + 13) / 25), h = (19 * a + b - d - g + 15) % 30, i = Math.floor(c / 4), k = c % 4;
  const l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451);
  const n = h + l - 7 * m + 114;
  return isoDate(Date.UTC(year, Math.floor(n / 31) - 1, (n % 31) + 1) - 2 * 864e5);
}
// Last regular NYSE session of a quarter. Good Friday is the only exchange
// holiday that can fall on the last weekday of March, June, September or December.
function quarterSession(q) {
  const [y, n] = quarterParts(q);
  let date = isoDate(Date.UTC(y, n * 3, 0));
  while ([0, 6].includes(new Date(`${date}T00:00:00Z`).getUTCDay()) || date === goodFriday(y)) date = addDays(date, -1);
  return date;
}
// 16:00 New York time as an instant, from the platform's own time-zone data.
function sessionClose(date) {
  const hour = Number(new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour: "numeric", hourCycle: "h23" }).format(new Date(`${date}T20:00:00Z`)));
  return time(`${date}T00:00:00Z`) + (20 + 16 - hour) * 36e5;
}
const kstText = (t) => { if (!finite(t)) return "미기록"; const s = new Date(t + 9 * 36e5).toISOString(); return `${Number(s.slice(5, 7))}월 ${Number(s.slice(8, 10))}일 ${s.slice(11, 16)}`; };
const dateText = (d) => day(d) ? `${Number(d.slice(5, 7))}월 ${Number(d.slice(8, 10))}일` : "날짜 미기록";
const bps = (v) => finite(v) ? `${Number((v / 100).toFixed(2))}%` : "—";
const bpsChange = (v) => !finite(v) ? "—" : v === 0 ? "0" : `${v > 0 ? "+" : "−"}${Number((Math.abs(v) / 100).toFixed(2))}%p`;

const planKeys = (o, fields, where) => {
  if (!o || typeof o !== "object" || Array.isArray(o)) planFail("SCHEMA", where);
  for (const k of Object.keys(o)) if (PLAN_FORBIDDEN.test(k)) planFail("FORBIDDEN", k); else if (!fields.includes(k)) planFail("SCHEMA", `모르는 항목 ${k}`);
  for (const k of fields) if (!(k in o)) planFail("SCHEMA", `${where} ${k} 누락`);
};
const isSha = (v) => /^[0-9a-f]{64}$/.test(v || "");
const exact = (list, fn) => list.length === new Set(list.map(fn)).size;
function planRefs(record) {
  const [cap, e] = record.sourceRefs;
  if (record.sourceRefs.length !== 2 || cap?.id !== "CAP" || e?.id !== "E") planFail("SCHEMA", "근거 원장");
  planKeys(cap, ["id", "asOf", "ruleVersion", "sha256", "supportSha256"], "시총 근거");
  planKeys(e, ["id", "asOf", "ruleVersion", "sha256", "commit", "ledgerSha256", "latestSha256", "statusSha256", "codeSha256"], "재무점수 근거");
  if (cap.ruleVersion !== PLAN_CAP || typeof e.ruleVersion !== "string" || !/^[0-9a-f]{40}$/.test(e.commit)
    || ![cap.sha256, cap.supportSha256, e.sha256, e.ledgerSha256, e.latestSha256, e.statusSha256, e.codeSha256].every(isSha)) planFail("SCHEMA", "근거 해시");
  if (cap.asOf !== record.asOf || e.asOf !== record.asOf) planFail("DATE", "근거 기준일");
}
function planPositions(record) {
  const rows = record.positions;
  if (rows.length < 5 || rows.length > 10) planFail("WEIGHT", `기업 ${rows.length}개`);
  for (const p of rows) {
    planKeys(p, POSITION_FIELDS, "기업");
    if (!/^CIK\d{10}$/.test(p.issuerId) || !/^[A-Z][A-Z0-9.-]{0,14}$/.test(p.label)) planFail("TEXT", "기업 식별");
    if (p.securityId !== `US-${p.issuerId.slice(3)}-${p.label}`) planFail("ISSUER", p.label);
    for (const [rank, weight, full] of [[p.capRank, p.capBps, 1400], [p.eRank, p.eBps, 600]]) if (rank === null ? weight !== 0 : ![1, 2, 3, 4, 5].includes(rank) || weight !== full) planFail("WEIGHT", p.label);
    if (p.targetBps !== p.capBps + p.eBps || !p.targetBps) planFail("WEIGHT", p.label);
    if (p.reason !== (p.capRank && p.eRank ? "BOTH" : p.capRank ? "CAP" : "E") || JSON.stringify(p.sourceRefs) !== JSON.stringify([...(p.capRank ? ["CAP"] : []), ...(p.eRank ? ["E"] : [])])) planFail("SCHEMA", `${p.label} 이유`);
    if (p.eRank) {
      if (!finite(p.score) || !Number.isInteger(p.signals) || p.signals < 8 || p.signals > 13) planFail("SCHEMA", `${p.label} 점수`);
      if (!day(p.filingDate) || p.filingDate >= record.asOf) planFail("DATE", `${p.label} 공시일`);
    } else if (p.score !== null || p.signals !== null || p.filingDate !== null) planFail("SCHEMA", `${p.label} 점수`);
  }
  if (!exact(rows, (p) => p.issuerId) || !exact(rows, (p) => p.label)) planFail("ISSUER");
  for (const [rank, name] of [["capRank", "시총 묶음"], ["eRank", "재무점수 묶음"]]) {
    const picked = rows.filter((p) => p[rank]);
    if (picked.length !== 5 || !exact(picked, (p) => p[rank])) planFail("WEIGHT", name);
  }
  if (rows.reduce((s, p) => s + p.targetBps, 0) !== 10000) planFail("WEIGHT", "합계");
}
// Every old and new target once, read against the previous receipt itself.
function planChanges(record, previous) {
  if (!previous) { if (record.changes.length) planFail("CHANGE", "비교 기준 없음"); return; }
  const target = (r, id) => r.positions.find((p) => p.issuerId === id)?.targetBps ?? 0;
  const ids = new Set([...previous.positions, ...record.positions].map((p) => p.issuerId));
  if (record.changes.length !== ids.size || !exact(record.changes, (c) => c.issuerId)) planFail("CHANGE", "기업 수");
  for (const c of record.changes) {
    planKeys(c, CHANGE_FIELDS, "변경");
    const a = target(previous, c.issuerId), b = target(record, c.issuerId);
    if (!ids.has(c.issuerId) || c.beforeBps !== a || c.afterBps !== b || c.deltaBps !== b - a || c.reason !== "QUARTERLY_TARGET"
      || c.action !== (!a ? "ADD" : !b ? "REMOVE" : b > a ? "INCREASE" : b < a ? "DECREASE" : "KEEP")) planFail("CHANGE", c.issuerId);
  }
}
const planStamp = (s) => /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(s || "") && finite(time(s));
function planRecord(p, history, now) {
  planKeys(p, PLAN_FIELDS, "자료");
  if (p.schema !== "quarterly-paper-v1" || p.mode !== "PAPER" || !PLAN_STATES.includes(p.state) || !quarterParts(p.quarter) || p.approximate !== true || p.basis !== "REPLICA"
    || ![p.positions, p.changes, p.warnings, p.sourceRefs].every(Array.isArray) || !p.warnings.every((w) => /^[A-Z_0-9]{1,60}$/.test(w))) planFail("SCHEMA");
  // The back-test's rule and this one share the 70/30 split, not the cap source. Neither passes for the other.
  if (p.ruleVersion !== PLAN_RULE) planFail("SCHEMA", "규칙 버전");
  if (!planStamp(p.generatedAt) || time(p.generatedAt) > now + 3e5) planFail("DATE", "계산 시각");
  const previous = history.at(-1)?.quarter === previousQuarterOf(p.quarter) ? history.at(-1) : null;
  if (p.previousQuarter !== (previous?.quarter ?? null)) planFail("CHANGE", "직전 분기");
  const end = quarterSession(p.quarter);
  if (p.state !== "RECORDED") {
    if (p.positions.length || p.changes.length || p.capUniverse !== null) planFail("SCHEMA", `${p.state}에 비중이 있음`);
    if (!day(p.nextReview)) planFail("DATE", "다음 확인일");
    return p;
  }
  if (history.length && p.quarter <= history.at(-1).quarter) planFail("CHANGE", "분기 순서");
  if (p.capUniverse !== PLAN_CAP) planFail("SCHEMA", "시총 기준");
  // Receipts are made from 21:30 UTC on the last session to the next open, 13:30 UTC.
  if (p.asOf !== end || time(p.cutoffAt) !== sessionClose(end) || !day(p.executionSession) || p.executionSession <= end || p.executionSession > addDays(end, 5)) planFail("DATE", "분기 마지막 거래일이 아님");
  if (time(p.generatedAt) < time(`${end}T21:30:00Z`) || time(p.generatedAt) >= time(`${p.executionSession}T13:30:00Z`)) planFail("DATE", "기록 시한 밖");
  if (p.nextReview !== quarterSession(nextQuarterOf(p.quarter))) planFail("DATE", "다음 확인일");
  planRefs(p); planPositions(p); planChanges(p, previous);
  return p;
}
// The receipts as they were written. Each digest is taken over the published text, so a number is
// never re-serialised on the way, and what the pattern read must rebuild the file byte for byte.
async function planReceipts(text) {
  const found = [...text.matchAll(/\{"digest":"([0-9a-f]{64})",("payload":(\{.*?\}),"previousDigest":(null|"[0-9a-f]{64}")\})/g)];
  if (text !== `{"receipts":[${found.map((m) => m[0]).join(",")}],"schema":"quarterly-history-1"}\n`) planFail("SCHEMA", "history.json");
  let last = null;
  for (const [, digest, body, , before] of found) {
    if (JSON.parse(before) !== last || (await sha256(new TextEncoder().encode(`{${body}`))) !== digest) planFail("HASH", "영수증 연결");
    last = digest;
  }
  return { digest: last, raw: found.map((m) => m[3]) };
}
async function parsePlan(files, commit, now = Date.now()) {
  if (!files.latest || !files.history || !files.status) planFail("HASH", "짝이 되는 파일 없음");
  const status = JSON.parse(decode(files.status));
  planKeys(status, STATUS_FIELDS, "게시 상태");
  if (status.schema !== "quarterly-publication-1") planFail("SCHEMA", "게시 상태");
  if (status.status !== "PUBLISHED" || status.synthetic !== false) planFail("SCHEMA", "게시용이 아닌 시험 자료");
  if ((await sha256(files.latest)) !== status.latestSha256) planFail("HASH", "latest.json");
  if ((await sha256(files.history)) !== status.historySha256) planFail("HASH", "history.json");
  const text = decode(files.latest), latest = JSON.parse(text), book = await planReceipts(decode(files.history)), history = [];
  for (const raw of book.raw) {
    const r = JSON.parse(raw);
    if (r.state !== "RECORDED" || r.publishedAt !== null) planFail("SCHEMA", "확정 기록 상태");
    history.push(planRecord(r, history, now));
  }
  if (status.records !== history.length || status.lastDigest !== book.digest || status.lastSuccess !== (history.at(-1)?.quarter ?? null)) planFail("HASH", "마지막 영수증");
  if (latest.state === "RECORDED") {
    if (text !== `${book.raw.at(-1)}\n`.replace('"publishedAt":null', `"publishedAt":"${latest.publishedAt}"`)) planFail("CHANGE", "확정본과 영수증이 다름");
  } else planRecord(latest, history, now);
  if (!planStamp(latest.publishedAt) || latest.publishedAt !== status.publishedAt || time(latest.publishedAt) < time(latest.generatedAt) || time(latest.publishedAt) > now + 3e5) planFail("DATE", "게시 시각");
  const tried = status.lastAttempt;
  if (!tried || ["quarter", "generatedAt", "state"].some((k) => tried[k] !== latest[k]) || JSON.stringify(tried.warnings) !== JSON.stringify(latest.warnings)) planFail("HASH", "마지막 시도");
  history.reverse();
  return { commit, status, latest, history, comparable: latest.state === "RECORDED" && latest.previousQuarter !== null };
}
async function loadPlan() {
  const commit = JSON.parse(decode(await getBytes(`https://api.github.com/repos/${REPO}/git/ref/heads/signal-history`))).object?.sha;
  if (!/^[a-f0-9]{40}$/.test(commit || "")) planFail("SCHEMA", "원장 커밋");
  const get = async (name) => {
    try { return await getBytes(RAW(commit, PLAN_PATH + name)); }
    catch (error) { if (/HTTP 404/.test(error.message)) return null; throw error; }
  };
  const [latest, status, history] = await Promise.all(["latest.json", "publication-status.json", "history.json"].map(get));
  if (!latest && !status && !history) throw Object.assign(new Error("분기 자료 미게시"), { code: "NOT_PUBLISHED" });
  try {
    const bundle = await parsePlan({ latest, status, history }, commit);
    try {
      const bytes = await getBytes(RAW(commit, "ledger/research-strategies/forward-panel-v1/site/latest.json"));
      return { ...bundle, forward: validatePanel(JSON.parse(decode(bytes)), bundle.status.lastDigest) };
    } catch { return bundle; }
  }
  catch (error) { throw Object.assign(new Error(error.code ? error.message : PLAN_ERROR.SCHEMA), { code: error.code || "SCHEMA" }); }
}

// One reading of the plan for every screen: which quarter, what changed, when to
// look again, and whether the material can be trusted. A failed or missing
// publication never borrows the last good record; that one is shown under its own date.
function planView(bundle, failure, now = Date.now()) {
  const today = isoDate(now - 5 * 36e5), p = bundle?.latest;
  let quarter = p?.quarter || quarterOf(today);
  if (!p && now > sessionClose(quarterSession(quarter)) + 4 * 864e5) quarter = quarterOf(addDays(today, 7));
  const review = p?.nextReview || quarterSession(quarter);
  const last = bundle?.history?.find((r) => !(p?.state === "RECORDED" && r.quarter === p.quarter)) || null;
  const view = { forward: failure ? null : bundle?.forward, quarter, review, reviewAt: sessionClose(review), last, record: null, base: null, trust: "ok", recorded: bundle ? bundle.history.length : null };
  const set = (kind, title, note, trust) => Object.assign(view, { kind, title, note, trust });
  if (!bundle && !failure) return set("LOADING", "분기 투자안을 확인하고 있습니다", "게시된 원장을 읽는 중입니다.", "wait");
  if (failure) {
    if (failure.code === "NOT_PUBLISHED") return set("NOT_PUBLISHED", `${dateText(review)} 종가 뒤 첫 명단을 정합니다`, "지금 보이는 기업은 현재 자료로 본 후보입니다. 확정 비중과 직전 대비 변경은 첫 기록부터 남습니다.", "wait");
    if (failure.code === "FETCH_FAILED") return set("FETCH_FAILED", "분기 투자안을 불러오지 못했습니다", "네트워크나 게시처 문제입니다. 저장된 옛 명단으로 대신하지 않습니다.", "bad");
    return set("INVALID", "분기 투자안을 표시하지 않습니다", `${failure.message || "무결성을 확인하지 못했습니다"}. 확인될 때까지 비중을 보여 주지 않습니다.`, "bad");
  }
  if (p.state === "RECORDED") { view.record = p; view.aiDigest = bundle.status?.lastDigest; }
  const why = p.warnings.map((w) => PLAN_WARNING[w] || w).join(", "), retry = "기록 시한(다음 거래일 개장 전)까지 매일 다시 시도합니다.";
  if (bundle.comparable) view.base = bundle.history.find((r) => r.quarter === p.previousQuarter) || null;
  const late = p.state !== "RECORDED" && p.state !== "MISSED" && now > sessionClose(quarterSession(p.quarter)) + 4 * 864e5;
  if (late) return set("OVERDUE", `${quarterLabel(p.quarter)} 확정 기록이 늦어지고 있습니다`, `${dateText(quarterSession(p.quarter))} 종가 뒤 확정 기록이 없습니다. 소급해 채우지 않습니다.`, "bad");
  if (p.state === "WAITING") return set("WAITING", view.recorded ? `${dateText(review)} 종가 뒤 다음 명단을 정합니다` : `${dateText(review)} 종가 뒤 첫 명단을 정합니다`, view.recorded ? "이번 분기 명단은 아직 없습니다. 지난 확정본은 아래에 날짜와 함께 따로 둡니다." : "아직 확정 기록이 없습니다. 지난 날짜로 소급해 채우지 않습니다.", "wait");
  if (p.state === "PREVIEW") return set("PREVIEW", `${quarterLabel(p.quarter)} 명단을 확정하는 중입니다`, `${dateText(review)} 장이 끝났고 월말 재무점수 기록을 기다립니다. ${retry}`, "wait");
  if (p.state === "RECORDED") return set("RECORDED", `${quarterLabel(p.quarter)} 모의 명단을 확정했습니다`, `${dateText(p.asOf)} 종가 기준의 모의 기록입니다. 실제 매매나 계좌 보유가 아닙니다.`, "ok");
  if (p.state === "STALE") return set("STALE", `${quarterLabel(p.quarter)} 자료가 오래됐습니다`, `${why}. 옛 자료로 확정하지 않습니다. ${retry}`, "bad");
  if (p.state === "BLOCKED") return set("BLOCKED", `${quarterLabel(p.quarter)} 명단을 아직 확정하지 못했습니다`, `이유: ${why}. 빠진 값을 추정해 채우지 않습니다. ${retry}`, "bad");
  return set("MISSED", `${quarterLabel(p.quarter)} 기록을 놓쳤습니다`, "정해진 시간 안에 기록하지 못했습니다. 이 분기는 소급해 채우지 않고 다음 분기는 직전 비교 없이 시작합니다.", "bad");
}
// Old and new targets side by side, one row an issuer. The action is read off the
// numbers so a mislabelled word in the file cannot describe the wrong trade.
function planRows(record, base, comparable) {
  if (!record) return [];
  const changes = new Map(comparable ? record.changes.map((c) => [c.issuerId, c]) : []);
  const old = new Map((base?.positions || []).map((p) => [p.issuerId, p]));
  const row = (id, p) => {
    const c = changes.get(id), was = old.get(id), before = c ? c.beforeBps : null, after = p ? p.targetBps : 0;
    const action = !comparable ? null : before === 0 ? "편입" : after === 0 ? "제외" : after > before ? "확대" : after < before ? "축소" : "유지";
    const cause = [];
    if (comparable && was) for (const [key, name] of [["capBps", "시총 묶음"], ["eBps", "재무점수 묶음"]]) {
      const from = was[key] ?? 0, to = p?.[key] ?? 0;
      if (from !== to) cause.push(`${name} ${from ? "이탈" : "진입"}`);
    } else if (comparable && p) cause.push(...[p.capBps ? "시총 묶음 진입" : "", p.eBps ? "재무점수 묶음 진입" : ""].filter(Boolean));
    return { id, label: p?.label || was?.label || id, securityId: p?.securityId ?? was?.securityId ?? null, before, after, delta: c ? c.deltaBps : null, action, cap: p?.capBps ?? 0, e: p?.eBps ?? 0, capRank: p?.capRank, eRank: p?.eRank, reason: PLAN_REASON[p?.reason] || "", cause: cause.join(" · "), position: p || null };
  };
  const rows = record.positions.map((p) => row(p.issuerId, p));
  for (const [id] of changes) if (!record.positions.some((p) => p.issuerId === id)) rows.push(row(id, null));
  return rows.sort((a, b) => b.after - a.after || (a.capRank || 9) - (b.capRank || 9) || (a.eRank || 9) - (b.eRank || 9) || (b.before || 0) - (a.before || 0) || a.label.localeCompare(b.label));
}
function planChangeText(view, rows) {
  if (!view.record) return view.recorded ? "이번 분기 명단 전" : "비교할 직전 명단 없음";
  if (!rows.some((r) => r.action)) return "비교할 직전 명단 없음";
  const n = (a) => rows.filter((r) => r.action === a).length;
  const parts = [["편입", n("편입")], ["제외", n("제외")], ["비중 변경", n("확대") + n("축소")]].filter(([, v]) => v).map(([k, v]) => `${k} ${v}`);
  return parts.length ? parts.join(" · ") : "바뀐 기업 없음";
}
// Company names come from the other published files. The ledger itself carries only the SEC number and ticker.
function planNames(rows, quant, feed, site) {
  const cap = feed?.payload.cap, known = new Map([...Object.entries(site?.names || {}), ...[...(cap?.top || []), ...(cap?.next || []), ...(quant?.payload?.candidates || [])].map((x) => [x.ticker, x.name])]);
  return rows.map((r) => ({ ...r, name: known.get(r.label) || null }));
}
const moved = (v, digits, suffix) => signed(finite(v) && Math.abs(v) < 0.5 / 10 ** digits ? 0 : v, digits, suffix).replace("-", "−"); // same minus everywhere in the new tables; no "−0.0"
const ACTION_CLASS = { 편입: "in", 확대: "in", 제외: "out", 축소: "out", 유지: "same" };
function planTable(rows, caption) {
  const compared = rows.some((r) => r.action);
  return `<div class="plan-wrap"><table class="plan-table${compared ? "" : " single"}"><caption>${esc(caption)}</caption><thead><tr><th scope="col">기업</th>${compared ? '<th scope="col" class="num">직전</th>' : ""}<th scope="col" class="num">${compared ? "이번" : "비중"}</th>${compared ? '<th scope="col" class="num">변화</th>' : ""}<th scope="col" class="num">시총</th><th scope="col" class="num">재무점수</th><th scope="col">${compared ? "바뀐 이유" : "이유"}</th></tr></thead><tbody>${rows.map((r) => `<tr${r.after ? "" : ' class="gone"'}><th scope="row"><b>${esc(r.label)}</b><small>${esc(r.name || `SEC 등록번호 ${Number(r.id.slice(3))}`)}</small></th>${compared ? `<td class="num" data-k="직전">${bps(r.before)}</td>` : ""}<td class="num now" data-k="${compared ? "이번" : "비중"}">${bps(r.after)}</td>${compared ? `<td class="num ${ACTION_CLASS[r.action]}" data-k="변화">${bpsChange(r.delta)}</td>` : ""}<td class="num part" data-k="시총">${r.cap ? bps(r.cap) : "—"}</td><td class="num part" data-k="재무점수">${r.e ? bps(r.e) : "—"}</td><td class="why">${compared ? `<b class="act ${ACTION_CLASS[r.action]}">${r.action}</b> ` : ""}${esc(compared ? r.cause || "묶음 변화 없음" : r.reason)}</td></tr>`).join("")}</tbody><tfoot><tr><th scope="row">합계 · ${rows.filter((r) => r.after).length}개 기업</th>${compared ? `<td class="num" data-k="직전">${bps(rows.reduce((s, r) => s + (r.before || 0), 0))}</td>` : ""}<td class="num now" data-k="${compared ? "이번" : "비중"}">${bps(rows.reduce((s, r) => s + r.after, 0))}</td>${compared ? '<td class="num"></td>' : ""}<td class="num part" data-k="시총">${bps(rows.reduce((s, r) => s + r.cap, 0))}</td><td class="num part" data-k="재무점수">${bps(rows.reduce((s, r) => s + r.e, 0))}</td><td class="why"></td></tr></tfoot></table></div>`;
}

// ---------------------------------------------------------------------------
// Daily desk feed (scripts/build_desk_feed.py): market rows, what moved, and the
// five largest US issuers. Display only. A bad hash or shape hides all of it.
// ---------------------------------------------------------------------------
const FEED_PATH = "ledger/research-strategies/investment-desk-v1/site/";
const FEED_KINDS = { POLICY: "정책", MACRO: "경제", COMPANY: "기업", INDUSTRY: "산업", MARKET: "시장" };
const FEED_HOSTS = ["www.federalreserve.gov", "www.bea.gov", "www.sec.gov", "data.sec.gov", "home.treasury.gov", "www.bls.gov", "www.congress.gov", "www.bok.or.kr", "investors.micron.com", "investors.broadcom.com", "nvidianews.nvidia.com", "apnews.com", "www.reuters.com", "news.bgov.com", "www.scmp.com", "scmp.com", "www.etoday.co.kr", "www.mt.co.kr", "biz.newdaily.co.kr", "s25.q4cdn.com"];
async function parseFeed(latestBytes, statusBytes, ref, now = Date.now()) {
  const status = JSON.parse(decode(statusBytes)), p = JSON.parse(decode(latestBytes)), today = isoDate(now);
  if ((await sha256(latestBytes)) !== status.latestSha256) throw new Error("시장 요약 자료 해시 불일치");
  const bad = (o) => o && typeof o === "object" && Object.entries(o).some(([k, v]) => (!Array.isArray(o) && QUANT_FORBIDDEN.test(k)) || bad(v));
  const past = (d) => day(d) && d <= addDays(today, 1), text = (v) => typeof v === "string" && v.length > 0 && v.length <= 300;
  const row = (r) => text(r.id) && text(r.label) && finite(r.value) && past(r.date) && ["USD", "KRW", "PCT"].includes(r.unit);
  const news = (n) => FEED_KINDS[n.kind] && ["title", "fact", "meaning", "counter", "next"].every((k) => text(n[k])) && past(n.eventDate) && text(n.source?.label) && Array.isArray(n.tickers);
  const c = p.cap, issuer = (r, i) => r.rank === i + 1 && /^CIK\d{10}$/.test(r.issuerId) && text(r.ticker) && text(r.name) && finite(r.mcap) && r.mcap > 0;
  const capOk = c === null || (["READY", "UNVERIFIED", "BLOCKED"].includes(c.state) && past(c.asOf) && Array.isArray(c.reasons)
    && (c.state === "BLOCKED" || (c.top.length === 5 && [...c.top, ...c.next].every(issuer) && new Set([...c.top, ...c.next].map((r) => r.issuerId)).size === c.top.length + c.next.length
      && [...c.top, ...c.next].every((r, i, a) => !i || a[i - 1].mcap >= r.mcap) && (c.state !== "READY" || (!c.reasons.length && c.top.every((r) => r.check && Math.abs(r.check.diffPct) <= 5))))));
  if (p.schema !== "investment-desk-feed-v1" || !(time(p.generatedAt) <= now + 3e5) || !past(p.marketAsOf) || bad(p) || !capOk
    || !p.indicators.every(row) || !p.news.every(news) || !p.industries.every((r) => text(r.label) && past(r.date) && [r.weekPct, r.monthPct, r.weekVsSpyPp, r.monthVsSpyPp].every(finite))) throw new Error("시장 요약 자료 형식 오류");
  return { ref, payload: p, status };
}
async function loadFeed() {
  let files;
  try { files = await Promise.all(["latest.json", "publication-status.json"].map((n) => getBytes(RAW("signal-history", FEED_PATH + n)))); }
  catch (error) { throw Object.assign(error, { code: /HTTP 404/.test(error.message) ? "NOT_PUBLISHED" : "FETCH_FAILED" }); }
  return parseFeed(files[0], files[1], "signal-history");
}
const feedAge = (feed, now) => feed ? (now - time(feed.payload.generatedAt)) / 864e5 : null;
// Four days covers a long weekend; past that the list is no longer "today's".
const FEED_LATE_DAYS = 4;
// limit: how many stories to print; the rest stay on the market page.
function feedMarkup(feed, failure, now = Date.now(), limit = Infinity) {
  if (failure) return `<p class="state-line">${failure.code === "NOT_PUBLISHED" ? "첫 게시 전입니다. 일일 작업이 한 번 돌면 시장·산업·기업 변화가 여기에 올라옵니다." : "헤드라인을 불러오지 못했습니다. 큰 변화가 없었다는 뜻이 아닙니다."}</p>`;
  if (!feed) return '<p class="state-line">시장과 산업의 변화를 확인하고 있습니다.</p>';
  const p = feed.payload, late = feedAge(feed, now) > FEED_LATE_DAYS;
  const li = (n) => `<li><p class="tagline">${FEED_KINDS[n.kind]} · ${esc(dateText(n.eventDate))}</p><h3>${esc(n.title).replace(/%(?=[가-힣])/g, "%\u2060")}</h3><p>${esc(n.meaning)}</p><details><summary>사실·반론·출처</summary><dl><div><dt>사실</dt><dd>${esc(n.fact)}</dd></div><div><dt>반론</dt><dd>${esc(n.counter)}</dd></div><div><dt>다음 확인</dt><dd>${esc(n.next)}</dd></div><div><dt>출처</dt><dd>${n.source.url ? safeSourceLink(n.source.url, n.source.label, FEED_HOSTS) : esc(n.source.label)}</dd></div></dl></details></li>`;
  return `${late ? `<p class="state-line"><span class="late">${esc(dateText(p.generatedAt.slice(0, 10)))} 뒤로 갱신되지 않았습니다.</span> 이후 상황은 확인되지 않았습니다.</p>` : ""}${briefing(feed,now).length ? `<ol class="stories">${latestStories(briefing(feed,now),limit).map(li).join("")}</ol>` : '<p class="state-line">기준을 넘는 변화가 없었습니다.</p>'}`;
}
// What the two published lists would hold under the fixed 70/30 rule if the
// quarter closed on their dates. Not a record: the quarterly ledger alone makes one.
function candidateRows(feed, quant, now = Date.now()) {
  const c = feed?.payload.cap, q = quant?.payload, fresh = (d, n) => (now - time(`${d}T00:00:00Z`)) / 864e5 <= n;
  if (!c || c.state === "BLOCKED" || !fresh(c.asOf, 7) || q?.status !== "APPROXIMATE" || !fresh(q.asOf, 45)) return null;
  const rows = c.top.map((r) => ({ ticker: r.ticker, name: r.name, cap: 1400, e: 0, why: [`시총 ${r.rank}위, ${fmt(r.mcap / 1e12, 2)}조 달러`] }));
  for (const x of q.candidates.slice(0, 5)) {
    const ticker = x.ticker.replace(".", "-"), same = rows.find((r) => r.ticker === ticker || (r.ticker === "GOOGL" && ticker === "GOOG"));
    const why = `재무점수 ${x.rank}위, ${x.strengths.slice(0, 2).map((s) => s.label).join("·") || "강점 신호 없음"}`;
    if (same) { same.e = 600; same.why.push(why); } else rows.push({ ticker, name: x.name.split(" - ")[0].replace(/,? (Class [A-Z] )?Common Stock$/, ""), cap: 0, e: 600, why: [why] });
  }
  return rows.sort((a, b) => b.cap + b.e - a.cap - a.e);
}
// ---------------------------------------------------------------------------
// Weight table. One mark per company: the bar is the weight argued for, the
// thin line is the weight the rule gives. Both share a 0–20% scale.
// ---------------------------------------------------------------------------
const WEIGHT_SCALE = 2000;
const weightBar = (value, rule = null) => `<span class="weight" aria-hidden="true"><i style="width:${Math.min(100, value / WEIGHT_SCALE * 100)}%"></i>${finite(rule) ? `<b style="left:${Math.min(100, rule / WEIGHT_SCALE * 100)}%"></b>` : ""}</span>`;
const SLEEVES = [["cap", "시총 상위 5개사", 7000], ["e", "재무점수 상위 5개사", 3000]];
function sleeveRows(rows, isCap, line, span) {
  const both = rows.some((r) => r.both);
  return SLEEVES.map(([key, name, total]) => `<tbody><tr class="group"><th scope="rowgroup" colspan="${span}">${name} · ${bps(total)}${key === "e" && both ? " · 겹친 기업은 위에 합산" : ""}</th></tr>${rows.filter((r) => isCap(r) === (key === "cap")).map(line).join("")}</tbody>`).join("");
}
function candidateTable(rows) {
  return `<div class="plan-wrap"><table class="alloc two"><caption><b>표 1</b> 규칙이 고른 후보와 비중</caption><thead><tr><th scope="col">기업</th><th scope="col" class="graph">비중</th><th scope="col" class="num"></th><th scope="col">들어온 이유</th></tr></thead>${sleeveRows(rows.map((r) => ({ ...r, both: r.cap && r.e })), (r) => r.cap > 0, (r) => `<tr><th scope="row"><b>${esc(r.ticker)}</b><small>${esc(r.name)}</small></th><td class="graph">${weightBar(r.cap + r.e)}</td><td class="num now">${bps(r.cap + r.e)}</td><td class="why">${esc(r.why.join(". "))}</td></tr>`, 4)}</table></div>`;
}

// ---------------------------------------------------------------------------
// The three things worth checking first. Filings by possible holdings come
// before macro shocks, and data defects come last; nothing is written when the
// sources say nothing. Every line carries its date, source, effect and rebuttal.
// ---------------------------------------------------------------------------
function headlineItems(quant, view, now = Date.now()) {
  const p = quant?.payload, items = [];
  if (!p || p.status !== "APPROXIMATE") return items;
  const top = p.candidates.slice(0, 5), next = p.candidates[5], check = `${dateText(view.review)} 종가 뒤 재계산`;
  const age = Math.floor((now - time(`${p.asOf}T00:00:00Z`)) / 864e5);
  // Old candidates cannot tell what is new. Their age is then the only finding.
  if (age > 45) return [{ kind: "자료", title: "재무점수 후보 자료가 오래됐습니다", body: `${p.asOf} 기준에서 ${age}일 지났습니다. 그 뒤의 실적과 순위 변화는 이 화면에 없습니다.`, impact: "재무점수 묶음 전체", counter: "분기 원장이 확정돼 있다면 확정 비중에는 영향이 없습니다.",
    occurred: `${dateText(p.asOf)} 계산`, published: p.generatedAt ? `${kstText(time(p.generatedAt))} 게시(한국시간)` : "게시 시각 미확인", check, sources: [{ label: "정량 후보 자료", url: LINK(`${QUANT_PATH}latest.json`, quant.ref) }] }];
  const fresh = top.map((x) => ({ x, e: (x.eventsAfterScore || []).filter((e) => e.level === "RESULTS" && e.filed > (x.filings.quarterFiled || x.filings.annualFiled || "") && e.filed <= isoDate(now)) })).filter((r) => r.e.length);
  if (fresh.length) items.push({
    kind: "공시", title: `${fresh.map((r) => r.x.ticker).join("·")} 점수에 최신 실적이 빠져 있습니다`,
    body: `재무점수 상위 5곳 중 ${fresh.length}곳이 점수 계산에 쓴 공시 뒤에 새 실적을 냈습니다. 새 숫자를 넣으면 순서가 바뀔 수 있습니다.`,
    impact: fresh.map((r) => r.x.ticker).join(", "), counter: "새 실적이 점수를 올릴지 내릴지는 아직 계산하지 않았습니다.",
    occurred: fresh.map((r) => `${r.x.ticker} ${dateText(r.e.map((e) => e.filed).sort().at(-1))}`).join(" · "), published: "공시일만 제공, 시각 미확인", check,
    sources: fresh.map((r) => { const e = [...r.e].sort((a, b) => b.filed.localeCompare(a.filed))[0]; return { label: `${r.x.ticker} ${e.label}(${e.form})`, url: e.url }; }),
  });
  for (const x of top.filter((c) => c.warnings.some((w) => w.code === "SHARE_DENOMINATOR") && c.companyBasis)) {
    if (x.companyBasis.rank <= 5) continue;
    const enters = (p.companyBasisLists?.top5 || []).filter((t) => !top.some((c) => c.ticker === t));
    items.push({
      kind: "자료", title: `${x.ticker}, 주식 수를 세는 기준에 따라 5위 안팎이 갈립니다`,
      body: `지금 규칙은 미국 등록 주식만 세어 ${x.rank}위입니다. 회사 전체 주식으로 세면 ${x.companyBasis.rank}위로 내려갑니다.${enters.length ? ` 그 자리에 들어올 기업: ${enters.join(", ")}.` : ""}`,
      impact: [x.ticker, ...enters].join(", "), counter: "어느 기준이 수익에 유리한지는 측정하지 않았습니다. 규칙 원형을 유지하고 두 결과를 함께 적습니다.",
      occurred: `${dateText(p.asOf)} 계산`, published: p.generatedAt ? `${kstText(time(p.generatedAt))} 게시(한국시간)` : "게시 시각 미확인", check,
      sources: [{ label: "정량 후보 자료", url: LINK(`${QUANT_PATH}latest.json`, quant.ref) }],
    });
    break;
  }
  const last = top[4];
  if (next && last && last.score - next.score < 3) items.push({
    kind: "경계", title: `5위와 6위의 차이가 ${fmt(last.score - next.score, 1)}점뿐입니다`,
    body: `5위 ${last.ticker} ${fmt(last.score, 1)}점, 6위 ${next.ticker} ${fmt(next.score, 1)}점입니다. 가격이나 공시 하나로 자리가 바뀔 수 있습니다.`,
    impact: `${last.ticker}, ${next.ticker}`, counter: `이 근사 명단은 과거 ${p.reproduction.months}개월 동안 원본 5곳 중 평균 ${p.reproduction.top5AverageMatch}곳만 맞혔습니다. 경계의 순서는 신호로 읽지 않습니다.`,
    occurred: `${dateText(p.asOf)} 계산`, published: p.generatedAt ? `${kstText(time(p.generatedAt))} 게시(한국시간)` : "게시 시각 미확인", check,
    sources: [{ label: "정량 후보 자료", url: LINK(`${QUANT_PATH}latest.json`, quant.ref) }],
  });
  return items.slice(0, 3);
}
const HEADLINE_HOSTS = ["www.sec.gov", "github.com"];

// What each number rests on, in one list. The first bad line decides the answer.
function trustItems(view, quant, quantFailure, site, siteLoading, decisions, now = Date.now(), feed = null, feedFailure = null) {
  const items = [];
  const plan = { LOADING: ["확인 중", "wait"], NOT_PUBLISHED: ["첫 기록 전", "wait"], WAITING: ["첫 기록 전", "wait"], PREVIEW: ["확정 대기", "wait"], RECORDED: ["확정 기록", "ok"], STALE: ["확정 보류", "bad"], BLOCKED: ["확정 보류", "bad"], MISSED: ["기록 없음", "bad"], OVERDUE: ["기록 지연", "bad"], FETCH_FAILED: ["불러오지 못함", "bad"] }[view.kind] || ["표시 중지", "bad"];
  if (view.kind === "WAITING" && view.recorded) plan[0] = "다음 기록 전";
  items.push({ name: "분기 원장", at: view.record ? dateText(view.record.asOf) : "—", text: plan[0], state: plan[1] });
  const p = quant?.payload, old = p ? (now - time(`${p.asOf}T00:00:00Z`)) / 864e5 : null;
  items.push({ name: "재무점수 후보", at: p ? dateText(p.asOf) : "—", text: quantFailure ? "불러오지 못함" : !p ? "확인 중" : p.status !== "APPROXIMATE" ? "자료 부족" : old > 45 ? "오래된 자료" : "근사 계산", state: quantFailure || (p && (p.status !== "APPROXIMATE" || old > 45)) ? "bad" : p ? "ok" : "wait" });
  const cap = feed?.payload.cap, lateFeed = feedAge(feed, now) > FEED_LATE_DAYS, first = feedFailure?.code === "NOT_PUBLISHED";
  items.push({ name: "시총 상위 5개", at: cap ? dateText(cap.asOf) : "—", text: feedFailure ? (first ? "첫 게시 전" : "불러오지 못함") : !feed ? "확인 중" : !cap ? "자료 없음" : cap.state === "BLOCKED" ? "검산에서 멈춤" : lateFeed ? "갱신 지연" : cap.state === "READY" ? "SEC와 대조됨" : "대조 전", state: first || (!feed && !feedFailure) || cap?.state === "UNVERIFIED" ? "wait" : feedFailure || !cap || cap.state === "BLOCKED" || lateFeed ? "bad" : "ok" });
  const live = sourceMode(site) === "live", current = live && siteIsCurrent(site, now), h = site?.marketDataHealth;
  items.push({ name: "시장·거시", at: live ? dateText(site.generatedAt?.slice(0, 10)) : "—", text: siteLoading ? "확인 중" : !live ? "불러오지 못함" : !current ? "게시 지연" : h && h.current < h.requested ? `지수 ${h.current}/${h.requested} 최신` : "최신", state: siteLoading ? "wait" : !live || !current ? "bad" : "ok" });
  for (const d of decisions) items.push({ name: `${d.name} 운영 판단`, at: d.at ? dateText(d.at) : "—", text: d.loading ? "확인 중" : d.ok ? "검증됨" : d.midweek ? "이번 주 확정 전" : "확인 불가", state: d.loading || d.midweek ? "wait" : d.ok ? "ok" : "bad" });
  return items;
}
function trustText(items) {
  const bad = items.filter((i) => i.state === "bad");
  if (bad.length) return { state: "bad", value: `${bad.length}건 확인 필요`, note: bad.map((i) => `${i.name} ${i.text}`).join(" · ") };
  const wait = items.filter((i) => i.text === "확인 중");
  if (wait.length) return { state: "wait", value: "확인 중", note: wait.map((i) => i.name).join(" · ") };
  return { state: "ok", value: "사용 가능", note: `근사 계산 · 후보 ${items[1].at} 기준` };
}
// Dated editorial research only. Never feed this into parsePlan or the signal ledger.
// Append a new entry on review. For a recorded plan use its unmodified receipt digest.
// Each row: symbol, baseline cap/E bp, proposed cap/E bp, thesis, reversal condition.
// title is the report's headline; theme names the companies that share one risk.
const AI_REVIEWS = [{
  asOf: "2026-12-24", reviewed: "2026-12-28", receipt: null,
  title: "MS·엔비디아·알파벳을 늘리고 애플·아마존을 줄입니다",
  theme: { label: "AI 투자 연결 기업", ids: ["MSFT", "NVDA", "GOOGL", "AMZN", "ASML"] },
  thesis: "클라우드·데이터센터·검색 이익이 이어지는 쪽에 더 싣습니다. 높은 성장을 전제로 한 가격의 애플과 설비투자로 잉여현금흐름이 적자인 아마존은 줄입니다. 재무점수 묶음에서는 FCNCA가 가장 큽니다.",
  risk: "AI 인프라 투자와 공급에 연결된 5개 기업의 합산 비중이 62%에서 70%로 높아집니다. 고객사의 설비투자 축소가 동시에 영향을 줄 수 있습니다.",
  rows: [
    ["MSFT",1400,0,1800,0,"Azure 성장과 기업 고객망을 높게 평가했습니다.","클라우드 성장 둔화와 투자비 증가가 겹치면 재검토합니다."],
    ["NVDA",1400,0,1700,0,"데이터센터 수익성 대비 가격에 주목했습니다.","고객사 자체 칩 전환과 매출총이익률 하락을 확인합니다."],
    ["GOOGL",1400,0,1700,0,"검색 광고가 성장하는 가운데 자체 칩으로 비용을 통제할 여지가 있습니다.","검색 수익성이 약해지고 설비투자 회수가 지연되는지 봅니다."],
    ["AMZN",1400,0,1100,0,"AWS 성장에도 설비투자로 잉여현금흐름이 적자입니다.","AWS 성장과 현금흐름 회복이 함께 나타나면 다시 평가합니다."],
    ["AAPL",1400,0,700,0,"현재 가격을 뒷받침하려면 높은 주당이익 성장이 필요합니다.","서비스와 기기 수익이 기대 이상으로 늘면 다시 평가합니다."],
    ["FCNCA",0,600,0,1000,"예금 기반 확대와 주주환원 여력을 반영했습니다.","순이자마진 하락과 대손비용 증가가 겹치는지 봅니다."],
    ["ASML",0,600,0,700,"첨단 노광장비의 공급 제약을 반영했습니다. 전사 주식 수 기준 재무 순위는 25위입니다.","고객의 주문 지연과 수출 제한에 따른 인도 차질을 점검합니다."],
    ["CRM",0,600,0,600,"계약 증가와 투자자산 평가이익을 제외한 이익 부담을 함께 봤습니다.","AI 매출이 기존 좌석 과금 감소를 상쇄하는지 봅니다."],
    ["ADBE",0,600,0,500,"낮은 이익 배수에도 반복매출 성장 둔화가 부담입니다.","개인 유료 고객과 반복매출 성장이 회복되는지 봅니다."],
    ["ANF",0,600,0,200,"관세 환급을 제외하면 가격 매력이 줄어듭니다.","환급 없이도 마진과 정상가 판매가 유지되는지 봅니다."],
  ],
}];

function validReview(a, now) {
  if (!a || !day(a.asOf) || !day(a.reviewed) || a.reviewed < a.asOf || a.reviewed > isoDate(now + 9*36e5)
      || !(a.receipt === null || /^[a-f0-9]{64}$/.test(a.receipt)) || !Array.isArray(a.rows) || !a.title || !a.thesis || !a.risk) return false;
  const seen = new Set(), totals = [0,0,0,0];
  for (const row of a.rows) {
    if (!Array.isArray(row) || row.length !== 7) return false;
    const [id,c,e,x,y,why,watch] = row;
    if (!/^[A-Z0-9.-]{1,16}$/.test(id) || seen.has(id) || !why || !watch ||
        ![0,1400].includes(c) || ![0,600].includes(e) || !(c+e) ||
        ![x,y].every(n => Number.isInteger(n) && n >= 0) || (!c && x) || (!e && y)) return false;
    seen.add(id);
    [c,e,x,y].forEach((n,i) => { totals[i] += n; });
  }
  return totals.join() === "7000,3000,7000,3000" && (!a.theme || (a.theme.label && a.theme.ids.every((id) => seen.has(id))));
}
// The review that applies now, or null. It must argue about exactly the names on
// show: a recorded list by its receipt, a candidate list by the same ten names
// before the quarter closes. Prices may move after the review; names may not.
function activeReview(view, feed, quant, now = Date.now(), reviews = AI_REVIEWS) {
  if (!["NOT_PUBLISHED","WAITING","RECORDED"].includes(view.kind)) return null;
  const record = view.record;
  return reviews.filter((a) => validReview(a, now)).findLast((a) => {
    if (record) {
      return a.receipt && a.receipt === view.aiDigest && a.asOf === record.asOf &&
        a.reviewed >= isoDate(time(record.publishedAt) + 9*36e5) &&
        record.positions.length === a.rows.length && a.rows.every(([id,c,e]) =>
          record.positions.some((p) => p.label === id && p.capBps === c && p.eBps === e));
    }
    if (a.receipt !== null || view.recorded || quarterOf(a.asOf) !== view.quarter || now >= sessionClose(quarterSession(view.quarter)) ||
        feed?.payload.cap?.state !== "READY" || feed.payload.cap.asOf < a.asOf || quant?.payload.asOf !== a.asOf) return false;
    const base = candidateRows(feed, quant, now);
    return base?.length === a.rows.length && a.rows.every(([id,c,e]) => base.some((p) => p.ticker === id && p.cap === c && p.e === e));
  }) || null;
}
function reviewTable(a, names = new Map(), number = "표 1") {
  const rows = a.rows.map(([id, c, e, x, y, why, watch]) => ({ id, rule: c + e, to: x + y, cap: c, both: c && e, why, watch }));
  const line = (r) => { const d = r.to - r.rule; return `<tr><th scope="row"><b>${esc(r.id)}</b><small>${esc(names.get(r.id) || "")}</small></th><td class="graph">${weightBar(r.to, r.rule)}</td><td class="num now" data-k="검토안">${bps(r.to)}</td><td class="num rule" data-k="규칙안">${bps(r.rule)}</td><td class="num" data-k="차이">${d ? `<span class="${d > 0 ? "up" : "down"}">${bpsChange(d)}</span>` : "0"}</td><td class="why">${esc(r.why)}</td><td class="watch">${esc(r.watch)}</td></tr>`; };
  return `<div class="plan-wrap"><table class="alloc"><caption><b>${number}</b> AI 검토안과 규칙안의 비중 <span class="key"><i class="bar"></i>검토안 <i class="tick"></i>규칙안</span></caption><thead><tr><th scope="col">기업</th><th scope="col" class="graph"></th><th scope="col" class="num">검토안</th><th scope="col" class="num">규칙안</th><th scope="col" class="num">차이</th><th scope="col">판단 근거</th><th scope="col">판단을 바꿀 조건</th></tr></thead>${sleeveRows(rows, (r) => r.cap > 0, line, 7)}</table></div>`;
}
const reviewSums = (a, ids) => a.rows.filter(([id]) => ids.includes(id)).reduce((s, [, c, e, x, y]) => ({ rule: s.rule + c + e, to: s.to + x + y }), { rule: 0, to: 0 });
function reviewArchive(active, names, now = Date.now(), reviews = AI_REVIEWS) {
  const past = reviews.filter((a) => a !== active && validReview(a, now)).reverse();
  return past.length ? `<section><h2>지난 AI 검토</h2><p>지금 명단에 적용하지 않습니다.</p>${past.map((a) => `<details><summary>${esc(dateText(a.reviewed))} 검토 · ${esc(a.title)}</summary>${reviewTable(a, names, "보관")}</details>`).join("")}</section>` : "";
}

// ---------------------------------------------------------------------------
// The report: a conclusion, the weights behind it, what would make it wrong and
// what moved in the market. Everything else sits on the pages it links to.
// ---------------------------------------------------------------------------
const PLAN_STATUS = { LOADING: "확인 중", NOT_PUBLISHED: "확정 전 후보", WAITING: "확정 전 후보", PREVIEW: "확정 대기", RECORDED: "모의 확정", STALE: "확정 보류", BLOCKED: "확정 보류", MISSED: "기록 없음", OVERDUE: "기록 지연", FETCH_FAILED: "불러오지 못함", INVALID: "표시 중지" };
const knownNames = (feed, quant, site) => new Map([...Object.entries(site?.names || {}), ...(quant?.payload?.candidates || []).map((x) => [x.ticker, shortName(x.name)]), ...[...(feed?.payload.cap?.top || []), ...(feed?.payload.cap?.next || [])].map((x) => [x.ticker, x.name])]);
const shortName = (s) => String(s || "").split(" - ")[0].replace(/,? (Class [A-Z] )?Common Stock$/, "").replace(/,? (Inc\.?|N\.V\.|Company)$/, "");
function figuresMarkup(items) {
  return `<dl class="figures">${items.map(([k, v, n]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd><dd class="sub">${esc(n)}</dd></div>`).join("")}</dl>`;
}
function coverMarkup(view, rows, review, held, trust, feed) {
  const asOf = view.record?.asOf || (held && feed.payload.cap.asOf), weights = review ? review.rows.map(([id, c, e, x, y]) => [id, x + y, c + e]) : view.record ? rows.filter((r) => r.after).map((r) => [r.label, r.after]) : held ? held.map((r) => [r.ticker, r.cap + r.e]) : [];
  const top = [...weights].sort((a, b) => b[1] - a[1]).slice(0, 3), sum = (list, i) => list.reduce((s, w) => s + w[i], 0), theme = review?.theme && reviewSums(review, review.theme.ids);
  const next = ["다음 기준 종가", kstText(view.reviewAt), `${dateText(view.review)} 미국 종가 · 한국시간`], change = ["지난번과 달라진 점", planChangeText(view, rows), view.base ? `${quarterLabel(view.base.quarter)} 대비` : view.last ? `마지막 확정 ${quarterLabel(view.last.quarter)}` : "첫 확정 뒤부터 비교"];
  const figures = weights.length ? [["기업 수", `${weights.length}곳`, "시총 상위 5개사 70% · 재무점수 상위 5개사 30%"], ["상위 3개사 비중", bps(sum(top, 1)), top.map((w) => w[0]).join(" · ")], theme ? [review.theme.label, bps(theme.to), `규칙안 ${bps(theme.rule)} · ${review.theme.ids.join(" · ")}`] : change, next] : [["이번 분기", quarterLabel(view.quarter), PLAN_STATUS[view.kind]], change, next];
  const title = review?.title || view.title;
  return `<header class="cover"><p class="cover-meta"><span>미국 공식 70/30 · 분기 모의 포트폴리오</span><span>${esc(quarterLabel(view.quarter))}</span>${review ? `<span>${esc(dateText(review.reviewed))} AI 검토</span>` : ""}${asOf ? `<span>${esc(dateText(asOf))} 종가 기준</span>` : ""}</p>
    <h1 tabindex="-1">${esc(title)}</h1><p class="deck">${esc(review ? review.thesis : view.note)}</p>
    <p class="cover-state"><b data-kind="${view.kind}">${PLAN_STATUS[view.kind]}</b> ${review ? `${view.record ? "확정된 명단은 그대로 두고 비중만 조정한 의견입니다." : `규칙이 고른 기업은 그대로 두고 비중만 조정한 의견입니다. 명단은 ${esc(dateText(view.review))} 종가 뒤에 확정합니다.`} 원장에는 규칙안만 기록하며 실제 매매가 아닙니다.` : view.record ? "" : "모의 기록이며 실제 매매가 아닙니다."}</p>
    ${trust.state === "bad" ? `<p class="alert"><b>자료 확인 필요</b> ${esc(trust.note)}</p>` : ""}${figuresMarkup(figures)}</header>`;
}
function holdingsMarkup(view, rows, review, held, feed, quant, names, feedFailure = null) {
  const head = '<div class="block-head"><h2>포트폴리오</h2><a class="more" href="#/quarter">산출 근거</a></div>', cap = feed?.payload.cap;
  if (view.record) return `${head}${planTable(rows, `${quarterLabel(view.record.quarter)} 모의 확정본 · ${dateText(view.record.asOf)} 기준`)}${review ? reviewTable(review, names, "표 2") : '<p class="fine">이 확정 명단에 대한 AI 검토는 아직 없습니다. 이전 검토안을 이어 쓰지 않습니다.</p>'}`;
  if (review) return `${head}${reviewTable(review, names)}<p class="fine">${cap.asOf > review.asOf ? `검토는 ${esc(dateText(review.asOf))} 종가를 보고 했습니다. 그 뒤 가격 변화는 반영하지 않았습니다. ` : ""}차이는 규칙안에서 벗어난 폭이며 사고팔 양이 아닙니다.</p>`;
  if (held) return `${head}${candidateTable(held)}<p class="fine">${esc(dateText(cap.asOf))} 자료로 본 후보이며 확정이 아닙니다. 같은 기준의 AI 검토안은 없습니다.</p>`;
  const top = quant?.payload?.status === "APPROXIMATE" ? quant.payload.candidates.slice(0, 5) : [], why = !["NOT_PUBLISHED", "WAITING"].includes(view.kind) ? "이번 분기 비중은 원장이 확정된 뒤에만 보여 줍니다." : feedFailure && feedFailure.code !== "NOT_PUBLISHED" ? "시총 상위 5곳은 불러오지 못했습니다." : !cap ? "시총 상위 5곳은 첫 게시 뒤에 나옵니다." : cap.state === "BLOCKED" ? "시총 상위 5곳은 검산에서 멈춰 보여 주지 않습니다." : "두 명단의 기준일이 오래돼 합치지 않습니다.";
  return `${head}<p class="state-line">${view.last ? `지금 보여 줄 확정 명단이 없습니다. 지난 확정본 · ${esc(quarterLabel(view.last.quarter))}은 <a href="#/quarter">산출 근거</a>에 있습니다.` : `${top.length ? `재무점수 상위 5곳(${esc(dateText(quant.payload.asOf))} 근사)은 ${top.map((x) => esc(x.ticker)).join(", ")}입니다. ` : ""}${why}`}</p>`;
}
// What would make the conclusion wrong, strongest first. A line appears only when
// its own source says so; the two research results are fixed citations.
// Match the exact publication verified by parseQuant. Any revision reopens the checks.
const REVIEWED_QUANT = "f58f5255ac1feb612d8c5147afd9f2b165001ef3c99c5de88145d00dd5f90c5c";
function filingReview(review, quant, now) {
  if (review !== AI_REVIEWS[0] || review.receipt !== null || review.reviewed !== "2026-12-28" ||
      review.asOf !== "2026-12-24" || quant?.payload?.asOf !== review.asOf ||
      quant.payload.status !== "APPROXIMATE" || quant.status?.latestSha256 !== REVIEWED_QUANT ||
      now < Date.parse("2026-12-28T00:00:00+09:00") || now >= sessionClose(quarterSession("2026Q4"))) return [];
  const sec = (path, label) => safeSourceLink("https://www.sec.gov/Archives/edgar/data/" + path, label, HEADLINE_HOSTS);
  return [
    ["ASML은 재무 순위로 뽑을 근거가 약합니다", "원장에 쓴 미국 등록분 8,773만 주는 2025년 말 전사 발행분 3억 8,542만 주의 22.8%입니다. 전사 재무와 범위를 맞추면 66.55점(3위)에서 53.06점(25위)으로 내려갑니다. 전사 기준 4~6위는 FCNCA 66.04점, CRUS 65.25점, PINS 63.28점입니다. AI안의 ASML 7%는 장비 경쟁력에 건 별도 판단입니다.", sec("937966/000162828026011378/asml-20251231.htm","연차보고서") + " · " + safeSourceLink(LINK(QUANT_PATH+"latest.json",quant.ref),"비교 원장",HEADLINE_HOSTS)],
    ["ADBE · 성장 둔화로 5%로 축소", "연간 반복매출은 9.5% 늘었지만 회사의 다음 해 성장 전망은 약 3%입니다. 2027 회계연도 예상 주당이익 중간값 21.35달러의 9.8배입니다. 유료 전환이 회복돼야 낮은 배수가 매력적입니다.", sec("796343/000079634326000177/adbeex991q426.htm","4분기 실적")],
    ["ANF · 환급 효과를 빼고 2%로 축소", "연간 예상 주당이익 중간값 13.80달러에서 관세 환급과 이자 2.15달러를 빼면 11.65달러입니다. 이익 배수는 13.5배에서 16.0배로 높아집니다.", sec("1018840/000101884026000052/q32026pressrelease.htm","3분기 실적")],
    ["CRM · 투자이익을 감안해 6% 유지", "연간 예상 주당이익 중간값 10.64달러에서 9개월 누적 전략투자 이익 효과 3.33달러를 단순 차감하면 7.31달러입니다. 이익 배수는 14.7배에서 약 21.4배가 됩니다.", sec("1108524/000110852426000258/crm-q3fy27xexhibit991.htm","3분기 실적")]
  ];
}
function riskItems(view, review, quant, states, now = Date.now()) {
  const items = [];
  if (review) items.push([review.theme ? `${review.theme.label}에 ${bps(reviewSums(review, review.theme.ids).to)}가 몰립니다` : "한쪽에 몰려 있습니다", review.risk]);
  items.push(["시총 5개는 과거에 QQQ를 앞섰습니다", "2014.4~2025.11 연복리 24.24%, QQQ 19.16%. 현재와 시총 산식이 다르고 여러 종목 수를 비교한 뒤 5개를 선택했습니다. 시총 5개 단독의 QQQ 대비 보정 p는 0.388입니다. 별도 실험인 QQQ 80% + 시총 5개 20%는 12개월 +0.89%p로 다중검정 보정 후 유의하지 않았습니다.", '<a href="#/backtest">보정 결과와 분기별 종목</a> · <a href="#/research/qqq-satellite-quant-v1">혼합 실험</a>']);
  if (view.record) items.push(["재무 5개의 차이가 전체 성과에 미치는 영향", "과거 근사 명단과 원본의 연 추적오차는 21.5%였습니다. 공식안과 시총 5개의 성과 차이로 재무 30%를 더한 효과를 확인합니다."]);
  const checked = filingReview(review, quant, now).length > 0;
  // Only a verified, fresh midweek preview may refer to the preceding final.
  for (const { name, bench, d } of states) {
    if (d.state !== "UNAVAILABLE_OR_BLOCKED" || !d.midweek || !d.last) continue;
    const last = d.last;
    const description = last.stockCount === 0
      ? `${name} ${bench}만 보유한 모의 기록입니다.`
      : `${name} 개별 종목 ${last.stockCount}개와 ${bench} ${pct(last.benchmarkWeightPct, 1)}를 기록했습니다.`;
    items.push([`${name} 주간 판단은 이번 주 확정 전입니다`,
      `${description} ${dateText(last.asOfDate)} 확정 기준입니다. 이번 주 미리보기는 분기 투자안에 반영하지 않습니다.`,
      '<a href="#decision">운영 판단 보기</a>']);
  }
  for (const h of headlineItems(quant, view, now).filter((x) => x.kind !== "경계" && !(checked && ["공시","자료"].includes(x.kind)))) items.push([h.title, h.body, h.sources.map((s) => safeSourceLink(s.url, s.label, HEADLINE_HOSTS)).join(" · ")]);
  return items;
}
const riskMarkup = (items) => `<ol class="risks">${items.map(([t, b, refs]) => `<li><h3>${esc(t)}</h3><p>${esc(b)}${refs ? ` ${refs}` : ""}</p></li>`).join("")}</ol>`;
function sourcesMarkup(items, feed) {
  return `<details class="trust"><summary>자료별 기준일과 상태</summary><table class="lines"><thead><tr><th scope="col">자료</th><th scope="col">기준일</th><th scope="col">상태</th></tr></thead><tbody>${items.map((i) => `<tr><th scope="row">${esc(i.name)}</th><td>${esc(i.at)}</td><td data-trust="${i.state}">${esc(i.text)}</td></tr>`).join("")}</tbody></table>${feed ? `<p class="fine">시장 자료 갱신 ${esc(kstText(time(feed.payload.generatedAt)))}(한국시간)</p>` : ""}</details>`;
}
const RULE_LINE = '<div class="mix" role="img" aria-label="시가총액 상위 5개사 70%, 재무점수 상위 5개사 30%"><span class="mix-cap"><b>70%</b> 시총 상위 5개사 · 각 14%</span><span class="mix-e"><b>30%</b> 재무점수 상위 5개사 · 각 6%</span></div>';

// ---------------------------------------------------------------------------
// Market summary. A row the feed does not carry says so; an index is never
// passed off as the ETF that tracks it.
// ---------------------------------------------------------------------------
function changeSince(points, days, relative) {
  const rows = observations(points), last = rows.at(-1);
  if (!last) return null;
  const cut = addDays(last.date, -days), prior = rows.filter((p) => p.date <= cut).at(-1);
  if (!prior || time(`${cut}T00:00:00Z`) - time(`${prior.date}T00:00:00Z`) > 10 * 864e5) return null;
  return relative ? (prior.value ? (last.value / prior.value - 1) * 100 : null) : last.value - prior.value;
}
function marketRows(site, feed = null) {
  const macro = new Map(macroIndicators(site).map((i) => [i.name, i])), index = new Map((site?.indices || []).map((i) => [i.symbol, i]));
  const raw = new Map((site?.macro?.US?.indicators || []).map((r) => [r[0], r])), detail = site?.details || {};
  const price = (label, symbol) => { const x = index.get(symbol); return x ? { label, value: number(x.last, x.digits ?? 2), week: moved(changeSince(x.history, 7, true), 1, "%"), month: moved(changeSince(x.history, 30, true), 1, "%"), at: x.asOf, late: x.freshnessStatus !== "CURRENT" } : { label, why: "시세 미수신" }; };
  const fed = new Map((feed?.payload.indicators || []).map((r) => [r.id, r])), stale = (r) => r.date < addDays(feed.payload.generatedAt.slice(0, 10), -5);
  const published = (label, id) => { const r = fed.get(id); if (!r) return null; const pp = r.unit === "PCT", step = (a, b) => pp ? moved(a, 2, "%p") : moved(b, 1, "%"); return { label, value: pp ? `${fmt(r.value, 2)}%` : r.unit === "USD" ? `$${fmt(r.value, 2)}` : `${number(r.value, 0)}원`, week: step(r.weekPp, r.weekPct), month: step(r.monthPp, r.monthPct), at: r.date, late: stale(r) }; };
  const fund = (label, ticker) => { const own = published(label, ticker); if (own) return own; const x = detail[ticker]; return x && finite(x.lastClose) ? { label, value: `$${fmt(x.lastClose, 2)}`, week: "—", month: "—", at: x.asOf, why: "종가만 제공, 기간 변화 미연동" } : { label, why: "시세 미연동" }; };
  const obs = (label, name, digits, suffix, changeSuffix, scale = 1) => { const x = macro.get(name); if (!x || !finite(x.transformedValue)) return { label, why: "자료 미수신" }; const c = (d) => { const v = changeSince(x.history, d, false); return finite(v) ? `${v > 0 ? "+" : ""}${(v * scale).toLocaleString("ko-KR", { minimumFractionDigits: digits, maximumFractionDigits: digits }).replace("-", "−")}${changeSuffix}` : "—"; }; return { label, value: `${number(x.transformedValue * scale, digits).replace("-", "−")}${suffix}`, week: c(7), month: c(30), at: x.observationDate, late: x.stale === true }; };
  const rate = (label, key) => { const own = published(label, `UST${parseInt(key, 10)}`); if (own) return own; const r = raw.get(key); return r ? { label, value: r[1], week: "—", month: "—", at: null, why: "현재값만 제공, 관측일 미기록" } : { label, why: "자료 미수신" }; };
  return [
    ["주식과 환율", [price("S&P 500 지수", "^GSPC"), price("나스닥 종합지수", "^IXIC"), price("코스피 지수", "^KS11"), price("원/달러", "KRW=X"), fund("QQQ", "QQQ"), fund("SPY", "SPY"), fund("SPMO", "SPMO"), fund("KODEX 200", "069500.KS")]],
    ["금리와 신용", [rate("미국 2년 금리", "2Y"), rate("미국 10년 금리", "10Y"), obs("10년−2년 금리차", "Yield_Curve", 2, "%p", "%p"), obs("하이일드 스프레드", "HY_Spread", 2, "%p", "%p"), obs("투자등급 스프레드", "IG_Spread", 2, "%p", "%p")]],
    ["변동성과 유동성", [obs("VIX", "VIX", 1, "", ""), obs("금융여건지수(NFCI)", "NFCI", 2, "", ""), obs("연준 총자산 13주 증가율", "Fed_Assets", 2, "%", "%p"), obs("연준 역레포", "RRP", 0, "억 달러", "억", 10), obs("재무부 일반계정", "TGA", 0, "억 달러", "억", 0.01), obs("M2 전년 대비", "M2", 1, "%", "%p")]],
    ["이익", [{ label: "이익 전망 수정", why: "수정 이력을 주는 자료원 미연동. 추정해 채우지 않음" }]],
  ];
}
function marketSummary(site, loading, compact = false, feed = null) {
  if (loading && !site) return '<p class="state-line">시장 자료를 읽고 있습니다. 파일이 커서 몇 초 걸립니다.</p>';
  if (sourceMode(site) !== "live") return '<p class="state-line">시장 자료를 불러오지 못했습니다. 이전 값으로 대신하지 않습니다.</p>';
  let groups = marketRows(site, feed);
  if (compact) { const keep = ["SPY", "QQQ", "SPMO", "KODEX 200", "원/달러", "미국 10년 금리", "하이일드 스프레드", "VIX"]; groups = [["", groups.flatMap((g) => g[1]).filter((r) => keep.includes(r.label))]]; }
  const off = groups.flatMap((g) => g[1]).filter((r) => !r.value);
  groups = groups.map(([name, rows]) => [name, rows.filter((r) => r.value)]).filter((g) => g[1].length);
  return `<table class="lines market-lines"><thead><tr><th scope="col">지표</th><th scope="col" class="num">현재</th><th scope="col" class="num">1주 변화</th><th scope="col" class="num">1개월 변화</th><th scope="col">기준일</th></tr></thead>${groups.map(([name, rows]) => `<tbody>${name ? `<tr class="group"><th scope="rowgroup" colspan="5">${esc(name)}</th></tr>` : ""}${rows.map((r) => `<tr><th scope="row">${esc(r.label)}<small class="at">${r.at ? esc(dateText(r.at)) : "관측일 미기록"}${r.late ? " · 지연" : ""}</small></th><td class="num now">${esc(r.value)}</td><td class="num">${esc(r.week)}</td><td class="num">${esc(r.month)}</td><td>${r.at ? esc(dateText(r.at)) : ""}${r.late ? ' <span class="late">지연</span>' : ""}${r.why ? `<small>${esc(r.why)}</small>` : ""}</td></tr>`).join("")}</tbody>`).join("")}</table>${off.length ? `<p class="fine">싣지 못한 지표: ${off.map((r) => `${esc(r.label)}(${esc(r.why)})`).join(", ")}</p>` : ""}`;
}
// Relative return by US industry fund. Two hues carry the sign, and the sign is
// printed beside every bar, so the colour is never the only cue.
function industryChart(feed, number = "그림 1") {
  const rows = [...(feed?.payload.industries || [])].sort((a, b) => b.monthVsSpyPp - a.monthVsSpyPp);
  if (!rows.length) return "";
  const max = Math.max(...rows.map((r) => Math.abs(r.monthVsSpyPp)), 1);
  return `<table class="diverge"><caption><b>${number}</b> 미국 산업 ETF의 SPY 대비 수익률, 1개월 · ${esc(dateText(rows[0].date))}</caption><thead><tr><th scope="col">산업</th><th scope="col" class="graph"></th><th scope="col" class="num">1개월</th><th scope="col" class="num">1주</th></tr></thead><tbody>${rows.map((r) => { const v = r.monthVsSpyPp, w = Math.abs(v) / max * 50; return `<tr><th scope="row">${esc(r.label)}</th><td class="graph"><span class="axis" aria-hidden="true"><i class="${v < 0 ? "neg" : "pos"}" style="width:${w.toFixed(1)}%;${v < 0 ? "right" : "left"}:50%"></i></span></td><td class="num now">${moved(v, 1, "%p")}</td><td class="num">${moved(r.weekVsSpyPp, 1, "%p")}</td></tr>`; }).join("")}</tbody></table>`;
}
// Two indices rebased to 100 on their first shared date. Labels are HTML so they
// keep their size when the plot shrinks; a pointer or arrow key reads any date.
const INDEX_LINES = [["^GSPC", "S&P 500", "a"], ["^KS11", "코스피", "b"]];
function indexChart(site, number = "그림 2") {
  if (sourceMode(site) !== "live") return "";
  const raw = INDEX_LINES.map(([symbol, label, cls]) => ({ label, cls, points: observations(site.indices?.find((x) => x.symbol === symbol)?.history) }));
  if (raw.some((l) => l.points.length < 30)) return "";
  const from = raw.map((l) => l.points[0].date).sort().at(-1), t0 = time(from), t1 = Math.max(...raw.map((l) => time(l.points.at(-1).date)));
  const lines = raw.map((l) => { const p = l.points.filter((x) => x.date >= from), base = p[0].value; return { ...l, points: p.map((x) => ({ date: x.date, v: x.value / base * 100 })) }; });
  const all = lines.flatMap((l) => l.points.map((p) => p.v)), step = [5, 10, 20, 50, 100].find((s) => (Math.max(...all) - Math.min(...all)) / s <= 5) || 200, lo = Math.floor(Math.min(...all) / step) * step, hi = Math.ceil(Math.max(...all) / step) * step;
  const x = (d) => (time(d) - t0) / (t1 - t0) * 100, y = (v) => (hi - v) / (hi - lo) * 100, ticks = Array.from({ length: Math.round((hi - lo) / step) + 1 }, (_, i) => lo + i * step);
  const end = lines.map((l) => ({ ...l, last: l.points.at(-1) })), monthText = (d) => `${d.slice(0, 4)}년 ${Number(d.slice(5, 7))}월`;
  return `<figure class="line-figure"><figcaption><b>${number}</b> S&amp;P 500과 코스피, ${esc(monthText(from))} = 100 <span class="key">${end.map((l) => `<i class="line ${l.cls}"></i>${esc(l.label)}`).join(" ")}</span></figcaption><div class="plot" data-plot="${esc(JSON.stringify({ t0, t1, lo, hi, lines: lines.map((l) => ({ label: l.label, cls: l.cls, points: l.points.map((p) => [p.date, Number(p.v.toFixed(1))]) })) }))}" tabindex="0" role="img" aria-label="${esc(end.map((l) => `${l.label} ${l.last.date} ${fmt(l.last.v, 1)}`).join(", "))}. 좌우 화살표로 날짜별 값을 봅니다.">
    ${ticks.map((t) => `<span class="grid" style="top:${y(t)}%"><em>${t}</em></span>`).join("")}<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">${lines.map((l) => `<polyline class="${l.cls}" vector-effect="non-scaling-stroke" points="${l.points.map((p) => `${x(p.date).toFixed(2)},${y(p.v).toFixed(2)}`).join(" ")}"/>`).join("")}</svg>${end.map((l) => `<span class="end" style="top:${y(l.last.v)}%"><b>${fmt(l.last.v, 0)}</b> ${esc(l.label)}</span>`).join("")}<span class="cursor" hidden></span><span class="tip" hidden></span></div><div class="plot-x"><span>${esc(from)}</span><span>${esc(end.map((l) => l.last.date).sort().at(-1))}</span></div></figure>`;
}
function readPlot(plot, share) {
  const d = JSON.parse(plot.dataset.plot), at = d.t0 + Math.max(0, Math.min(1, share)) * (d.t1 - d.t0), tip = plot.querySelector(".tip"), cursor = plot.querySelector(".cursor");
  const near = d.lines.map((l) => ({ ...l, p: l.points.reduce((a, b) => Math.abs(time(b[0]) - at) < Math.abs(time(a[0]) - at) ? b : a) })), pos = (time(near[0].p[0]) - d.t0) / (d.t1 - d.t0) * 100;
  tip.innerHTML = `<strong>${esc(near[0].p[0])}</strong>${near.map((l) => `<span><i class="line ${esc(l.cls)}"></i><b>${fmt(l.p[1], 1)}</b> ${esc(l.label)}</span>`).join("")}`;
  tip.hidden = cursor.hidden = false; cursor.style.left = `${pos}%`; tip.style.left = `${Math.max(12, Math.min(88, pos))}%`; plot.dataset.at = String(pos / 100);
}
function sectorTable(site, market) {
  if (sourceMode(site) !== "live") return "";
  const block = site.rotation?.[market], rows = block?.sectors || [];
  if (!rows.length) return '<p class="state-line">섹터 자료가 없습니다.</p>';
  return `<table class="lines"><caption>${market === "US" ? "미국 섹터 · SPY 대비" : "한국 섹터 · KODEX 200 대비"} · 상대강도 순 · ${esc(dateText((site.generatedAt || "").slice(0, 10)) || "")} 갱신</caption><thead><tr><th scope="col">섹터</th><th scope="col" class="num">1개월</th><th scope="col" class="num">3개월</th><th scope="col" class="num">상대강도</th><th scope="col">흐름</th></tr></thead><tbody>${[...rows].sort((a, b) => b.rsRatio - a.rsRatio).map((s) => `<tr><th scope="row">${esc(s.name)} <small>${esc(s.ticker || "")}</small></th><td class="num">${moved(s.ret1mPct, 1, "%")}</td><td class="num">${moved(s.ret3mPct, 1, "%")}</td><td class="num">${moved(s.rsRatio, 1, "")}</td><td>${esc(s.quadrant || "—")}</td></tr>`).join("")}</tbody></table>`;
}

function marketPage(site, loading, feed, feedFailure, now = Date.now()) {
  const index = indexChart(site, "그림 1"), industry = industryChart(feed, index ? "그림 2" : "그림 1");
  return `<header class="page-head"><h1 tabindex="-1">시장과 산업</h1><p class="brief-note">비중 규칙에는 들어가지 않는 참고 자료입니다.</p></header><section><h2>무엇이 바뀌었나</h2>${feedMarkup(feed, feedFailure, now)}</section><div class="pair charts"><div class="stack">${index}<h2>한국 섹터</h2>${sectorTable(site, "KR") || '<p class="state-line">섹터 자료를 불러오지 못했습니다.</p>'}</div><div>${industry}</div></div><section><h2>주요 지표</h2>${marketSummary(site, loading, false, feed)}</section>`;
}
// The first page, from the same parts whichever state the ledger is in.
function reportPage({ view, rows, quant, quantFailure = null, site, siteLoading = false, feed, feedFailure = null, states = [] }, now = Date.now(), reviews = AI_REVIEWS) {
  const open = ["NOT_PUBLISHED", "WAITING"].includes(view.kind), held = open ? candidateRows(feed, quant, now) : null, review = activeReview(view, feed, quant, now, reviews), names = knownNames(feed, quant, site);
  const items = trustItems(view, quant, quantFailure, site, siteLoading, states.map((s) => ({ name: s.name, loading: s.loading, ok: s.d.state !== "UNAVAILABLE_OR_BLOCKED", midweek: s.d.midweek === true, at: (s.d.receipt || (s.d.midweek && s.d.last))?.asOfDate })), now, feed, feedFailure);
  const industry = industryChart(feed, "그림 1"), index = indexChart(site, industry ? "그림 2" : "그림 1"), risks = riskItems(view, review, quant, states, now), known = view.kind !== "LOADING";
  return `${coverMarkup(view, rows, review, held, trustText(items), feed)}${deskStrip(view, feed, now)}<section class="block">${holdingsMarkup(view, rows, review, held, feed, quant, names, feedFailure)}</section>
    <section class="block"><div class="block-head"><h2>전향 성과 · 같은 날 출발한 전략</h2><a href="#/backtest">과거 백테스트 →</a></div>${performanceBlock(view,now)}
    ${!quantFailure && quant?.payload?.paper?.bookNames ? `<details class="trust"><summary>별도 실험 · 정량 5·10·20 및 AI 선정</summary><p>AI 선정 5개는 2026년 12월 28일에 먼저 시작했습니다. 시작월과 보유 규칙이 다른 장부끼리 누적 순위를 매기지 않습니다.</p>${aiPair(quant.payload)}${quantPaperMarkup(quant.payload)}</details>` : ""}
    <details class="trust"><summary>적립식 내 계좌와 비교하는 방법</summary><p>실제 입금일·금액을 동일하게 적용한 SPY와 원화 평가액을 비교합니다. 입출금 시점을 반영한 개인 수익률(XIRR)은 위 전략 수익률과 분리합니다. 계좌는 연결하지 않았습니다.</p></details></section>
    ${weeklyOverview(states)}
    ${known && !quantFailure && filingReview(review,quant,now).length ? `<section class="block"><h2>공시와 주식 수 검토 결과</h2><p class="fine">12월 28일 검토 · 12월 24일 종가 기준. 이익 조정은 참고용 추정입니다. 새 실적은 AI 판단에 반영했고 원래 재무점수는 다시 계산하지 않았습니다.</p>${riskMarkup(filingReview(review,quant,now))}</section>` : ""}
    <section class="block"><h2>백테스트 근거와 이번 분기의 점검 사항</h2>${quantFailure ? '<p class="state-line">재무점수 후보 자료를 불러오지 못했습니다. 확인할 일이 없다는 뜻이 아닙니다.</p>' : ""}${known ? riskMarkup(risks) : ""}</section>
    <section class="block"><div class="block-head"><h2>시장과 산업의 변화</h2><a class="more" href="#/market">전체 보기</a></div>${feedMarkup(feed, feedFailure, now, 3)}${industry || index ? `<div class="pair charts">${industry ? `<div>${industry}</div>` : ""}<div>${index}${marketSummary(site, siteLoading, true, feed)}</div></div>` : marketSummary(site, siteLoading, true, feed)}</section>
    <section class="block last"><h2>자료 기준</h2><p>확정 비중은 분기 원장에서만 읽습니다. 과거 백테스트와 다른 운용 버전이므로 그 성과를 이 명단의 성과로 옮겨 적지 않습니다.</p>${sourcesMarkup(items, feed)}</section>`;
}

// ---------------------------------------------------------------------------
// Basis page: how the list is made and what is on record
// ---------------------------------------------------------------------------
function evidenceRow(r, quant, commit) {
  const p = r.position, c = r.e ? quant?.payload?.candidates?.find((x) => x.ticker === p.label) : null;
  const signals = p.signals === null ? null : `${p.signals}개 확보${c && c.score === p.score ? ` · ${c.allSignals.map((s) => `${s.label} ${signed(s.points, 1, "점")}`).join(" · ")}` : ""}`;
  const events = c?.eventsAfterScore || [];
  const line = (k, v) => `<div><dt>${k}</dt><dd>${v}</dd></div>`;
  return `<details class="basis"><summary><b>${esc(r.label)}</b><span>${[r.cap ? `시총 ${r.capRank}위` : "", r.e ? `재무점수 ${r.eRank}위` : ""].filter(Boolean).join(" · ")}</span><span class="num">${bps(r.after)}</span></summary><dl>
    ${line("비중 구성", `${r.cap ? `시총 묶음 ${bps(r.cap)}` : ""}${r.cap && r.e ? " + " : ""}${r.e ? `재무점수 묶음 ${bps(r.e)}` : ""}${r.cap && r.e ? ". 같은 기업이라 합산" : ""}`)}
    ${r.e ? line("재무점수", finite(p.score) ? `${fmt(p.score, 1)}점` : "미제공") + line("신호", signals ? esc(signals) : "미제공") + line("반영한 공시", p.filingDate ? esc(p.filingDate) : "미제공") : ""}
    ${c?.missingSignals?.length ? line("빠진 자료", esc(c.missingSignals.join(", "))) : ""}
    ${c ? line("점수 뒤 공시", events.length ? events.slice(0, 4).map((e) => `${esc(e.filed)} ${safeSourceLink(e.url, e.label, ["www.sec.gov"])}`).join("<br>") : "확인된 공시 없음") : ""}
    ${line("근거 원장", [r.cap ? link(FEED_PATH.replace("site/", "caps.jsonl"), "시총 기록", commit) : "", r.e ? link(QUANT_PATH.replace("site/", "ledger.jsonl"), "재무점수 기록", commit) : ""].filter(Boolean).join(" · "))}</dl></details>`;
}
function concentrationMarkup(rows, site) {
  const held = rows.filter((r) => r.after), both = held.filter((r) => r.cap && r.e), top3 = [...held].sort((a, b) => b.after - a.after).slice(0, 3);
  const sector = new Map(); let known = 0;
  for (const r of held) {
    const s = r.label, f = site?.details?.[s]?.fundamentals?.sector;
    if (f) { sector.set(f, (sector.get(f) || 0) + r.after); known += r.after; }
  }
  const lead = [...sector.entries()].sort((a, b) => b[1] - a[1])[0];
  return `<table class="lines"><thead><tr><th scope="col">집중도</th><th scope="col">값</th></tr></thead><tbody><tr><th scope="row">기업 수</th><td>${held.length}개</td></tr><tr><th scope="row">두 묶음에 모두 든 기업</th><td>${both.length ? `${both.map((r) => esc(r.label)).join(", ")} · 합 ${bps(both.reduce((s, r) => s + r.after, 0))}` : "없음"}</td></tr><tr><th scope="row">상위 3개사</th><td>${bps(top3.reduce((s, r) => s + r.after, 0))} · ${top3.map((r) => esc(r.label)).join(", ")}</td></tr><tr><th scope="row">업종 집중</th><td>${lead ? `${esc(lead[0])} ${bps(lead[1])} · 업종을 확인한 비중 ${bps(known)}` : "업종 자료 미연동"}</td></tr></tbody></table>`;
}
const PANEL_KEYS = {official:"공식 70/30", cap:"시총 5", financial:"재무 5", SPY:"SPY", QQQ:"QQQ", SPMO:"SPMO", XLK:"XLK"};
const FIRST_CLOSE = "2027-01-04";
function validatePanel(p, digest, now = Date.now()) {
  if (!digest || p?.schema !== "forward-v1" || p.digest !== digest || !Array.isArray(p.series) ||
      p.series[0]?.day !== FIRST_CLOSE) return null;
  let last = null;
  for (const row of p.series) {
    if (!day(row?.day) || sessionClose(row.day) > now || [0,6].includes(new Date(row.day).getUTCDay()) ||
        (last && (row.day <= last || row.day > addDays(last, 7))) ||
        !Object.keys(PANEL_KEYS).every(k => finite(row[k]) && row[k] > 0 &&
          (last || row[k] === (["cap","financial","official"].includes(k) ? 99.75 : 99.9)))) return null;
    last = row.day;
  }
  return p.series;
}
function performanceBlock(view, now = Date.now()) {
  if (!view.recorded) return '<p class="state-line">확정 기록 0건. 수익률이 0%라는 뜻이 아니라 아직 측정을 시작하지 않았습니다.</p>';
  const rows = view.forward, end = rows?.at(-1);
  const head = `<p>확정 기록 ${view.recorded}건. ${end ? "" : "기록 이후 수익률은 아직 계산하지 않습니다. "}2027년 1월 4일 미국 종가부터 비교합니다(한국 1월 5일 06:00). 개인 입금일과 매매는 반영하지 않습니다.</p>`;
  const note = '<p class="fine">달러 기준 · 배당 반영 수정주가 · 세전 · 편도 주식 0.25%, ETF 0.10% 가정. 최초 매수 비용 포함. 분기마다 새 원장의 다음 거래일 종가에 교체하며 ETF는 보유합니다. 시세 정정 시 재계산합니다.</p>';
  const tr = Object.entries(PANEL_KEYS).map(([k,name]) => {
    let peak = 100, dd = 0;
    for (const r of rows || []) { peak = Math.max(peak,r[k]); dd = Math.min(dd, r[k]/peak - 1); }
    return `<tr><th scope="row">${name}</th><td class="num">${end ? signed(end[k]-100,2,"%") : "—"}</td><td class="num">${end && k !== "SPY" ? signed(end[k]-end.SPY,2,"%p") : "—"}</td><td class="num">${end ? pct(100*dd,2) : "—"}</td></tr>`;
  }).join("");
  const status = end ? `${end.day} 미국 종가까지${now - sessionClose(end.day) > 4*864e5 ? " · 갱신 지연" : ""}` :
    now < sessionClose(FIRST_CLOSE) ? "첫 종가 대기" : "동일 기간의 가격과 분기 기록 확인 필요";
  return head + `<table class="lines"><caption>${status}</caption><thead><tr><th>전략</th><th class="num">누적</th><th class="num">SPY 대비</th><th class="num">최대낙폭</th></tr></thead><tbody>${tr}</tbody></table>` + note;
}
function weeklyOverview(states) {
  const cards = states.map(s => {
    const r = s.d.state === "UNAVAILABLE_OR_BLOCKED" ? null : s.d.receipt;
    const c = s.champion?.state === "READY" ? s.champion.receipt : null;
    const a = c?.decisions.C1;
    return `<article><h3>${esc(s.name)} · ${esc(s.bench)}</h3>
      <p>${r ? `P1 · 지수 ${pct(r.benchmarkWeightPct,1)} / 종목 ${pct(r.stockWeightPct,1)} <small>${esc(r.asOfDate)}</small>` : s.d.midweek && s.d.last ? `P1 · 이번 주 확정 전 · 직전 확정 ${esc(s.d.last.asOfDate)}` : "P1 · 주간 판단 확인 중"}</p>
      ${a ? `<p>${a.holdings.map(h=>esc(h.ticker)+" "+pct(h.weightPct,2)).join(" · ") || "개별주 없음"}</p><p class="fine">잔여 ${pct(a.residualWeightPct,1)}는 C1 현금, C2 ${esc(s.bench)} · ${esc(c.asOfDate)}</p>` : '<p class="fine">C1·C2 비교 비중 미확인</p>'}</article>`;
  }).join("");
  return `<section class="block"><div class="block-head"><h2>한·미 주간 비교</h2><a href="#decision">운영 판단 →</a></div>
    <p>${states.length === 2 && states.every(s=>s.d.state !== "UNAVAILABLE_OR_BLOCKED" && s.d.receipt?.stockCount===0) ? "주간 운영 판단은 두 시장 모두 지수 ETF 100%입니다. " : ""}주간 전략은 미국 공식 70/30 비중을 바꾸지 않습니다.</p>
    <div class="desk-pair">${cards}</div><div class="desk-links"><a href="#institutional">기관 13F</a><a href="#watchlist">관찰 종목</a><a href="#quant">정량 후보</a><a href="#performance">주간 성과</a><a href="#/research">연구 근거</a></div></section>`;
}
function briefing(feed, now) {
  const news = feed.payload.news;
  if (feedAge(feed,now) > FEED_LATE_DAYS || now < time("2026-12-31T22:00:00Z") ||
      now >= time("2027-01-07T15:00:00Z") || feed.payload.generatedAt < "2026-12-31T21:00:00Z") return news;
  return [
    {kind:"MARKET",eventDate:"2026-12-31",title:"미국 3대 지수, 나흘 연속 하락 마감",
     fact:"로이터는 연말 증시의 부담으로 통화 긴축과 AI 투자 불확실성을 짚었습니다.",
     meaning:"대형 기술주가 동시에 약해지면 시총 70%가 함께 흔들립니다. AI 투자 비용 대비 매출과 현금흐름을 봅니다.",
     counter:"나흘간의 하락만으로 장기 수익성을 판단하기 어렵습니다.",next:"대형 기술주 실적 발표에서 설비투자와 잉여현금흐름을 함께 확인합니다.",
     source:{url:"https://www.reuters.com/business/wall-st-set-weakest-year-since-2022-ai-jitters-rate-hikes-dent-appetite-2026-12-31/",label:"Reuters · 미국 증시 마감"}},
    {kind:"MACRO",eventDate:"2026-12-31",title:"금리 시장은 상반기 세 차례 인상 가능성에 주목",
     fact:"로이터가 보도한 12월 31일 시장 예상은 회당 0.25%p 인상입니다.",
     meaning:"장기금리가 오르면 먼 미래의 이익에 높은 가격을 지불하는 성장주가 부담을 받습니다.",
     counter:"연준의 결정은 아직 미정입니다. 물가가 둔화하면 시장 예상도 바뀝니다.",next:"근원 물가와 미국 2년·10년 금리, 신용 스프레드가 함께 오르는지 확인합니다.",
     source:{url:"https://www.reuters.com/business/traders-expect-three-fed-rate-hikes-by-june-inflation-risks-rise-2026-12-31/",label:"Reuters · 금리 시장"}}
  ].concat(news);
}
function aiPair(p) {
  const b = p.paper.evaluation?.books?.AI_EDGE_01_TOP5;
  if (p.paper.aiEdge01 !== "APPROVED" || !b || b.incomplete || !finite(b.returnPct)) return "";
  const pairs = ["SPY","QQQ"].flatMap(k => {
    const e = b.pairedEtf?.[k];
    return e && !e.incomplete && e.start===b.start && e.end===b.end && finite(e.returnPct) ?
      [k+" 대비 "+signed(b.returnPct-e.returnPct,2,"%p")] : [];
  });
  return pairs.length ? `<p>AI 5개 · ${esc(b.start)}~${esc(b.end)} · ${pairs.join(" · ")}</p>` : "";
}
function deskStrip(view, feed, now) {
  const items = feed && feedAge(feed,now) <= FEED_LATE_DAYS ? latestStories(briefing(feed,now),3) : [];
  return `<div class="desk-pair desk-strip"><article><h2>공식 투자안 · 분기 리밸런싱</h2>
    <p>시총 5개 70% + 재무 5개 30% · 중복 기업 합산</p>
    <p class="fine">${view.kind === "RECORDED" ? `${esc(view.record.executionSession)} 미국 종가 적용 · 다음 기준일 ${esc(view.review)}` : "이번 분기 확정 전"} · <a href="#/quarter">산출 근거</a> · <a href="#/scenario">시나리오별 수익·낙폭 →</a></p></article>
    <article><h2>시장 브리핑</h2>${items.map(n=>`<p><small>${dateText(n.eventDate)}</small> ${esc(n.title)}</p>`).join("") || "<p>최신 기사 확인 전</p>"}<a href="#/market">시장·산업 전체 →</a></article></div>`;
}
function latestStories(news, limit) {
  const sorted = [...news].sort((a,b)=>b.eventDate.localeCompare(a.eventDate));
  const kinds = new Set(), first = [], rest = [];
  for (const n of sorted) {
    (kinds.has(n.kind) ? rest : first).push(n);
    kinds.add(n.kind);
  }
  return first.concat(rest).slice(0,limit);
}

function capMarkup(feed) {
  const c = feed?.payload.cap, T = (v) => `${fmt(v / 1e12, 2)}조 달러`;
  const versus = '<p class="fine">과거 연구(#437)는 분기 직전 주의 S&P 500 비중 근사치를 분기말 종가로 고쳐 썼고 2026년 8월에 자료가 끊겼습니다. 지금은 발행사 전체 시총을 씁니다. 다시 계산한 2024년 4분기부터 2026년 1분기까지 여섯 분기는 순서까지 같았고, 2026년 2분기 원본의 1위 워터스는 자료 오류였습니다. <a href="#/research/qqq-satellite-quant-v1">연구 보기</a></p>';
  if (!c) return `<p class="state-line">첫 게시 전이거나 자료를 불러오지 못했습니다.</p>${versus}`;
  if (c.state === "BLOCKED") return `<p class="state-line">${esc(dateText(c.asOf))} 자료가 검산을 통과하지 못해 명단을 보여 주지 않습니다. 사유 <code>${esc(c.reasons.join(", "))}</code></p>${versus}`;
  return `<p>${esc(dateText(c.asOf))} 종가 기준입니다. ${c.state === "READY" ? "SEC에 신고한 주식 수에 종가를 곱해 다시 계산했고 5곳 모두 5% 안에서 맞았습니다." : "SEC 자료를 아직 읽지 못해 다시 계산하지 못한 명단입니다."}</p><table class="lines cand"><thead><tr><th scope="col">기업</th><th scope="col" class="num">시총</th><th scope="col" class="num">다시 계산</th><th scope="col">주식 수 신고</th></tr></thead><tbody>${[...c.top, ...c.next].map((r) => `<tr${r.rank > 5 ? ' class="off"' : ""}><th scope="row">${r.rank}위 ${esc(r.ticker)}<small>${esc(r.name)}</small></th><td class="num now">${T(r.mcap)}</td><td class="num">${r.check ? T(r.check.mcap) : "—"}</td><td>${r.check ? `${esc(r.check.form)} · ${esc(dateText(r.check.filed))}` : "주식 수 신고값 없음"}</td></tr>`).join("")}</tbody></table>${versus}`;
}
function quarterPage(bundle, view, rows, quant, site, feed = null, now = Date.now(), reviews = AI_REVIEWS) {
  const r = view.record, p = bundle?.latest, stamp = (s) => s ? `${kstText(time(s))}` : "—";
  const lastRows = view.last ? planNames(planRows(view.last, bundle.history.find((h) => h.quarter === view.last.previousQuarter), view.last.changes.length > 0 && view.last.previousQuarter === previousQuarterOf(view.last.quarter)), quant, feed, site) : [];
  const c = quant?.payload?.companyBasisLists, top = quant?.payload?.candidates?.slice(0, 5) || [], next = quant?.payload?.candidates?.[5];
  return `<p class="back"><a href="#/">리포트</a></p><header class="page-head" data-kind="${view.kind}"><p class="kicker">산출 근거 · ${esc(quarterLabel(view.quarter))} · ${PLAN_STATUS[view.kind]}</p><h1 tabindex="-1">${esc(view.title)}</h1><p class="brief-note">${esc(view.note)}</p></header>
    ${r ? `<section aria-label="비중 비교">${bundle.comparable ? "" : `<p class="state-line">직전 확정본이 ${view.last ? `${esc(quarterLabel(view.last.quarter))}이라 바로 앞 분기가 아닙니다` : "없습니다"}. 변화는 계산하지 않습니다.</p>`}${planTable(rows, `${quarterLabel(r.quarter)} 모의 확정본`)}<p class="fine">변화는 직전 확정 목표와의 차이입니다. 계좌에서 사고팔 양이 아닙니다.</p></section>
    <section><h2>얼마나 몰려 있나</h2>${concentrationMarkup(rows, site)}</section>
    <section><h2>기업별 근거</h2>${rows.filter((x) => x.position).map((x) => evidenceRow(x, quant, bundle.commit)).join("")}</section>` : ""}
    ${view.last ? `<section class="past"><h2>지난 확정본 · ${esc(quarterLabel(view.last.quarter))}</h2><p>${esc(dateText(view.last.asOf))} 종가 기준입니다. 이번 분기 명단이 아닙니다.</p>${view.base ? `<details><summary>지난 확정본 전체 보기</summary>${planTable(lastRows, `${quarterLabel(view.last.quarter)} 모의 확정본`)}</details>` : planTable(lastRows, `${quarterLabel(view.last.quarter)} 모의 확정본`)}</section>` : ""}
    <section><h2>명단을 정하는 규칙</h2>${RULE_LINE}<p>3·6·9·12월의 마지막 미국 거래일 종가로 다시 정합니다. 두 묶음에 같은 기업이 있으면 비중을 합쳐 20%로 두고 다른 기업으로 채우지 않습니다. 분기 중간의 후보는 확정 명단을 바꾸지 않습니다.</p><p>이 운용 버전(<code>${PLAN_RULE}</code>)은 과거 백테스트와 다릅니다. 백테스트는 2026년 8월에 끊긴 S&P 500 비중 근사치로, 지금은 매일 계산하는 발행사 전체 시총으로 상위 5개를 고릅니다. 그래서 백테스트 성과를 이 명단의 성과로 옮겨 적지 않습니다.</p></section>
    <section><h2>시총 묶음 70%: 현재 상위 5개사</h2>${capMarkup(feed)}</section>
    <section><h2>재무점수 묶음 30%: 현재 상위 5개사</h2>${top.length ? `<p>${esc(dateText(quant.payload.asOf))} 자료의 근사 계산입니다. 확정 명단이 아닙니다.</p><table class="lines"><thead><tr><th scope="col">기업</th><th scope="col" class="num">점수</th><th scope="col">반영한 공시</th><th scope="col">회사 전체 주식 기준</th></tr></thead><tbody>${[...top, next].filter(Boolean).map((x) => `<tr${x.rank === 6 ? ' class="off"' : ""}><th scope="row">${x.rank}위 ${esc(x.ticker)}</th><td class="num now">${fmt(x.score, 1)}</td><td>${esc(x.filings.quarterFiled || `${x.filings.annualFiled || "없음"} (연간)`)}</td><td>${c ? (c.top5.includes(x.ticker) ? "5위 안" : `5위 밖${finite(x.companyBasis?.rank) ? ` · ${x.companyBasis.rank}위` : ""}`) : "미제공"}</td></tr>`).join("")}</tbody></table><p class="fine">회사 전체 주식 기준은 비교용입니다. 규칙은 바꾸지 않습니다. <a href="#quant">20위까지의 신호별 점수</a></p>` : '<p class="state-line">후보 자료가 없습니다.</p>'}</section>
    <section><h2>성과와 과거 연구</h2>${performanceBlock(view)}<p>과거 시뮬레이션은 기록 이후 성과와 섞지 않습니다. <a href="#/method">70/30 조합의 과거 결과와 한계</a>를 함께 보세요.</p><ul class="refs"><li><a href="#/research/qqq-satellite-quant-v1">시총 상위 5개사: QQQ에 20% 더한 계좌가 12개월 +0.89%p, 다중검정 뒤 유의하지 않음</a></li><li><a href="#/research/top5-free-data-ops-v1">재무점수 상위 5개사: 근사 명단의 추적오차가 연 21.5%</a></li></ul></section>
    ${reviewArchive(activeReview(view, feed, quant, now, reviews), knownNames(feed, quant, site), now, reviews)}
    ${p ? `<section><h2>기록 시각</h2><table class="lines kv"><tbody>${[["원장 기준일", p.asOf || "—"], ["정보 마감", stamp(p.cutoffAt)], ["계산", stamp(p.generatedAt)], ["게시", stamp(p.publishedAt)], ["다음 거래일", p.executionSession || "—"], ["규칙 버전", p.ruleVersion], ["시총 기준", p.capUniverse || "—"], ["참고", p.warnings.map((w) => PLAN_WARNING[w] || w).join(", ") || "없음"]].map(([k, v]) => `<tr><th scope="row">${k}</th><td>${esc(v)}</td></tr>`).join("")}</tbody></table><p class="fine">시각은 한국시간입니다. 종가를 본 뒤 같은 종가에 샀다고 가정하지 않습니다. ${link(PLAN_PATH + "latest.json", "이번 자료 원문", bundle.commit)} · ${link(PLAN_PATH + "history.json", "확정 기록 전체", bundle.commit)}</p></section>` : ""}`;
}

// ---------------------------------------------------------------------------
// Research lab. The index is generated by scripts/build_research_index.py and
// accepted only when its bytes match the digest below, wherever they came from.
// ---------------------------------------------------------------------------
const INDEX_PATH = "docs/research-index/research-index.json";
const INDEX_SHA256 = "fa0195a38d60120c5c2fef6e4d47bb3971d6d62ea9bdea9cd94ea3b80f2283c9";
async function loadResearchIndex() {
  // Pages publishes only the three page files and site-data.json, so the hosted
  // site reads the index from the repository; a local checkout reads its own copy.
  const local = typeof location !== "undefined" && !location.hostname.endsWith("github.io");
  const sources = [...(local ? [INDEX_PATH] : []), RAW("main", INDEX_PATH)];
  let mismatch = false;
  for (const url of sources) {
    let bytes;
    try { bytes = await getBytes(url); } catch (_) { continue; }
    if ((await sha256(bytes)) !== INDEX_SHA256) { mismatch = true; continue; }
    const index = JSON.parse(decode(bytes));
    if (index.schema !== "research-index-v1" || !Array.isArray(index.studies)) throw Object.assign(new Error("연구 색인 형식 오류"), { code: "INVALID" });
    return index;
  }
  throw Object.assign(new Error("연구 색인을 찾지 못했습니다"), { code: mismatch ? "INVALID" : "NOT_FOUND" });
}
const LAB_FILTERS = ["market", "theme", "sector", "stage", "adoption"];
const MARKET_LABEL = { US: "미국", KR: "한국" };
// A dated research example, independent of live positions and publication state.
function impactExample(spread) {
  const gap = Math.max(-30, Math.min(30, Number(spread) || 0));
  return `두 묶음의 수익률 차이 ${gap > 0 ? "+" : ""}${gap}%p → 전체 수익률 차이 ${gap > 0 ? "+" : ""}${(gap * 0.15).toFixed(2)}%p`;
}
/* HISTORICAL_PANEL */
const HISTORY_PANEL = {"quarters":[{"date":"2014-03-31","end":201406,"cap":["AAPL","XOM","MSFT","JNJ","WFC"],"fin":[["WU",10,91461],["FLEX",12,80329],["LHX",12,25582],["DILLARDS INC CL A",13,49429],["IBM",12,12490]],"returns":[8.66276,8.08607,10.00838,5.15906,7.40542]},{"date":"2014-06-30","end":201409,"cap":["XOM","MSFT","JNJ","WFC","CVX"],"fin":[["LHX",12,25582],["FLEX",12,80329],["WU",10,91461],["DILLARDS INC CL A",13,49429],["BALL",12,57568]],"returns":[-1.94542,-0.10308,-6.24421,1.13472,5.44672]},{"date":"2014-09-30","end":201412,"cap":["AAPL","XOM","MSFT","JNJ","WFC"],"fin":[["LHX",12,25582],["IBM",12,12490],["INTC",13,59328],["WU",10,91461],["NVDA",13,86580]],"returns":[3.15769,2.89026,3.78169,4.90026,4.90406]},{"date":"2014-12-31","end":201503,"cap":["AAPL","XOM","MSFT","JNJ","WFC"],"fin":[["WU",10,91461],["INTC",13,59328],["LHX",12,25582],["NTAP",13,82598],["DILLARDS INC CL A",13,49429]],"returns":[-0.81821,-1.86715,1.62932,0.88127,2.51124]},{"date":"2015-03-31","end":201506,"cap":["AAPL","XOM","GE","MSFT","WFC"],"fin":[["INTC",13,59328],["LHX",12,25582],["WU",10,91461],["NTAP",13,82598],["LMT",11,21178]],"returns":[1.44701,4.14885,-4.85728,0.20411,1.6253]},{"date":"2015-06-30","end":201509,"cap":["AAPL","XOM","MSFT","GE","WFC"],"fin":[["DILLARDS INC CL A",13,49429],["INTC",13,59328],["JCI",11,45356],["JBL",13,79094],["NTAP",13,82598]],"returns":[-6.47635,-6.58208,-6.22964,-6.42393,-4.7282]},{"date":"2015-09-30","end":201512,"cap":["AAPL","GE","MSFT","XOM","WFC"],"fin":[["DILLARDS INC CL A",13,49429],["INTC",13,59328],["JBL",13,79094],["LHX",12,25582],["BROCADE COMMUNICATIONS SYS INC COM",13,86881]],"returns":[8.36562,11.75971,0.44606,7.0204,10.26106]},{"date":"2015-12-31","end":201603,"cap":["AAPL","MSFT","GE","XOM","AMZN"],"fin":[["TDC",13,92293],["JCI",11,45356],["DXC",13,40125],["JBL",13,79094],["INTC",13,59328]],"returns":[0.16892,0.52308,-0.65745,1.32929,-2.08839]},{"date":"2016-03-31","end":201606,"cap":["AAPL","XOM","MSFT","FB","JNJ"],"fin":[["INTC",13,59328],["AAPL",13,14593],["CTAS",13,23660],["NTAP",13,82598],["DXC",13,40125]],"returns":[2.97975,1.334,6.81986,2.45684,-1.25785]},{"date":"2016-06-30","end":201609,"cap":["AAPL","GOOGL","MSFT","AMZN","JNJ"],"fin":[["EBAY",13,86356],["AAPL",13,14593],["CITRIX SYS INC COM",12,82686],["TER",13,51369],["CTAS",13,23660]],"returns":[13.77755,12.06898,17.76421,3.77732,10.67272]},{"date":"2016-09-30","end":201612,"cap":["AAPL","MSFT","AMZN","FB","JNJ"],"fin":[["EBAY",13,86356],["DOW CHEM CO COM",13,20626],["AAPL",13,14593],["VMWARE INC CL A COM",13,92257],["DXC",12,40125]],"returns":[-0.15245,-2.30372,4.86716,3.95169,0.09298]},{"date":"2016-12-30","end":201703,"cap":["AAPL","XOM","MSFT","AMZN","FB"],"fin":[["EBAY",13,86356],["NTAP",13,82598],["AAPL",13,14593],["CITRIX SYS INC COM",12,82686],["INTC",13,59328]],"returns":[13.31849,12.79203,14.54691,5.92117,11.96437]},{"date":"2017-03-31","end":201706,"cap":["AAPL","XOM","MSFT","AMZN","FB"],"fin":[["STX",11,89641],["EBAY",13,86356],["ASML",12,81472],["TXN",13,15579],["TESORO CORP COM",13,37284]],"returns":[2.82951,4.1253,-0.194,3.07083,4.25659]},{"date":"2017-06-30","end":201709,"cap":["AAPL","GOOGL","MSFT","AMZN","FB"],"fin":[["STX",11,89641],["CDNS",12,11403],["TXN",13,15579],["TDC",13,92293],["LVS",13,90505]],"returns":[6.80023,6.55748,7.36665,4.41554,5.90554]},{"date":"2017-09-29","end":201712,"cap":["AAPL","GOOGL","XOM","MSFT","FB"],"fin":[["STX",11,89641],["CDNS",12,11403],["NTAP",13,82598],["LVS",13,90505],["TXN",13,15579]],"returns":[10.7513,7.90557,17.39133,6.76431,7.31233]},{"date":"2017-12-29","end":201803,"cap":["AAPL","GOOGL","MSFT","AMZN","FB"],"fin":[["CDNS",12,11403],["LIBERTY GLOBAL PLC SHS CL C",10,90866],["STX",11,89641],["TXN",13,15579],["XILINX INC COM",13,76201]],"returns":[4.21718,3.8027,5.18429,-0.9953,2.9724]},{"date":"2018-03-29","end":201806,"cap":["AAPL","AMZN","MSFT","BRK-B","FB"],"fin":[["RACE",11,15735],["STX",11,89641],["CDNS",12,11403],["BN",11,85259],["STM",12,81132]],"returns":[8.99487,10.25153,6.06267,3.55244,7.42355]},{"date":"2018-06-29","end":201809,"cap":["AAPL","AMZN","GOOGL","MSFT","FB"],"fin":[["STX",11,89641],["INTC",13,59328],["INTU",13,78975],["CDW",12,13949],["CITRIX SYS INC COM",12,82686]],"returns":[7.05649,9.52753,1.29072,7.65115,8.43249]},{"date":"2018-09-28","end":201812,"cap":["AAPL","AMZN","GOOGL","MSFT","BRK-B"],"fin":[["STX",11,89641],["INTC",13,59328],["ADSK",12,85631],["INTU",13,78975],["LRCX",13,48486]],"returns":[-15.31946,-16.84625,-11.75695,-13.53213,-16.73321]},{"date":"2018-12-31","end":201903,"cap":["MSFT","AAPL","GOOGL","AMZN","FB"],"fin":[["STX",12,89641],["INTC",13,59328],["ADSK",12,85631],["RCL",12,79145],["MAXIM INTEGRATED PRODS INC COM",13,11896]],"returns":[18.38944,19.04454,16.86088,13.52605,16.67766]},{"date":"2019-03-29","end":201906,"cap":["MSFT","AAPL","AMZN","GOOGL","BRK-B"],"fin":[["INTC",13,59328],["ADSK",12,85631],["CITRIX SYS INC COM",12,82686],["STX",12,89641],["V",10,92611]],"returns":[3.34142,4.50563,0.62494,4.22865,4.17061]},{"date":"2019-06-28","end":201909,"cap":["MSFT","AMZN","AAPL","GOOGL","FB"],"fin":[["NXPI",11,12084],["CITRIX SYS INC COM",12,82686],["ADSK",12,85631],["MTCH",12,15850],["TER",13,51369]],"returns":[3.58492,2.77997,5.46314,1.75437,1.31233]},{"date":"2019-09-30","end":201912,"cap":["MSFT","AAPL","GOOGL","AMZN","FB"],"fin":[["NXPI",11,12084],["AVGO",12,93002],["QORVO INC COM",13,85035],["MTCH",12,15850],["HLF",11,90516]],"returns":[18.43117,15.31768,25.69597,8.98762,12.84942]},{"date":"2019-12-31","end":202003,"cap":["AAPL","MSFT","GOOGL","AMZN","FB"],"fin":[["ORCL",12,10104],["AVGO",12,93002],["MTCH",12,15850],["CITRIX SYS INC COM",12,82686],["HLF",11,90516]],"returns":[-9.32893,-7.88912,-12.68847,-19.4477,-10.25551]},{"date":"2020-03-31","end":202006,"cap":["MSFT","AAPL","AMZN","GOOGL","FB"],"fin":[["VMWARE INC CL A COM",12,92257],["AVGO",12,93002],["AAPL",13,14593],["INTC",13,59328],["HLF",11,90516]],"returns":[34.36906,34.55443,33.93654,20.16179,30.26815]},{"date":"2020-06-30","end":202009,"cap":["AAPL","MSFT","AMZN","GOOGL","FB"],"fin":[["INTC",13,59328],["VMWARE INC CL A COM",12,92257],["MU",13,53613],["SWKS",13,45911],["CHKP",12,83639]],"returns":[8.64056,12.7158,-0.86834,9.03831,12.21325]},{"date":"2020-09-30","end":202012,"cap":["MSFT","AMZN","GOOGL","FB","BRK-B"],"fin":[["MU",13,53613],["INTC",13,59328],["SWKS",13,45911],["CHKP",12,83639],["AAPL",13,14593]],"returns":[11.0409,8.32118,17.3869,12.11851,13.12577]},{"date":"2020-12-31","end":202103,"cap":["AAPL","MSFT","AMZN","GOOGL","FB"],"fin":[["SWKS",13,45911],["MU",13,53613],["TXN",13,15579],["CHKP",12,83639],["WSM",13,83011]],"returns":[9.36576,3.67413,22.64623,6.35179,1.84645]},{"date":"2021-03-31","end":202106,"cap":["AAPL","MSFT","AMZN","GOOGL","FB"],"fin":[["EBAY",12,86356],["TROW",11,10138],["SWKS",13,45911],["GOOG",1,14542],["LOGI",12,84621]],"returns":[14.83564,15.00121,14.44932,8.35932,11.19017]},{"date":"2021-06-30","end":202109,"cap":["AAPL","MSFT","AMZN","GOOGL","FB"],"fin":[["TROW",11,10138],["GOOG",1,14542],["EBAY",12,86356],["MSFT",13,10107],["QORVO INC COM",13,85035]],"returns":[1.10716,2.05987,-1.11583,0.57345,1.10796]},{"date":"2021-09-30","end":202112,"cap":["AAPL","MSFT","GOOGL","AMZN","FB"],"fin":[["GOOG",1,14542],["TROW",11,10138],["GDDY",12,15315],["MSFT",13,10107],["QORVO INC COM",13,85035]],"returns":[10.17301,10.81948,8.66458,11.06602,11.28565]},{"date":"2021-12-31","end":202203,"cap":["AAPL","MSFT","GOOGL","AMZN","TSLA"],"fin":[["GOOG",1,14542],["AAPL",13,14593],["KNX",12,12473],["QORVO INC COM",13,85035],["MSFT",13,10107]],"returns":[-5.1434,-2.90311,-10.37074,-4.61447,-8.76256]},{"date":"2022-03-31","end":202206,"cap":["AAPL","MSFT","GOOGL","AMZN","TSLA"],"fin":[["GOOG",1,14542],["FDS",13,83597],["QCOM",13,77178],["DECK",13,79686],["FTNT",13,93132]],"returns":[-22.97727,-26.42069,-14.94264,-16.11026,-22.5413]},{"date":"2022-06-30","end":202209,"cap":["AAPL","MSFT","GOOGL","TSLA","BRK-B"],"fin":[["DECK",13,79686],["QCOM",13,77178],["FDS",13,83597],["CDNS",13,11403],["SNPS",13,77357]],"returns":[0.80511,-0.92911,4.85163,-4.93117,-4.474]},{"date":"2022-09-30","end":202212,"cap":["AAPL","MSFT","GOOGL","AMZN","BRK-B"],"fin":[["QCOM",13,77178],["FDS",13,83597],["CDNS",13,11403],["AAPL",13,14593],["SNPS",13,77357]],"returns":[-3.23722,-4.17469,-1.04978,7.56093,-0.12814]},{"date":"2022-12-30","end":202303,"cap":["AAPL","MSFT","GOOGL","AMZN","BRK-B"],"fin":[["FDS",13,83597],["AAPL",13,14593],["CDNS",13,11403],["LULU",13,92203],["QCOM",13,77178]],"returns":[17.80009,17.59316,18.28292,7.45823,20.71009]},{"date":"2023-03-31","end":202306,"cap":["AAPL","MSFT","GOOGL","AMZN","TSLA"],"fin":[["EBAY",13,86356],["META",13,13407],["AAPL",13,14593],["SLAB",13,87812],["DECK",13,79686]],"returns":[18.05315,20.66781,11.95228,8.68036,15.2671]},{"date":"2023-06-30","end":202309,"cap":["AAPL","MSFT","GOOGL","AMZN","NVDA"],"fin":[["ETSY",12,15291],["ADBE",12,75510],["CARR",12,19285],["META",13,13407],["GOOGL",13,90319]],"returns":[-1.10541,-1.90634,0.76342,-3.22416,-2.87785]},{"date":"2023-09-29","end":202312,"cap":["AAPL","MSFT","GOOGL","AMZN","NVDA"],"fin":[["ETSY",12,15291],["TROW",11,10138],["WIX",11,14326],["META",13,13407],["ADBE",12,75510]],"returns":[15.88745,14.39403,19.3721,11.63963,14.59339]},{"date":"2023-12-29","end":202403,"cap":["AAPL","MSFT","GOOGL","AMZN","NVDA"],"fin":[["ETSY",12,15291],["GOOGL",13,90319],["META",13,13407],["TROW",11,10138],["ADBE",12,75510]],"returns":[17.17575,22.089,5.71151,10.3901,8.56543]},{"date":"2024-03-28","end":202406,"cap":["MSFT","AAPL","NVDA","GOOGL","AMZN"],"fin":[["BLDR",12,90720],["GOOGL",13,90319],["ADBE",12,75510],["META",13,13407],["QCOM",13,77178]],"returns":[14.22329,18.76251,3.63177,4.37908,8.07673]},{"date":"2024-06-28","end":202409,"cap":["GOOGL","MSFT","AAPL","AMZN","META"],"fin":[["BLDR",12,90720],["STX",11,89641],["APP",12,20894],["META",13,13407],["LRCX",13,48486]],"returns":[6.62225,1.55938,18.43561,5.75134,2.0133]},{"date":"2024-09-30","end":202412,"cap":["AAPL","MSFT","NVDA","GOOGL","AMZN"],"fin":[["BLDR",12,90720],["STX",11,89641],["LRCX",13,48486],["FCNCA",10,10777],["QCOM",13,77178]],"returns":[3.46195,9.53824,-10.71608,2.49103,4.91411]},{"date":"2024-12-31","end":202503,"cap":["AAPL","NVDA","MSFT","GOOGL","AMZN"],"fin":[["LRCX",13,48486],["QCOM",13,77178],["BLDR",12,90720],["FCNCA",10,10777],["GOOGL",13,90319]],"returns":[-12.70919,-14.55808,-8.39509,-4.26688,-8.13932]},{"date":"2025-03-31","end":202506,"cap":["AAPL","MSFT","NVDA","AMZN","GOOGL"],"fin":[["VRSK",12,93089],["FCNCA",10,10777],["LOGI",12,84621],["GOOGL",13,90319],["META",13,13407]],"returns":[17.50946,20.07193,11.53036,10.77719,17.77267]},{"date":"2025-06-30","end":202509,"cap":["NVDA","MSFT","AAPL","AMZN","GOOGL"],"fin":[["LOGI",12,84621],["ADBE",13,75510],["ASML",12,81472],["GOOGL",13,90319],["QCOM",13,77178]],"returns":[16.46629,16.9258,15.39412,8.12123,8.95981]},{"date":"2025-09-30","end":202511,"cap":["NVDA","MSFT","AAPL","GOOGL","AMZN"],"fin":[["ASML",12,81472],["ADBE",13,75510],["WST",13,62498],["AMAT",13,14702],["CIEN",13,84519]],"returns":[9.33664,7.4908,13.64358,2.58339,3.14474]}],"perf":{"SPY":[13.65932,-23.92719],"QQQ":[19.15827,-32.57701],"E":[23.27222,-24.90161],"1/0":[15.71815,-30.46074],"1/20":[17.70995,-26.99008],"1/30":[18.61616,-25.26258],"1/50":[20.2488,-23.52115],"2/0":[19.41796,-27.92893],"2/20":[20.5039,-25.71945],"2/30":[20.98722,-25.09798],"2/50":[21.83553,-23.87118],"3/0":[21.92047,-31.16864],"3/20":[22.47694,-29.10283],"3/30":[22.70143,-28.07151],"3/50":[23.04316,-26.01323],"4/0":[23.1504,-33.7894],"4/20":[23.42747,-31.24492],"4/30":[23.51873,-29.96531],"4/50":[23.60664,-27.39311],"5/0":[24.23643,-32.17539],"5/20":[24.28012,-29.8771],"5/30":[24.25775,-28.73483],"5/50":[24.12444,-26.46597],"6/0":[23.16235,-34.24038],"6/20":[23.41598,-31.62377],"6/30":[23.49989,-30.31138],"6/50":[23.58119,-27.71059],"7/0":[19.62116,-36.36914],"7/20":[20.56414,-33.34225],"7/30":[20.99626,-31.81592],"7/50":[21.78105,-28.89912],"8/0":[19.63401,-33.75584],"8/20":[20.61227,-30.99762],"8/30":[21.05554,-29.62103],"8/50":[21.84885,-27.5524],"9/0":[20.69918,-32.35643],"9/20":[21.46793,-29.86277],"9/30":[21.80592,-28.62113],"9/50":[22.38744,-26.32979],"10/0":[20.42259,-31.66988],"10/20":[21.21883,-29.33626],"10/30":[21.57563,-28.17072],"10/50":[22.2051,-25.84376],"11/0":[19.61797,-28.66125],"11/20":[20.56708,-26.89695],"11/30":[21.00191,-26.02241],"11/50":[21.7905,-24.28974],"12/0":[18.31175,-28.31259],"12/20":[19.51695,-26.60112],"12/30":[20.08092,-25.75606],"12/50":[21.12979,-24.08862],"13/0":[17.82393,-28.64035],"13/20":[19.12842,-26.9002],"13/30":[19.74177,-26.03424],"13/50":[20.8888,-24.3729],"14/0":[18.41877,-27.77659],"14/20":[19.59137,-26.20354],"14/30":[20.14088,-25.4223],"14/50":[21.16488,-23.89796],"15/0":[16.98598,-27.06823],"15/20":[18.435,-25.62108],"15/30":[19.12472,-24.90573],"15/50":[20.433,-23.4922],"16/0":[16.73688,-26.34747],"16/20":[18.23474,-25.03453],"16/30":[18.94906,-24.3883],"16/50":[20.30686,-23.11682],"17/0":[16.64817,-26.20283],"17/20":[18.16099,-24.91737],"17/30":[18.88338,-24.28511],"17/50":[20.25843,-23.04207],"18/0":[16.41293,-25.71957],"18/20":[17.97189,-24.53519],"18/30":[18.71745,-23.95274],"18/50":[20.13913,-22.80773],"19/0":[15.96178,-26.54114],"19/20":[17.60553,-25.21902],"19/30":[18.3945,-24.56284],"19/50":[19.90505,-23.27161],"20/0":[15.17723,-26.41439],"20/20":[16.96976,-25.11809],"20/30":[17.83473,-24.47482],"20/50":[19.50036,-23.19814]},"tests":[["E","SPY",0.019449,1.0,0.250237,-2.384902,20.504513,0.446278,0.115494],["E","QQQ",0.283886,1.0,0.952202,-5.92839,13.768872,0.9936,0.901855],["1/0","SPY",0.732613,1.0,1.0,-12.948671,19.074146,1.0,1.0],["1/0","QQQ",0.540373,1.0,0.99885,-15.85384,12.07798,0.9996,0.99835],["1/20","SPY",0.431828,1.0,0.99295,-9.320464,18.278824,0.99615,0.987451],["1/20","QQQ",0.757062,1.0,1.0,-12.270293,11.232405,1.0,1.0],["1/30","SPY",0.298885,1.0,0.958352,-7.689951,17.985495,0.964452,0.938803],["1/30","QQQ",0.897605,1.0,1.0,-10.657496,10.91268,1.0,1.0],["1/50","SPY",0.112194,1.0,0.711364,-4.942279,17.750832,0.720864,0.668267],["1/50","QQQ",0.766412,1.0,1.0,-7.964177,10.651219,1.0,1.0],["2/0","SPY",0.188891,1.0,0.868357,-6.239562,17.73607,0.913154,0.780311],["2/0","QQQ",0.943503,1.0,1.0,-8.495713,9.761351,1.0,1.0],["2/20","SPY",0.087196,1.0,0.627219,-4.337211,17.50302,0.659867,0.511674],["2/20","QQQ",0.681016,1.0,0.9999,-6.67369,9.584642,1.0,0.9999],["2/30","SPY",0.057997,1.0,0.497225,-3.572966,17.508716,0.512074,0.387931],["2/30","QQQ",0.557122,1.0,0.99915,-5.986884,9.658465,0.99945,0.9992],["2/50","SPY",0.026749,1.0,0.308835,-2.477569,17.823868,0.321134,0.215539],["2/50","QQQ",0.374531,1.0,0.984301,-5.140303,10.209183,0.99045,0.983901],["3/0","SPY",0.026299,1.0,0.300035,-2.440822,17.943783,0.505075,0.097995],["3/0","QQQ",0.240788,1.0,0.921854,-3.518369,8.507628,0.983001,0.630868],["3/20","SPY",0.011599,1.0,0.145793,-1.221644,17.553832,0.249438,0.040948],["3/20","QQQ",0.117844,1.0,0.719964,-2.478333,8.332605,0.863507,0.40658],["3/30","SPY",0.0085,0.99445,0.107895,-0.829123,17.518169,0.176541,0.030898],["3/30","QQQ",0.093045,1.0,0.650067,-2.295617,8.526761,0.80521,0.40018],["3/50","SPY",0.0055,0.687466,0.082596,-0.527202,17.814988,0.128044,0.025949],["3/50","QQQ",0.097895,1.0,0.668917,-2.607665,9.481772,0.830958,0.515974],["4/0","SPY",0.011049,1.0,0.139793,-1.252667,18.887494,0.237538,0.030998],["4/0","QQQ",0.058847,1.0,0.504375,-1.934248,8.919567,0.713264,0.066347],["4/20","SPY",0.00555,0.688166,0.074846,-0.425875,18.431447,0.125194,0.015699],["4/20","QQQ",0.032348,1.0,0.351432,-1.429293,8.849738,0.575671,0.077896],["4/30","SPY",0.00425,0.552472,0.061647,-0.205178,18.344357,0.102545,0.013649],["4/30","QQQ",0.033648,1.0,0.358482,-1.491509,9.079621,0.60122,0.127244],["4/50","SPY",0.00345,0.458977,0.060497,-0.182548,18.485989,0.107395,0.016049],["4/50","QQQ",0.057847,1.0,0.511224,-2.183207,10.007369,0.771811,0.330533],["5/0","SPY",0.00535,0.679416,0.089496,-0.68981,20.307863,0.119094,0.034098],["5/0","QQQ",0.039998,1.0,0.388231,-1.871599,10.778332,0.484376,0.19679],["5/20","SPY",0.00245,0.345433,0.045998,0.102805,19.43923,0.063897,0.013499],["5/20","QQQ",0.022749,1.0,0.256037,-1.275999,10.187471,0.419529,0.105895],["5/30","SPY",0.0018,0.268187,0.037898,0.302317,19.158736,0.057347,0.010299],["5/30","QQQ",0.022049,1.0,0.257887,-1.277653,10.149646,0.472026,0.108745],["5/50","SPY",0.002,0.293985,0.039748,0.253856,18.96068,0.072596,0.00995],["5/50","QQQ",0.039998,1.0,0.40438,-1.899408,10.610056,0.692515,0.221039],["6/0","SPY",0.00695,0.827009,0.108845,-0.882827,18.466882,0.160292,0.038348],["6/0","QQQ",0.130243,1.0,0.758062,-3.214687,10.381967,0.776211,0.576521],["6/20","SPY",0.0034,0.458977,0.047848,0.048455,17.848031,0.073846,0.010599],["6/20","QQQ",0.070896,1.0,0.559522,-2.304358,9.804275,0.644468,0.319234],["6/30","SPY",0.00235,0.336033,0.037348,0.293703,17.719764,0.062197,0.007],["6/30","QQQ",0.061797,1.0,0.511874,-2.135324,9.763718,0.655117,0.267237],["6/50","SPY",0.0014,0.221189,0.037848,0.285507,17.884433,0.075496,0.0065],["6/50","QQQ",0.072246,1.0,0.568622,-2.433129,10.243749,0.79011,0.336733],["7/0","SPY",0.078896,1.0,0.59452,-3.579922,14.878412,0.670666,0.321484],["7/0","QQQ",0.835108,1.0,1.0,-5.031751,6.118033,1.0,1.0],["7/20","SPY",0.028299,1.0,0.328884,-2.237916,15.094819,0.40148,0.108895],["7/20","QQQ",0.491575,1.0,0.99745,-3.86684,6.491447,0.99975,0.965302],["7/30","SPY",0.018249,1.0,0.241788,-1.774862,15.374848,0.316734,0.068297],["7/30","QQQ",0.373281,1.0,0.984701,-3.596113,6.954968,0.99785,0.898705],["7/50","SPY",0.010249,1.0,0.165742,-1.296683,16.310141,0.253037,0.041198],["7/50","QQQ",0.265237,1.0,0.941853,-3.647203,8.404354,0.9906,0.817059],["8/0","SPY",0.051447,1.0,0.459577,-2.706702,13.871834,0.548273,0.243688],["8/0","QQQ",0.849458,1.0,1.0,-5.516394,6.685281,1.0,1.0],["8/20","SPY",0.012099,1.0,0.179491,-1.230413,14.011751,0.263337,0.044148],["8/20","QQQ",0.489126,1.0,0.99735,-3.976914,6.698647,0.99965,0.982301],["8/30","SPY",0.00715,0.843658,0.115794,-0.765489,14.31323,0.19794,0.020749],["8/30","QQQ",0.355132,1.0,0.981651,-3.541385,6.999051,0.99705,0.910054],["8/50","SPY",0.00335,0.455577,0.080396,-0.431017,15.427344,0.172241,0.011699],["8/50","QQQ",0.235138,1.0,0.920254,-3.403752,8.251578,0.986601,0.770311],["9/0","SPY",0.014399,1.0,0.188191,-1.309652,14.2678,0.221139,0.110594],["9/0","QQQ",0.569872,1.0,0.99935,-5.242343,8.279428,0.99955,0.9981],["9/20","SPY",0.0027,0.375281,0.045648,0.081204,14.119708,0.065697,0.012849],["9/20","QQQ",0.306835,1.0,0.963252,-3.659061,7.860895,0.973801,0.913854],["9/30","SPY",0.00165,0.254087,0.028599,0.457457,14.325871,0.050997,0.00515],["9/30","QQQ",0.223139,1.0,0.906655,-3.189236,7.935616,0.951102,0.79696],["9/50","SPY",0.001,0.161992,0.027599,0.512264,15.357161,0.068797,0.00365],["9/50","QQQ",0.156592,1.0,0.823009,-3.024808,8.783915,0.943353,0.649718],["10/0","SPY",0.013499,1.0,0.186741,-1.249128,13.674972,0.20014,0.116744],["10/0","QQQ",0.620269,1.0,0.9999,-5.119765,7.644479,0.99995,0.9995],["10/20","SPY",0.00305,0.417829,0.053297,-0.041619,13.791766,0.066297,0.017199],["10/20","QQQ",0.349083,1.0,0.978951,-3.715394,7.481796,0.984401,0.960352],["10/30","SPY",0.002,0.293985,0.036098,0.262141,14.115862,0.055697,0.008],["10/30","QQQ",0.259137,1.0,0.939203,-3.327972,7.68219,0.968302,0.891805],["10/50","SPY",0.00155,0.243338,0.037648,0.25148,15.312873,0.081346,0.00635],["10/50","QQQ",0.188791,1.0,0.870356,-3.255137,8.718234,0.960702,0.765312],["11/0","SPY",0.011249,1.0,0.167142,-0.971857,11.846943,0.161292,0.140993],["11/0","QQQ",0.864707,1.0,1.0,-6.2208,7.457802,1.0,1.0],["11/20","SPY",0.0017,0.260087,0.033098,0.279243,12.211236,0.042898,0.014499],["11/20","QQQ",0.552022,1.0,0.9991,-4.620885,7.338575,0.9996,0.9981],["11/30","SPY",0.0009,0.146693,0.023999,0.552167,12.715316,0.038598,0.006],["11/30","QQQ",0.419829,1.0,0.99225,-4.112389,7.540882,0.99685,0.983701],["11/50","SPY",0.0012,0.19079,0.029399,0.421837,14.337467,0.074046,0.00505],["11/50","QQQ",0.275936,1.0,0.948403,-3.776061,8.56637,0.987501,0.893805],["12/0","SPY",0.043798,1.0,0.425079,-1.959686,10.520025,0.40723,0.387531],["12/0","QQQ",0.762962,1.0,1.0,-7.517394,6.597577,1.0,1.0],["12/20","SPY",0.0054,0.680366,0.087396,-0.372251,10.986106,0.097345,0.053247],["12/20","QQQ",0.882956,1.0,1.0,-5.588307,6.557707,1.0,1.0],["12/30","SPY",0.00215,0.311734,0.047548,0.037308,11.577315,0.070846,0.021099],["12/30","QQQ",0.695015,1.0,0.9999,-4.913157,6.801953,1.0,0.9999],["12/50","SPY",0.00195,0.288586,0.044098,0.104432,13.458878,0.104245,0.011699],["12/50","QQQ",0.40973,1.0,0.9911,-4.275218,7.951611,0.9989,0.979051],["13/0","SPY",0.062547,1.0,0.526674,-2.210064,9.891153,0.483276,0.518924],["13/0","QQQ",0.658667,1.0,0.9999,-8.397503,6.736093,1.0,0.9998],["13/20","SPY",0.00575,0.707215,0.101945,-0.464674,10.368059,0.100945,0.080196],["13/20","QQQ",0.989801,1.0,1.0,-6.29182,6.660807,1.0,1.0],["13/30","SPY",0.0026,0.363982,0.050297,-0.003459,10.993174,0.070146,0.029949],["13/30","QQQ",0.815859,1.0,1.0,-5.508753,6.868912,1.0,1.0],["13/50","SPY",0.00175,0.264237,0.043848,0.106201,13.00589,0.104595,0.014449],["13/50","QQQ",0.482726,1.0,0.99715,-4.640618,7.934518,0.9997,0.99265],["14/0","SPY",0.029799,1.0,0.352132,-1.668187,10.391839,0.296085,0.39168],["14/0","QQQ",0.80636,1.0,1.0,-8.000062,7.35078,1.0,1.0],["14/20","SPY",0.00295,0.40708,0.049948,0.001542,10.708987,0.055397,0.037348],["14/20","QQQ",0.867257,1.0,1.0,-5.964248,7.116972,1.0,1.0],["14/30","SPY",0.00115,0.185141,0.026699,0.408467,11.27592,0.044798,0.010199],["14/30","QQQ",0.694065,1.0,0.9999,-5.219962,7.25471,1.0,0.9999],["14/50","SPY",0.00115,0.185141,0.029499,0.387319,13.204729,0.084146,0.00505],["14/50","QQQ",0.418829,1.0,0.99185,-4.437123,8.197177,0.999,0.982801],["15/0","SPY",0.096595,1.0,0.669717,-2.351697,8.490783,0.60657,0.727414],["15/0","QQQ",0.494925,1.0,0.99755,-9.421648,6.41304,0.9965,0.99715],["15/20","SPY",0.00585,0.713664,0.102695,-0.412564,9.029858,0.123094,0.088046],["15/20","QQQ",0.787011,1.0,1.0,-7.117473,6.359845,1.0,1.0],["15/30","SPY",0.0024,0.340783,0.044748,0.068291,9.773427,0.088096,0.020699],["15/30","QQQ",0.989601,1.0,1.0,-6.225546,6.578814,1.0,1.0],["15/50","SPY",0.00155,0.243338,0.042748,0.117366,12.142818,0.133493,0.008],["15/50","QQQ",0.613619,1.0,0.9999,-5.132004,7.676981,1.0,0.99935],["16/0","SPY",0.084096,1.0,0.626769,-2.003933,7.645884,0.60517,0.659467],["16/0","QQQ",0.446978,1.0,0.9943,-9.618424,6.191043,0.99235,0.9928],["16/20","SPY",0.00495,0.633568,0.081146,-0.252502,8.487102,0.114794,0.062197],["16/20","QQQ",0.736813,1.0,1.0,-7.38395,6.305464,1.0,1.0],["16/30","SPY",0.0022,0.316784,0.041298,0.117032,9.39663,0.087746,0.017999],["16/30","QQQ",0.937903,1.0,1.0,-6.516232,6.595143,1.0,1.0],["16/50","SPY",0.00175,0.264237,0.048098,0.028669,12.007258,0.142543,0.011699],["16/50","QQQ",0.660767,1.0,0.9999,-5.417994,7.776445,1.0,0.9998],["17/0","SPY",0.073046,1.0,0.585971,-1.800417,7.259584,0.563572,0.59922],["17/0","QQQ",0.417279,1.0,0.99145,-9.511396,5.904297,0.988601,0.988001],["17/20","SPY",0.0034,0.458977,0.059897,-0.081853,8.166745,0.089746,0.037998],["17/20","QQQ",0.709415,1.0,1.0,-7.284244,6.058702,1.0,1.0],["17/30","SPY",0.0016,0.247988,0.031148,0.247366,9.133789,0.072346,0.010649],["17/30","QQQ",0.915604,1.0,1.0,-6.426197,6.375017,1.0,1.0],["17/50","SPY",0.0017,0.260087,0.044498,0.084764,11.854374,0.135893,0.010099],["17/50","QQQ",0.666667,1.0,0.9999,-5.358747,7.622278,1.0,0.9998],["18/0","SPY",0.146493,1.0,0.80686,-2.604049,7.708869,0.775961,0.827109],["18/0","QQQ",0.39133,1.0,0.987851,-9.931967,5.970115,0.978301,0.987651],["18/20","SPY",0.012949,1.0,0.186691,-0.806555,8.608542,0.210539,0.150292],["18/20","QQQ",0.668867,1.0,0.9999,-7.667367,6.158179,1.0,0.9999],["18/30","SPY",0.00605,0.732013,0.093645,-0.37155,9.505425,0.148393,0.046698],["18/30","QQQ",0.868057,1.0,1.0,-6.778817,6.479529,1.0,1.0],["18/50","SPY",0.0034,0.458977,0.075596,-0.296186,12.059085,0.178341,0.020699],["18/50","QQQ",0.709215,1.0,1.0,-5.621949,7.708395,1.0,1.0],["19/0","SPY",0.235588,1.0,0.917304,-3.025175,7.339772,0.886356,0.926154],["19/0","QQQ",0.315184,1.0,0.966102,-10.264906,5.540482,0.939853,0.965752],["19/20","SPY",0.018949,1.0,0.248638,-1.001141,8.147176,0.264387,0.189191],["19/20","QQQ",0.565822,1.0,0.99935,-7.840813,5.698411,0.9996,0.9992],["19/30","SPY",0.0066,0.79196,0.113944,-0.484199,9.033748,0.177641,0.046698],["19/30","QQQ",0.766862,1.0,1.0,-6.883425,6.019979,1.0,1.0],["19/50","SPY",0.0034,0.458977,0.080246,-0.330338,11.661096,0.19694,0.015949],["19/50","QQQ",0.773311,1.0,1.0,-5.636213,7.305314,1.0,1.0],["20/0","SPY",0.414229,1.0,0.9909,-3.46147,6.370808,0.988401,0.9909],["20/0","QQQ",0.212839,1.0,0.895455,-10.958792,4.928585,0.835508,0.878856],["20/20","SPY",0.034798,1.0,0.379831,-1.264823,7.266766,0.421629,0.317834],["20/20","QQQ",0.420779,1.0,0.99195,-8.386081,5.181014,0.99385,0.987801],["20/30","SPY",0.010549,1.0,0.168792,-0.697965,8.237655,0.272636,0.085596],["20/30","QQQ",0.610919,1.0,0.99985,-7.350501,5.549254,1.0,0.99935],["20/50","SPY",0.00485,0.625619,0.101595,-0.49165,11.088421,0.250637,0.025699],["20/50","QQQ",0.893505,1.0,1.0,-5.949606,6.937351,1.0,1.0],["5/30","5/0",0.985801,1.0,1.0,-3.035818,3.166261,1.0,1.0]],"drawdowns":{"5/30":[202112,202212,202307,8],"5/0":[202112,202212,202307,11],"E":[202108,202206,202306,6],"SPY":[202112,202209,202312,1],"QQQ":[202112,202212,202312,11]},"hashes":{"candidates.csv":"80b8a935cb5170b1692959f9fb9d0b3b6b81d3d8c0030844edc366b9e66e4c58","blend/members.csv":"4f4e2eb221e7ea9e817da9440f3bab8a1342c7a92f0f801c127e2e81702a6c0a","blend/monthly.csv":"07584199c8a1d3351e7645adffb8ba3874cdfbb70f8f30474e523a2ac27628b8","blend/phases.csv":"c4c9f096f469f4358abc0f0ff314094398b6f61c226a1c13bdd8e5916615c3f7","FINAL-EDGE-01/ledger/월별_선정_탈락_원장.csv.gz":"eec6bcfaba6a58ee588d9f5059f87d724dff80b9486cefc5e6f882feca19296f","EXPECTATIONS-01-handoff/tables/id-crosswalk.csv":"35a752cf3946e5fcfb666701ee06883733cf6ca838a815a980996cbaa0b6479d","EXPECTATIONS-01-handoff/data/osap_return_inputs_1999_2025.parquet":"eec2605dd327282ceae56792fe1ff4de68ff052034764152282b30f4259aa8aa","EXPECTATIONS-01-handoff/code/osap_returns.py":"ff482ea73108ab3879e8362d678d26ad0de9a123bdd8a66e11d99782438d951c"}};
/* END_PANEL */
const HIST_KEYS = ["5/30","5/0","E","SPY","QQQ"];
const histName = k => ({"5/30":"70/30","5/0":"시총 5","E":"재무 5",SPY:"SPY",QQQ:"QQQ"})[k] || ("시총 "+k.split("/")[0]+" · 재무 "+k.split("/")[1]+"%");
function historyGrowth(quarters) {
  const colors = ["#1057a0","#b55a08","#22775d","#677280","#794299"];
  const paths = HIST_KEYS.map((k,i) => {
    const path = [100];
    for (const q of quarters) path.push(path.at(-1)*(1+q.returns[i]/100));
    return path;
  });
  const top = Math.ceil(Math.max(...paths.flat())/200)*200;
  const y = v => 202-190*v/top;
  return `<figure class="hist-chart"><figcaption>처음 100을 투자했다면 · 분기 말 평가액</figcaption>
    <svg viewBox="0 0 600 230" role="img" aria-label="분기별 누적 자산. 아래 표에서 마지막 평가액을 비교할 수 있습니다.">
    ${[0,top/2,top].map(v=>`<path d="M48 ${y(v)}H590" stroke="#cdd6df"/><text x="42" y="${y(v)+4}" text-anchor="end">${v}</text>`).join("")}
    ${[0,12,24,36,47].map(i=>`<text x="${48+i*542/47}" y="224" text-anchor="${i===47?"end":"middle"}">${i===47?"25.11":(14+i/4)+".03"}</text>`).join("")}
    ${paths.map((path,i)=>`<polyline fill="none" stroke="${colors[i]}" stroke-width="${i?1.9:3}" stroke-dasharray="${i===1?"6 3":"none"}" points="${path.map((v,j)=>[48+j*542/47,y(v)].map(n=>n.toFixed(2)).join(",")).join(" ")}"/>`).reverse().join("")}</svg></figure>
    <table class="lines"><thead><tr><th>전략</th><th class="num">최종</th><th class="num">연복리</th><th class="num">최대낙폭</th></tr></thead><tbody>
    ${HIST_KEYS.map((k,i)=>`<tr><th scope="row"><span style="color:${colors[i]}">●</span> ${histName(k)}</th><td class="num">${fmt(paths[i].at(-1),1)}</td>${HISTORY_PANEL.perf[k].map(v=>`<td class="num">${pct(v,2)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
}
function historyTests(rows) {
  return `<div class="table-scroll" tabindex="0" role="region" aria-label="전략별 양측 검정 결과"><table class="lines hist-tests">
    <thead><tr><th>전략 / 비교군</th><th>연복리 차이</th><th>보정 전 p</th><th>Holm p</th><th>최대 통계량 p</th><th>동시 95% 구간¹</th><th>6개월 / 24개월 p</th></tr></thead>
    <tbody>${rows.map(([k,b,p,h,m,l,u,s,t])=>`<tr><th scope="row">${histName(k)} / ${histName(b)}</th><td>${signed(HISTORY_PANEL.perf[k][0]-HISTORY_PANEL.perf[b][0],2)}</td><td>${fmt(p,4)}</td><td>${fmt(h,4)}</td><td><b>${fmt(m,4)}</b></td><td>${signed(l,2,"%")} ~ ${signed(u,2,"%")}</td><td>${fmt(s,4)} / ${fmt(t,4)}</td></tr>`).join("")}</tbody></table></div>`;
}
function historyQuarters(year) {
  const {quarters} = HISTORY_PANEL;
  const years = [...new Set(quarters.map(q=>q.date.slice(0,4)))].reverse();
  const filter = years.includes(year) ? year : "all";
  const norm = t => ({GOOGL:"GOOG",FB:"META"})[t] || t;
  return `<nav class="hist-years" aria-label="선정 연도">${["all",...years].map(y=>`<a href="#/backtest?year=${y}" ${filter===y?'aria-current="true"':""}>${y==="all"?"전체":y}</a>`).join("")}</nav>
    ${quarters.map((q,i)=>{
      if (filter!=="all" && !q.date.startsWith(filter)) return "";
      const prev = quarters[i-1], held = new Set(q.cap.map(norm)), both = q.fin.map(f=>norm(f[0])).filter(t=>held.has(t));
      const listing = (tickers,last,weight) => tickers.map(t=>`<span>${esc(t)} ${weight}%${both.includes(norm(t))?" · 중복":""}${last && !last.map(norm).includes(norm(t))?" · 신규":""}</span>`).join("");
      const month = Number(q.date.slice(5,7)), next = month===12 ? Number(q.date.slice(0,4))+1 : Number(q.date.slice(0,4));
      return `<details class="hist-quarter" ${i===quarters.length-1 || filter!=="all"?"open":""}>
        <summary>${q.date} 선정 · ${next}년 ${month%12/3+1}분기${q.end===202511?" (11월까지)":""} <b>${signed(q.returns[0],2,"%")}</b></summary>
        <p>${HIST_KEYS.map((k,j)=>histName(k)+" "+signed(q.returns[j],2,"%")).join("　")}</p>
        <div class="desk-pair"><article><h3>시총 순위 · 각 14%</h3>${listing(q.cap,prev?.cap,14)}</article>
        <article><h3>교정 재무 순위 · 각 6%</h3>${listing(q.fin.map(f=>f[0]),prev?.fin.map(f=>f[0]),6)}</article></div>
        <p>${10-both.length}개 발행사 · ${both.length ? "합산 20%씩 "+both.map(esc).join(", ") : "중복 없음"} · SPY 대비 ${signed(q.returns[0]-q.returns[3],2)} · QQQ 대비 ${signed(q.returns[0]-q.returns[4],2)}</p>
        <p class="fine">연결 전 신호 수 · PERMNO(증권 식별번호)<br>${q.fin.map(([name,n,id])=>esc(name)+" "+n+"개 · "+id).join("　")}</p>
        ${q.fin.some(f=>f[1]<8)?'<p>구글 C주의 1개는 연결 전 수치입니다. 교정 순위에는 발행사 연결 후 8개 이상 조건을 적용했습니다. 연결 후 정확한 개수는 이 표에 없습니다.</p>':""}
        </details>`;
    }).reverse().join("")}`;
}
// The historical sample, approximate reconstructions and verified receipts have different cutoffs.
const BRIDGE_LISTS = [
  ["2026-09-30","NVDA AAPL MSFT Alphabet AMZN","ADBE FCNCA CRUS BSY LOGI","Franklin S&P 500 인덱스펀드의 보유 비중 순위 대용. 알파벳은 발행사 단위."],
  ["2026-06-30","NVDA GOOGL AAPL MSFT AMZN","ADBE FCNCA META LOGI AAPL","기존 시총 대용 순위에서 주식 수 오류가 확인된 WAT 제외 후 6위까지 사용."],
  ["2026-03-31","NVDA AAPL GOOGL MSFT AMZN","ADBE LOGI AAPL AMKR META","기존 #437 시총 대용 순위."],
  ["2025-12-31","NVDA AAPL GOOGL MSFT AMZN","STM ADBE AMKR WST ASML","기존 #437 시총 대용 순위."]
];
function recordPanel(bundle, failure) {
  const history = failure ? [] : bundle?.history || [];
  const card = r => {
    const leg = k => r.positions.filter(p=>p[k]>0).sort((a,b)=>b[k]-a[k]).map(p=>esc(p.label)+" "+bps(p[k])).join(" · ");
    return `<p>${esc(r.asOf)} 선정 → ${esc(r.executionSession)} 미국 종가 적용 · <a href="#/quarter">분기 원장</a></p>
      <div class="desk-pair"><article><h3>시총 70%</h3><p>${leg("capBps")}</p></article><article><h3>재무 30%</h3><p>${leg("eBps")}</p></article></div>`;
  };
  return `<section class="block"><h2>공식 분기 모의 원장 · ${history.length ? "최근 확정 "+esc(history[0].asOf) : "확인 중"}</h2>
    ${history.length ? card(history[0]) + history.slice(1).map(r=>`<details><summary>${esc(r.asOf)} 확정</summary>${card(r)}</details>`).join("") : `<p>${failure ? "원장 확인 실패 · 비중을 표시하지 않습니다." : bundle ? "확정 기록이 없습니다." : "원장의 무결성을 확인하고 있습니다."}</p>`}
    <p class="fine">확정은 모의 기록 상태를 의미합니다. 실계좌 체결과 다르며 재무 순위는 무료 자료 근사판입니다.</p></section>`;
}
function gapPanel() {
  return `<section class="block"><h2>2026년 운용분 · 사후 복원 후보</h2>
    <p>시총과 재무는 자료 출처가 달라 당시 공식 투자안으로 확정할 수 없습니다. 아래 네 번의 후보는 과거 통계와 전향 성과에서 모두 제외했습니다.</p>
    ${BRIDGE_LISTS.map(([date,cap,fin,source],i)=>`<details class="hist-quarter bridge-card" ${i===0?"open":""}><summary>${date} 기준 → 2026년 ${4-i}분기 · 근사</summary>
      <p>시총 대용　${cap.split(" ").join(" · ")}</p><p>재무 근사　${fin.split(" ").join(" · ")}</p>
      <p class="fine">${esc(source)} ${i===0?'<a href="https://www.franklintempleton.com/forms-literature/download/90138-FF#page=2" target="_blank" rel="noopener noreferrer">9월 말 원문 ↗</a>':""}</p></details>`).join("")}
    <p class="fine">재무는 FINAL-EDGE-01의 14_2026_approx.csv (5종목·시작위상 0)입니다. 기존 교정 E 선정 원장은 2025년 10월, 비교 월수익률은 11월까지여서 마지막 공통 분기 말은 9월입니다. 2025년 12월부터 자료와 산식이 달라졌습니다.</p></section>`;
}
function drawdownPanel() {
  const ym = n => n ? String(n).slice(0,4)+"."+String(n).slice(4) : "미회복";
  return `<section class="block"><h2>하락은 얼마나 깊고 오래갔나</h2>
    <p>시총 5개와 70/30은 2021년 12월 고점을 2023년 7월에 함께 회복했습니다. 전 고점보다 20% 이상 낮았던 월말은 전체 기간 중 11회에서 8회로 줄었습니다.</p>
    <div class="table-scroll"><table class="lines hist-tests"><thead><tr><th>전략</th><th>최대낙폭</th><th>고점</th><th>저점</th><th>회복</th><th>−20% 이하 월말</th></tr></thead><tbody>
    ${HIST_KEYS.map(k=>{const [a,b,c,n]=HISTORY_PANEL.drawdowns[k];return `<tr><th>${histName(k)}</th><td>${pct(HISTORY_PANEL.perf[k][1],2)}</td><td>${ym(a)}</td><td>${ym(b)}</td><td>${ym(c)}</td><td>${n}회</td></tr>`;}).join("")}</tbody></table></div>
    <p class="fine">회복은 최대낙폭 직전 고점 이상으로 처음 돌아온 월말입니다. 마지막 열은 전체 140개월에서 각 시점까지의 최고점과 비교한 횟수입니다.</p></section>`;
}

// Scenario inputs are illustrative basket assumptions, never securities forecasts.
const CASES = [
  ["이익 성장 · 금리 부담","이익은 늘지만 높은 금리 때문에 투자자가 지불하는 이익 배수가 낮아지는 경우",[[14,-7,8],[10,-4,7],[16.4,-7,7],[17,-9,9]]],
  ["AI 투자 결실","클라우드·반도체 매출이 투자비보다 더 빠르게 늘고 대형주 배수가 유지되는 경우",[[24,4,6],[10,0,7],[18,1,6],[23,3,7]]],
  ["상승세 확산","대형 기술주 이외 기업의 현금흐름 개선과 재무 후보의 재평가가 겹치는 경우",[[8,-8,12],[17,6,6],[13,0,7],[10,-6,10]]],
  ["금리 재상승","물가 압력으로 금리가 오르고 장기 성장주 배수가 더 크게 내려가는 경우",[[10,-22,14],[4,-13,11],[7,-16,12],[10,-23,15]]],
  ["경기 침체","이익과 배수가 함께 하락하고 소비·은행 실적도 악화되는 경우",[[-9,-14,23],[-17,-15,26],[-12,-13,22],[-11,-17,25]]]
];
const LEG_NAMES = ["시총 5","재무 5","SPY","QQQ"];
function simulate(values, fx = 0) {
  if (values.length!==4 || !finite(fx) || Math.abs(fx)>30 || values.some(row=>row.length!==3 ||
      !row.every(finite) || row[0]<-50 || row[0]>60 || row[1]<-50 || row[1]>50 || row[2]<0 || row[2]>50)) throw new Error("scenario inputs");
  const legs = values.map(([eps,pe,shock])=>[0,.5,1,.5,0].map((s,i)=>
    ((1+eps/100)*(1+pe/100))**(i/4)*(1-s*shock/100)));
  const mix=[1];
  for(let i=1;i<=4;i++) mix.push(mix[i-1]*(.7*legs[0][i]/legs[0][i-1]+.3*legs[1][i]/legs[1][i-1]));
  return [mix,...legs].map(path=>{
    let high=1, dd=0;
    for(const x of path){high=Math.max(high,x);dd=Math.min(dd,x/high-1);}
    return {usd:(path[4]-1)*100,krw:(path[4]*(1+fx/100)-1)*100,dd:100*dd,path};
  });
}
function caseChart(rows) {
  const colors=["#1057a0","#a35405","#117256","#4c606c","#794299"];
  const all=rows.flatMap(r=>r.path);
  const bottom=Math.floor(Math.min(.9,...all)*10)/10, top=Math.ceil(Math.max(1.1,...all)*10)/10;
  const y=x=>12+156*(top-x)/(top-bottom);
  return `<figure class="hist-chart"><figcaption>달러 평가액 경로 · 시작 100</figcaption>
  <svg viewBox="0 0 460 197" role="img" aria-label="다섯 전략의 가정별 분기 말 평가액. 자세한 값은 아래 경로 표에 있습니다.">
  ${[bottom,1,top].map(v=>`<path d="M38 ${y(v)}H447" stroke="${v===1?"#586d81":"#cdd6df"}"/><text x="33" y="${y(v)+5}" text-anchor="end">${Math.round(100*v)}</text>`).join("")}
  ${["시작","3개월","6개월","9개월","12개월"].map((t,i)=>`<text x="${40+101*i}" y="191" text-anchor="${i===4?"end":"middle"}">${t}</text>`).join("")}
  ${rows.map((r,i)=>`<polyline points="${r.path.map((x,q)=>(40+101*q)+","+y(x).toFixed(2)).join(" ")}" stroke="${colors[i]}" stroke-width="${i?2:3.5}" fill="none" stroke-dasharray="${i===1?"5 3":"none"}"/>`).reverse().join("")}</svg>
  <figcaption>${rows.map((r,i)=>`<span style="color:${colors[i]}">● ${histName(HIST_KEYS[i])}</span>`).join("　")}</figcaption></figure>`;
}
function scenarioMatrix() {
  return `<section class="block"><h2>다섯 가지 가정 한눈에 보기</h2>
    <p>각 칸은 12개월 달러 가격 수익률과 분기 말 최대낙폭입니다. 위에서 값을 조정해도 이 표의 초기 가정은 유지됩니다.</p>
    <div class="table-scroll"><table class="lines hist-tests"><thead><tr><th>초기 가정</th>${HIST_KEYS.map(k=>`<th>${histName(k)}</th>`).join("")}</tr></thead><tbody>
    ${CASES.map(([name,,v])=>`<tr><th scope="row">${name}</th>${simulate(v).map(r=>`<td>${signed(r.usd,1,"%")}<br><small>낙폭 ${pct(r.dd,1)}</small></td>`).join("")}</tr>`).join("")}
    </tbody></table></div></section>`;
}


function scenarioTable(values,fx) {
  const rows=simulate(values,fx), diff=rows[0].dd-rows[1].dd;
  const num=x=>signed(Math.abs(x)<.005?0:x,2,"%");
  return `<div class="desk-pair"><article><h3>70/30 · 12개월 달러 수익률</h3><strong>${num(rows[0].usd)}</strong><p>SPY 대비 ${signed(rows[0].usd-rows[3].usd,2)}</p></article>
    <article><h3>70/30 · 가정한 경로의 최대낙폭</h3><strong>${pct(rows[0].dd,2)}</strong><p>시총 5개 대비 ${Math.abs(diff)<.005?"동일":fmt(Math.abs(diff),2)+"%p "+(diff>0?"완화":"확대")}</p></article></div>
    <div class="table-scroll"><table class="lines hist-tests"><thead><tr><th>전략</th><th>달러 수익</th><th>원화 수익</th><th>달러 낙폭</th><th>1천만원 평가액</th></tr></thead><tbody>
    ${rows.map((r,i)=>`<tr><th>${histName(HIST_KEYS[i])}</th><td>${num(r.usd)}</td><td>${num(r.krw)}</td><td>${pct(r.dd,2)}</td><td>${Math.round(1000+10*r.krw).toLocaleString("ko-KR")}만원</td></tr>`).join("")}</tbody></table></div>
    ${caseChart(rows)}<details><summary>분기별 경로 표 · 시작 100 → 3·6·9·12개월</summary>
    ${rows.map((r,i)=>`<p class="case-path"><b>${histName(HIST_KEYS[i])}</b> ${r.path.map(v=>fmt(v*100,1)).join(" → ")}</p>`).join("")}</details>`;
}
function scenarioPage() {
  const control=(name,key,low,high,v)=>`<label>${name} <output>${v}%</output><input data-factor="${key}" type="range" min="${low}" max="${high}" step="0.1" value="${v}" aria-label="${name}"></label>`;
  return `<header class="cover"><p class="cover-meta">미국 · 2027년 초 가정 · 12개월 모의실험</p><h1 tabindex="-1">이익과 금리가 달라지면</h1>
    <p class="deck">이익 성장률과 주가수익비율(PER) 변화를 조절해 수익과 하락 경로를 비교하세요. 각 경우에 확률을 붙이지 않았습니다.</p>
    <p><a href="#/quarter">공식 명단</a> · <a href="#/backtest">과거 성과와 낙폭</a></p></header>
    <section class="block"><h2>시장 전망과 실험의 출발점</h2>
    <p>2026년 12월 18일 <a href="https://insight.factset.com/hubfs/Website/Resources%20Section/Research%20Desk/Earnings%20Insight/EarningsInsight_121826.pdf" target="_blank" rel="noopener noreferrer">FactSet</a>의 2027년 S&amp;P 500 이익 성장 전망은 16.4%였습니다. 엔비디아와 마이크론을 제외하면 9.5%입니다. <a href="https://www.reuters.com/business/wall-st-week-ahead-jobs-data-could-provide-early-2027-jolt-us-stocks-2026-12-31/" target="_blank" rel="noopener noreferrer">12월 31일 로이터</a>는 고용·금리와 AI 투자 수익성을 주요 변수로 짚었습니다.</p>
    <p class="fine">첫 설정의 SPY 이익 증가율에만 위 전망을 대입했습니다. 나머지 수치는 효과를 비교하기 위해 정한 가정입니다. 실시간 전망이나 개별 기업 목표가가 아닙니다.</p></section>
    <section class="block" id="case-lab"><h2>시나리오 선택</h2>
    <div class="case-tabs">${CASES.map(([name],i)=>`<button type="button" data-preset="${i}" aria-pressed="${i===0}">${name}</button>`).join("")}</div>
    <p id="case-desc">${CASES[0][1]}</p>
    <div class="case-layout"><div><div class="case-controls">${LEG_NAMES.map((name,i)=>`<fieldset><legend>${name}</legend>${["이익 증가","PER 변화","중간 충격"].map((label,j)=>control(label,3*i+j,j===2?0:-50,j===0?60:50,CASES[0][2][i][j])).join("")}</fieldset>`).join("")}</div>
    ${control("원/달러 변화",12,-30,30,0)}<p class="fine">양수는 달러 강세입니다. 시나리오를 다시 누르면 환율도 초기화됩니다.</p></div>
    <div id="case-results" aria-live="polite">${scenarioTable(CASES[0][2],0)}</div></div>
    <details class="trust"><summary>경로를 계산하는 방법과 한계</summary>
    <p>각 묶음의 가격 배율은 (1 + 이익 증가율) × (1 + PER 변화율)입니다. PER 변화는 배수의 상대 증감률입니다. 이익 전망이 이미 가격에 반영되었을 수 있습니다.</p>
    <p>연간 가격 배율이 매 분기 같은 비율로 변한다고 놓고 3·6·9개월에 중간 충격의 절반·전부·절반만큼 기준 경로를 낮춥니다. 12개월에는 일시 충격을 해제합니다. 70/30은 분기 말에 두 묶음의 비중을 복원합니다.</p>
    <p>낙폭은 시작점과 가정한 분기 말 네 점에서만 계산합니다. 실제 일중 저점이나 과거 월말 낙폭과 직접 비교할 수 없습니다. 묶음 단위로 가정해 공통 종목, 종목 교체, 배당, 환전비, 거래비, 세금, 추가 입금은 따로 모형화하지 않았습니다.</p></details></section>${scenarioMatrix()}`;
}
function changeCase(root, preset=null) {
  const controls=[...root.querySelectorAll("[data-factor]")];
  const data=CASES[preset];
  const defaults=data ? [...data[2].flat(),0] : null;
  const v=controls.map((el,i)=>{
    if(defaults) el.value=String(defaults[i]);
    el.parentElement.querySelector("output").textContent=el.value+"%";
    return Number(el.value);
  });
  for(const button of root.querySelectorAll("[data-preset]")) button.setAttribute("aria-pressed",String(Number(button.dataset.preset)===preset));
  root.querySelector("#case-desc").textContent=data ? data[1] : "직접 조정한 가정";
  root.querySelector("#case-results").innerHTML=scenarioTable([0,3,6,9].map(i=>v.slice(i,i+3)),v[12]);
}


function backtestPage(params = new URLSearchParams(), bundle=null, failure=null) {
  const {tests,quarters,hashes} = HISTORY_PANEL;
  const main = tests.filter(([a])=>HIST_KEYS.includes(a));
  return `<header class="cover"><p class="cover-meta">미국 · 공식 원장 / 사후 복원 / 백테스트</p>
    <h1 tabindex="-1">분기별 종목과 백테스트</h1>
    <p><a href="#/scenario">12개월 시나리오 비교 →</a> · <a href="#/method">투자 원칙</a></p></header>
    ${recordPanel(bundle,failure)}${gapPanel()}
    <section class="block"><h2>과거 검증 · 2014년 4월~2025년 11월</h2><p class="fine">140개월 · 달러 세전 · 위 후보와 공식 원장 제외</p>
    <p class="deck">70/30의 연복리는 24.26%였습니다. 시총 5개만 담았을 때보다 연 0.02%p 높았고, 월말 최대낙폭은 약 3.44%p 작았습니다. 재무 30%가 수익률을 더 높였다는 통계적 근거는 약합니다.</p>
    </section>
    <section class="block"><h2>같은 기간의 다섯 전략</h2>${historyGrowth(quarters)}
    <p><b>마지막 두 달을 빼면 순서가 바뀝니다.</b> 2025년 9월까지 완결된 46개 분기에서 70/30은 연 23.69%, 시총 5개는 23.85%였습니다. 70/30이 앞선 분기는 24회입니다. 최대낙폭 차이도 한 표본에서 관찰한 값으로, 위험 감소가 반복된다고 단정할 수 없습니다.</p>
    <p class="fine">마지막 점은 2025년 11월 말입니다. 최대낙폭은 월말 기준이며 분기 중 일별 저점은 더 낮을 수 있습니다.</p></section>
    ${drawdownPanel()}<section class="block"><h2>가설을 먼저 세웠어도 무엇을 보정해야 할까?</h2>
    <p>대형 선도 기업에 더 배분하자는 가설은 비교 전에 있었습니다. SAT-01 설계서에는 여러 종목 수를 본 뒤 5개를 골랐다고 기록돼 있습니다. 70/30도 여러 배합 가운데 택했습니다. 같은 표본에서 선택한 조건을 평가하므로 수익률과 선택의 불확실성을 함께 봅니다.</p>
    <div class="desk-pair"><article><h3>SPY 대비 · 보정 방법에 민감</h3><p>70/30은 연 +10.60%p였습니다. 전략 간 동행을 고려한 보정에서는 5% 기준을 통과했지만 Holm 보정과 6개월 블록에서는 통과하지 못했습니다.</p></article>
    <article><h3>QQQ 대비 · 우위 불확실</h3><p>시총 5개와 70/30 모두 보정 전에는 5% 기준을 통과했습니다. 여러 선택지를 함께 고려하면 어느 쪽도 통과하지 못했습니다.</p></article></div>
    ${historyTests(main)}
    <p class="fine">¹ 연복리 차이는 두 수익률의 뺄셈(%p)이고, 동시 구간은 두 전략의 연간 자산 증가배율을 나눈 뒤 1을 뺀 값(%)입니다. 구간이 0을 포함하면 상대 성장률이 같을 가능성을 배제하지 못합니다. p는 전략이 실패할 확률이 아닙니다.</p>
    <details class="trust"><summary>163개 검정과 계산 방법</summary>
    <p>시총 순위 1~20개 각각에 재무 5개의 비중 0·20·30·50%를 적용하고 재무 단독을 더했습니다. 81개 전략 × SPY·QQQ + 70/30과 시총 5개의 직접 비교입니다. 종목 수 1~20은 이번에 넓혀 본 민감도 범위입니다. 과거 연구 전체의 시도 횟수는 알 수 없습니다.</p>
    <p>월별 로그수익률 차이 평균이 0인지 양측 검정합니다. 같은 달을 함께 뽑는 원형 블록 부트스트랩 2만 회, 기본 12개월, 난수 시드 20270102입니다. 표본 평균을 빼 귀무분포를 만들고 Holm 순차 보정과 163개 표준화 통계량의 절댓값 중 최댓값을 쓰는 동시 보정(maxT)을 각각 적용했습니다. 표준오차는 각 차이의 부트스트랩 표준편차로 고정했습니다. 마지막 열은 블록 길이만 바꾼 maxT입니다.</p>
    <p>이전 <a href="#/research/qqq-satellite-quant-v1">#437 실험</a>은 QQQ 80%에 시총 5개를 20%만 더해 12개월 +0.89%p, 14개 Holm p=0.421이었습니다. 위 표와 질문·기간·단위가 다릅니다.</p></details>
    <details class="trust"><summary>모든 비교 결과 163개 펼치기</summary>${historyTests(tests)}</details></section>
    <section class="block"><h2>47번의 분기 말 선정</h2><p>날짜는 선정일, 수익률은 다음 달부터입니다. 제목은 70/30 성과입니다. 신규는 직전 같은 묶음과 비교합니다. 2025년 4분기는 두 달만 포함합니다.</p>
    <p class="fine">시총은 당시 대용 순위, 재무는 발행사 연결과 최소 8개 조건을 적용한 교정 E입니다. 이름은 식별용으로 현재 기호나 보관 명칭일 수 있습니다. 중복 기업은 발행사 기준으로 합산합니다.</p>${historyQuarters(params.get("year"))}</section>
    <section class="block"><h2>어디까지 신뢰할 수 있나</h2>
    <ul><li>47번의 선정이 독립적인 47번의 실험은 아닙니다. 같은 대형주를 거듭 보유했고 12개월 블록은 약 12개 분량입니다. 특정 기업·국면 편중, 기간 선택과 연구 간 반복 탐색은 남습니다.</li>
    <li>시총은 당시 S&amp;P 500 비중 기반 대용치입니다. 현재의 발행사 전체 시총과 다릅니다. 복원 수익률과 종목 식별 오류, 상장폐지 자료 결손 가능성이 있습니다.</li>
    <li>주식은 편도 0.25% 비용을 적용했습니다. 시총은 처음 매수 비용부터, 재무는 2013년 말 보유분에서 교체한 비용부터 계산했습니다. 묶음 간 비중 복원 추가 비용, 세금, 환전, 개인 입금, AI 판단은 빠졌습니다.</li>
    <li>이번 보정은 선택한 비교군 안의 우연을 점검합니다. 이미 본 자료를 독립 검증으로 바꾸거나 미래 수익률을 보장하지 않습니다. 현재 운용판은 전향 성과로 따로 봅니다.</li></ul>
    <details class="trust"><summary>원자료 버전과 재현 절차</summary><p>보관본에서 47개 시총 명단을 대조하고 재무 종목의 월별 수익률을 합산해 기존 140개월과 오차 0.00001%p 이내인지 검사합니다. 원자료는 별도 보관합니다. 저장소 루트에서 python scripts/quarter_evidence.py 보관폴더 경로를 실행하면 내장 결과가 갱신됩니다.</p>
    ${Object.entries(hashes).map(([k,v])=>`<p class="digest">${esc(k)}<br>SHA-256 ${v}</p>`).join("")}</details></section>`;
}


function methodPage() {
  return `<header class="cover"><p class="cover-meta"><span>Investment Lab</span><span>투자 원칙 · 2026년 12월 29일</span></p>
  <h1 tabindex="-1">우리는 어떻게 투자하는가</h1>
  <p class="deck">미국에서는 시장을 이끄는 대형주와 재무 성과가 좋은 기업을 함께 담는 분기 모의 포트폴리오를 추적합니다. AI는 기업의 최근 실적과 현재 가격을 검토해 같은 명단 안에서 비중을 제안합니다.</p>
  <p class="cover-state"><a href="#/">이번 분기 리포트</a> · <a href="#/quarter">원래 규칙과 기록</a> · <a href="#/research">연구실</a></p></header>
  <section class="block"><h2>미국 주식 두 묶음을 분기마다 다시 고릅니다</h2>${RULE_LINE}
  <div class="pair"><div><h3>시총은 시장이 선택한 기업을 보여줍니다</h3><p>발행사 시가총액 상위 5곳을 같은 비중으로 담습니다. 소수의 큰 승자를 놓칠 위험을 줄이려는 선택입니다. 이미 가격에 반영된 높은 기대가 꺾이면 손실도 커집니다.</p></div>
  <div><h3>재무는 다른 후보를 찾는 기준입니다</h3><p>거래대금 상위 보통주 1,000개에서 수익성·투자·현금흐름 등 13개 신호의 상대 순위를 구합니다. 업종 분류와 시총 조건을 통과하고 유효 신호가 8개 이상인 후보 중 발행사별 중복을 정리해 5곳을 고릅니다.</p></div></div>
  <p>3·6·9·12월 미국 마지막 거래일 종가를 기준으로 정합니다. 두 명단에 겹치면 원안은 20%입니다. 분기 중에는 새 공시와 위험을 점검하고, 지난 결정을 소급해 고치지 않습니다.</p></section>
  <section class="block"><h2>70%와 30%를 섞어 얻은 것</h2>
  <p>같은 기간에 재무주를 섞자 시총 5개만 담았을 때보다 연복리는 0.02%p 높았고, 월말 최대낙폭은 3.44%p 작았습니다. 70/30은 집중 위험을 나누기 위해 선택한 비율입니다. 최적 비율은 확인하지 못했습니다.</p>
  <table class="lines"><caption>2014년 4월~2025년 11월 · 과거 모의 계산 · 달러 세전</caption><thead><tr><th scope="col">구성</th><th scope="col" class="num">연복리</th><th scope="col" class="num">최대낙폭</th></tr></thead><tbody>
  ${[["SPY","13.66","23.93"],["QQQ","19.16","32.58"],["시총 5개","24.24","32.18"],["교정 재무 5개","23.27","24.90"],["시총 70% + 재무 30%","24.26","28.73"]].map(([name,c,d])=>`<tr><th scope="row">${name}</th><td class="num">${c}%</td><td class="num">−${d}%</td></tr>`).join("")}</tbody></table>
  <p><a href="#/backtest">선택·다중검정 보정 결과와 47개 분기별 명단 보기 →</a></p>
  <details class="trust"><summary>보정 전 · 시총 5개 단독 · 연복리 차이의 불확실성</summary>
  <p>같은 140개월의 달러 수익률을 짝지어 다시 뽑았습니다. 시총 5개와 QQQ의 연복리 차이는 +5.08%p(95% 구간 +0.47~+10.74%p), SPY 대비 +10.58%p(+3.00~+19.34%p)입니다.</p>
  <p>12개월 원형 블록으로 1만 번 재표집한 백분위 구간입니다. QQQ 대비 하한은 6개월 블록에서 +0.13%p, 24개월에서 +1.13%p입니다. 앞 70개월(2014.4~2020.1)은 QQQ보다 연 1.86%p, 뒤 70개월(2020.2~2025.11)은 8.44%p 앞서 후반에 차이가 더 컸습니다. 전략 선택과 다중검정을 보정하지 않은 사후 분석이며 새 시장 환경이나 자료 오류까지 설명하지 못합니다.</p>
  <p>따라서 전향 관측에서는 시총 5개를 따로 기록합니다. 과거 70/30의 연복리는 시총 단독보다 0.02%p 높았고 최대낙폭은 3.44%p 작았습니다. 재무 30%의 역할은 하락 폭과 비용까지 함께 비교해야 판단할 수 있습니다.</p></details>
  <p class="fine">보관된 연구 자료로 재계산한 사후 비교입니다. AI 조정은 포함하지 않았습니다. 현재 사이트와 시총 자료 및 재무 명단이 달라 미래 기대수익으로 쓸 수 없습니다.</p>
  <details class="trust"><summary>계산 방법과 가장 큰 한계</summary><p>47개 분기 말의 시총 후보를 S&amp;P 500 비중 자료에서 가져오고, 월수익률 140개를 연결했습니다. 시총 쪽은 편도 0.25% 비용을 적용했고 재무 쪽은 FINAL-EDGE-01 교정 E의 분기 말 교체 경로를 사용했습니다. 분기마다 70/30으로 복귀할 때의 묶음 간 추가 비용과 개인 세금은 제외했습니다. 연구 입력 전체는 이 사이트에 없습니다.</p>
  <p>구글의 두 주식 종류를 같은 발행사로 연결하고 신호 수를 제한하자 2018년 이후 재무 5개의 연복리는 26.0%에서 25.1%로 낮아졌습니다. 순위가 세 달 늦으면 15.0%였습니다. 별도 27개월 대조에서 무료 자료로 복원한 5개의 연 추적오차는 21.5%였습니다.</p></details></section>
  <section class="block"><h2>AI가 바꾼 15%가 성과를 가릅니다</h2>
  <p>2026년 12월 28일 잠정안의 예입니다. 12월 24일 후보와 비교해 시총 묶음 안에서 10%p, 재무 묶음 안에서 5%p를 옮겼습니다. 두 안의 공통 비중은 85%입니다.</p>
  <div class="pair"><div><h3>비중을 늘린 기업</h3><p>MSFT·FCNCA 각 +4%p, NVDA·GOOGL 각 +3%p, ASML +1%p</p></div><div><h3>비중을 줄인 기업</h3><p>AAPL −7%p, ANF −4%p, AMZN −3%p, ADBE −1%p. CRM은 유지했습니다.</p></div></div>
  <p>어도비의 반복매출 성장 둔화와 ANF의 일회성 관세 환급을 반영했습니다. ASML은 전사 주식 수 기준으로 재무 순위가 3위에서 25위로 내려갔습니다. 장비 경쟁력을 이유로 비중을 높인 결정은 따로 평가합니다.</p>
  <h3>늘린 쪽이 줄인 쪽을 얼마나 앞선다면?</h3>
  <label for="impact">조정 폭으로 가중한 두 묶음의 수익률 차이</label>
  <p><input id="impact" type="range" min="-30" max="30" value="10" step="1"> <output id="impact-result" for="impact">${impactExample(10)}</output></p>
  <p class="fine">한 기간, 추가 비용 차감 전의 가정입니다. 예상 수익률은 아닙니다. AI 인프라와 연결된 5곳의 합산 비중이 62%에서 70%로 올라 같은 충격에 취약해졌습니다.</p>
  <p>AI의 기여는 같은 날 같은 금액으로 시작한 AI안과 원안의 세후 원화 자산 차이로 평가합니다. 종목별 비중 변화와 수익률을 곱해 기여를 나누고, 추가 거래비와 세금을 따로 봅니다. SPY·QQQ와의 차이는 전략 전체의 성적입니다. AI의 전향 성과는 아직 미측정입니다.</p></section>
  <section class="block"><h2>한국에서는 반도체 비중부터 확인합니다</h2>
  <p>한국 후보 B5는 삼성전자·SK하이닉스 비중과 업종·규모를 맞춘 비교군보다 연 3.64%p 앞섰습니다. SK스퀘어 비중까지 맞추자 차이는 0.11%p로 줄었습니다. 특정 종목이 만든 성과를 일반적인 선별 능력으로 보기 어렵습니다.</p>
  <p>한국은 KODEX 200을 기준으로 주간 판단을 따로 기록합니다. 개별주를 평가할 때는 지수와 겹치는 반도체 노출을 먼저 확인합니다. 미국의 70/30 규칙은 한국에 적용하지 않습니다.</p>
  <p class="fine">2017년 4월~2026년 9월 · 사후 분석 · <a href="#/research/kr-alpha-attribution-v1">한국 후보 성과 분해</a> · <a href="#decision">주간 운영 판단</a></p></section>
  <section class="block"><h2>반년 동안 바뀐 생각</h2>
  <ol class="risks"><li><h3>7~9월 · 예측이 맞으면 돈도 더 벌까?</h3><p>매수 시점과 비용을 맞추고 지수에 그대로 투자했을 때 얼마가 남는지부터 비교하기 시작했습니다.</p></li>
  <li><h3>10~11월 · 좋은 설명이 반복해서 통할까?</h3><p>한국에서 업종과 시장 신호를 더한 전략은 긴 구간에서 지수에 뒤졌습니다. 거시 지표는 위험을 이해하는 데 씁니다. <a href="#/research/kr-integrated-alpha-portfolio-v1">한국 통합 전략</a></p></li>
  <li><h3>12월 · 큰 승자를 놓치지 않으려면?</h3><p>모멘텀 ETF와 대형주 집중을 비교했고, 공시 위험을 이유로 기업을 걸러내다가 큰 승자도 놓쳤습니다. AI에 자동 제외 권한을 주지 않고 비중 조정의 결과를 별도로 추적합니다. <a href="#/research/spmo-satellite">모멘텀</a> · <a href="#/research/qqq-satellite-quant-v1">대형주</a> · <a href="#/research/qqq-satellite-evidence-v1">AI의 선별 한계</a></p></li></ol></section>`;
}

function parseRoute(hash) {
  const m = /^#\/([a-z]*)(?:\/([^?]*))?(?:\?(.*))?$/.exec(hash || "");
  if (!m) return null;
  let id = null;
  try { id = m[2] ? decodeURIComponent(m[2]) : null; } catch (_) { id = m[2]; }
  return { page: ["method", "backtest", "scenario", "quarter", "market", "research", "paper", "investor"].includes(m[1]) ? m[1] : "home", id, params: new URLSearchParams(m[3] || "") };
}
function labQuery(filter) {
  const q = new URLSearchParams();
  for (const k of ["tab", "q", ...LAB_FILTERS]) if (filter[k]) q.set(k, filter[k]);
  return `#/research${q.toString() ? `?${q}` : ""}`;
}
function labFilter(params) {
  const f = Object.fromEntries(["tab", "q", ...LAB_FILTERS].map((k) => [k, params.get(k) || ""]));
  if (!["papers", "investors"].includes(f.tab)) f.tab = "";
  return f;
}
const searchText = (...parts) => parts.flat(3).filter((v) => typeof v === "string").join(" ").toLowerCase();
function searchLab(index, f) {
  const words = f.q.trim().toLowerCase().split(/\s+/).filter(Boolean), hit = (t) => words.every((w) => t.includes(w));
  if (f.tab === "papers") return index.papers.filter((p) => hit(searchText(p.authors, p.title, String(p.year), p.journal, p.claim, p.difference)));
  if (f.tab === "investors") return index.investors.filter((p) => hit(searchText(p.name, p.source, p.philosophy, p.conditions, p.counter)));
  const order = ["IN_USE", "HOLD", "REJECTED", "NOT_APPLICABLE", "UNSTATED"], rank = (s) => (s.curated ? 0 : 10) + order.indexOf(s.adoption);
  const inside = { market: "markets", theme: "themes", sector: "sectors" };
  return index.studies.filter((s) => Object.entries(inside).every(([k, field]) => !f[k] || s[field].includes(f[k])) && (!f.stage || s.stage === f.stage) && (!f.adoption || s.adoption === f.adoption)
    && hit(searchText(s.id, s.title, s.question, s.principle, s.sample, s.benchmark, s.result, s.counter, s.impact, s.correction, s.metrics, s.prs.map((n) => `#${n}`), s.themes.map((t) => index.labels.themes[t]))))
    .sort((a, b) => rank(a) - rank(b) || String(b.date || "").localeCompare(String(a.date || "")));
}
const ADOPTION_CLASS = { IN_USE: "in", HOLD: "hold", REJECTED: "out", NOT_APPLICABLE: "same", UNSTATED: "same" };
const LAB_FIRST = 20;
function labList(index, f) {
  const rows = searchLab(index, f);
  if (!rows.length) return `<div class="empty-lab"><p>조건에 맞는 항목이 없습니다.</p><a class="button" href="${esc(f.tab ? `#/research?tab=${f.tab}` : "#/research")}">조건 지우기</a></div>`;
  if (f.tab === "papers") return `<ul class="study-list">${rows.map((p) => `<li><a href="#/paper/${encodeURIComponent(p.id)}"><h3>${esc(p.title)}</h3><p>${esc(p.claim || "요약 없음")}</p><p class="meta">${esc(p.authors)} · ${esc(p.year)} · ${p.kind === "further" ? "추가로 읽을 자료" : `연결된 연구 ${p.studies.length}건`}</p></a></li>`).join("")}</ul>`;
  if (f.tab === "investors") return `<ul class="study-list">${rows.map((p) => `<li><a href="#/investor/${encodeURIComponent(p.id)}"><h3>${esc(p.name)}</h3><p>${esc(p.philosophy)}</p><p class="meta">${esc(p.source)} · 연결된 연구 ${p.studies.length}건</p></a></li>`).join("")}</ul>`;
  const line = (s) => `<li><a href="#/research/${encodeURIComponent(s.id)}"><h3>${esc(s.title)}</h3><p>${esc(s.result || s.question || "색인에 결과 요약 없음")}</p><p class="meta"><b class="act ${ADOPTION_CLASS[s.adoption]}">${esc(index.labels.adoption[s.adoption])}</b> ${esc([index.labels.stages[s.stage], s.markets.map((m) => MARKET_LABEL[m] || m).join("·"), s.themes.slice(0, 2).map((t) => index.labels.themes[t]).join("·"), s.date].filter(Boolean).join(" · "))}</p></a></li>`, list = (part) => `<ul class="study-list">${part.map(line).join("")}</ul>`;
  return `${list(rows.slice(0, LAB_FIRST))}${rows.length > LAB_FIRST ? `<details class="more-studies"><summary>나머지 ${rows.length - LAB_FIRST}건 보기</summary>${list(rows.slice(LAB_FIRST))}</details>` : ""}`;
}
function labCount(index, f) {
  const n = searchLab(index, f).length, all = f.tab === "papers" ? index.papers.length : f.tab === "investors" ? index.investors.length : index.studies.length;
  return n === all ? `${all}건` : `${all}건 중 ${n}건`;
}
function labPage(index, f) {
  const l = index.labels, select = (key, name, options) => `<label><span>${name}</span><select name="${key}"><option value="">전체</option>${Object.entries(options).filter(([k]) => index.studies.some((s) => [s.markets, s.themes, s.sectors, s.stage, s.adoption].flat().includes(k))).map(([k, v]) => `<option value="${esc(k)}"${f[key] === k ? " selected" : ""}>${esc(v)}</option>`).join("")}</select></label>`;
  const tab = (key, name) => `<a href="${esc(labQuery({ tab: key, q: f.q }))}"${f.tab === key ? ' aria-current="page"' : ""}>${name}</a>`;
  const n = (k) => index.studies.filter((s) => s.adoption === k).length;
  return `<header class="page-head"><h1 tabindex="-1">연구실</h1><p class="brief-note">연구 ${index.studies.length}건 가운데 운영에 참고하는 것은 ${n("IN_USE")}건, 채택하지 않은 것은 ${n("REJECTED")}건입니다. 실패와 보류도 그대로 둡니다. ${esc(index.capturedOn)} 정리.</p></header>
    <nav class="lab-tabs" aria-label="연구실 구분">${tab("", "연구")}${tab("papers", "논문")}${tab("investors", "투자자")}</nav>
    <form class="lab-form" role="search"><label class="search"><span>검색</span><input type="search" name="q" value="${esc(f.q)}" placeholder="${f.tab ? "이름, 제목, 내용" : "모멘텀, 반도체, #437"}" autocomplete="off" /></label>${f.tab ? "" : `${select("market", "시장", MARKET_LABEL)}${select("theme", "주제", l.themes)}${select("adoption", "채택 여부", l.adoption)}${["sector", "stage"].map((k) => f[k] ? select(k, k === "sector" ? "산업" : "증거 단계", l[`${k}s`]) : "").join("")}`}</form>
    <div class="lab-bar"><p id="labCount" role="status">${labCount(index, f)}</p><button type="button" class="link-button" data-copy-link>이 조건의 주소 복사</button></div><div id="labList">${labList(index, f)}</div>`;
}
const RESEARCH_HOSTS = ["github.com", "raw.githubusercontent.com"];
const openLink = (url, label) => { let host = ""; try { const u = new URL(url); if (u.protocol === "https:" && !u.username) host = u.host; } catch (_) { /* shown as text */ } return host ? `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(label)}</a>` : esc(label); };
const studyLinks = (index, ids) => ids.map((id) => index.studies.find((s) => s.id === id)).filter(Boolean).map((s) => `<li><a href="#/research/${encodeURIComponent(s.id)}">${esc(s.title)}</a> <small>${esc(index.labels.adoption[s.adoption])}</small></li>`).join("");
const missingText = (v) => v ? esc(v) : '<span class="none">색인에 없음. 원문에서 확인</span>';
function studyPage(index, id, back) {
  const s = index.studies.find((x) => x.id === id), l = index.labels;
  if (!s) return `<header class="page-head"><h1 tabindex="-1">없는 연구 주소입니다</h1></header><p><a href="#/research">연구 목록으로</a></p>`;
  const row = (k, v) => `<div><dt>${k}</dt><dd>${missingText(v)}</dd></div>`, led = s.ledger, papers = s.papers.map((p) => index.papers.find((x) => x.id === p)).filter(Boolean), people = s.investors.map((p) => index.investors.find((x) => x.id === p)).filter(Boolean);
  const differs = led && Object.entries(led).some(([k, v]) => v && v !== s[k]);
  return `<p class="back"><a href="${esc(back)}">연구 목록</a></p><header class="page-head"><p class="kicker">${esc([s.markets.map((m) => MARKET_LABEL[m] || m).join("·"), ...s.themes.map((t) => l.themes[t]), ...s.sectors.map((t) => l.sectors[t])].filter(Boolean).join(" · "))}</p><h1 tabindex="-1">${esc(s.title)}</h1><p class="brief-note">${missingText(s.result)}</p></header>
    <dl class="facts study-facts"><div><dt>채택 여부</dt><dd>${esc(l.adoption[s.adoption])}</dd></div><div><dt>증거 단계</dt><dd>${esc(l.stages[s.stage])}</dd></div><div><dt>최종 갱신</dt><dd>${esc(s.date || "미기록")}</dd></div><div><dt>정정</dt><dd>${s.correction ? "있음" : "기록 없음"}</dd></div></dl>
    ${s.metrics.length ? `<section><h2>핵심 숫자</h2><table class="lines kv"><tbody>${s.metrics.map(([k, v]) => `<tr><th scope="row">${esc(k)}</th><td class="num now">${esc(v)}</td></tr>`).join("")}</tbody></table></section>` : ""}
    <section class="reading"><h2>무엇을 물었고 왜 될 거라 봤나</h2><dl>${row("질문", s.question)}${row("경제적 이유", s.principle)}${row("표본과 기간", s.sample)}${row("비교 기준과 비용", s.benchmark)}</dl></section>
    <section class="reading"><h2>믿기 어려운 이유와 쓰임</h2><dl>${row("가장 강한 반례", s.counter)}${row("현재 정책에 미친 영향", s.impact)}${row("정정 이력", s.correction)}${s.prospective ? row("전향 기록", s.prospective) : ""}${s.rerun ? row("재실행", s.rerun) : ""}</dl></section>
    ${papers.length || people.length ? `<section><h2>참고한 논문과 투자자</h2><ul class="refs">${papers.map((p) => `<li><a href="#/paper/${encodeURIComponent(p.id)}">${esc(p.authors)} (${esc(p.year)}), ${esc(p.title)}</a></li>`).join("")}${people.map((p) => `<li><a href="#/investor/${encodeURIComponent(p.id)}">${esc(p.name)}, ${esc(p.source)}</a></li>`).join("")}</ul></section>` : ""}
    <section><h2>원문</h2><ul class="refs">${s.refs.map((r) => `<li>${safeSourceLink(r.url, r.label, RESEARCH_HOSTS)}</li>`).join("") || "<li>연결된 원문 없음</li>"}</ul>${differs ? `<details class="trust"><summary>증거 원장에 적힌 그대로 보기</summary><dl class="reading">${[["question", "질문"], ["sample", "표본"], ["result", "결과"], ["correction", "정정"]].filter(([k]) => led[k]).map(([k, n]) => `<div><dt>${n}</dt><dd>${esc(led[k])}</dd></div>`).join("")}</dl></details>` : ""}<p class="fine">기준 커밋 <code>${esc((s.commit || "").slice(0, 12) || "미기록")}</code>${s.curated ? "" : " · 경제적 이유나 반례가 정리되지 않은 항목입니다"} · 경제적 이유는 질문의 배경 논리를 풀어 쓴 것이며 검증된 사실이 아닙니다</p></section>`;
}
function paperPage(index, id) {
  const p = index.papers.find((x) => x.id === id);
  if (!p) return '<header class="page-head"><h1 tabindex="-1">없는 논문 주소입니다</h1></header><p><a href="#/research?tab=papers">논문 목록으로</a></p>';
  return `<p class="back"><a href="#/research?tab=papers">논문 목록</a></p><header class="page-head"><p class="kicker">${esc(p.authors)} · ${esc(p.year)}${p.journal ? ` · ${esc(p.journal)}` : ""}</p><h1 tabindex="-1">${esc(p.title)}</h1><p class="brief-note">${missingText(p.claim)}</p></header><section class="reading"><dl><div><dt>우리 구현과 다른 점</dt><dd>${missingText(p.difference)}</dd></div><div><dt>구분</dt><dd>${p.kind === "further" ? "추가로 읽을 자료. 연구에 쓰지 않았습니다" : "연구에서 실제로 참고"}</dd></div><div><dt>원문</dt><dd>${openLink(p.url, p.url.replace(/^https:\/\//, ""))}</dd></div></dl></section><section><h2>연결된 연구</h2><ul class="refs">${studyLinks(index, p.studies) || "<li>없음</li>"}</ul></section>`;
}
function investorPage(index, id) {
  const p = index.investors.find((x) => x.id === id);
  if (!p) return '<header class="page-head"><h1 tabindex="-1">없는 투자자 주소입니다</h1></header><p><a href="#/research?tab=investors">투자자 목록으로</a></p>';
  return `<p class="back"><a href="#/research?tab=investors">투자자 목록</a></p><header class="page-head"><p class="kicker">${esc(p.origin)}</p><h1 tabindex="-1">${esc(p.name)}</h1><p class="brief-note">${esc(p.philosophy)}</p></header><section class="reading"><dl><div><dt>통하는 조건</dt><dd>${missingText(p.conditions)}</dd></div><div><dt>반례</dt><dd>${missingText(p.counter)}</dd></div><div><dt>원문</dt><dd>${openLink(p.url, p.source)} · ${esc(p.access)}</dd></div></dl></section><section><h2>연결된 연구</h2><ul class="refs">${studyLinks(index, p.studies) || "<li>없음</li>"}</ul></section>`;
}

function startTerminal() {
  const $ = (s) => document.querySelector(s);
  let market = "KR";
  try {
    if (sessionStorage.getItem("investment-market") === "US") market = "US";
  } catch (_) {
    /* Storage can be disabled. */
  }
  let kind = "weekly";
  let bundle = null;
  let researchBundle = null;
  let researchFailure = null;
  let quantBundle = null;
  let quantFailure = null;
  let quantShown = null;
  let feedBundle = null;
  let feedFailure = null;
  let planBundle = null;
  let planFailure = null;
  let labIndex = null;
  let labFailure = null;
  let labLoading = false;
  let labBack = "#/research";
  let viewShown = null;
  let shownHash = null;
  let followed = false; // the last hash change came from a link, not from Back
  let settled = false; // the reader has moved the page; stop holding an anchor in place
  const scrolls = new Map();
  let site = null;
  let siteLoading = true;
  let activeContext = null;
  let performanceOpened = false;
  let loading = true;
  let publicationError = false;
  let inFlight = false;
  const reports = {};
  const sourceLoading = new Set();
  const failures = {};
  const visible = { P0: true, P1: true, C1: true, C2: true };
  const currentStudy = () => studyData(reports[kind], market, kind);
  function renderEvidence(d) {
    const rows = (bundle?.receipts || [])
      .filter((r) => validReceipt(r, market))
      .sort((a, b) => a.asOfDate.localeCompare(b.asOfDate));
    $("#evidencePanel").innerHTML =
      `<div class="evidence-grid"><article class="evidence-box"><h3>투자 판단 이력과 과거 연구</h3><p>${rows.length ? `확정된 투자 판단 ${rows.length}건 · 첫 기록 ${esc(rows[0].asOfDate)}. 이후 성과를 평가할 기간이 아직 부족합니다.` : "현재 조회에서 확정된 투자 판단을 확인하지 못했습니다."} 2013–2026 시뮬레이션은 그 전향 실적이 아닙니다.</p><details><summary>투자 판단 이력·데이터 근거</summary>${rows.map((r) => `<p>${esc(r.asOfDate)} · 종목 ${r.stockCount}개 · ${esc(statusText(r.status))}<br><span class="digest">${esc(r.digest)}</span></p>`).join("")}${bundle ? `<p>${link("ledger/weekly-decisions/receipts.jsonl", "투자 판단 이력 원문", bundle.commit)}</p><p class="digest">조회 commit ${esc(bundle.commit)} · 숫자 토큰 보존 SHA-256 확인</p>` : "<p>네트워크나 게시 자료가 복구되면 다시 확인합니다.</p>"}</details></article>
      <article class="evidence-box"><h3>${market === "KR" ? "교정 지수와 종목 가격의 한계" : "미국 데이터의 범위"}</h3><p>${market === "KR" ? "KODEX 200 분배금 이중 반영 수치는 헤드라인에서 제외했습니다. 교정 지수는 공식 분배금 대조를 거쳤지만, 종목 시세는 6종목 표본 감사 범위입니다." : "SPY가 공식 기준지수입니다. 퇴출 종목 가격과 생존편향 때문에 과거 미국 종목선택 성과를 검증된 결과로 표시하지 않습니다."}</p><details><summary>원천 감사·연구 문서</summary><p>${link("docs/weekly-passive-first-v1.md", "주간 규칙과 평가")}<br>${link(market === "KR" ? "docs/weekly-decision/kodex200-benchmark-audit.md" : "docs/us-source-readiness-v1.md", "데이터 품질과 한계")}<br>${link("docs/alpha-research-philosophy-v2.md", "연구 원칙")}</p><p>${market === "KR" ? "과거 보정의 기대초과는 봉인된 구형 기준지수 자료를 읽습니다. 교정 성과를 보고 판단 문턱이나 파라미터를 바꾸지 않았습니다." : "SPY는 공식 기준이고, 병합된 QQQ 자료는 별도 수동 연구 대안입니다. 원천 빈티지·기간·통화·분배금 및 외부 대조 한계를 함께 확인해야 하며, 현재 정책의 잔여 자산은 SPY를 유지합니다."}</p></details></article></div>`;
  }
  const route = () => (location.hash && location.hash !== "#" ? parseRoute(location.hash) : parseRoute("#/"));
  function viewMarkup(at) {
    if (at.page === "scenario") return scenarioPage();
    if (at.page === "backtest") return backtestPage(at.params,planBundle,planFailure);
    if (at.page === "method") return methodPage();
    if (["research", "paper", "investor"].includes(at.page)) {
      if (labFailure) return `<header class="page-head"><h1 tabindex="-1">연구 목록을 표시하지 않습니다</h1><p class="brief-note">${labFailure.code === "INVALID" ? "목록 파일이 이 화면과 맞지 않습니다. 새로 고치면 풀릴 수 있습니다." : "목록 파일을 불러오지 못했습니다."}</p></header><p><button type="button" class="button" data-load-lab>다시 불러오기</button> ${link("research/next_alpha_program_v1/EVIDENCE-MAP-ko.md", "증거 원장 원문", "main")}</p>`;
      if (!labIndex) return '<header class="page-head"><h1 tabindex="-1">연구실</h1><p class="brief-note">연구 목록을 불러오고 있습니다.</p></header>';
      if (at.page === "paper") return paperPage(labIndex, at.id);
      if (at.page === "investor") return investorPage(labIndex, at.id);
      return at.id ? studyPage(labIndex, at.id, labBack) : labPage(labIndex, labFilter(at.params));
    }
    const view = planView(planBundle, planFailure), rows = planNames(planRows(view.record, view.base, Boolean(planBundle?.comparable)), quantBundle, feedBundle, site);
    if (at.page === "quarter") return quarterPage(planBundle, view, rows, quantBundle, site, feedBundle);
    if (at.page === "market") return marketPage(site, siteLoading, feedBundle, feedFailure);
    const states = ["KR", "US"].map((m) => ({ name: MARKET_LABEL[m], bench: m === "KR" ? "KODEX 200" : "SPY", d: decisionState(bundle, m), champion: championState(researchBundle, m, site, Date.now(), researchFailure), loading }));
    return reportPage({ view, rows, quant: quantBundle, quantFailure, site, siteLoading, feed: feedBundle, feedFailure, states });
  }
  function renderView() {
    const at = route(), hash = location.hash || "#/", moved = hash !== shownHash, view = $("#view");
    $("#operations").hidden = Boolean(at); view.hidden = !at;
    const active = at ? { scenario: "backtest", paper: "research", investor: "research", quarter: "home" }[at.page] || at.page : "operations";
    document.querySelectorAll("[data-page]").forEach((a) => { if (a.dataset.page === active) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
    document.querySelectorAll(".ops-nav a").forEach((a) => { if (a.getAttribute("href") === hash) a.setAttribute("aria-current", "true"); else a.removeAttribute("aria-current"); });
    if (at) {
      if (["research", "paper", "investor"].includes(at.page)) { ensureLab(); if (at.page === "research" && !at.id) labBack = hash; }
      const markup = viewMarkup(at);
      if (markup !== viewShown) {
        const open = moved ? [] : [...view.querySelectorAll("details[open] > summary")].map((s) => s.textContent), focus = !moved && view.contains(document.activeElement) ? document.activeElement : null, key = focus && (focus.getAttribute("href") || focus.textContent);
        view.innerHTML = viewShown = markup;
        view.querySelectorAll("details > summary").forEach((s) => { if (open.includes(s.textContent)) s.parentElement.open = true; });
        if (focus) [...view.querySelectorAll("a,button,summary,h1")].find((e) => (e.getAttribute("href") || e.textContent) === key)?.focus({ preventScroll: true });
      }
    }
    if (moved) {
      const first = shownHash === null;
      shownHash = hash; settled = false;
      document.title = `${at ? view.querySelector("h1")?.textContent || "리포트" : "보관된 기록"} · Investment Research`;
      if (at) { if (!first) view.querySelector("h1")?.focus({ preventScroll: true }); window.scrollTo(0, followed ? 0 : scrolls.get(hash) || 0); }
      followed = false;
    }
    if (!at && !settled) { if (hash === "#decision") window.scrollTo(0, 0); else document.getElementById(hash.slice(1))?.scrollIntoView(); }
  }
  async function ensureLab() {
    if (labIndex || labLoading || labFailure) return;
    labLoading = true;
    try { labIndex = await loadResearchIndex(); } catch (error) { labFailure = error; }
    labLoading = false; render();
    document.title = `${$("#view h1")?.textContent || "연구실"} · Investment Research`;
  }
  async function refreshPlan() {
    try { planBundle = await loadPlan(); planFailure = null; }
    catch (error) { planBundle = null; planFailure = { code: error.code || "FETCH_FAILED", message: error.message }; }
    render();
  }
  function render() {
    document.documentElement.dataset.market = market;
    document
      .querySelectorAll("button[data-market]")
      .forEach((b) =>
        b.setAttribute("aria-pressed", String(b.dataset.market === market)),
      );
    document
      .querySelectorAll("[data-study]")
      .forEach((b) =>
        b.setAttribute("aria-pressed", String(b.dataset.study === kind)),
      );
    $("#marketContext").textContent =
      market === "KR"
        ? "KR / KRX · KRW · 독립 판단"
        : "US / NYSE·Nasdaq · USD · 독립 판단";
    $("#studySwitch").hidden = market === "US";
    const s = currentStudy();
    const d = decisionState(bundle, market);
    if (publicationError)
      d.reason =
        /무결성|중복/.test(publicationError.message) || publicationError instanceof SyntaxError
          ? "투자 판단 데이터 검증 실패: 공개 기록의 형식·무결성을 확인할 수 없습니다."
          : "투자 판단이나 게시 상태 조회에 실패했습니다. 현재 비중을 표시하지 않습니다.";
    $("#decisionPanel").setAttribute("aria-busy", String(loading));
    let p1 = decisionMarkup(d, market, bundle?.commit, bundle?.publication);
    if (d.state === "UNAVAILABLE_OR_BLOCKED") p1=`<article class="decision-card strategy-current" data-current-strategy="P1"><div class="card-meta"><b>P1 · 주간 비교 판단</b><span class="pill warn">현재 판단 확인 불가</span></div>${p1}</article>`;
    else {
      p1=p1.replace('class="decision-card"','class="decision-card strategy-current" data-current-strategy="P1"')
        .replace("</h2>",`</h2><p class="current-total">확정된 투자 판단 · ${esc(statusText(d.receipt.status))} · 합계 100%</p>`)
        .replace("</details></article>",`<p class="digest">원천 입력 SHA-256 ${esc(d.receipt.inputs?.siteDataSha256 || "투자 판단 원문 참조")}</p><p>제외: ${esc((d.receipt.excluded || []).map(x=>`${x.ticker}: ${exclusionText(x.codes)}`).join(" · ") || d.receipt.noTradeReason || "추가 제외 미기록")}</p><p>이전 관측 차이: ${esc(JSON.stringify(d.receipt.previousWeekChange || "미기록"))}</p></details></article>`);
    }
    const champion=championState(researchBundle,market,site,Date.now(),researchFailure);
    $("#decisionPanel").innerHTML = loading
      ? '<p class="loading">게시된 투자 판단을 확인하고 있습니다.</p>'
      : `<p class="watch-note">미국 공식 투자안은 <a href="#/">70/30 분기안</a>입니다. P1은 별도 주간 비교 전략입니다. C1은 CHAMPION 선정 종목과 현금, C2는 같은 종목·비중과 잔여 지수 ETF를 비교하는 연구 전용 판단입니다.</p><div class="current-strategies">${p1}${championMarkup(champion,"C1",market)}${championMarkup(champion,"C2",market)}</div>`;
    $("#performancePanel").setAttribute(
      "aria-busy",
      String(performanceOpened && !reports[kind] && !failures[kind]),
    );
    $("#performancePanel").innerHTML =
      !performanceOpened ? '<div class="empty"><p>과거 연구 자료는 요청할 때만 불러옵니다. 현재 전략 판단·시장·13F는 별도 원천을 사용합니다.</p><button type="button" class="detail-button" data-load-performance>전략별 과거 성과 불러오기</button></div>' : !reports[kind] && !failures[kind]
        ? '<p class="loading">교정된 원본 연구 자료를 확인하고 있습니다.</p>'
        : performanceMarkup(s, market, visible, reports.usd, archivedChampionMarkup(archivedChampionSnapshot(researchBundle,market),market)) + (market==="US"?`<p class="notice">미국의 과거 C1/C2는 생존편향·가격 이력 한계로 검증된 종목 선택 성과를 표시하지 않습니다.</p>${qqqMarkup(reports.qqq)}`:"");
    $("#watchlistPanel").innerHTML = loading
      ? '<p class="loading">투자 판단의 관찰 기록을 확인하고 있습니다.</p>'
      : watchlistMarkup(d);
    const quant = quantMarkup(quantBundle, quantFailure, market);
    if (quant !== quantShown) $("#quantPanel").innerHTML = quantShown = quant; // keep opened rows open
    renderEvidence(d);
    $("#siteStatus").textContent=siteLoading?"운영 시장 자료 확인 중":site ? `${statusText(sourceMode(site))} · 자료 관측 ${site.generatedAt || "미기록"} · ${siteIsCurrent(site)?"게시 시각 기준 충족":"게시 지연/미확인 — 과거 관측으로만 표시"}${site.recommendationsBlocked?" · 전략 안전 차단":""}` : "운영 시장 자료 조회 불가 · 저장된 공식 기관 공시는 별도 표시 가능";
    $("#marketPanel").innerHTML=marketMarkup(site,market);
    if (sourceMode(site)==="live") {
      const h=site.marketDataHealth;
      $("#siteStatus").textContent += h ? ` · 시장 자료 ${statusText(h.status)} · 수집 ${number(h.fetched)}/${number(h.requested)} · 최신 ${number(h.current)} / 지연 ${number(h.delayed)} / 오래됨 ${number(h.stale)} · 중요 누락 ${(h.missingCritical || []).join(", ") || "없음"} · 중요 지연 ${(h.staleCritical || []).join(", ") || "없음"}` : " · 시장 자료 품질 요약 미보고";
    }
    $("#macroPanel").innerHTML=macroMarkup(site,market);
    if (sourceMode(site)==="live" && site.macroRegime?.pointInTimeLimitations)
      $("#macroPanel").insertAdjacentHTML("beforeend",`<p class="notice">발표 시점 검증 한계: ${esc(site.macroRegime.pointInTimeLimitations)}</p>`);
    const institutions=(sourceMode(site)==="live"?site?.institutionalHoldings13F:null) || cachedInstitutions(reports.institutionalCache);
    const nps=(sourceMode(site)==="live"?site?.nationalPensionService:null) || cachedNps(reports.npsCache);
    $("#institutionalPanel").innerHTML=institutionalMarkup(institutions);
    $("#npsPanel").innerHTML=npsMarkup(nps);
    if (institutions?.sourceIdentity) $("#institutionalPanel").insertAdjacentHTML("beforeend",`<p class="source-caption">운영 자료 조회 실패 시 사용하는 저장된 공식 공시 · ${link(institutions.sourceIdentity.path,"저장된 공시 원문")}</p><details><summary>공시 자료 무결성 검증값</summary><p class="digest">${esc(institutions.sourceIdentity.sha256)}</p></details>`);
    if (nps?.sourceIdentity) $("#npsPanel").insertAdjacentHTML("beforeend",`<p class="source-caption">저장된 공식 공시 · ${link(nps.sourceIdentity.path,"기금 캐시 원본")}</p>`);
    renderView();
  }
  async function ensureSource(key) {
    if (reports[key] || sourceLoading.has(key)) return;
    sourceLoading.add(key);
    try {
      reports[key] = await loadSource(key);
      delete failures[key];
    } catch (_) {
      failures[key] = true;
    }
    sourceLoading.delete(key);
    render();
  }
  async function refresh() {
    if (inFlight) return;
    inFlight = true;
    loading = true;
    bundle = null;
    researchBundle = null;
    researchFailure = null;
    publicationError = false;
    $("#refresh").disabled = true;
    render();
    try {
      bundle = await loadPublication();
      try { researchBundle = await loadResearchPublication(bundle.commit); }
      catch (error) { researchBundle=null; researchFailure={code:error.code || (/데이터 검증 실패/.test(error.message) ? "INTEGRITY_FAILED" : "FETCH_FAILED")}; }
    } catch (error) {
      publicationError = error;
    }
    loading = false;
    inFlight = false;
    $("#refresh").disabled = false;
    render();
  }
  window.history.scrollRestoration = "manual";
  window.addEventListener("scroll", () => { if (shownHash === (location.hash || "#/")) scrolls.set(shownHash, window.scrollY); }, { passive: true });
  for (const type of ["wheel", "touchmove", "keydown"]) window.addEventListener(type, () => { settled = true; }, { passive: true });
  window.addEventListener("hashchange", () => {
    if (location.hash === "#quant" && market !== "US") market = "US"; // the list is US only
    if (location.hash === "#performance" && !performanceOpened) openPerformance();
    render();
  });
  document.addEventListener("click", (event) => {
    const button=event.target.closest("#case-lab [data-preset]");
    if (button) changeCase(button.closest("#case-lab"),Number(button.dataset.preset));
  });
  document.addEventListener("input", (event) => {
    if (event.target.matches("#case-lab [data-factor]")) {
      changeCase(event.target.closest("#case-lab"));
      return;
    }
    if (event.target.id === "impact") { $("#impact-result").textContent = impactExample(event.target.value); return; }
    const form = event.target.closest(".lab-form");
    if (!form || !labIndex) return;
    const f = labFilter(new URLSearchParams({ ...Object.fromEntries(new FormData(form)), tab: labFilter(route().params).tab }));
    history.replaceState(null, "", labQuery(f));
    shownHash = labBack = location.hash; viewShown = labPage(labIndex, f);
    $("#labList").innerHTML = labList(labIndex, f); $("#labCount").textContent = labCount(labIndex, f);
    const next = document.createElement("template"); next.innerHTML = viewShown;
    $(".lab-tabs").replaceWith(next.content.querySelector(".lab-tabs"));
  });
  document.addEventListener("submit", (event) => { if (event.target.closest(".lab-form")) event.preventDefault(); });
  document.addEventListener("click", (event) => {
    if (event.target.closest(".skip-link")) { event.preventDefault(); $("#main").focus(); return; }
    if (event.target.closest('a[href^="#"]')) followed = true;
    if (event.target.closest("[data-load-lab]")) { labFailure = null; render(); return; }
    const copy = event.target.closest("[data-copy-link]");
    if (copy) {
      const done = (text) => { copy.textContent = text; window.setTimeout(() => { copy.textContent = "이 조건의 주소 복사"; }, 2500); };
      Promise.resolve().then(() => navigator.clipboard.writeText(location.href)).then(() => done("복사했습니다"), () => done("주소창의 주소를 복사하세요"));
      return;
    }
    if (event.target.closest('a[href="#performance"], [data-load-performance]')) openPerformance();
    const contextButton=event.target.closest("[data-context-kind]");
    if (contextButton) {
      const type=contextButton.dataset.contextKind, id=contextButton.dataset.contextId;
      const institutions=(sourceMode(site)==="live"?site?.institutionalHoldings13F:null) || cachedInstitutions(reports.institutionalCache);
      const x=type==="index" ? site?.indices?.find(r=>r.symbol===id) : type==="macro" ? macroIndicators(site).find(r=>r.name===id) : institutions?.managers.find(r=>r.id===id);
      if (!x) return;
      activeContext={type,x,range:type==="macro"?"1Y":"3M"};
      renderContext(); $("#contextDialog").showModal(); return;
    }
    const rangeButton=event.target.closest("[data-context-range]");
    if (rangeButton && activeContext) { activeContext.range=rangeButton.dataset.contextRange; renderContext(); return; }
    const marketButton = event.target.closest("button[data-market]");
    if (marketButton) {
      market = marketButton.dataset.market;
      kind = "weekly";
      try {
        sessionStorage.setItem("investment-market", market);
      } catch (_) {
        /* No persistence required when denied. */
      }
      render();
      refreshQuant();
      if (performanceOpened) openPerformance();
      return;
    }
    const studyButton = event.target.closest("[data-study]");
    if (studyButton && market === "KR") {
      kind = studyButton.dataset.study;
      render();
      openPerformance();
      return;
    }
    const weekButton = event.target.closest("[data-week]");
    if (weekButton) {
      const d = currentStudy()?.stockDecisions.find(
        (r) => r.date === weekButton.dataset.week,
      );
      if (!d) return;
      const expanded = weekButton.getAttribute("aria-expanded") === "true";
      document
        .querySelectorAll("[data-week]")
        .forEach((b) => b.setAttribute("aria-expanded", "false"));
      const detail = $("#weekDetail");
      detail.hidden = expanded;
      if (!expanded) {
        weekButton.setAttribute("aria-expanded", "true");
        detail.innerHTML = `<b>실행 ${esc(d.date)} · 신호 ${esc(d.signalDate)}</b><div class="tickers">${d.holdings.map((t) => `<span>${esc(t)}</span>`).join("")}</div><p>이 과거 결정 자료에는 종목별 비중이 없습니다. 개별 주 초과수익이나 비중을 추정해 채우지 않습니다.</p>`;
      }
    }
  });
  const point = (event) => { const plot = event.target.closest?.(".plot"); if (!plot) return; const box = plot.getBoundingClientRect(); readPlot(plot, (event.clientX - box.left) / box.width); };
  document.addEventListener("pointermove", point);
  document.addEventListener("pointerdown", point);
  document.addEventListener("pointerout", (event) => { const plot = event.target.closest?.(".plot"); if (plot && !plot.contains(event.relatedTarget)) plot.querySelectorAll(".tip, .cursor").forEach((e) => { e.hidden = true; }); });
  document.addEventListener("keydown", (event) => {
    const plot = event.target.closest?.(".plot"), step = { ArrowLeft: -0.01, ArrowRight: 0.01 }[event.key];
    if (!plot || !step) return;
    event.preventDefault(); readPlot(plot, Number(plot.dataset.at || 1) + step);
  });
  document.addEventListener("change", (event) => {
    if (event.target.matches("[data-line]")) {
      visible[event.target.dataset.line] = event.target.checked;
      const s = currentStudy();
      if (s) $("#chartPlot").innerHTML = chartMarkup(s, visible);
    }
  });
  $("#refresh").addEventListener("click", () => {
    refresh();
    loadSite();
    refreshQuant();
    refreshPlan();
    refreshFeed();
    if (performanceOpened) openPerformance();
  });
  function renderContext() {
    if (activeContext) $("#contextDialogBody").innerHTML=activeContext.type==="manager"?managerDetail(activeContext.x):chartDetail(activeContext.x,activeContext.type,activeContext.range);
  }
  $("#closeDialog").addEventListener("click",()=>$("#contextDialog").close());
  async function loadSite() {
    siteLoading=true; render();
    try { site=JSON.parse(decode(await getBytes("data/site-data.json"))); } catch (_) { site=null; }
    siteLoading=false; render();
    if (sourceMode(site)!=="live" || !site?.institutionalHoldings13F) ensureSource("institutionalCache");
    if (sourceMode(site)!=="live" || !site?.nationalPensionService) ensureSource("npsCache");
  }
  function openPerformance() {
    performanceOpened=true; ensureSource(kind);
    if (market==="US") { ensureSource("usd"); ensureSource("qqq"); }
  }
  async function refreshQuant() {
    try { quantBundle = await loadQuant(); quantFailure = null; }
    catch (error) { quantBundle = null; quantFailure = { code: error.code || "INTEGRITY_FAILED" }; }
    render();
  }
  async function refreshFeed() {
    try { feedBundle = await loadFeed(); feedFailure = null; }
    catch (error) { feedBundle = null; feedFailure = { code: error.code || "INTEGRITY_FAILED" }; }
    render();
  }
  if (location.hash === "#quant") market = "US";
  render();
  refresh();
  refreshPlan();
  refreshQuant();
  refreshFeed();
  loadSite();
  window.setInterval(()=>{refresh();refreshPlan();refreshQuant();refreshFeed();loadSite();}, 15 * 60 * 1000);
}

// Pure adapter contracts are exercised in Node; the deployed file has no module
// dependency and works with the unchanged Pages staging list.
if (typeof module !== "undefined" && module.exports)
  module.exports = { aiPair, briefing, validatePanel, performanceBlock, weeklyOverview, latestStories,
    SOURCES,
    SOURCE_COMMIT,
    canonicalReceiptLine,
    sha256,
    parseReceipts,
    validReceipt,
    decisionState,
    studyData,
    decisionMarkup,
    performanceMarkup,
    watchlistMarkup,
    chartMarkup,
    fmt,
    esc,
    CHAMPION_PATH, CHAMPION_VERSION, parseChampionReceipts, validChampionPair,
    championState, championMarkup, archivedChampionSnapshot, archivedChampionMarkup, archivedChampionReasonMarkup, displayText, statusText, decisionDatesMarkup, loadResearchPublication, siteIsCurrent, observations, rangePoints, trendSvg,
    marketMarkup, macroIndicators, macroMarkup, chartDetail, institutionalMarkup,
    parseQuant, quantMarkup, managerDetail, npsMarkup, safeSourceLink, cachedInstitutions, cachedNps, qqqMarkup,
    validReview, activeReview, reviewTable, reviewArchive, reviewSums, AI_REVIEWS, reportPage, marketPage, holdingsMarkup, riskItems, filingReview, industryChart, indexChart,
    PLAN_PATH, parsePlan, planView, planRows, planNames, planChangeText, planTable, quarterPage, quarterSession, sessionClose,
    FEED_PATH, FEED_HOSTS, parseFeed, feedMarkup, candidateRows, candidateTable,
    headlineItems, trustItems, trustText, marketRows, marketSummary, sectorTable, changeSince,
    INDEX_PATH, INDEX_SHA256, HISTORY_PANEL, CASES, simulate, scenarioPage, scenarioTable, changeCase, backtestPage, methodPage, impactExample, parseRoute, labQuery, labFilter, searchLab, labPage, studyPage, paperPage, investorPage,
  };
if (typeof document !== "undefined") startTerminal();
