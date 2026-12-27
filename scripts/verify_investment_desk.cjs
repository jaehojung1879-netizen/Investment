/* Rendered check of the summary, quarterly plan, market and research pages.
 * Reads local files only: published evidence comes from `git show`, quarterly
 * states from tests/quarterly_plan_fixtures.cjs (synthetic, labelled as such).
 *   DESK_SITE_DATA=<site-data.json>  optional market file (absent = failure state)
 *   DESK_OUTPUT=<dir>                screenshots and report.json
 *   DESK_LEDGER_REF=<git ref>        default origin/signal-history
 *   DESK_FEED=<dir>                  optional site/ folder of the daily desk feed (absent = not published)
 *   DESK_ONLY=states|pages|flow|use  run one part
 *   DESK_WIDTH=1280|390|360          run one screen width of states or pages, so they can run side by side
 */
const fs = require("node:fs"), path = require("node:path"), os = require("node:os"), http = require("node:http"), assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { chromium } = require("playwright");
const F = require("../tests/quarterly_plan_fixtures.cjs");
const ROOT = path.resolve(__dirname, ".."), OUT = process.env.DESK_OUTPUT || path.join(os.tmpdir(), "investment-desk"), REF = process.env.DESK_LEDGER_REF || "origin/signal-history";
const show = (file) => { try { return execFileSync("git", ["show", `${REF}:${file}`], { cwd: ROOT, maxBuffer: 1 << 28, stdio: ["ignore", "pipe", "ignore"] }); } catch (_) { return null; } };
const tree = execFileSync("git", ["ls-tree", "-r", "--name-only", REF, "ledger/research-strategies/"], { cwd: ROOT }).toString().trim().split("\n").map((p) => ({ type: "blob", path: p }));
const SHA = "a".repeat(40), PLAN = "ledger/research-strategies/quarterly-paper-v1/";
const FEED = "ledger/research-strategies/investment-desk-v1/site/", feedDir = process.env.DESK_FEED;
const MIME = { ".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".json": "application/json" };
async function main() {
  fs.mkdirSync(OUT, { recursive: true });
  const siteData = process.env.DESK_SITE_DATA ? fs.readFileSync(process.env.DESK_SITE_DATA) : null, cache = new Map();
  let plan = null, fail = null, siteOn = true;
  const server = http.createServer((req, res) => {
    const p = decodeURIComponent(new URL(req.url, "http://x").pathname), file = path.join(ROOT, p === "/" ? "index.html" : p);
    const body = p === "/data/site-data.json" ? (siteOn ? siteData : null) : file.startsWith(ROOT + path.sep) && fs.existsSync(file) && fs.statSync(file).isFile() ? fs.readFileSync(file) : null;
    if (!body) { res.writeHead(404); res.end(); return; }
    res.writeHead(200, { "Content-Type": MIME[path.extname(p)] || "text/html" }); res.end(body);
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const url = `http://127.0.0.1:${server.address().port}/`, browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH, args: ["--no-sandbox"] } : {});
  const report = { schema: "INVESTMENT_DESK_BROWSER_V1", sources: { quarterlyPlan: "SYNTHETIC_FIXTURE", receipts: REF, site: siteData ? "PUBLISHED_FILE" : "ABSENT", deskFeed: feedDir ? "REAL_FILE" : "NOT_PUBLISHED" }, checks: [], shots: [], errors: [] };
  const check = (name, ok, detail = "") => { report.checks.push({ name, ok: Boolean(ok), detail }); if (!ok) console.error("FAIL", name, detail); };
  async function open(width, now, scale = 1) {
    const context = await browser.newContext({ viewport: { width, height: width < 700 ? 780 : 900 }, deviceScaleFactor: scale, locale: "ko-KR", timezoneId: "Asia/Seoul" }), page = await context.newPage();
    if (now) await page.clock.setFixedTime(now);
    page.on("pageerror", (e) => report.errors.push(e.message));
    await page.route(/api\.github\.com/, (r) => fail ? r.fulfill({ status: fail }) : r.fulfill({ json: { object: { sha: SHA, type: "commit" } } }));
    await page.route(/api\.github\.com.*\/git\/trees\//, (r) => fail ? r.fulfill({ status: fail }) : r.fulfill({ json: { truncated: false, tree } }));
    await page.route(/raw\.githubusercontent\.com/, (r) => {
      const [, , , ref, ...rest] = new URL(r.request().url()).pathname.split("/"), file = rest.join("/");
      if (file.startsWith(PLAN)) { const name = { "site/latest.json": "latest", "site/publication-status.json": "status", "site/history.json": "history" }[file.slice(PLAN.length)], b = plan?.[name]; return b ? r.fulfill({ body: b }) : r.fulfill({ status: 404 }); }
      if (file.startsWith(FEED)) { const f = feedDir && siteOn && path.join(feedDir, path.basename(file)); return f && fs.existsSync(f) ? r.fulfill({ body: fs.readFileSync(f) }) : r.fulfill({ status: 404 }); }
      if (!cache.has(file)) cache.set(file, ref === SHA || ref === "signal-history" ? show(file) : fs.existsSync(path.join(ROOT, file)) ? fs.readFileSync(path.join(ROOT, file)) : null);
      const b = cache.get(file); return b ? r.fulfill({ body: b }) : r.fulfill({ status: 404 });
    });
    return page;
  }
  const ready = (page) => page.waitForFunction(() => !/확인하고 있습니다|불러오고 있습니다/.test(document.querySelector("#view h1")?.textContent || "") && !document.querySelector("#refresh").disabled && !/읽고 있습니다|확인 중/.test(document.querySelector("#view").textContent), null, { timeout: 30000 });
  async function measure(page, name) {
    const m = await page.evaluate(() => ({ page: document.documentElement.scrollWidth, view: innerWidth, small: [...document.querySelectorAll("#view *")].filter((e) => e.childNodes.length && [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()) && e.offsetParent && parseFloat(getComputedStyle(e).fontSize) < 12).length,
      clipped: [...document.querySelectorAll("#view td, #view th, #view dd, #view h1, #view h3, .navigation a")].filter((e) => e.offsetParent && e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).display !== "inline").map((e) => e.textContent.slice(0, 40)),
      touch: [...document.querySelectorAll("#view button, #view select, #view input, #view summary, .topbar a, .topbar button")].filter((e) => e.offsetParent && e.getBoundingClientRect().height < 40).map((e) => e.textContent.slice(0, 30)) }));
    check(`${name}: 가로 넘침 없음`, m.page <= m.view, `${m.page}/${m.view}`); check(`${name}: 잘린 글자 없음`, !m.clipped.length, m.clipped.join("|")); check(`${name}: 12px 미만 없음`, !m.small, String(m.small)); check(`${name}: 누를 곳 40px 이상`, !m.touch.length, m.touch.join("|"));
  }
  const shot = async (page, name, fullPage = true) => { await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage }); report.shots.push(`${name}.png`); };
  const only = process.env.DESK_ONLY, part = (n) => !only || only === n, widths = [[1280, 2], [390, 2], [360, 1]].filter(([w]) => !process.env.DESK_WIDTH || Number(process.env.DESK_WIDTH) === w);
  const pageNow = feedDir ? Date.now() : F.NOW.before; // a published feed is read on today's clock

  if (part("states")) for (const [width, scale] of widths) {
    for (const [name, scene] of Object.entries({ unpublished: { now: F.NOW.before, files: null }, ...F.SCENES, forbidden: { now: F.NOW.before, files: null, status: 403 } })) {
      plan = scene.files; fail = scene.status || null; siteOn = false;
      const page = await open(width, scene.now, scale);
      for (const at of ["", "#/quarter"]) {
        await page.goto(url + at); if (at) await page.evaluate(() => dispatchEvent(new HashChangeEvent("hashchange")));
        await ready(page); await measure(page, `${name} ${at || "#/"} ${width}`);
        if (width !== 360 && (width === 1280 || ["nextRecorded", "waiting"].includes(name))) await shot(page, `state-${name}-${at ? "quarter" : "home"}-${width}`);
      }
      const text = await page.locator("#view").innerText(), held = /SYN[AK]\b/.test(text);
      check(`${name} ${width}: 비중 표시 여부`, held === F.HELD.includes(name), text.slice(0, 80));
      if (["nextWaiting", "stale", "blocked", "missed"].includes(name)) check(`${name} ${width}: 지난 확정본은 따로`, /지난 확정본 · 2026년 4분기/.test(text) && !/이번 분기 확정/.test(text));
      await page.context().close();
    }
  }
  fail = null; siteOn = true;
  if (part("flow")) {
    // One open page; the ledger moves underneath it and the page follows.
    plan = F.SCENES.waiting.files; siteOn = false;
    const page = await open(1280, F.SCENES.waiting.now); await page.goto(url); await ready(page);
    for (const [name, expect] of [["waiting", /첫 명단을 정합니다/], ["preview", /4분기 명단을 확정하는 중/], ["firstBlocked", /4분기 명단을 아직 확정하지 못했습니다/], ["recorded", /2026년 4분기 모의 명단을 확정/], ["nextWaiting", /3월 31일 종가 뒤 다음 명단/], ["blocked", /2027년 1분기 명단을 아직/], ["nextRecorded", /2027년 1분기 모의 명단을 확정/], ["tampered", /표시하지 않습니다/], ["replaced", /2027년 2분기 모의 명단을 확정/]]) {
      plan = F.SCENES[name].files; await page.clock.setFixedTime(F.SCENES[name].now);
      await page.click("#refresh"); await page.waitForFunction((s) => new RegExp(s).test(document.querySelector("#view h1").textContent), expect.source, { timeout: 15000 }).catch(() => {});
      await ready(page); const h1 = await page.locator("#view h1").innerText();
      check(`게시 갱신 ${name}`, expect.test(h1), h1.replace(/\n/g, " ")); await shot(page, `flow-${name}`, false);
    }
    await page.context().close(); siteOn = true;
  }
  if (part("pages")) {
    plan = null;
    const index = JSON.parse(fs.readFileSync(path.join(ROOT, "docs/research-index/research-index.json")));
    for (const [width, scale] of widths) {
      const page = await open(width, pageNow, scale);
      for (const [name, hash] of [["home", "#/"], ["quarter", "#/quarter"], ["market", "#/market"], ["lab", "#/research"], ["lab-filter", "#/research?q=%EB%AA%A8%EB%A9%98%ED%85%80&market=US"], ["lab-empty", "#/research?q=zzzz"], ["study", `#/research/qqq-satellite-quant-v1`], ["papers", "#/research?tab=papers"], ["paper", `#/paper/${index.papers[0].id}`], ["investors", "#/research?tab=investors"], ["investor", `#/investor/${index.investors[0].id}`], ["missing", "#/research/none"]]) {
        await page.goto(url + hash); await page.waitForFunction((h) => location.hash === h && !document.querySelector("#view").hidden, hash); await ready(page);
        await measure(page, `${name} ${width}`); if (width !== 360) await shot(page, `page-${name}-${width}`, !name.startsWith("lab") && name !== "papers");
      }
      for (const id of ["decision", "market", "quant", "evidence"]) {
        await page.goto(`${url}#${id}`); await page.waitForTimeout(400);
        const b = await page.evaluate((i) => ({ w: document.documentElement.scrollWidth, v: innerWidth, on: document.getElementById(i).offsetParent !== null, view: document.getElementById("view").hidden }), id);
        check(`기존 구역 #${id} ${width}`, b.on && b.view && b.w <= b.v, JSON.stringify(b)); if (width !== 360 && id === "decision") await shot(page, `ops-${width}`, false);
      }
      await page.context().close();
    }
  }
  if (part("use")) {
    plan = null;
    const page = await open(1280, pageNow); await page.goto(url); await ready(page);
    await page.click('[data-page="research"]'); await ready(page);
    check("이동 뒤 제목에 초점", await page.evaluate(() => document.activeElement.tagName === "H1")); check("문서 제목", (await page.title()).startsWith("연구실"));
    await page.fill("input[name=q]", "모멘텀"); check("입력 중 초점 유지", await page.evaluate(() => document.activeElement.name === "q"));
    await page.selectOption("select[name=market]", "US"); const shared = page.url(), n = await page.locator("#labCount").innerText();
    check("필터가 주소에 남음", /q=.+market=US/.test(shared), shared);
    await page.click("#labList li a >> nth=1"); await page.waitForFunction(() => /^#\/research\/./.test(location.hash)); await page.goBack(); await page.waitForSelector("#labCount");
    check("뒤로 가기로 조건 복원", page.url() === shared && (await page.locator("#labCount").innerText()) === n && (await page.inputValue("input[name=q]")) === "모멘텀");
    const other = await open(1280, pageNow); await other.goto(shared); await ready(other); check("공유한 주소를 새 창에서 열기", (await other.locator("#labCount").innerText()) === n, n);
    await other.goto(url); await ready(other); await other.keyboard.press("Tab"); check("첫 탭은 본문 건너뛰기", await other.evaluate(() => document.activeElement.className === "skip-link")); await other.keyboard.press("Enter"); check("본문으로 이동", await other.evaluate(() => document.activeElement.id === "main"));
    for (let i = 0; i < 12 && !(await other.evaluate(() => document.activeElement.tagName === "SUMMARY")); i++) await other.keyboard.press("Tab");
    await other.keyboard.press("Enter"); check("키보드로 펼치기", await other.evaluate(() => document.querySelector("#view details").open));
    const outline = await other.evaluate(() => getComputedStyle(document.activeElement).outlineStyle); check("초점 표시", outline !== "none", outline);
    if (siteData) { await other.focus(".plot"); await other.keyboard.press("ArrowLeft"); check("차트 값을 화살표로 읽기", /\d{4}-\d{2}-\d{2}/.test(await other.locator(".plot .tip").innerText())); }
    await other.context().close(); await page.context().close();
  }
  await browser.close(); server.close();
  report.status = report.checks.every((c) => c.ok) && !report.errors.length ? "PASS" : "FAIL";
  fs.writeFileSync(path.join(OUT, `report${only ? `-${only}` : ""}${process.env.DESK_WIDTH ? `-${process.env.DESK_WIDTH}` : ""}.json`), JSON.stringify(report, null, 1));
  console.log(JSON.stringify({ status: report.status, checks: report.checks.length, failed: report.checks.filter((c) => !c.ok).length, errors: report.errors.slice(0, 5), shots: report.shots.length, output: OUT }));
  if (report.status !== "PASS") process.exitCode = 1;
}
main().catch((e) => { console.error(e); process.exitCode = 1; });
