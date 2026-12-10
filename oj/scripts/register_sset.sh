#!/bin/bash
# Register the stress set (oj-lab/sset, node-stress-1, oj_context.md 15.14) without queuing jobs: s1-s5 and the
# dependent-load chain xc, the hold-out chain xh and the branch benchmark xb (amendment), C++ only. The canaries were registered by register_eval.sh.
set -e
PY=${PY:-.venv/bin/python}
cd "$(dirname "$0")/.."
S=../oj-lab/sset/subs
for p in s1 s2 s3 s4 s5 xc xh xb; do
  $PY -m oj submit $p cpp $S/${p}_cpp_A.cpp --id ${p}_cpp_A --label sset --no-job
done
