"""Actions transport for the three signed PR #400 commits."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit

PROGRAM = Path("research/global_alpha_buffett_v1")
SPECS = {
    "E1": "horizon-structure-v2.json",
    "E1B": "horizon-structure-largecap-v1.json",
    "E2": "korea-jkp-horizon-v1.json",
}
REVIEWS = {
    "E1": "b582e9a99d780ec4f2c48a47ea54a494d74a673e",
    "E1B": "b582e9a99d780ec4f2c48a47ea54a494d74a673e",
    "E2": "0b1dc9ca73a0583cfe29150494395e39a42319fd",
}
VERSIONS = {"python": "3.13.18", "numpy": "2.3.1"}
ORIGIN = "https://github.com/jaehojung1879-netizen/Investment"
REVIEW_URL = ORIGIN + "/pull/400#pullrequestreview-6205438695"
HOSTS = {"french": "mba.tuck.dartmouth.edu", "jkp": "data.jkpfactors.com"}


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch_inputs(spec: dict) -> None:
    pinned = {row["file"]: row["sha256"] for row in spec["inputs"]}
    if direction := spec.get("directionProvenance"):
        pinned[direction["file"]] = direction["sha256"]
    sources = {}
    for manifest in ("source-manifest.jsonl", "source-manifest-addendum-e2.jsonl"):
        path = PROGRAM / "sources" / manifest
        if path.is_file():
            for line in path.read_text().splitlines():
                row = json.loads(line)
                sources[row["localName"], row["sha256"]] = row

    target = Path(spec["execution"]["inputDir"])
    target.mkdir(parents=True, exist_ok=True)
    for name, digest in pinned.items():
        if Path(name).name != name or name in ("", ".", ".."):
            raise SystemExit("Invalid input filename")
        row = sources[name, digest]
        url = urlsplit(row["url"])
        if url.scheme != "https" or url.netloc != HOSTS.get(row["family"]):
            raise SystemExit(f"Unregistered data source for {name}")
        dest = target / name
        if not dest.exists():
            partial = dest.with_suffix(".download")
            encoded = urlunsplit(url._replace(path=quote(unquote(url.path))))
            try:
                subprocess.run(
                    ["curl", "--fail", "--silent", "--show-error", "--location", "--proto", "=https",
                     "--proto-redir", "=https", "--retry", "2", "--max-time", "90",
                     "--output", str(partial), encoded],
                    check=True,
                )
                if sha(partial) != digest:
                    raise SystemExit(f"Frozen input unavailable: SHA-256 mismatch for {name}")
                partial.replace(dest)
            finally:
                partial.unlink(missing_ok=True)
        if sha(dest) != digest:
            raise SystemExit(f"Frozen input unavailable: SHA-256 mismatch for {name}")
    print(f"Verified {len(pinned)} pinned input files", flush=True)


def main() -> None:
    mode, = sys.argv[1:]
    if mode not in {"execute", "save", "preflight"}:
        raise SystemExit("Unsupported mode")
    study = os.environ["STUDY"]
    key = study.lower()
    approval = os.environ["APPROVAL"]
    artifact = Path(os.environ["RUNNER_TEMP"]) / "global-alpha-result"
    spec_path = PROGRAM / "prereg" / SPECS[study]
    spec = json.loads(spec_path.read_bytes())
    ex = spec["execution"]
    auth_path = Path(ex["authorizationPath"])
    auth = json.loads(auth_path.read_bytes())
    exec_ref = f"refs/heads/exec/global-alpha-buffett-v1-{key}"
    result_ref = f"refs/heads/results/global-alpha-buffett-v1-{key}"
    lock = f"refs/tags/global-alpha-buffett-v1-{key}-execution-lock"
    result = Path(ex["resultPath"])
    if (
        git("remote", "get-url", "origin").removesuffix(".git") != ORIGIN
        or git("rev-parse", "HEAD") != approval
        or git("rev-list", "--parents", "-n", "1", "HEAD") != f"{approval} {REVIEWS[study]}"
        or git("diff", "--name-status", "HEAD^", "HEAD") != f"A\t{auth_path}"
        or auth["reviewedCommit"] != REVIEWS[study]
        or auth["independentReview"]["reviewUrl"] != REVIEW_URL
        or auth["environment"] != VERSIONS
        or ex["lockRef"] != lock
        or ex["lockRefPrefix"] != lock.removesuffix("execution-lock")
        or ex["argv"] != ["--execute", "--study", study]
        or result != PROGRAM / "results" / key / f"{key}-result.json"
    ):
        raise SystemExit("Approved execution identity mismatch")

    if mode == "save":
        if git("ls-remote", "origin", lock) != f"{approval}\t{lock}":
            raise SystemExit("Cannot save a result without its original lock")
        sealed = result.with_name("SOURCES.md")
        shutil.copyfile(artifact / "SOURCES.md", sealed)
        shutil.copyfile(artifact / result.name, result)
        git("add", "-f", "--", str(result), str(sealed))
        git("-c", "user.name=github-actions[bot]", "-c",
            "user.email=41898282+github-actions[bot]@users.noreply.github.com",
            "commit", "-m", f"Store exact PR #400 {study} result")
        print(git("push", f"--force-with-lease={result_ref}:", "origin", f"HEAD:{result_ref}"))
        return

    if git("ls-remote", "origin", exec_ref) != f"{approval}\t{exec_ref}":
        raise SystemExit("Execution branch no longer points to the signed approval")
    if git("ls-remote", "origin", result_ref, ex["lockRefPrefix"] + "*"):
        raise SystemExit("Study already locked or result already saved")

    fetch_inputs(spec)

    # Reuse the audited checks and structure preflight before the production entry point takes the lock.
    code = (PROGRAM / "code").resolve()
    sys.path.insert(0, str(code))
    import exec_gate  # noqa: PLC0415

    script = Path(ex["script"])
    exec_gate.verify(Path.cwd(), spec_path, ex["argv"], script, Path.cwd())
    checked = subprocess.run(
        [sys.executable, "-I", str(code / "preflight_inputs.py"), "--study", study, ex["inputDir"]],
        capture_output=True,
    )
    if checked.returncode:
        raise SystemExit("Frozen input structure preflight failed before the lock")
    print("Signed approval, runtime, and frozen input structure verified", flush=True)
    if mode == "preflight":
        return

    artifact.mkdir()
    # Keep vendor observations and exception details out of the public Actions log.
    completed = subprocess.run([sys.executable, "-I", str(script), *ex["argv"]], capture_output=True)
    if completed.returncode:
        acquired = git("ls-remote", "origin", ex["lockRefPrefix"] + "*")
        status = "remote lock exists; study consumed" if acquired else "remote lock absent"
        raise SystemExit(f"Approved command failed ({completed.returncode}); {status}")
    if git("ls-remote", "origin", lock) != f"{approval}\t{lock}":
        raise SystemExit("Result exists but its remote lock could not be verified")
    payload = json.loads(result.read_bytes())
    if (payload["head"], payload["lockRef"], payload["specSha256"], payload["authorizationSha256"]) != (
        approval, lock, sha(spec_path), sha(auth_path)
    ):
        raise SystemExit("Result provenance mismatch")

    shutil.copyfile(result, artifact / result.name)
    sources = (
        "# Data attribution\n\n"
        "Kenneth R. French Data Library, © Eugene F. Fama and Kenneth R. French.\n"
        "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html\n"
    )
    if study == "E2":
        sources += (
            "\nGlobal Factor Data. Jensen, Theis Ingerslev, Bryan Kelly, and Lasse Heje Pedersen (2023), "
            "Is There a Replication Crisis in Finance? The Journal of Finance 78(5), 2465–2518.\n"
            "https://jkpfactors.com/ · https://creativecommons.org/licenses/by-nc/4.0/\n"
            "Noncommercial research. Korean portfolio and market data transformed into aggregate study statistics.\n"
        )
    (artifact / "SOURCES.md").write_text(sources)
    print(f"Verified result SHA-256 {sha(result)}")


if __name__ == "__main__":
    main()
