"""Collect the repository's research record into one searchable index.

``snapshot`` reads git objects, the pull-request list and the Control Tower
handoffs once and writes ``docs/research-index/inputs.json``. ``build`` is a pure
function of that snapshot and ``curation.json``: the same bytes in give the same
bytes out, so a test can hold the published index to its inputs. ``links``
checks the external references and records how each one answered.

The index quotes verdicts; it never computes a return and never upgrades one.
A field the sources do not state is left null and counted in the report.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import unicodedata
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "research-index"
REPO = "jaehojung1879-netizen/Investment"
REGISTRY = "research/next_alpha_program_v1/EVIDENCE-MAP-ko.md"
ARCHIVE = "docs/research-memory/PR-ARCHIVE-INDEX-ko.md"
ROLE_MAP = "research/integrated_decision_tool_v1/research-role-map.json"

THEMES = {
    "macro": "거시·유동성", "momentum": "모멘텀·SPMO", "value": "가치·퀄리티",
    "earnings": "이익 기대", "filings": "공시·기관", "ai": "AI 판단",
    "cost": "비용·세금", "risk": "리스크·재진입", "portfolio": "구성·교체", "data": "자료·검증",
}
SECTORS = {
    "semis": "반도체·IT", "industrials": "조선·방산·기계", "materials": "정유·화학·배터리",
    "financials": "금융", "consumer": "소비·자동차", "broad": "업종 공통",
}
STAGES = {
    "PROSPECTIVE": "전향 기록", "HISTORICAL": "과거 탐색", "DESCRIPTIVE": "서술·사례",
    "SOURCE": "원천·구현", "DESIGN": "설계·미실행", "ARCHIVED": "보존·격리", "UNSTATED": "미분류",
}
ADOPTION = {
    "IN_USE": "운영 참고", "HOLD": "보류·관찰", "REJECTED": "미채택",
    "NOT_APPLICABLE": "판정 대상 아님", "UNSTATED": "미분류",
}
FIELDS = ("question", "principle", "sample", "benchmark", "result", "counter", "impact", "correction")

THEME_RULES = {
    "macro": r"거시|유동성|금리|신용|NTFS|macro|mvma|market.causal|regime|국면|ALFRED|수출|valuation.macro",
    "momentum": r"모멘텀|SPMO|momentum|top.?k|상위 ?5|시총 상위|S2|승자|winner|trend|추세|technical",
    "value": r"가치|퀄리티|수익성|value|profit|OCF|quality|버핏|buffett|factor|팩터|working.capital",
    "earnings": r"이익|실적|기대|earnings|guidance|가이던스|수주|backlog|expectation|SUE",
    "filings": r"공시|13F|N-PORT|filing|DART|SEC|공개.*매수|insider|fund.disclosure|자사주|event|holdings|공모주",
    "ai": r"\bAI\b|\bML\b|tournament|토너먼트|reasoning|narrative|model.v\d|opportunity.model|discovery.tournament|calibration",
    "cost": r"비용|세금|회전|turnover|cost|hurdle|tax|세후|exposure|ETF",
    "risk": r"하락|낙폭|위험|리스크|재진입|방어|drawdown|MDD|risk|recovery|prebreak|entry.state|진입 상태",
    "portfolio": r"배분|집중|교체|보유기간|비중|구성|portfolio|breadth|quota|construction|ladder|slot|replacement|allocation|persistence|위성|satellite",
    "data": r"원천|감사|자료|복원|수집|source|audit|coverage|lineage|foundation|registry|readiness|terminat|xbrl|receipt|inventory|preflight|fundamentals.v1",
}
SECTOR_RULES = {
    "semis": r"반도체|메모리|HBM|SK하이닉스|삼성전자|NVDA|NVIDIA|semis?\b|AI CAPEX|Nasdaq|나스닥|QQQ",
    "industrials": r"조선|방산|수주|backlog|중공업|설비투자",
    "materials": r"정유|화학|배터리|석유|refin",
    "financials": r"은행|금융지주|KB금융|보험",
    "consumer": r"기아|자동차|소비재|Nike|Costco",
}


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True).stdout


def blob(ref: str, path: str) -> str | None:
    r = subprocess.run(["git", "-C", str(ROOT), "show", f"{ref}:{path}"], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def plain(text: str | None) -> str:
    """Markdown cell to plain text: keep a link's words, drop its address."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text or "")
    return re.sub(r"\s+", " ", re.sub(r"[`*]|<br\s*/?>", " ", text)).strip()


