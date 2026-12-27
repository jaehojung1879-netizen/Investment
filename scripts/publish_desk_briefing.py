"""주간 해설 헤드라인을 signal-history에 올리고 일일 자료를 다시 만든다.

    python scripts/publish_desk_briefing.py <briefing.json> [--push]

briefing.json의 형식은 docs/investment-desk-briefing.json과 같다. 형식, 출처, 만료일이 어긋나면 아무것도 올리지 않는다.
게시된 site-data.json과 signal-history를 새로 받아 임시 폴더에서 일하고 investment-desk-v1 폴더만 바꾼다.
SEC가 응답하는 환경에서 돌리면 시총 검산용 주식 수(shares.json)도 함께 새로워진다. --push가 없으면 결과만 보여 준다.
"""

import json
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_desk_feed as desk  # noqa: E402

SITE = "https://jaehojung1879-netizen.github.io/Investment/data/site-data.json"
FOLDER = f"ledger/research-strategies/{desk.STUDY}"
FILES = {f"{FOLDER}/{n}" for n in ("briefing.json", "caps.jsonl", "shares.json", "site/latest.json", "site/publication-status.json")}


def git(work: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(work), *args], check=True, capture_output=True, text=True).stdout


def check(raw: dict, now) -> list[dict]:
    items = desk.briefing_items(raw, now)
    if len({r["id"] for r in raw["items"]}) != len(raw["items"]):
        raise ValueError("briefing id 중복")
    if not items:
        raise ValueError("만료되지 않은 항목이 없다")
    return items


def update(work: Path, brief: bytes, site_file: Path) -> set[str]:
    """체크아웃 하나에 해설을 넣고 일일 자료를 다시 만든다. 다른 파일이 바뀌면 거부한다."""
    out = work / FOLDER
    out.mkdir(parents=True, exist_ok=True)
    (out / "briefing.json").write_bytes(brief)
    if desk.publish(site_file, work / "ledger"):
        raise RuntimeError("일일 자료를 만들지 못했다")
    feed = json.loads((out / "site/latest.json").read_text(encoding="utf-8"))
    if not any(n["origin"] == "BRIEFING" for n in feed["news"]):
        raise RuntimeError("해설이 자료에 실리지 않았다")
    changed = {line[3:] for line in git(work, "status", "--porcelain", "-uall").splitlines()}
    if changed - FILES:
        raise RuntimeError(f"다른 파일이 바뀌었다: {sorted(changed - FILES)}")
    return changed


def run(brief_file: Path, push: bool, remote: str | None = None) -> str:
    brief = brief_file.read_bytes()
    items = check(json.loads(brief), desk.now_utc())
    remote = remote or git(ROOT, "remote", "get-url", "origin").strip()
    with tempfile.TemporaryDirectory() as tmp:
        site_file, error = Path(tmp) / "site-data.json", None
        with urllib.request.urlopen(SITE, timeout=120) as r:
            site_file.write_bytes(r.read())
        for i in range(3):  # 일일 원장 작업과 겹치면 최신 원장에서 처음부터 다시 한다
            work = Path(tmp) / f"work{i}"
            subprocess.run(["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--sparse", "--branch", "signal-history", remote, str(work)], check=True)
            git(work, "sparse-checkout", "set", "ledger/research-strategies")
            changed = update(work, brief, site_file)
            if not push:
                return f"확인만 함: 항목 {len(items)}건, 바뀔 파일 {sorted(changed)}"
            git(work, "add", FOLDER)
            git(work, "-c", "user.name=investment-desk", "-c", "user.email=investment-desk@users.noreply.github.com", "commit", "-q", "-m", "desk: 주간 해설 헤드라인")
            try:
                git(work, "push", "-q", "origin", "HEAD:signal-history")
            except subprocess.CalledProcessError as e:
                error = e.stderr
                continue
            head, seen = git(work, "rev-parse", "HEAD").strip(), git(work, "ls-remote", "origin", "refs/heads/signal-history").split()[0]
            return f"게시함: 항목 {len(items)}건, 커밋 {head[:12]}{'' if head == seen else ' (그 뒤 다른 기록이 더해짐)'}"
        raise RuntimeError(f"올리지 못했다: {error}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--push"]
    if len(args) != 1:
        raise SystemExit(__doc__)
    print(run(Path(args[0]), "--push" in sys.argv))
