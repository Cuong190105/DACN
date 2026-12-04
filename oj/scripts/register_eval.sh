#!/bin/bash
# Register the 18 evaluation submissions (ids as in oj-lab/eval/eval.json) without queuing jobs.
# Python runs only t1 of e1/e2 (t2 needs > 10 s): plans skip "e[12]_py_*/t2".
set -e
PY=${PY:-.venv/bin/python}
cd "$(dirname "$0")/.."
S=../oj-lab/eval/subs
for p in 1 2 3; do for v in A B; do
  $PY -m oj submit e$p cpp  $S/e${p}_cpp_$v.cpp --id e${p}_cpp_$v  --label eval --no-job
  $PY -m oj submit e$p java $S/E$p$v.java       --id e${p}_java_$v --label eval --no-job
  $PY -m oj submit e$p py   $S/e${p}_py_$v.py   --id e${p}_py_$v   --label eval --no-job
done; done
# the worker canaries, for the node experiment (TL scale as the system computes it)
$PY -m oj submit canary cpp oj/worker/canary_src/compute.cpp --id canary_compute --label canary --no-job
$PY -m oj submit canary cpp oj/worker/canary_src/memory.cpp  --id canary_memory  --label canary --no-job