def links(text: str, base: str) -> list[dict]:
    out = []
    for label, target in re.findall(r"\[([^\]]+)\]\(([^)\s]+)\)", text or ""):
        if target.startswith("http"):
            out.append({"label": plain(label), "url": target})
        elif not target.startswith("#"):
            parts: list[str] = []
            for piece in f"{Path(base).parent}/{target.split('#')[0]}".split("/"):
                if piece == "..":
                    parts.pop()
                elif piece not in ("", "."):
                    parts.append(piece)
            out.append({"label": plain(label), "path": "/".join(parts)})
    return out


def registry_rows(text: str) -> list[dict]:
    """The registry's study table. A stray pipe inside a cell must not shift the
    columns after it, so a long row is re-joined around its last three cells."""
    rows, active = [], False
    for number, line in enumerate(text.splitlines(), 1):
        if line.startswith("## "):
            active = "연구별 등록" in line
        if not active or not line.startswith("|") or re.match(r"^\|\s*:?-", line):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells[0].startswith("ID"):
            continue
        repaired = len(cells) > 8
        # "연 |0.5|%p" is an absolute value, not two column breaks.
        while len(cells) > 8:
            at = next((i for i in range(1, len(cells) - 1) if re.fullmatch(r"[\d.]+", cells[i]) and cells[i + 1].startswith("%")), None)
            if at is None:
                break
            cells[at - 1:at + 2] = [f"{cells[at - 1]} |{cells[at]}|{cells[at + 1]}"]
        rows.append({"line": number, "cells": cells, "repaired": repaired, "links": links(cells[0], REGISTRY) + [x for c in cells[1:] for x in links(c, REGISTRY)]})
    return rows


def first_heading(text: str | None) -> str:
    return next((plain(re.sub(r"^#+\s*", "", x)) for x in (text or "").splitlines() if x.startswith("#")), "")


def snapshot(args: argparse.Namespace) -> dict:
    base = git("rev-parse", args.base).strip()
    files = git("ls-tree", "-r", "--name-only", base).splitlines()
    dirs = {}
    for path in files:
        match = re.match(r"(research/[^/]+)/", path)
        if match:
            dirs.setdefault(match[1], []).append(path)
    main_dirs = []
    for name, members in sorted(dirs.items()):
        notes = sorted((p for p in members if p.endswith(".md")), key=lambda p: (p.count("/"), "REPORT" not in p, "README" not in p, len(p), p))
        main_dirs.append({"dir": name, "files": len(members), "report": notes[0] if notes else None,
                          "title": first_heading(blob(base, notes[0])) if notes else "",
                          "commit": git("log", "-1", "--format=%H", base, "--", name).strip(),
                          "date": git("log", "-1", "--format=%cs", base, "--", name).strip()})
    results = sorted({p for p in files if p.startswith("docs/results/")})
    sections = [{"title": m[1], "version": m[2]} for m in re.finditer(r"^## (.+?) invariants(?: \((v[\d.]+)\))?", blob(base, "AGENTS.md") or "", re.M)]
    archive = []
    for line in (blob(base, ARCHIVE) or "").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        number = re.search(r"#(\d+)", cells[0]) if cells else None
        if line.startswith("|") and number and len(cells) >= 6:
            archive.append({"pr": int(number[1]), "decision": plain(cells[1]), "reason": plain(cells[5]), "replaced": plain(cells[6]) if len(cells) > 6 else ""})
    role = json.loads(Path(args.role_map).read_text(encoding="utf-8"))
    prs = [json.loads(x) for x in Path(args.pulls).read_text(encoding="utf-8").splitlines() if x.strip()]
    handoffs = [x.split("\t", 2) for x in Path(args.handoffs).read_text(encoding="utf-8").splitlines() if x.count("\t") >= 2]
    return {
        "schema": "research-index-inputs-v1", "capturedOn": args.date, "baseCommit": base, "roleMapCommit": args.role_map_commit,
        "registry": registry_rows(blob(base, REGISTRY) or ""),
        "mainDirs": main_dirs, "unmergedDirs": json.loads(Path(args.unmerged).read_text(encoding="utf-8")),
        "results": results, "docs": sorted(p for p in files if re.fullmatch(r"docs/[^/]+\.md", p)), "sections": sections, "archive": archive,
        "roleMap": {"manual": role["manual"], "keyword": role["keywordUnits"], "nonResearch": sorted(x["n"] for x in role["nonResearchPrs"])},
        "pulls": sorted(({"n": p["number"], "title": p["title"], "state": "merged" if p["merged_at"] else p["state"], "date": (p["merged_at"] or p["created_at"])[:10], "head": p["head"]} for p in prs), key=lambda p: p["n"]),
        "handoffs": [{"id": int(i), "date": d[:10], "title": plain(t)[:120]} for i, d, t in handoffs],
    }


