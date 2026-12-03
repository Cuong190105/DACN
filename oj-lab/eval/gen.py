#!/usr/bin/env python3
"""Evaluation tests (fixed seeds). e1/e2 inputs are parameters (data generated inside the program by a shared LCG);
e3 inputs are N random integers. Expected outputs come from the C++ A variant; `judge --check` cross-checks all."""
import random, subprocess, os
os.chdir(os.path.dirname(os.path.abspath(__file__)))
TESTS = {"e1_t1": "3000 101", "e1_t2": "10000 102",
         "e2_t1": "300000 1500000 201", "e2_t2": "2000000 8000000 202",
         "e3_t1": 200_000, "e3_t2": 1_000_000}
for name, spec in TESTS.items():
    path = f"tests/{name}.in"
    with open(path, "w") as f:
        if isinstance(spec, int):
            rng = random.Random(name); f.write(f"{spec}\n" + "\n".join(str(rng.randrange(10**9)) for _ in range(spec)) + "\n")
        else: f.write(spec + "\n")
    with open(path) as fi, open(f"tests/{name}.out", "w") as fo:
        subprocess.run([f"bin/{name[:2]}_cpp_A"], stdin=fi, stdout=fo, check=True)
    print(name, open(f"tests/{name}.out").read().strip()[:60])
