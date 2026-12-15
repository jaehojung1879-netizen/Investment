"""Restore only the frozen, non-secret research inputs, or verify them offline."""

import argparse
import hashlib
import json
import subprocess
import urllib.request
from pathlib import Path


def restore():
    p = argparse.ArgumentParser()
    p.add_argument("--repo", type=Path)
    p.add_argument("--fetch", action="store_true")
    cfg = p.parse_args()
    path = Path("raw")
    path.mkdir(exist_ok=True)
    missing = []
    for name, item in json.loads(
        Path(__file__).with_name("inputs.json").read_text()
    ).items():
        f = path / name
        url = item["source"]
        try:
            if f.exists():
                data = f.read_bytes()
            elif not cfg.fetch:
                raise ValueError("missing")
            elif url.startswith("git:"):
                if not cfg.repo:
                    raise ValueError("requires --repo")
                data = subprocess.check_output(
                    ["git", "-C", str(cfg.repo), "show", url[4:]]
                )
            else:
                with urllib.request.urlopen(url, timeout=60) as r:
                    data = r.read()
            if hashlib.sha256(data).hexdigest() != item["sha256"]:
                raise ValueError("different vintage, obtain authorized snapshot")
            if not f.exists():
                with f.open("xb") as out:
                    out.write(data)
        except Exception as err:
            missing.append((name, str(err)))
    if missing:
        raise SystemExit(str(missing))
    print("All required input hashes verified")


if __name__ == "__main__":
    restore()