def slug(text: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", text.lower())).strip("-")


def result_stem(path: str) -> str:
    name = re.sub(r"\.(json|md|jsonl|csv|gz|sha256)(\.(gz|sha256))?$", "", path.split("/")[-1])
    return re.sub(r"\.(json|jsonl|sha256)$", "", name)


def classify(text: str, rules: dict[str, str]) -> list[str]:
    return [key for key, pattern in rules.items() if re.search(pattern, text, re.I)]


def stage_of(text: str) -> str | None:
    order = [("ARCHIVED", r"보존 전용|대체됨|격리"), ("HISTORICAL", r"탐색"), ("DESCRIPTIVE", r"서술|사례"), ("SOURCE", r"원천|구현|감사|계보"), ("DESIGN", r"설계|준비")]
    hits = [(m.start(), key) for key, pattern in order if (m := re.search(pattern, text))]
    return min(hits)[1] if hits else None


def blank(identifier: str, title: str) -> dict:
    return {"id": identifier, "title": title, "markets": [], "sectors": [], "themes": [], "stage": None, "adoption": None, "date": None,
            **{f: None for f in FIELDS}, "metrics": [], "grade": None, "prospective": None, "rerun": None, "prs": [], "commit": None,
            "ledger": None, "refs": [], "papers": [], "investors": [], "from": [], "curated": False}


def markets(text: str) -> list[str]:
    kr = bool(re.search(r"\bKR\b|한국|KOSPI|KODEX|DART|^kr[-_]", text, re.I))
    us = bool(re.search(r"\bUS\b|미국|SPY|QQQ|S&P|SEC\b|FCNTX|^us[-_]", text, re.I))
    return [m for m, on in (("KR", kr), ("US", us)) if on]


def add_ref(entry: dict, label: str, url: str) -> None:
    if all(r["url"] != url for r in entry["refs"]):
        entry["refs"].append({"label": label, "url": url})


def build(inputs: dict, curation: dict) -> tuple[dict, dict]:
    base = inputs["baseCommit"]
    at = lambda path, commit=base: f"https://github.com/{REPO}/blob/{commit}/{path}"
    tree = lambda path, commit=base: f"https://github.com/{REPO}/tree/{commit}/{path}"
    pull = {p["n"]: p for p in inputs["pulls"]}
    entries: dict[str, dict] = {}
    by_dir: dict[str, str] = {}
    by_result: dict[str, str] = {}
    alias, prefixes, skip = curation["alias"], curation["aliasPrefix"], curation["notAStudy"]
    problems: list[dict] = []

    def canonical(identifier: str) -> str:
        if identifier in alias:
            return alias[identifier]
        return next((target for prefix, target in prefixes if identifier.startswith(prefix)), identifier)

    def entry(identifier: str, title: str, source: str) -> dict:
        identifier = canonical(identifier)
        item = entries.setdefault(identifier, blank(identifier, title))
        if source not in item["from"]:
            item["from"].append(source)
        return item

    def add_prs(item: dict, numbers) -> None:
        item["prs"] = sorted(set(item["prs"]) | {n for n in numbers if n in pull})

    names = {k: v for k, v in curation["registryIds"]}
    for row in inputs["registry"]:
        cells = row["cells"]
        name = plain(cells[0])
        identifier = names.get(name)
        if identifier is None:
            identifier = slug(name) or f"registry-line-{row['line']}"
            problems.append({"kind": "REGISTRY_ROW_WITHOUT_STABLE_ID", "item": name})
        item = entry(identifier, name, "registry")
        item.update(question=plain(cells[1]), sample=plain(cells[2]), result=plain(cells[3]), correction=plain(cells[4]),
                    grade=plain(cells[5]), prospective=plain(cells[6]), rerun=plain(cells[7]), stage=stage_of(plain(cells[5])))
        item["ledger"] = {k: item[k] for k in ("question", "sample", "result", "correction")}
        add_prs(item, (int(n) for n in re.findall(r"#(\d+)", cells[0])))
        for link in row["links"]:
            if "path" in link:
                folder = re.match(r"(research/[^/]+)", link["path"])
                if folder and folder[1] in {d["dir"] for d in inputs["mainDirs"]}:
                    by_dir.setdefault(folder[1], item["id"])
                add_ref(item, f"원문 · {link['label']}", at(link["path"]))
            else:
                add_ref(item, link["label"], link["url"])
        add_ref(item, f"증거 원장 {row['line']}행", f"{at(REGISTRY)}#L{row['line']}")
        if row["repaired"]:
            problems.append({"kind": "REGISTRY_ROW_COLUMNS_REJOINED", "item": name})

    for folder, target in curation["dirOwner"].items():
        by_dir[f"research/{folder}"] = target

    for unit in inputs["mainDirs"] + inputs["unmergedDirs"]:
        merged = "pr" not in unit
        folder = unit["dir"]
        short = slug(folder.split("/")[-1])
        item = entry(by_dir.get(folder, short), unit["title"] or folder.split("/")[-1], "directory" if merged else "unmergedPr")
        by_dir[folder] = item["id"]
        commit = base if merged else unit["head"]
        if unit["report"]:
            add_ref(item, f"원문 · {unit['report'].split('/')[-1]}", at(unit["report"], commit))
        else:
            problems.append({"kind": "DIRECTORY_WITHOUT_REPORT", "item": folder})
        add_ref(item, f"폴더 · {folder.split('/')[-1]}", tree(folder, commit))
        if item["commit"] is None or not merged:
            item["commit"] = unit.get("commit") or unit["head"]
        item["date"] = max(filter(None, (item["date"], unit["date"])), default=None)
        if not merged:
            add_prs(item, unit["prs"])

    artifacts = 0
    for unit in inputs["roleMap"]["manual"] + inputs["roleMap"]["keyword"]:
        path = unit.get("sourcePath") or unit["unitId"]
        folder = re.match(r"(research/[^/]+)", path)
        if unit["originalVerdict"] == "study artifact":
            artifacts += 1
            continue
        if unit["unitId"] in skip:
            continue
        if folder and folder[1] in by_dir:
            identifier = by_dir[folder[1]]
        else:
            identifier = slug(path.split("/")[-1] if path.startswith("docs/results/") else unit["unitId"].split("/")[-1])
        item = entry(identifier, identifier, "roleMap")
        if path.startswith("docs/results/"):
            by_result[path.split("/")[-1]] = item["id"]
        if item["result"] is None:
            item["result"] = unit["originalVerdict"]
        item["impact"] = item["impact"] or unit.get("decisionEffect")
        for market in (unit.get("market") or "").split("/"):
            if market in ("KR", "US") and market not in item["markets"]:
                item["markets"].append(market)
        add_prs(item, unit["prs"])

    for stem, target in curation["resultOwner"].items():
        by_result[stem] = target
    loose = 0
    for path in inputs["results"]:
        stem = result_stem(path)
        owner = max((k for k in by_result if stem.startswith(k)), key=len, default=None)
        if owner is None:
            item = entry(slug(re.sub(r"-report$", "", stem)), stem, "results")
            loose += 1
        else:
            item = entries[canonical(by_result[owner])]
        if path.endswith((".md", "report.json", "result.json")):
            add_ref(item, f"결과 · {path.split('/')[-1]}", at(path))

    linked_sections = 0
    for section in inputs["sections"]:
        key = canonical(curation["sectionOwner"].get(section["title"], slug(section["title"])))
        targets = [key] if key in entries else []
        for target in targets:
            add_ref(entries[target], f"판정 원칙 {section['version'] or ''} · AGENTS.md".replace("  ", " "), at("AGENTS.md"))
            linked_sections += 1
    for path in inputs["docs"]:
        stem = slug(path.split("/")[-1][:-3])
        target = max((k for k in entries if len(k) > 8 and stem.startswith(k)), key=len, default=None)
        if target and len(entries[target]["refs"]) < 14:
            add_ref(entries[target], f"문서 · {path.split('/')[-1]}", at(path))

    for identifier, overlay in curation["studies"].items():
        item = entries.get(identifier)
        if item is None:
            problems.append({"kind": "CURATED_ID_NOT_COLLECTED", "item": identifier})
            continue
        for key, value in overlay.items():
            if key == "refs":
                for ref in value:
                    add_ref(item, ref["label"], ref["url"])
            elif key == "prs":
                add_prs(item, value)
            else:
                item[key] = value

    for item in entries.values():
        text = " ".join(str(item[k] or "") for k in ("id", "title", "question", "result", "impact"))
        titles = " ".join(pull[n]["title"] for n in item["prs"][:3])
        item["markets"] = item["markets"] or markets(f"{item['id']} {item['title']} {item['question'] or ''}") or markets(titles)
        item["themes"] = item["themes"] or classify(text, THEME_RULES) or classify(titles, THEME_RULES)
        item["sectors"] = item["sectors"] or classify(text, SECTOR_RULES)
        verdict = curation["verdicts"].get(item["id"])
        if verdict:
            item["stage"], item["adoption"] = verdict
        item["curated"] = bool(item["principle"] and item["counter"])
        item["stage"] = item["stage"] or "UNSTATED"
        item["adoption"] = item["adoption"] or ("NOT_APPLICABLE" if item["stage"] in ("SOURCE", "DESIGN") else "UNSTATED")
        numbers = item["prs"]
        if item["date"] is None and numbers:
            item["date"] = max(pull[n]["date"] for n in numbers)
        if item["commit"] is None:
            item["commit"] = base
        for n in numbers[-3:]:
            add_ref(item, f"PR #{n}", f"https://github.com/{REPO}/pull/{n}")
        item["from"].sort()

    mentioned = {n for item in entries.values() for n in item["prs"]}
    for item in entries.values():
        item["handoffs"] = []
    unlinked = 0
    for note in inputs["handoffs"]:
        numbers = {int(n) for n in re.findall(r"#(\d+)", note["title"])}
        lowered = slug(note["title"])
        targets = [i for i in entries.values() if numbers & set(i["prs"]) or (len(i["id"]) > 12 and i["id"] in lowered)]
        if not targets:
            unlinked += 1
        for item in targets[:3]:
            item["handoffs"].append(note["id"])
    for item in entries.values():
        item["handoffs"] = item["handoffs"][-3:]

    non_research = set(inputs["roleMap"]["nonResearch"]) | set(curation["nonResearchPrs"])
    unmapped = [n for n in pull if n not in mentioned and n not in non_research]
    papers, investors = curation["papers"], curation["investors"]
    for item in entries.values():
        for kind, pool in (("papers", papers), ("investors", investors)):
            for key in item[kind]:
                if key not in {p["id"] for p in pool}:
                    problems.append({"kind": "UNKNOWN_REFERENCE", "item": f"{item['id']}:{key}"})
    problems += [{"kind": "STUDY_WITHOUT_REFERENCE", "item": key} for key, item in entries.items() if not item["refs"]]
    for pool in (papers, investors):
        for ref in pool:
            for key in ref["studies"]:
                if key not in entries:
                    problems.append({"kind": "UNKNOWN_STUDY", "item": f"{ref['id']}:{key}"})
    checks = curation.get("linkChecks", {})
    for paper in papers:
        found = checks.get(paper["url"], {})
        if found.get("authors") and accent_free(found["authors"][0].split()[-1]) not in accent_free(paper["authors"]):
            problems.append({"kind": "CITATION_AUTHOR_MISMATCH", "item": paper["id"]})
    order = sorted(entries.values(), key=lambda i: (i["date"] or "", i["id"]), reverse=True)
    index = {
        "schema": "research-index-v1", "capturedOn": inputs["capturedOn"], "baseCommit": base,
        "labels": {"themes": THEMES, "sectors": SECTORS, "stages": STAGES, "adoption": ADOPTION},
        "studies": order, "papers": papers, "investors": investors,
    }
    count = lambda test: sum(1 for i in order if test(i))
    report = {
        "schema": "research-index-report-v1", "capturedOn": inputs["capturedOn"], "baseCommit": base,
        "collected": {"evidenceRegistryRows": len(inputs["registry"]), "researchDirectories": len(inputs["mainDirs"]), "unmergedResearchDirectories": len(inputs["unmergedDirs"]),
                      "resultFiles": len(inputs["results"]), "roleMapUnits": len(inputs["roleMap"]["manual"]) + len(inputs["roleMap"]["keyword"]), "pullRequests": len(pull),
                      "archivedPullRequests": len(inputs["archive"]), "controlTowerHandoffs": len(inputs["handoffs"]), "ruleSections": len(inputs["sections"])},
        "index": {"studies": len(order), "curated": count(lambda i: i["curated"]), "fromSeveralSources": count(lambda i: len(i["from"]) > 1),
                  "papers": len(papers), "investors": len(investors)},
        "merged": {"studyArtifactsFoldedIntoTheirStudy": artifacts, "resultFilesWithoutARoleEntry": loose, "ruleSectionsLinked": linked_sections},
        "byStage": {STAGES[k]: count(lambda i, k=k: i["stage"] == k) for k in STAGES},
        "byAdoption": {ADOPTION[k]: count(lambda i, k=k: i["adoption"] == k) for k in ADOPTION},
        "missing": {**{f: count(lambda i, f=f: not i[f]) for f in FIELDS}, "market": count(lambda i: not i["markets"]), "theme": count(lambda i: not i["themes"]), "metrics": count(lambda i: not i["metrics"])},
        "unclassified": {"adoption": [i["id"] for i in order if "UNSTATED" in (i["adoption"], i["stage"])], "market": [i["id"] for i in order if not i["markets"]], "theme": [i["id"] for i in order if not i["themes"]],
                         "pullRequests": unmapped, "handoffsWithoutAStudy": unlinked},
        "notAStudyUnits": skip, "nonResearchPullRequests": len([n for n in pull if n in non_research and n not in mentioned]),
        "links": {"checked": len(checks), "ok": sum(1 for v in checks.values() if v["state"] == "OK"),
                  "automatedAccessRefused": sorted(u for u, v in checks.items() if v["state"] == "REFUSED"), "broken": sorted(u for u, v in checks.items() if v["state"] == "BROKEN")},
        "problems": problems,
    }
    return index, report


def accent_free(name: str) -> str:
    """Künsch and Kunsch are one author; registries differ only in the accent."""
    return "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c)).lower()


def dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=False) + "\n"


