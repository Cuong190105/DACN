#!/usr/bin/env python3
"""Stress set for node-stress-1 (oj_context.md 15.14). Inputs are parameters; data is generated inside each program.
Expected outputs are each program's own output (one variant only; programs were checked against Python brute force
on small inputs). Iteration counts chosen from one run on CPU 2 (0.3-1.2 s with turbo as set), sizes fixed by design."""
import os
import subprocess
os.chdir(os.path.dirname(os.path.abspath(__file__)))
TESTS = {"s1_t1": "80 12 300000000 101",        "s1_t2": "1500 12 200000000 102",
         "s2_t1": "10000 5000000 201",          "s2_t2": "60000 3000000 202",
         "s3_t1": "400000 60000000 301",        "s3_t2": "4000000 20000000 302",
         "s4_t1": "400000 100000 1000 401",     "s4_t2": "4000000 12000 1000 402",
         "s5_t1": "400000 5000000 501",         "s5_t2": "4000000 2000000 502",
         "xc_t1": "16384 500000000 601",        "xc_t2": "40960 500000000 602",
         "xc_t3": "524288 160000000 603",       "xc_t4": "1638400 80000000 604",
         "xc_t5": "6291456 40000000 605",       "xc_t6": "67108864 4000000 606",
         # amendment (15.14, before data): hold-out sizes (same code as xc) and branch microbenchmark, not in r_min
         "xh_t1": "24576 500000000 801",        "xh_t2": "1048576 160000000 802",
         "xh_t3": "1992292 80000000 803",
         "xb_t1": "1 300000000 701",            "xb_t2": "2 10000000 702"}
for name, spec in TESTS.items():
    with open(f"tests/{name}.in", "w") as f:
        f.write(spec + "\n")
    with open(f"tests/{name}.in") as fi, open(f"tests/{name}.out", "w") as fo:
        subprocess.run(["taskset", "-c", "2", f"bin/{name[:2]}_cpp_A"], stdin=fi, stdout=fo, check=True)
    print(name, open(f"tests/{name}.out").read().strip())
