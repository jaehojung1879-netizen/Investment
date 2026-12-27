"""모의투자 원장의 영속 저장과 복원. 실행 환경이나 Actions 캐시가 아니라 원격 git 브랜치의 커밋이 원본이다.

- restore: 원격 브랜치에서 원장·머리 기록·과거 실행 묶음을 받아 무결성을 확인한다.
- publish: 원격의 현재 원장이 새 원장의 앞부분과 글자까지 같을 때만 커밋을 덧붙인다. 강제 푸시는 하지 않는다.
- verify: 그 경로의 모든 과거 커밋을 훑어 기록이 사라지거나 바뀐 적이 없는지 확인한다.
- migrate: 다른 브랜치의 원장을 글자 그대로 옮기고 이전 전후 해시를 남긴다. 옮길 곳에 원장이 있으면 멈춘다.
- pins: 반드시 있어야 하는 기록의 요약값이다. 코드 쪽에 따로 두므로 브랜치 이력을 통째로 고쳐 써도 유실을 알 수 있다.
저장 위치는 store.json(원격·브랜치·경로)로 정한다. 다른 브랜치에 쓰려면 저장소 소유자의 허락이 먼저다.
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paper                                   # noqa: E402

LEDGER, MOVED = "ledger.jsonl", "MOVED.json"
CONFIG = Path(__file__).resolve().parent / "data/store.json"


def git(*a, cwd=None, ok=(0,)):
    r = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True)
    if r.returncode not in ok:
        raise SystemExit(f"git {a[0]} 실패: {r.stderr.strip()[-400:]}")
    return r


def config(path=None): return json.loads(Path(path or CONFIG).read_text(encoding="utf-8"))


def check_pins(rows, pins):
    have = [r["digest"] for r in rows]; lost = [p for p in pins if p not in have]
    if lost:
        raise SystemExit(f"반드시 있어야 할 기록이 원장에 없다: {[p[:16] for p in lost]}")


def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def clone(remote, branch, path, folder, full=False):
    """필요한 폴더만 받는다. 이력 확인에는 전체 이력을 쓴다"""
    git("clone", "-q", "--no-checkout", "--single-branch", "--branch", branch, "--filter=blob:none", *([] if full else ["--depth", "1"]), remote, str(folder))
    git("sparse-checkout", "set", "--no-cone", f"/{path}/", cwd=folder); git("checkout", "-q", branch, cwd=folder); return Path(folder) / path


def restore(remote, branch, path, out, pins=()):
    """반환: 기록 수, 마지막 요약값, 원격 커밋. 이미 있는 로컬 원장이 원격보다 앞서 있으면 덮지 않고 멈춘다"""
    out = Path(out)
    with tempfile.TemporaryDirectory() as d:
        src = clone(remote, branch, path, Path(d) / "r"); commit = git("rev-parse", "HEAD", cwd=Path(d) / "r").stdout.strip(); far = (src / LEDGER).read_text(encoding="utf-8") if (src / LEDGER).exists() else ""; near = (out / LEDGER).read_text(encoding="utf-8") if (out / LEDGER).exists() else ""
        if near and not far.startswith(near):
            raise SystemExit("로컬 원장이 원격과 다르거나 앞서 있다. 덮어쓰지 않는다")
        out.mkdir(parents=True, exist_ok=True)
        if src.exists():
            shutil.copytree(src, out, dirs_exist_ok=True)
    rows = paper.read(out / LEDGER); check_pins(rows, pins); return dict(records=len(rows), lastDigest=rows[-1]["digest"] if rows else None, commit=commit)


def publish(remote, branch, path, folder, message, tries=4, author=("top5-paper", "noreply@anthropic.com"), pins=()):
    folder = Path(folder); rows = paper.read(folder / LEDGER); mine = (folder / LEDGER).read_text(encoding="utf-8") if rows else ""; check_pins(rows, pins)
    for _ in range(tries):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d) / "r"; dst = clone(remote, branch, path, r); far = (dst / LEDGER).read_text(encoding="utf-8") if (dst / LEDGER).exists() else ""
            if (dst / MOVED).exists():
                raise SystemExit("이 위치의 원장은 다른 곳으로 옮겨졌다. 여기에는 더 쓰지 않는다")
            if not mine.startswith(far):
                raise SystemExit("원격 원장이 새 원장의 앞부분과 다르다. 기록 유실이나 동시 기록이 의심되어 저장하지 않는다")
            shutil.copytree(folder, dst, dirs_exist_ok=True); git("add", "--", path, cwd=r)
            if git("diff", "--cached", "--quiet", cwd=r, ok=(0, 1)).returncode == 0:
                return dict(commit=git("rev-parse", "HEAD", cwd=r).stdout.strip(), changed=False, records=len(rows))
            git("-c", f"user.name={author[0]}", "-c", f"user.email={author[1]}", "commit", "-q", "-m", message, cwd=r)
            if git("push", "-q", "origin", f"HEAD:{branch}", cwd=r, ok=(0, 1, 128)).returncode == 0:
                commit = git("rev-parse", "HEAD", cwd=r).stdout.strip(); break
    else:
        raise SystemExit("원격 저장에 실패했다")
    with tempfile.TemporaryDirectory() as d:      # 저장이 됐다는 판단은 새로 받아 본 결과로만 한다
        back = restore(remote, branch, path, Path(d) / "check")
    if back["records"] != len(rows) or back["lastDigest"] != (rows[-1]["digest"] if rows else None):
        raise SystemExit("저장 후 다시 받은 원장이 다르다")
    return dict(commit=commit, changed=True, records=len(rows))


def verify(remote, branch, path, pins=()):
    """과거 모든 커밋에서 원장이 뒤로만 늘었는지 확인한다"""
    with tempfile.TemporaryDirectory() as d:
        r = Path(d) / "r"; clone(remote, branch, path, r, full=True); f = f"{path}/{LEDGER}"; prev, n = "", 0
        for c in git("log", "--reverse", "--format=%H", "--", f, cwd=r).stdout.split():
            q = git("show", f"{c}:{f}", cwd=r, ok=(0, 128))
            if q.returncode or not q.stdout.startswith(prev):
                raise SystemExit(f"커밋 {c[:12]} 에서 기록이 사라지거나 바뀌었다")
            prev, n = q.stdout, n + 1
        rows = paper.read(r / f); check_pins(rows, pins); return dict(commits=n, records=len(rows), lastDigest=rows[-1]["digest"] if rows else None)


def migrate(source, target, folder, now=None):
    """source·target: (원격, 브랜치, 경로). 원장과 머리 기록을 바꾸지 않고 옮긴 뒤 새로 받아 해시를 비교한다"""
    folder = Path(folder); names = (LEDGER, LEDGER + ".head.json")
    if folder.exists():
        raise SystemExit("빈 폴더가 필요하다")
    with tempfile.TemporaryDirectory() as d:
        if (clone(*target, Path(d) / "r") / LEDGER).exists():
            raise SystemExit("옮길 곳에 이미 원장이 있다")
    old = restore(*source, folder); before = {n: sha(folder / n) for n in names}
    (folder / "migration.json").write_text(json.dumps(dict(schema="top5-migration-1", migratedAt=paper.stamp(now or datetime.now(timezone.utc)), source=dict(branch=source[1], path=source[2], commit=old["commit"]), target=dict(branch=target[1], path=target[2]), records=old["records"], lastDigest=old["lastDigest"], sha256=before), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    p = publish(*target, folder, "paper: Top 5 모의투자 원장 이전", pins=[old["lastDigest"]])
    with tempfile.TemporaryDirectory() as d:
        restore(*target, Path(d) / "check"); after = {n: sha(Path(d) / "check" / n) for n in names}
    if after != before:
        raise SystemExit("이전 전후 해시가 다르다")
    return dict(p, sha256Before=before, sha256After=after, identical=True)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__); a.add_argument("what", choices=["restore", "publish", "verify", "migrate"]); a.add_argument("--folder", default="store"); a.add_argument("--config"); a.add_argument("--remote"); a.add_argument("--branch"); a.add_argument("--path"); a.add_argument("--message", default="paper: 모의투자 원장 추가"); a.add_argument("--from-branch"); a.add_argument("--from-path"); a = a.parse_args(argv)
    c = config(a.config); w = (a.remote or c["remote"], a.branch or c["branch"], a.path or c["path"])
    k = dict(pins=c.get("pins", ())); print(json.dumps(migrate((w[0], a.from_branch, a.from_path), w, a.folder) if a.what == "migrate" else restore(*w, a.folder, **k) if a.what == "restore" else verify(*w, **k) if a.what == "verify" else publish(*w, a.folder, a.message, **k), ensure_ascii=False)); return 0


if __name__ == "__main__":
    sys.exit(main())