def report_markdown(report: dict) -> str:
    table = lambda rows: "\n".join(["| 항목 | 수 |", "|---|---:|", *[f"| {k} | {v} |" for k, v in rows]])
    label = {"evidenceRegistryRows": "증거 원장 연구별 등록 행", "researchDirectories": "기준 커밋의 연구 폴더", "unmergedResearchDirectories": "미병합 PR에만 있는 연구 폴더",
             "resultFiles": "docs/results 결과 파일", "roleMapUnits": "연구 역할표 단위(#425·#426)", "pullRequests": "PR", "archivedPullRequests": "PR 보존 색인 행",
             "controlTowerHandoffs": "#292 인계 댓글", "ruleSections": "AGENTS.md 판정 원칙 절"}
    field = {"question": "질문", "principle": "경제 원리", "sample": "표본·기간", "benchmark": "벤치마크·비용", "result": "결과", "counter": "가장 강한 반례", "impact": "현 정책 영향",
             "correction": "정정 이력", "market": "시장", "theme": "주제", "metrics": "핵심 숫자 표"}
    kinds = {"REGISTRY_ROW_WITHOUT_STABLE_ID": "고정 ID가 없는 원장 행", "REGISTRY_ROW_COLUMNS_REJOINED": "셀 안의 세로줄 때문에 열이 밀려 복원한 원장 행", "DIRECTORY_WITHOUT_REPORT": "설명 문서가 없는 폴더",
             "CURATED_ID_NOT_COLLECTED": "수집되지 않은 요약 ID", "UNKNOWN_REFERENCE": "없는 참고문헌 연결", "STUDY_WITHOUT_REFERENCE": "원문 링크가 없는 연구", "UNKNOWN_STUDY": "없는 연구 연결", "CITATION_AUTHOR_MISMATCH": "서지 저자 불일치"}
    u, l = report["unclassified"], report["links"]
    lines = [
        "# 연구 색인 수집 보고", "",
        f"수집일 {report['capturedOn']} · 기준 커밋 `{report['baseCommit'][:12]}` · `scripts/build_research_index.py`가 만든 파일이다. 직접 고치지 않는다.", "",
        "## 자동 수집", "", table((label[k], v) for k, v in report["collected"].items()), "",
        "## 중복 제거 뒤 색인", "",
        table([("연구", report["index"]["studies"]), ("그중 원리와 반례까지 정리한 연구", report["index"]["curated"]), ("두 곳 이상에서 나와 합친 연구", report["index"]["fromSeveralSources"]),
               ("연구 본문에 합친 매니페스트·준비 파일", report["merged"]["studyArtifactsFoldedIntoTheirStudy"]), ("참고 논문", report["index"]["papers"]), ("투자자 자료", report["index"]["investors"])]), "",
        "### 증거 단계", "", table(report["byStage"].items()), "", "### 채택 여부", "", table(report["byAdoption"].items()), "",
        "## 비어 있는 필드", "", "원문에서 확인하지 못한 칸은 채우지 않고 화면에 `색인에 없음`으로 표시한다.", "", table((field[k], v) for k, v in report["missing"].items()), "",
        "## 미분류", "",
        table([("채택 여부를 읽지 못한 연구", len(u["adoption"])), ("시장 미분류", len(u["market"])), ("주제 미분류", len(u["theme"])), ("연구에 연결되지 않은 PR", len(u["pullRequests"])),
               ("운영·코드 PR(연구 아님)", report["nonResearchPullRequests"]), ("제목만으로 연구를 특정하지 못한 #292 댓글", u["handoffsWithoutAStudy"])]), "",
        "- 채택 여부 미분류: " + (", ".join(f"`{x}`" for x in u["adoption"]) or "없음"),
        "- 시장 미분류: " + (", ".join(f"`{x}`" for x in u["market"]) or "없음"),
        "- 주제 미분류: " + (", ".join(f"`{x}`" for x in u["theme"]) or "없음"),
        "- 연결되지 않은 PR: " + (", ".join(f"#{x}" for x in u["pullRequests"]) or "없음"), "",
        "## 외부 링크", "", table([("확인", l["checked"]), ("정상", l["ok"]), ("자동 접근 거부(사람은 열 수 있음)", len(l["automatedAccessRefused"])), ("깨짐", len(l["broken"]))]), "",
        *[f"- 자동 접근 거부: {x}" for x in l["automatedAccessRefused"]], *[f"- 깨짐: {x}" for x in l["broken"]], "",
        "## 수집 중 발견한 문제", "", *([f"- {kinds.get(p['kind'], p['kind'])}: {p['item']}" for p in report["problems"]] or ["- 없음"]), "",
    ]
    return "\n".join(lines)


