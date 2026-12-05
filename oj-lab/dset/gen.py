#!/usr/bin/env python3
"""Second confirmation set for the node experiment (node-pe-3, oj_context.md 15.12): programs that chose nothing.
Inputs are parameters (data generated inside each program by a 64-bit LCG). Expected outputs come from the C++ A
variant (bin/, build.sh first); the other variants were checked to print the same.
d1 union-find components (A arrays, B hash maps), d2 distinct length-20 substrings (A 2-bit codes + sort, B set of
strings), d3 0/1 knapsack (A one row, B full table). Python runs only t1 (plan skip "d*_py_*/t2")."""
import os
import subprocess
os.chdir(os.path.dirname(os.path.abspath(__file__)))
TESTS = {"d1_t1": "400000 800000 502", "d1_t2": "1500000 3000000 501",
         "d2_t1": "1000000 20 602", "d2_t2": "3000000 20 601",
         "d3_t1": "200 50000 702", "d3_t2": "500 200000 701"}
for name, spec in TESTS.items():
    with open(f"tests/{name}.in", "w") as f:
        f.write(spec + "\n")
    with open(f"tests/{name}.in") as fi, open(f"tests/{name}.out", "w") as fo:
        subprocess.run([f"bin/{name[:2]}_cpp_A"], stdin=fi, stdout=fo, check=True)
    print(name, open(f"tests/{name}.out").read().strip())
