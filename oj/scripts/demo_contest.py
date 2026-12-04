"""Demo contest (oj_architecture.md §15): an ICPC contest with three teams submitting C++/Java/Python, some
submissions close to the time limit, judged for real, then the same contest replayed under other rules.

    OJ_DB=~/oj-demo.sqlite .venv/bin/python scripts/demo_contest.py setup     # users, contest, submissions
    OJ_DB=~/oj-demo.sqlite .venv/bin/python -m oj worker --once --no-canary   # judge (isolate, box 1 / CPU 2)
    OJ_DB=~/oj-demo.sqlite .venv/bin/python scripts/demo_contest.py show      # scoreboard + what-if scenarios
    OJ_DB=~/oj-demo.sqlite .venv/bin/python -m oj web                          # http://127.0.0.1:8000/c/demo

Put the database on a Linux filesystem (not the ntfs3 shared partition). Sources: oj-lab/pilot/subs.
The contest started 2 h ago and lasts 5 h, so the submission minutes below are real contest times.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from oj.config import DB_PATH  # noqa: E402
from oj.contest import scoreboard as sb, service as cs  # noqa: E402
from oj.core.problems import load_problems  # noqa: E402
from oj.lang.registry import load_languages  # noqa: E402
from oj.store.db import Store  # noqa: E402

SUBS = ROOT.parent / "oj-lab" / "pilot" / "subs"
CID = "demo"
TEAMS = {"an": "Đội An", "binh": "Đội Bình", "chi": "Đội Chi"}
# (team, minute, label, language, file). Close to the limit: p1_cpp_B (~0.97 s vs TL 1 s),
# p2_py_B and p3_py_B (~2 s on t2: under the Python limit 3 x 2 s, but far above a limit set from references).
PLAN = [
    ("an", 12, "A", "cpp", "p1_cpp_A.cpp"),
    ("chi", 15, "A", "java", "P1A.java"),
    ("binh", 20, "A", "cpp", "p1_cpp_B.cpp"),
    ("an", 35, "B", "java", "P2A.java"),
    ("binh", 38, "B", "cpp", "p2_cpp_A.cpp"),
    ("chi", 40, "C", "cpp", "p3_cpp_A.cpp"),
    ("binh", 55, "A", "py", "p1_py_A.py"),
    ("chi", 70, "B", "py", "p2_py_B.py"),
    ("an", 80, "C", "py", "p3_py_B.py"),
]


def setup():
    s = Store(DB_PATH)
    for p in load_problems().values():
        s.upsert_problem(p)
    for lang in load_languages().values():
        s.upsert_language(lang)
    if s.db.execute("SELECT 1 FROM contests WHERE id=?", (CID,)).fetchone():
        sys.exit(f"contest {CID!r} already exists in {DB_PATH}: use a fresh OJ_DB")
    start = time.time() - 2 * 3600
    cs.create_contest(s, CID, "Contest demo (ICPC)", start, 5 * 3600, {"A": "p1", "B": "p2", "C": "p3"},
                      freeze_s=3600, submit_interval_s=0)
    users = {}
    for name, display in TEAMS.items():
        users[name] = cs.create_user(s, name, f"{name}-demo-pass", display_name=display)
        cs.register(s, CID, users[name])
    cs.create_user(s, "admin", "admin-demo-pass", "admin")
    for team, minute, label, lang, f in PLAN:
        r = cs.submit(s, CID, users[team], label, lang, (SUBS / f).read_text(), now=start + minute * 60)
        print(f"{minute:3d}' {team:5s} {label} {lang:4s} {f:14s} -> {r['submission_id']}")
    s.close()
    print(f"\n{len(PLAN)} submissions queued in {DB_PATH}. Judge them:\n"
          f"  OJ_DB={DB_PATH} .venv/bin/python -m oj worker --once --no-canary")


def oj(*args):
    print(f"\n$ oj {' '.join(args)}", flush=True)
    subprocess.run([sys.executable, "-m", "oj", *args], cwd=ROOT, check=False)


def show():
    s = Store(DB_PATH)
    left = s.db.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0]
    s.close()
    if left:
        print(f"note: {left} job(s) not judged yet")
    print("=== 1. Live scoreboard (public view; frozen during the last hour) ===")
    oj("contest", "scoreboard", CID)
    print("\n=== 2. Results revealed (admin view) ===")
    oj("contest", "scoreboard", CID, "--admin")
    print("\n=== 3. Limits each (problem, language) was judged with ===")
    oj("limits", "show")
    print("\n=== 4. What if wall time had been used instead of CPU time? ===")
    oj("contest", "whatif", CID, "wall_fixed")
    print("\n=== 5. What if every language had the C++ limit (the contest rule before per-language limits)? ===")
    print("(sets lang_limits in this demo database, replays, then removes them again)")
    st = Store(DB_PATH)
    probs = load_problems()
    for pid, p in probs.items():
        for lang in ("java", "py"):
            st.set_lang_limit(pid, lang, p.tl_ms, "demo: C++ limit for every language")
    oj("contest", "whatif", CID, "cpu_fixed", "--retl")
    with st.db:
        st.db.execute("DELETE FROM lang_limits WHERE method LIKE 'demo:%'")
    st.close()
    print("\n=== 6. What if every test needed 3 runs (median)? Live judging made 1: undecided ===")
    oj("contest", "whatif", CID, "median_of_k:k=3")


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)
    if len(sys.argv) != 2 or sys.argv[1] not in ("setup", "show"):
        sys.exit(__doc__)
    {"setup": setup, "show": show}[sys.argv[1]]()
