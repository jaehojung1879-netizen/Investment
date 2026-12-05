"""E4: Berkshire Hathaway annual per-share market value change regressed on published factors (Frazzini-Kabiller-Pedersen
style, ANNUAL, unlevered regressors). GATED; same gate as E1/E2.

  y_t = Berkshire per-share market value change - RF (calendar years 1968-2025; 1965-1967 are not calendar-aligned)
  M1 CAPM | M2 + SMB HML UMD | M3 + BAB | M4 + QMJ | M5 FF5 + UMD      (models and samples fixed in the spec)
  OLS, HC1 (White) standard errors, Student-t p with n-k degrees of freedom; a model is estimated in a sample only if
  n - k >= 5, and only those (model, sample) pairs are registered tests.

Also, descriptively and from the published table alone: Berkshire vs S&P 500 (with dividends) CAGR and its difference,
annual-path drawdown (understates intra-year drawdowns), longest spell behind the S&P, worst 3/5/10-year windows.

Modes: --synthetic OUT (invented inputs, SYN labels) | --execute --study E4 (exact argv, gate, absent-only lock).
This change ships NO authorization.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import pathlib
import sys
import zipfile

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import aqr_monthly as aq  # noqa: E402
import exec_gate as gate  # noqa: E402
import french_monthly as fm  # noqa: E402
import horizon_stats as hs  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parents[1]
REPO = HERE.parents[1]
STUDIES = {"E4": HERE / "prereg" / "buffett-annual-v2.json"}
LOCK_PREFIX = {"E4": "refs/tags/global-alpha-buffett-v1-e4-"}
MIN_DF = 5


def registered_pairs(spec: dict) -> list[tuple[str, str]]:
    """(model, sample) pairs whose n - k >= MIN_DF from the YEAR COUNTS alone (no data read)."""
    out = []
    for s, (a, b) in spec["samples"].items():
        n = b - a + 1
        for m, regs in spec["models"].items():
            if n - (len(regs) + 1) >= MIN_DF:
                out.append((m, s))
    return out


def load(spec: dict, in_dir: pathlib.Path, repo: pathlib.Path) -> dict:
    dg = {i["file"]: i["sha256"] for i in spec["inputs"]}
    brk = spec["committedInputs"][0]
    p = repo / brk["path"]
    if hashlib.sha256(p.read_bytes()).hexdigest() != brk["sha256"]:
        raise fm.InputRefused(f"COMMITTED_INPUT_DIGEST_MISMATCH {brk['path']}")
    rows = list(csv.DictReader(line for line in p.read_text().splitlines() if not line.startswith("#")))
    y = {r["year"]: float(r[brk["column"]]) / 100.0 for r in rows}
    sp = {r["year"]: float(r[brk["benchmarkColumn"]]) / 100.0 for r in rows}
    fac = {}
    for f in spec["factors"]:
        if f["kind"] == "FRENCH_ANNUAL":
            t = fm.annual_table(fm.verified_text(in_dir / f["file"], dg[f["file"]]), f["table"], [f["column"]])
            fac[f["name"]] = {yr: v / 100.0 for yr, v in zip(t["__years__"], t[f["column"]])}
        else:
            fac[f["name"]] = aq.calendar_years(aq.monthly_column(in_dir / f["file"], dg[f["file"]], f["sheet"], f["column"]))
    return {"brk": y, "sp": sp, "fac": fac}


def ols_hc1(y: np.ndarray, X: np.ndarray) -> dict:
    from scipy import stats
    n, k = X.shape
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    e = y - X @ b
    xtx = np.linalg.inv(X.T @ X)
    V = xtx @ ((X * e[:, None]).T @ (X * e[:, None])) @ xtx * n / (n - k)
    se = np.sqrt(np.diag(V))
    df = n - k
    t = b / se
    p = 2 * stats.t.sf(np.abs(t), df)
    crit = stats.t.ppf(0.975, df)
    r2 = 1 - float(e @ e) / float(((y - y.mean()) ** 2).sum())
    return {"b": b, "se": se, "t": t, "p": p, "df": df, "crit": crit, "r2": r2, "resid_sd": float(e.std(ddof=k)),
            "mde80": float((crit + stats.t.ppf(0.80, df)) * se[0])}


def regressions(data: dict, spec: dict) -> dict:
    out, primary, every = {}, {}, {}
    for m, s in registered_pairs(spec):
        every[f"{m}|{s}"] = None
    for key in spec["primaryTests"]:
        primary[key] = None
    for (m, s) in registered_pairs(spec):
        a, b = spec["samples"][s]
        regs = spec["models"][m]
        years = [str(t) for t in range(a, b + 1)]
        miss = [t for t in years if t not in data["brk"] or t not in data["fac"]["RF"] or any(t not in data["fac"][r] for r in regs)]
        if miss:
            out[f"{m}|{s}"] = {"status": "NOT_ESTIMABLE_MISSING_YEARS", "years": miss}
            continue
        y = np.array([data["brk"][t] - data["fac"]["RF"][t] for t in years])
        X = np.column_stack([np.ones(len(years))] + [np.array([data["fac"][r][t] for t in years]) for r in regs])
        r = ols_hc1(y, X)
        out[f"{m}|{s}"] = {"status": "OK", "n": len(years), "k": X.shape[1], "df": r["df"],
                           "alphaAnnual": float(r["b"][0]), "alphaSeHc1": float(r["se"][0]), "alphaT": float(r["t"][0]),
                           "alphaP": float(r["p"][0]),
                           "alphaCi95": [float(r["b"][0] - r["crit"] * r["se"][0]), float(r["b"][0] + r["crit"] * r["se"][0])],
                           "alphaMde80FromRealisedSe": r["mde80"],
                           "loadings": {reg: {"beta": float(r["b"][i + 1]), "se": float(r["se"][i + 1]), "t": float(r["t"][i + 1])}
                                        for i, reg in enumerate(regs)},
                           "r2": r["r2"], "residualSdAnnual": r["resid_sd"]}
        every[f"{m}|{s}"] = float(r["p"][0])
        if f"{m}|{s}" in primary:
            primary[f"{m}|{s}"] = float(r["p"][0])
    return {"regressions": out,
            "multiplicity": {"primaryHolm": hs.holm(primary), "primaryFamilySize": len(primary),
                             "byAcrossRegistered": hs.benjamini_yekutieli(every), "registeredTests": len(every),
                             "unmeasured": sorted(k for k, v in every.items() if v is None)}}


def annual_economics(data: dict, spec: dict) -> dict:
    out = {}
    for s, (a, b) in spec["samples"].items():
        years = [str(t) for t in range(a, b + 1) if str(t) in data["brk"] and str(t) in data["sp"]]
        r, m = np.array([data["brk"][t] for t in years]), np.array([data["sp"][t] for t in years])
        n = len(years)
        cg = lambda x: float(np.exp(np.log1p(x).mean()) - 1.0)  # noqa: E731
        rel = np.cumsum(np.log1p(r) - np.log1p(m))
        w = np.exp(np.cumsum(np.log1p(r)))
        dd = w / np.maximum.accumulate(np.concatenate([[1.0], w]))[1:] - 1
        reld = np.exp(rel) / np.maximum.accumulate(np.concatenate([[1.0], np.exp(rel)]))[1:] - 1
        longest = run = 0
        for x in reld:
            run = run + 1 if x < 0 else 0
            longest = max(longest, run)
        worst = {}
        for k in (3, 5, 10):
            if n >= k:
                lw = [float(np.exp(np.log1p(r[i:i + k]).mean()) - np.exp(np.log1p(m[i:i + k]).mean())) for i in range(n - k + 1)]
                worst[f"{k}y"] = {"worstCagrDifference": min(lw), "shareWindowsBehind": float(np.mean([x < 0 for x in lw])), "windows": len(lw)}
        out[s] = {"years": n, "cagrBerkshire": cg(r), "cagrSp500": cg(m), "cagrDifference": cg(r) - cg(m),
                  "maxDrawdownAnnualPath": float(dd.min()), "longestYearsBehindSp500Peak": int(longest),
                  "maxRelativeDrawdownVsSp500": float(reld.min()), "worstHoldingWindows": worst,
                  "note": "from Berkshire's published annual table; annual path understates intra-year drawdowns"}
    return out


def compute(spec: dict, in_dir: pathlib.Path, repo: pathlib.Path = REPO) -> dict:
    data = load(spec, in_dir, repo)
    res = regressions(data, spec)
    res["economics"] = annual_economics(data, spec)
    res["portfolioType"] = "BERKSHIRE_WHOLE_COMPANY_STOCK_LEVERED_VIA_FLOAT_VS_UNLEVERED_LONG_SHORT_FACTORS"
    return res


def execute(argv: list[str]) -> int:
    study = argv[argv.index("--study") + 1] if "--study" in argv else None
    if study not in STUDIES:
        raise gate.Refused("UNKNOWN_STUDY", str(study))
    print(gate.execute_study(REPO, STUDIES[study], argv, pathlib.Path(sys.argv[0]), pathlib.Path(os.getcwd()),
                             LOCK_PREFIX[study], compute))
    return 0


def minimal_xlsx(sheet: str, rows: list[list]) -> bytes:
    """A one-sheet workbook (inline strings, numeric cells) written with the standard library, for synthetic checks."""
    from xml.sax.saxutils import escape

    def cell(r: int, c: int, v) -> str:
        ref = f"{chr(65 + c)}{r}"
        if isinstance(v, str):
            return f'<c r="{ref}" t="inlineStr"><is><t>{escape(v)}</t></is></c>'
        return f'<c r="{ref}"><v>{v!r}</v></c>'

    m = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    body = "".join(f'<row r="{i}">' + "".join(cell(i, j, v) for j, v in enumerate(r)) + "</row>"
                   for i, r in enumerate(rows, 1))
    parts = {
        "[Content_Types].xml": '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<?xml version="1.0"?><workbook xmlns="{m}" xmlns:r="{rel}"><sheets>'
        f'<sheet name="{escape(sheet)}" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="rId1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": f'<?xml version="1.0"?><worksheet xmlns="{m}"><sheetData>{body}</sheetData></worksheet>',
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in parts.items():
            zf.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), text)
    return buf.getvalue()


def synthetic_inputs(spec: dict, d: pathlib.Path) -> dict:
    """Invented French-shaped annual tables, AQR-shaped workbooks and a Berkshire-shaped CSV (true alpha 0.05, beta 1)."""
    rng = np.random.default_rng(20261207)
    years = list(range(1927, 2026))
    fac = {n: rng.normal(0.01, 0.10, len(years)) for n in ("Mkt-RF", "SMB", "HML", "RMW", "CMA", "Mom")}
    rf = np.full(len(years), 0.03)
    files = {}
    by_file: dict[str, dict] = {}
    for f in spec["factors"]:
        if f["kind"] == "FRENCH_ANNUAL":
            by_file.setdefault(f["file"], {})[f["table"]] = by_file.get(f["file"], {}).get(f["table"], set()) | {f["column"]}
    for file, tables in by_file.items():
        txt = "note\n\n"
        for title, cols in tables.items():
            cols = sorted(cols)
            txt += f"{title}\n," + ",".join(cols) + "\n"
            for i, y in enumerate(years):
                txt += f"{y}," + ",".join(f"{100 * (rf[i] if c == 'RF' else fac.get(c, fac['Mkt-RF'])[i]):.4f}" for c in cols) + "\n"
            txt += "\n"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("x.csv", txt)
        files[file] = buf.getvalue()
    for f in spec["factors"]:
        if f["kind"] == "AQR_MONTHLY":
            rows = [["DATE", f["column"]]] + [[f"{mo:02d}/28/{y}", float(rng.normal(0.004, 0.03))]
                                              for y in years for mo in range(1, 13)]
            files[f["file"]] = minimal_xlsx(f["sheet"], rows)
    for name, b in files.items():
        (d / name).write_bytes(b)
    brk = spec["committedInputs"][0]
    lines = ["# synthetic", f"year,{brk['column']},{brk['benchmarkColumn']}"]
    for i, y in enumerate(years):
        if y >= 1965:
            mkt = fac["Mkt-RF"][i] + rf[i]
            lines.append(f"{y},{100 * (rf[i] + 0.05 + fac['Mkt-RF'][i] + rng.normal(0, 0.15)):.2f},{100 * mkt:.2f}")
    (d / "brk.csv").write_text("\n".join(lines) + "\n")
    return {name: hashlib.sha256(b).hexdigest() for name, b in files.items()} | {"__brk__": hashlib.sha256((d / "brk.csv").read_bytes()).hexdigest()}


def synthetic(out: pathlib.Path) -> int:
    if (HERE / "results") in out.resolve().parents or out.resolve() == HERE / "results":
        raise gate.Refused("SYNTHETIC_OUTPUT_INSIDE_RESULTS")
    spec = json.loads(STUDIES["E4"].read_text())
    out.mkdir(parents=True, exist_ok=True)
    raw = out / "inputs"
    raw.mkdir(exist_ok=True)
    dg = synthetic_inputs(spec, raw)
    syn = dict(spec)
    syn["inputs"] = [{"file": f, "sha256": h} for f, h in dg.items() if f != "__brk__"]
    syn["committedInputs"] = [{**spec["committedInputs"][0], "path": "brk.csv", "sha256": dg["__brk__"]}]
    res = compute(syn, raw, repo=raw)
    res["evidenceClass"] = "SYNTHETIC_FIXTURE_NOT_EVIDENCE"
    (out / "e4-result.json").write_text(json.dumps(res, indent=1, sort_keys=True) + "\n")
    print(out / "e4-result.json")
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["--synthetic"] and len(argv) == 2:
        return synthetic(pathlib.Path(argv[1]))
    if argv[:1] == ["--execute"]:
        return execute(argv)
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
