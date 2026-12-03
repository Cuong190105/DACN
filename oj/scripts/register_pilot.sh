#!/bin/bash
# Register the 18 pilot submissions (ids as in oj-lab/pilot/pilot.json) without queuing jobs.
set -e
cd "$(dirname "$0")/.."
S=../oj-lab/pilot/subs
for p in 1 2 3; do for v in A B; do
  python3 -m oj submit p$p cpp  $S/p${p}_cpp_$v.cpp --id p${p}_cpp_$v  --label pilot --no-job
  python3 -m oj submit p$p java $S/P$p$v.java       --id p${p}_java_$v --label pilot --no-job
  python3 -m oj submit p$p py   $S/p${p}_py_$v.py   --id p${p}_py_$v   --label pilot --no-job
done; done
