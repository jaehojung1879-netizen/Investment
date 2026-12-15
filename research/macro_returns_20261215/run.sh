#!/bin/sh
set -eu
export OPENBLAS_NUM_THREADS=1
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
python "$here/restore.py" "$@"
for p in study books relative checks; do python "$here/$p.py"; done
