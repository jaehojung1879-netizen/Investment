from lock import manifest
from pathlib import Path
from metrics import etfs
from engine import Market, cohorts
from signal_lab import main
from audit import audit

if __name__ == "__main__":
    if manifest() != Path("SHA256SUMS").read_text():
        raise SystemExit("Input mismatch")
    etfs()
    market = Market()
    cohorts(market)
    main(market)
    audit()
