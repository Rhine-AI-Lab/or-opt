#!/bin/bash
# Rebuild every number, table and figure of the report from the saved results. Needs no solver and no cluster.
#   cd report && bash scripts/make_all.sh
set -euo pipefail
PY=../.venv/bin/python
for name in main_tables run_checks by_group control combinations explain wrong_results choices_check retest_effect lost_defaults; do
    echo "$name -> data/$name.txt"
    $PY scripts/$name.py > data/$name.txt
done
$PY scripts/make_tables.py  # fills the tables and the figure in main.tex
