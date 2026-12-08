"""Context-retrieval pilot: plain file search vs a Graphify graph, on research memory only.

Not part of the pipeline. It never writes inside the repository, installs nothing,
registers no hook and edits no CLAUDE.md / AGENTS.md. Every step works on a copy of
the allowlisted documents in a directory outside the checkout.

  python tools/context-pilot/run_pilot.py selfcheck            # offline: gold facts exist in gold files
  python tools/context-pilot/run_pilot.py stage   --work DIR   # offline: copy allowlist, scan for secrets
  python tools/context-pilot/run_pilot.py build   --work DIR --graphify BIN   # LLM: build the graph
  python tools/context-pilot/run_pilot.py bench   --work DIR --graphify BIN [--only Q1,Q2] [--repeat 1]
  python tools/context-pilot/run_pilot.py report  --work DIR

`build` and `bench` call the local `claude` CLI (subscription; the same provider that
already reads these files in a session). Every other LLM credential is removed from the
child environment so Graphify cannot auto-select Gemini, Bedrock or another vendor.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
CORPUS_LIST = HERE / "corpus.txt"
QUESTIONS = HERE / "questions.json"

# Credential-shaped values. A hit refuses staging; nothing is redacted silently.
SECRET_PATTERNS = [
    re.compile(r"(?i)(api[_-]?key|secret|token|password)\s*[:=]\s*['\"]?[A-Za-z0-9_\-/+]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]
# Paths that may never enter the corpus, whatever corpus.txt says.
FORBIDDEN = re.compile(r"(^|/)(\.env|portfolio\.local\.json|ledger|data|state-work|ledger-work)(/|$)")

# Environment variables removed before any child process: every LLM vendor Graphify can
# auto-detect, cloud credentials (Bedrock uses the AWS chain), and data-source keys.
STRIP_ENV = re.compile(
    r"^(ANTHROPIC_API_KEY|OPENAI_.*|GEMINI_.*|GOOGLE_.*|MOONSHOT_.*|DEEPSEEK_.*|AZURE_.*|"
    r"OLLAMA_.*|AWS_.*|DART_.*|FRED_.*|KRX_.*|ECOS_.*|FINNHUB_.*|FMP_.*|GH_TOKEN|GITHUB_TOKEN|"
    r"CLOUDSDK_.*)$"
)

ANSWER_RULE = (
    "한국어로 간결하게 답하라. 근거 문서를 실제로 확인한 범위에서만 답하고, 확인하지 못한 부분은 "
    "미확인이라고 쓴다. 마지막 줄은 정확히 `SOURCES: <corpus 루트 기준 경로>; <경로>` 형식이다."
)
ARMS = {
    "grep": {
        "allowed": "Read,Grep,Glob",
        "prompt": "이 디렉터리의 마크다운 문서만 Grep/Glob/Read로 검색해 답하라.",
    },
    "graph": {
        "allowed": "Read,Bash(graphify query:*),Bash(graphify section:*),Bash(graphify explain:*),Bash(graphify path:*)",
        "prompt": (
            "먼저 `graphify query \"<질문 핵심어>\"`로 그래프를 조회하고, 필요한 경우에만 "
            "`graphify section` 또는 Read로 해당 부분을 확인해 답하라."
        ),
    },
}


def child_env(work: Path, graphify_bin: Path | None, model: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not STRIP_ENV.match(k)}
    env["GRAPHIFY_BACKEND"] = "claude-cli"
    env["GRAPHIFY_CLAUDE_CLI_MODEL"] = model
    env["GRAPHIFY_QUERY_LOG"] = str(work / "graphify-queries.log")  # not ~/.cache
    env["GRAPHIFY_HOOK_STRICT"] = "0"
    if graphify_bin is not None:
        env["PATH"] = f"{graphify_bin.parent}{os.pathsep}{env.get('PATH', '')}"
    return env


def corpus_paths() -> list[str]:
    paths = [line.strip() for line in CORPUS_LIST.read_text(encoding="utf-8").splitlines()]
    paths = [p for p in paths if p and not p.startswith("#")]
    bad = [p for p in paths if FORBIDDEN.search(p) or not p.endswith(".md")]
    if bad:
        raise SystemExit(f"REFUSED: non-allowlisted path in corpus.txt: {bad}")
    return paths


def secret_hits(text: str) -> list[str]:
    return [m.group(0)[:12] + "..." for pat in SECRET_PATTERNS for m in pat.finditer(text)]


def check_work(work: Path) -> Path:
    work = work.resolve()
    if work == REPO or REPO in work.parents:
        raise SystemExit("REFUSED: --work must be outside the repository checkout")
    return work


def cmd_selfcheck(_: argparse.Namespace) -> int:
    allowed = set(corpus_paths())
    failures = []
    for q in json.loads(QUESTIONS.read_text(encoding="utf-8"))["questions"]:
        text = ""
        for g in q["gold"]:
            if g not in allowed:
                failures.append(f"{q['id']}: gold {g} not in corpus.txt")
            text += (REPO / g).read_text(encoding="utf-8")
        for alts in q["facts"]:
            if not any(a in text for a in alts):
                failures.append(f"{q['id']}: none of {alts} in gold files")
    print("\n".join(failures) or "selfcheck OK")
    return 1 if failures else 0


def cmd_stage(a: argparse.Namespace) -> int:
    work = check_work(a.work)
    dest = work / "corpus"
    if dest.exists():
        shutil.rmtree(dest)
    total, hits = 0, {}
    for rel in corpus_paths():
        src = REPO / rel
        text = src.read_text(encoding="utf-8")
        found = secret_hits(text)
        if found:
            hits[rel] = found
            continue
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        (dest / rel).write_text(text, encoding="utf-8")
        total += len(text.encode("utf-8"))
    if hits:
        shutil.rmtree(dest)
        print(json.dumps({"refused": hits}, ensure_ascii=False, indent=2))
        return 1
    print(f"staged {len(corpus_paths())} files, {total:,} bytes -> {dest}")
    return 0


def cmd_build(a: argparse.Namespace) -> int:
    work = check_work(a.work)
    t0 = time.monotonic()
    proc = subprocess.run(
        [str(a.graphify), "extract", ".", "--backend", "claude-cli", "--no-gitignore", "--max-concurrency", "1"],
        cwd=work / "corpus", env=child_env(work, a.graphify, a.model), text=True, capture_output=True,
    )
    meta = {"seconds": round(time.monotonic() - t0, 1), "returncode": proc.returncode,
            "stdoutTail": proc.stdout[-3000:], "stderrTail": proc.stderr[-3000:]}
    graph = work / "corpus" / "graphify-out" / "graph.json"
    if graph.exists():
        g = json.loads(graph.read_text(encoding="utf-8"))
        meta["nodes"], meta["edges"] = len(g.get("nodes", [])), len(g.get("links", g.get("edges", [])))
    (work / "build.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in meta.items() if "Tail" not in k}))
    return proc.returncode


def score(answer: str, q: dict) -> dict:
    line = next((x for x in reversed(answer.splitlines()) if x.startswith("SOURCES:")), "")
    cited = {s.strip().lstrip("./") for s in line[len("SOURCES:"):].split(";") if s.strip()}
    gold = set(q["gold"])
    facts = [any(alt in answer for alt in alts) for alts in q["facts"]]
    return {"goldRecall": len(gold & cited) / len(gold), "citedCount": len(cited),
            "extraCited": sorted(cited - gold), "factRecall": sum(facts) / len(facts)}


def cmd_bench(a: argparse.Namespace) -> int:
    work = check_work(a.work)
    corpus = work / "corpus"
    if not (corpus / "graphify-out" / "graph.json").exists():
        raise SystemExit("run `build` first")
    qs = json.loads(QUESTIONS.read_text(encoding="utf-8"))["questions"]
    if a.only:
        qs = [q for q in qs if q["id"] in set(a.only.split(","))]
    out = work / "bench.jsonl"
    for rep in range(a.repeat):
        for q in qs:
            for arm, spec in ARMS.items():
                # The grep arm must not see the graph: hide it for that run only.
                hidden = corpus / "graphify-out"
                parked = work / "graphify-out.parked"
                if arm == "grep":
                    hidden.rename(parked)
                try:
                    t0 = time.monotonic()
                    proc = subprocess.run(
                        ["claude", "-p", f"{spec['prompt']}\n\n질문: {q['text']}\n\n{ANSWER_RULE}",
                         "--output-format", "json", "--no-session-persistence",
                         "--allowedTools", spec["allowed"], "--setting-sources", "project",
                         "--strict-mcp-config", "--max-budget-usd", str(a.max_usd), "--model", a.model],
                        cwd=corpus, env=child_env(work, a.graphify, a.model), text=True, capture_output=True,
                    )
                    wall = time.monotonic() - t0
                finally:
                    if arm == "grep":
                        parked.rename(hidden)
                try:
                    res = json.loads(proc.stdout)
                except json.JSONDecodeError:
                    res = {"is_error": True, "result": proc.stdout[-500:] + proc.stderr[-500:]}
                # Top-level `usage` can read 0 in print mode; per-model totals are authoritative.
                usage = {"input_tokens": 0, "cache_read_input_tokens": 0,
                         "cache_creation_input_tokens": 0, "output_tokens": 0}
                for mu in (res.get("modelUsage") or {}).values():
                    usage["input_tokens"] += mu.get("inputTokens", 0)
                    usage["cache_read_input_tokens"] += mu.get("cacheReadInputTokens", 0)
                    usage["cache_creation_input_tokens"] += mu.get("cacheCreationInputTokens", 0)
                    usage["output_tokens"] += mu.get("outputTokens", 0)
                row = {"rep": rep, "id": q["id"], "arm": arm, "wallSeconds": round(wall, 1),
                       "model": ",".join(res.get("modelUsage") or {}),
                       "durationMs": res.get("duration_ms"), "numTurns": res.get("num_turns"),
                       "costUsd": res.get("total_cost_usd"), "isError": res.get("is_error"),
                       "inputTokens": usage.get("input_tokens"),
                       "cacheReadTokens": usage.get("cache_read_input_tokens"),
                       "cacheWriteTokens": usage.get("cache_creation_input_tokens"),
                       "outputTokens": usage.get("output_tokens"),
                       **score(res.get("result") or "", q), "answer": res.get("result")}
                with out.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                print(f"{q['id']} {arm}: gold {row['goldRecall']:.2f} facts {row['factRecall']:.2f} "
                      f"cost {row['costUsd']} {row['wallSeconds']}s")
    return 0


def cmd_report(a: argparse.Namespace) -> int:
    rows = [json.loads(x) for x in (check_work(a.work) / "bench.jsonl").read_text(encoding="utf-8").splitlines()]
    keys = ["goldRecall", "factRecall", "costUsd", "wallSeconds", "numTurns", "inputTokens",
            "cacheReadTokens", "outputTokens"]
    summary = {}
    for arm in ARMS:
        rs = [r for r in rows if r["arm"] == arm and not r.get("isError")]
        summary[arm] = {"n": len(rs), **{k: round(sum(r[k] or 0 for r in rs) / max(len(rs), 1), 4) for k in keys}}
    paired = {}
    for qid in sorted({r["id"] for r in rows}):
        g = [r for r in rows if r["id"] == qid and r["arm"] == "grep"]
        h = [r for r in rows if r["id"] == qid and r["arm"] == "graph"]
        if g and h:
            paired[qid] = {k: round(sum(r[k] or 0 for r in h) / len(h) - sum(r[k] or 0 for r in g) / len(g), 4)
                           for k in ("goldRecall", "factRecall", "costUsd", "wallSeconds")}
    print(json.dumps({"meanByArm": summary, "graphMinusGrepByQuestion": paired}, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("selfcheck")
    for name in ("stage", "build", "bench", "report"):
        s = sub.add_parser(name)
        s.add_argument("--work", type=Path, required=True)
        if name in ("build", "bench"):
            s.add_argument("--graphify", type=Path, required=True)
            s.add_argument("--model", default="sonnet", help="same model for build and both arms")
        if name == "bench":
            s.add_argument("--only", default="")
            s.add_argument("--repeat", type=int, default=1)
            s.add_argument("--max-usd", type=float, default=1.0)
    a = p.parse_args()
    return {"selfcheck": cmd_selfcheck, "stage": cmd_stage, "build": cmd_build,
            "bench": cmd_bench, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
