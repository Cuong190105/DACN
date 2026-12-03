#!/usr/bin/env python3
"""Deterministic test generator for the pilot. Writes tests/<problem>_<test>.in and the expected .out
(computed by the C++ variant A, then cross-checked against every other submission by `judge --check`)."""
import random, subprocess, sys, os
os.chdir(os.path.dirname(os.path.abspath(__file__)))
SIZES = {  # problem -> {test: size}
    "p1": {"t1": 10_000_000, "t2": 30_000_000},
    "p2": {"t1": 1_000_000, "t2": 2_000_000},
    "p3": {"t1": 1_000_000, "t2": 2_000_000},
}
if len(sys.argv) > 1:   # override, e.g. gen.py p1:t2=40000000
    for a in sys.argv[1:]:
        k, v = a.split("="); p, t = k.split(":"); SIZES[p][t] = int(v)
for p, tests in SIZES.items():
    for t, n in tests.items():
        rng = random.Random(f"{p}-{t}-{n}")
        path = f"tests/{p}_{t}.in"
        with open(path, "w") as f:
            if p == "p1": f.write(f"{n}\n")
            elif p == "p2": f.write(f"{n}\n" + "\n".join(str(rng.randrange(10**9)) for _ in range(n)) + "\n")
            else: f.write(f"{n}\n" + "\n".join(str(rng.randrange(n // 2)) for _ in range(n)) + "\n")
        with open(path) as fi, open(f"tests/{p}_{t}.out", "w") as fo:
            subprocess.run([f"bin/{p}_cpp_A"], stdin=fi, stdout=fo, check=True)
        print(p, t, n, open(f"tests/{p}_{t}.out").read().strip())
