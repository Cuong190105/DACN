#!/bin/bash
# Register the 18 second confirmation-set submissions (oj-lab/dset, node-pe-3) without queuing jobs.
# Python runs only t1 (plans skip "d*_py_*/t2"). The canaries were registered by register_eval.sh.
set -e
PY=${PY:-.venv/bin/python}
cd "$(dirname "$0")/.."
S=../oj-lab/dset/subs
for p in 1 2 3; do for v in A B; do
  $PY -m oj submit d$p cpp  $S/d${p}_cpp_$v.cpp --id d${p}_cpp_$v  --label dset --no-job
  $PY -m oj submit d$p java $S/D$p$v.java       --id d${p}_java_$v --label dset --no-job
  $PY -m oj submit d$p py   $S/d${p}_py_$v.py   --id d${p}_py_$v   --label dset --no-job
done; done
