# us-regime-attention-v1

This study asks whether public macro state, news attention, and their interactions can improve the SPY/QQQ monthly allocation. Allocation here means where new money goes, or a full rebalance, for a Korean resident. It also asks whether any such improvement survives costs, FX and Korean tax.

- **Design** — `LOCK-ko.md`. It was committed before any signal–return computation. The hashes of each version are in `LOCK-SHA256`.
- **Report** — `REPORT-ko.md`.

## Reproduce

```bash
python3 fetch.py /path/to/raw          # public sources; writes fetch-log.json with sha256 per file
python3 run.py /path/to/raw            # writes results/tables/*.csv and results/results.json
python3 -m pytest -q tests/test_us_regime_attention_v1.py   # from the repository root
```

### What `fetch.py` downloads

- **Kenneth French data library**: factors, momentum, 12 industries, prior-return deciles, daily files.
- **Baker–Bloom–Davis–Kost EMV workbook**.
- **Philadelphia Fed RTDSM vintages**: `employMvMd`, `iptMvMd`, `ncprofatwMvQd`.
- **FRED daily and monthly series**.
- **FRED-MD `current.csv`**.
- **SSGA SPY NAV history**.

### Sources and run notes

- **Credit series fallback.** FRED intermittently refuses automated downloads. If daily `DBAA` cannot be fetched, copy the Moody's BAA monthly series the repository already holds:
  - From `research/market_valuation_macro_overlay_v1/data/raw/fred-BAA-current.csv.gz`
  - To `raw/fred/BAA.csv`
  - This is LOCK change 4.
- **Actual ETF total returns** are read from `data/research/us-dual-benchmark-v1/spy-qqq-total-return.csv.gz` in this repository.
- **Raw inputs are not committed** because of redistribution terms. `results/results.json` lists the sha256 of every raw file used in the recorded run.
- **Run environment.**
  - Python 3.13.18, numpy 2.5.3, pandas 3.0.5.
  - Bootstrap seed 20261219, 5,000 draws, 12-month blocks.
  - One full run takes about 1.5 minutes.
  - Two runs from the same inputs produced byte-identical tables.

## Files

| file | role |
|---|---|
| `io_raw.py` | parsers only |
| `panel.py` | monthly point-in-time panel, feature sets, actual-ETF targets |
| `model.py` | expanding / exponentially weighted standardised ridge, inner time-series CV |
| `evaluate.py` | OOS R², moving-block bootstrap, Newey–West, Clark–West, BY |
| `ledger.py` | KRW ledger: FX, withholding, annual CGT with deduction, tax funding |
| `diagnostics.py` | co-movement, rolling sensitivities, eras, drawdown events |
| `run.py` | orchestration; every choice traced to LOCK-ko.md |
