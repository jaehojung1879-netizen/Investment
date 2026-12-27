"""Three files, one publication: latest.json, history.json (receipts), publication-status.json. Bytes only, no push."""

import json
import re
import subprocess
from pathlib import Path

from . import shape
from .model import validate
from .sources import paper, require, sha, utc

FOLDER = "research-strategies/quarterly-paper-v1/site"  # below the ledger folder
FILES = ("latest.json", "history.json", "publication-status.json")
SCHEMA = json.loads((Path(__file__).parent / "schema/site.json").read_text(encoding="utf-8"))
KIND = dict(zip(FILES, ("latest", "history", "publication")))


def encode(x):
    return (paper.canon(x).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026") + "\n").encode()


def verify(files, synthetic=False):
    """Refuse the whole set unless hashes, schema, receipt chain, targets and the current page all agree."""
    data = {n: json.loads(files[n]) for n in FILES}
    for n in FILES:
        shape.validate(data[n], SCHEMA, KIND[n])
    latest, status = data["latest.json"], data["publication-status.json"]
    require(
        status["synthetic"] is synthetic and status["status"] == ("LOCAL_ONLY" if synthetic else "PUBLISHED"), "MODE"
    )
    require(
        status["latestSha256"] == sha(files["latest.json"]) and status["historySha256"] == sha(files["history.json"]),
        "SITE_HASH",
    )
    history, digest = [], None
    for r in data["history.json"]["receipts"]:
        p = r["payload"]
        require(p["state"] == "RECORDED" and r["previousDigest"] == digest and paper.digest(r) == r["digest"], "CHAIN")
        require(p["publishedAt"] is None, "CHAIN")
        validate(p, history)
        history.append(p)
        digest = r["digest"]
    require(
        digest == status["lastDigest"]
        and len(history) == status["records"]
        and status["lastSuccess"] == (history[-1]["quarter"] if history else None),
        "HEAD",
    )
    require(latest["publishedAt"] == status["publishedAt"] and (synthetic or latest["publishedAt"]), "PUBLISHED_AT")
    require(synthetic or utc(latest["generatedAt"]) <= utc(latest["publishedAt"]), "PUBLISHED_AT")
    if latest["state"] == "RECORDED":
        require(history and history[-1] == dict(latest, publishedAt=None), "SITE_LEDGER")
    else:
        validate(latest, history)
    require(status["lastAttempt"] == {k: latest[k] for k in status["lastAttempt"]}, "ATTEMPT")
    return history, data["history.json"]["receipts"], status


def assemble(payload, receipts, old, stamp, synthetic=False):
    if payload["state"] == "RECORDED":
        r = dict(payload=payload, previousDigest=receipts[-1]["digest"] if receipts else None)
        receipts = [*receipts, dict(r, digest=paper.digest(r))]
    published = None if synthetic else stamp
    files = {
        "latest.json": encode(dict(payload, publishedAt=published)),
        "history.json": encode(dict(schema="quarterly-history-1", receipts=receipts)),
    }
    files["publication-status.json"] = encode(
        dict(
            schema="quarterly-publication-1",
            status="LOCAL_ONLY" if synthetic else "PUBLISHED",
            synthetic=synthetic,
            latestSha256=sha(files["latest.json"]),
            historySha256=sha(files["history.json"]),
            records=len(receipts),
            lastDigest=receipts[-1]["digest"] if receipts else None,
            lastSuccess=receipts[-1]["payload"]["quarter"] if receipts else None,
            lastAttempt={k: payload[k] for k in ("quarter", "generatedAt", "state", "warnings")},
            previousSnapshot=sha(old["publication-status.json"]) if old else None,
            publishedAt=published,
            siteVerifiedAt=None,
        )
    )
    verify(files, synthetic)
    return files


def extends(old, new):
    """A new publication may add one receipt or none. It never drops, edits or reorders an earlier one."""
    a, b = (json.loads(x["history.json"])["receipts"] for x in (old, new))
    require(b[: len(a)] == a and len(b) - len(a) in (0, 1), "HISTORY_CONFLICT")


def show(repo, commit, name):
    p = subprocess.run(["git", "show", f"{commit}:{name}"], capture_output=True, cwd=repo)
    return None if p.returncode else p.stdout


def published(repo, commit, prefix="ledger"):
    """The publication on that commit, or None before the first one. A partial set is a fault, not a first run."""
    require(re.fullmatch("[a-f0-9]{40}", commit), "PIN_REQUIRED")
    files = {n: show(repo, commit, f"{prefix}/{FOLDER}/{n}") for n in FILES}
    if not any(files.values()):
        return None
    require(all(files.values()), "RESTORE_REQUIRED")
    return files


def write(ledger, files):
    folder = Path(ledger) / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    for n in FILES:  # the status file, which carries the hashes, goes last
        tmp = folder / (n + ".tmp")
        tmp.write_bytes(files[n])
        tmp.replace(folder / n)
