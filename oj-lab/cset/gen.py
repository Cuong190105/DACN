#!/usr/bin/env python3
"""Confirmation set for the node experiment (node-pe-2, oj_context.md 15.11): programs not used to choose anything.
Inputs are parameters (data generated inside each program by a 64-bit LCG). Expected outputs come from the C++ A
variant (bin/, build.sh first); the other variants were checked to print the same.
c1 primes <= N (sieve: A odd-only bytes, B full int/list), c2 most frequent of N values (A sort, B hash map),
c3 matrix product mod 2^32 (A i-k-j, B i-j-k). Python runs only t1 (plan skip "c*_py_*/t2")."""
import os
import subprocess
os.chdir(os.path.dirname(os.path.abspath(__file__)))
TESTS = {"c1_t1": "40000000", "c1_t2": "100000000",
         "c2_t1": "2000000 500000 302", "c2_t2": "10000000 1000000 301",
         "c3_t1": "200 402", "c3_t2": "1000 401"}
for name, spec in TESTS.items():
    with open(f"tests/{name}.in", "w") as f:
        f.write(spec + "\n")
    with open(f"tests/{name}.in") as fi, open(f"tests/{name}.out", "w") as fo:
        subprocess.run([f"bin/{name[:2]}_cpp_A"], stdin=fi, stdout=fo, check=True)
    print(name, open(f"tests/{name}.out").read().strip())