def check_links(curation: dict, earlier: dict) -> dict:
    """Ask each external reference once. A refusal to a script is not a dead page.
    An address that answered before is not asked again."""
    found = {}
    pools = [r["url"] for r in curation["papers"] + curation["investors"]] + [x["url"] for s in curation["studies"].values() for x in s.get("refs", [])]
    for url in sorted(set(pools)):
        if earlier.get(url, {}).get("state") == "OK":
            found[url] = earlier[url]
            continue
        doi = re.match(r"https://doi\.org/(.+)", url)
        time.sleep(2 if doi else 0)
        target = f"https://api.crossref.org/works/{doi[1]}" if doi else url
        try:
            request = urllib.request.Request(target, headers={"User-Agent": "Mozilla/5.0 (research-index link check)"})
            with urllib.request.urlopen(request, timeout=20) as response:
                body = response.read(400_000) if doi else b""
                state = {"state": "OK", "status": response.status}
                if doi:
                    work = json.loads(body)["message"]
                    year = (work.get("issued", {}).get("date-parts") or [[None]])[0][0]
                    state.update(title=(work.get("title") or [""])[0], authors=[a.get("family", "") for a in work.get("author", [])], year=year)
        except urllib.error.HTTPError as error:
            state = {"state": "REFUSED" if error.code in (401, 403, 405, 429) else "BROKEN", "status": error.code}
        except (OSError, ValueError, KeyError) as error:
            state = {"state": "BROKEN", "status": type(error).__name__}
        found[url] = state
        print(state["state"], state.get("status"), url, state.get("year", ""), state.get("title", "")[:80])
    return found


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    snap = sub.add_parser("snapshot")
    for name in ("base", "pulls", "handoffs", "unmerged", "role-map", "role-map-commit", "date"):
        snap.add_argument(f"--{name}", required=True)
    sub.add_parser("build").add_argument("--check", action="store_true")
    sub.add_parser("links")
    args = parser.parse_args(argv)
    if args.command == "snapshot":
        (OUT / "inputs.json").write_text(json.dumps(snapshot(args), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return 0
    curation = json.loads((OUT / "curation.json").read_text(encoding="utf-8"))
    checks = OUT / "link-checks.json"
    if args.command == "links":
        checks.write_text(json.dumps(check_links(curation, json.loads(checks.read_text(encoding="utf-8")) if checks.exists() else {}), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return 0
    if checks.exists():
        curation["linkChecks"] = json.loads(checks.read_text(encoding="utf-8"))
    index, report = build(json.loads((OUT / "inputs.json").read_text(encoding="utf-8")), curation)
    text = dump(index)
    outputs = {OUT / "research-index.json": text, OUT / "collection-report.json": json.dumps(report, ensure_ascii=False, indent=1) + "\n", OUT / "COLLECTION-REPORT-ko.md": report_markdown(report)}
    stale = [p.name for p, body in outputs.items() if not p.exists() or p.read_text(encoding="utf-8") != body]
    if args.check:
        print("STALE: " + ", ".join(stale) if stale else "UP_TO_DATE")
        return 1 if stale else 0
    for path, body in outputs.items():
        path.write_text(body, encoding="utf-8")
    print(json.dumps({"studies": len(index["studies"]), "bytes": len(text.encode()), "sha256": hashlib.sha256(text.encode()).hexdigest(), "problems": len(report["problems"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
