#!/usr/bin/env bash
set -euo pipefail
D="$(cd "$(dirname "$0")" && pwd)"
export OPENBLAS_NUM_THREADS=1 PYTHONHASHSEED=0
test ! -f daily.pkl && test ! -f G.pkl || { echo 'Use a fresh working directory without stale derived panels.'; exit 1; }
python "$D/prepare.py" "$1"
python "$D/fetch.py"
python "$D/qqq.py"
if ! sha256sum -c --quiet "$D/input.sha256"; then echo 'NEW INPUT VINTAGE. Preserve originals for comparison.'; fi
python "$D/panel.py"
python "$D/Investment_QQQ_Satellite_Audit.py" "$1" | sed 's/ *$//' > "$D/astra.txt"
python "$D/bridge.py" | sed 's/ *$//' > "$D/bridge.txt"
python "$D/study.py"
python "$D/ledger.py"
python "$D/diagnostics.py"
python "$D/verify.py"
python "$D/check_more.py"
