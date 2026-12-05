"""Execution gate shared by every gated study of this program (E1, E1B, E2, E4).

What it binds, all BEFORE any input byte is parsed:
  argv          the process argv after the script path equals the spec's argv exactly (no free output or input path)
  script        argv[0] resolves to the spec's script inside the repository root, and cwd is the repository root
  code          every listed code file's SHA-256 equals the authorization's
  spec          the spec's SHA-256 equals the authorization's
  inputs        every input file under the spec's fixed input directory has the pinned SHA-256 (a changed vendor vintage is
                refused; the digest is never edited, a new spec is written instead)
  environment   exact Python and numpy versions written in the authorization
  history       the authorization is committed at HEAD, the tree is clean, and the ONLY change since the reviewed commit is
                the authorization file itself
  one-shot      no result at the fixed result path, none in any fetched history, and no ref under the study's lock prefix
                on the remote; then the lock tag is created absent-only (see take_lock), which the server refuses if it exists.
                A failure after the lock consumes the study; nothing here deletes or moves a ref.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import platform
import subprocess


class Refused(SystemExit):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"REFUSED: {code} {detail}".strip())
        self.code_name = code


def sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(repo: pathlib.Path, *args: str, check: bool = True) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise Refused("GIT_ERROR", f"{' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def runtime_environment() -> dict:
    """Interpreter and numerical-library versions. A key absent from the authorization is not compared; a key present
    there must match exactly (E4 also binds scipy)."""
    from importlib import metadata
    env = {"python": platform.python_version()}
    for pkg in ("numpy", "scipy"):
        try:
            env[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            env[pkg] = None
    return env


def _placeholder(v) -> bool:
    return not isinstance(v, str) or not v.strip() or v.strip().startswith("<")


def check_identities(auth: dict, repository: str, spec_sha: str) -> None:
    """Bind the approval and the review to who and to what. Self-declared fields cannot prove identity: before running, the
    owner's account must be the GitHub-verified author of the authorization commit and the review record must exist at
    reviewUrl (both are checked by hand through the GitHub API; the gate checks that the record names the same commit and
    spec). The implementing agent never counts as the independent reviewer."""
    oa, ir = auth.get("ownerApproval"), auth.get("independentReview")
    if not isinstance(oa, dict) or any(_placeholder(oa.get(k)) for k in ("approverGitHubLogin", "date")):
        raise Refused("AUTHORIZATION_INCOMPLETE", "ownerApproval")
    if oa["approverGitHubLogin"].strip().lower() != repository.split("/")[0].lower():
        raise Refused("APPROVER_NOT_REPOSITORY_OWNER", oa["approverGitHubLogin"])
    if not isinstance(ir, dict) or any(_placeholder(ir.get(k)) for k in ("reviewer", "reviewUrl", "reviewedCommit", "specSha256")):
        raise Refused("AUTHORIZATION_INCOMPLETE", "independentReview")
    if "claude" in ir["reviewer"].lower():
        raise Refused("REVIEW_NOT_INDEPENDENT", ir["reviewer"])
    if not ir["reviewUrl"].lower().startswith(f"https://github.com/{repository.lower()}/"):
        raise Refused("REVIEW_URL_NOT_THIS_REPOSITORY", ir["reviewUrl"])
    if ir["reviewedCommit"] != auth.get("reviewedCommit"):
        raise Refused("REVIEW_COMMIT_MISMATCH", ir["reviewedCommit"])
    if ir["specSha256"] != spec_sha:
        raise Refused("REVIEW_SPEC_MISMATCH", ir["specSha256"])


def verify(repo: pathlib.Path, spec_path: pathlib.Path, argv: list[str], script: pathlib.Path, cwd: pathlib.Path,
           env: dict | None = None, remote: str = "origin") -> dict:
    """Every check that needs no lock. Returns the parsed spec and authorization. Raises Refused."""
    repo = repo.resolve()
    spec_bytes = spec_path.read_bytes()
    spec = json.loads(spec_bytes)
    ex = spec["execution"]
    if cwd.resolve() != repo:
        raise Refused("CWD_NOT_REPOSITORY_ROOT")
    if script.resolve() != (repo / ex["script"]).resolve():
        raise Refused("SCRIPT_PATH_MISMATCH", str(script))
    if list(argv) != list(ex["argv"]):
        raise Refused("ARGV_MISMATCH", f"{argv} != {ex['argv']}")
    auth_path = repo / ex["authorizationPath"]
    if not auth_path.exists():
        raise Refused("NO_OWNER_AUTHORIZATION")
    auth = json.loads(auth_path.read_text())
    if auth.get("historicalExecutionAuthorized") is not True:
        raise Refused("AUTHORIZATION_NOT_GRANTED")
    expect = {"studyId": spec["studyId"], "specSha256": hashlib.sha256(spec_bytes).hexdigest(), "argv": ex["argv"],
              "script": ex["script"], "resultPath": ex["resultPath"]}
    for k, v in expect.items():
        if auth.get(k) != v:
            raise Refused("AUTHORIZATION_FIELD_MISMATCH", k)
    check_identities(auth, ex["repository"], expect["specSha256"])
    for flag in ex.get("requiredAuthorizationFlags", []):  # e.g. E4: the owner explicitly accepts publishing AQR-derived statistics
        if auth.get(flag) is not True:
            raise Refused("AUTHORIZATION_FLAG_NOT_ACCEPTED", flag)
    for f in ex["codeFiles"]:
        if auth.get("codeSha256", {}).get(f) != sha(repo / f):
            raise Refused("CODE_DIGEST_MISMATCH", f)
    if set(auth.get("codeSha256", {})) != set(ex["codeFiles"]):
        raise Refused("CODE_SET_MISMATCH")
    want_env = auth.get("environment") or {}
    missing = [k for k in ex.get("environmentKeys", ["python", "numpy"]) if _placeholder(want_env.get(k))]
    if missing:
        raise Refused("ENVIRONMENT_KEYS_MISSING", str(missing))
    have_env = env if env is not None else runtime_environment()
    if not want_env or any(have_env.get(k) != v for k, v in want_env.items()):
        raise Refused("ENVIRONMENT_MISMATCH", f"{have_env} != {want_env}")
    # history: the authorization is the only change since the reviewed commit, committed, tree clean
    rel_auth = ex["authorizationPath"]
    if git(repo, "status", "--porcelain", "--untracked-files=no").strip():
        raise Refused("WORKING_TREE_NOT_CLEAN")
    if git(repo, "ls-files", "--error-unmatch", rel_auth, check=False) == "":
        raise Refused("AUTHORIZATION_NOT_COMMITTED")
    reviewed = auth.get("reviewedCommit", "")
    if subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", reviewed, "HEAD"]).returncode != 0:
        raise Refused("REVIEWED_COMMIT_NOT_ANCESTOR", reviewed)
    changed = sorted(x for x in git(repo, "diff", "--name-only", reviewed, "HEAD").splitlines() if x)
    if changed != [rel_auth]:
        raise Refused("CHANGES_SINCE_REVIEW_BEYOND_AUTHORIZATION", str(changed))
    url = git(repo, "remote", "get-url", remote).strip()
    if not url.rstrip("/").removesuffix(".git").lower().endswith("/" + ex["repository"].lower()):
        raise Refused("REMOTE_NOT_REGISTERED_REPOSITORY", url)
    # one-shot: local result, fetched history, remote lock refs
    result = repo / ex["resultPath"]
    if result.exists() or (result.parent / "FAILED_AFTER_LOCK.json").exists():
        raise Refused("RESULT_ALREADY_EXISTS")
    if git(repo, "log", "--all", "--format=%H", "--", str(pathlib.Path(ex["resultPath"]).parent)).strip():
        raise Refused("RESULT_IN_HISTORY")
    refs = git(repo, "ls-remote", remote, ex["lockRefPrefix"] + "*")
    if refs.strip():
        raise Refused("STUDY_ALREADY_LOCKED", refs.strip())
    # inputs: fixed directory, exact digests, nothing parsed
    in_dir = repo / ex["inputDir"]
    for i in spec["inputs"]:
        p = in_dir / i["file"]
        if not p.exists():
            raise Refused("INPUT_MISSING", i["file"])
        if sha(p) != i["sha256"]:
            raise Refused("INPUT_DIGEST_MISMATCH", f"{i['file']} (a new vendor vintage needs a new spec; the pinned digest is never edited)")
    if auth.get("inputSha256") != {i["file"]: i["sha256"] for i in spec["inputs"]}:
        raise Refused("AUTHORIZATION_INPUT_SET_MISMATCH")
    for i in spec.get("committedInputs", []):  # inputs committed in the repository (e.g. the transcribed Berkshire table)
        if not (repo / i["path"]).exists() or sha(repo / i["path"]) != i["sha256"]:
            raise Refused("COMMITTED_INPUT_DIGEST_MISMATCH", i["path"])
    return {"spec": spec, "auth": auth, "authSha256": sha(auth_path), "head": git(repo, "rev-parse", "HEAD").strip()}


def take_lock(repo: pathlib.Path, spec: dict, remote: str = "origin") -> str:
    """Create the study's lock tag on the remote, ATOMICALLY ABSENT-ONLY.

    A plain non-force push of a tag that already exists at the same commit reports "up to date" and exits 0, so it is not
    a lock against a second run from the same HEAD. `--force-with-lease=<ref>:` (empty expected value) makes the server
    accept the update only if the ref does not exist, and the porcelain flag must be '*' (new ref)."""
    ref = spec["execution"]["lockRef"]
    if not ref.startswith(spec["execution"]["lockRefPrefix"]):
        raise Refused("LOCK_REF_OUTSIDE_PREFIX")
    r = subprocess.run(["git", "-C", str(repo), "push", "--porcelain", f"--force-with-lease={ref}:", remote, f"HEAD:{ref}"],
                       capture_output=True, text=True)
    # porcelain ref lines are "<flag>\t<src>:<dst>\t<summary>"
    flags = [ln.split("\t")[0] for ln in r.stdout.splitlines() if ln[:1] in "*=+-!" and f":{ref}\t" in ln]
    if r.returncode != 0 or flags != ["*"]:
        raise Refused("LOCK_NOT_ACQUIRED", (r.stdout + r.stderr).strip())
    return ref


def execute_study(repo: pathlib.Path, spec_path: pathlib.Path, argv: list[str], script: pathlib.Path, cwd: pathlib.Path,
                  lock_prefix: str, compute) -> pathlib.Path:
    """verify -> study-prefix check -> absent-only lock -> compute(spec, input_dir) -> atomic result write.
    Every refusal happens before the lock. After the lock any failure writes FAILED_AFTER_LOCK.json and re-raises: the study
    is consumed and nothing here deletes or moves a ref."""
    import os
    import traceback
    ok = verify(repo, spec_path, argv, script, cwd)
    spec = ok["spec"]
    if spec["execution"]["lockRefPrefix"] != lock_prefix:
        raise Refused("LOCK_PREFIX_NOT_THE_STUDY_PREFIX", spec["execution"]["lockRefPrefix"])
    lock = take_lock(repo, spec)
    result = repo / spec["execution"]["resultPath"]
    try:  # from here on the study is consumed: computing, serialising and writing the result are one failure boundary
        result.parent.mkdir(parents=True, exist_ok=True)
        res = compute(spec, repo / spec["execution"]["inputDir"])
        res.update({"evidenceClass": spec["evidenceClass"], "studyId": spec["studyId"], "specSha256": ok["auth"]["specSha256"],
                    "authorizationSha256": ok["authSha256"], "head": ok["head"], "lockRef": lock,
                    "environment": runtime_environment()})
        tmp = result.with_suffix(".tmp")
        tmp.write_text(json.dumps(res, indent=1, sort_keys=True) + "\n")
        os.replace(tmp, result)
    except BaseException:
        # Recovery rule: the REMOTE lock is authoritative. If even this record cannot be written, the study is still
        # consumed (verify refuses on the lock prefix); refs are never deleted and the study is never re-run.
        try:
            result.parent.mkdir(parents=True, exist_ok=True)
            (result.parent / "FAILED_AFTER_LOCK.json").write_text(json.dumps(
                {"lockRef": lock, "head": ok["head"], "error": traceback.format_exc(limit=5)}, indent=1) + "\n")
        except BaseException:
            pass
        raise
    return result
