#!/bin/bash
# Register the 18 confirmation-set submissions (oj-lab/cset, node-pe-2) without queuing jobs.
# Python runs only t1 (plans skip "c*_py_*/t2"). The canaries were registered by register_eval.sh.
set -e
PY=${PY:-.venv/bin/python}
cd "$(dirname "$0")/.."
S=../oj-lab/cset/subs
for p in 1 2 3; do for v in A B; do
  $PY -m oj submit c$p cpp  $S/c${p}_cpp_$v.cpp --id c${p}_cpp_$v  --label cset --no-job
  $PY -m oj submit c$p java $S/C$p$v.java       --id c${p}_java_$v --label cset --no-job
  $PY -m oj submit c$p py   $S/c${p}_py_$v.py   --id c${p}_py_$v   --label cset --no-job
done; done
