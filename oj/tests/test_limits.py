"""Per-language time limits, node id per run, deterministic runtime settings, what-if scoreboard. No isolate."""
import os
import sqlite3
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from oj.config import profile as load_profile  # noqa: E402
from oj.contest import service as cs  # noqa: E402
from oj.core.limits import choose_limit, resolve  # noqa: E402
from oj.core.models import Problem, TestCase  # noqa: E402
from oj.lang.registry import load_languages  # noqa: E402
from oj.sandbox.isolate import BOX_ENV  # noqa: E402
from oj.store.db import Store  # noqa: E402
from dbtest import PG, db_for  # noqa: E402
from test_core import run  # noqa: E402

LANGS = load_languages()


class ChooseLimit(unittest.TestCase):
    def test_pass_only_is_slowest_times_mult(self):
        r = choose_limit([0.30, 0.42], mult=2.0)
        self.assertEqual((r["tl_ms"], r["method"]), (840, "pass_x_mult"))

    def test_capped_by_tle_reference(self):
        r = choose_limit([0.40], [1.00], mult=3.0, margin=0.1)       # 1.2 s wanted, TLE ref at 1.0 s
        self.assertEqual(r["method"], "capped_by_tle")
        self.assertEqual(r["tl_ms"], 910)                             # 1.0 / 1.1 rounded up to 10 ms
        self.assertTrue(r["separable"])

    def test_tle_far_away_keeps_mult(self):
        r = choose_limit([0.40], [5.0], mult=2.0)
        self.assertEqual((r["tl_ms"], r["method"]), (800, "pass_x_mult"))

    def test_inseparable_keeps_passing_solutions(self):
        r = choose_limit([0.50], [0.52], margin=0.1)
        self.assertEqual(r["method"], "inseparable")
        self.assertFalse(r["separable"])
        self.assertGreaterEqual(r["tl_ms"], 550)                      # the passing reference still passes
        self.assertIn("passing", r["warning"])

    def test_needs_a_passing_reference(self):
        with self.assertRaises(ValueError):
            choose_limit([], [1.0])


class Resolve(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.s = Store(db_for(self, self.dir.name))
        self.p = Problem("pa", "pa", 1000, 262144, lang_tl_ms=(("py", 4000),))

    def tearDown(self):
        self.s.db.close()
        self.dir.cleanup()

    def test_precedence(self):
        contest, research = load_profile("contest"), load_profile("default")
        java, py, cpp = LANGS["java"], LANGS["py"], LANGS["cpp"]
        self.assertEqual(resolve(self.s, self.p, java, research)[::2], (1000, "problem"))     # as before
        ms, lang, src = resolve(self.s, self.p, java, contest)
        self.assertEqual((ms, src, lang.tl_mult), (2000, "lang_mult", 1.0))                    # no double multiply
        self.assertEqual(resolve(self.s, self.p, py, contest)[::2], (4000, "problem.yaml"))
        self.s.set_lang_limit("pa", "java", 1700, "pass_x_mult", 0.1, {"refs": {}})
        self.assertEqual(resolve(self.s, self.p, java, research)[::2], (1700, "lang_limits"))
        self.assertEqual(resolve(self.s, self.p, cpp, contest)[::2], (1000, "lang_mult"))
        self.assertEqual([r["language_id"] for r in self.s.lang_limits("pa")], ["java"])

    def test_node_id_roundtrip(self):
        self.s.add_run(run(0.5, 1, node_id="host:box1"))
        self.s.add_run(run(0.5, 2))
        self.assertEqual([r.node_id for r in self.s.runs(experiment_id="e")], ["host:box1", None])


class Runtime(unittest.TestCase):
    def test_python_hash_seed_fixed_in_box(self):
        self.assertEqual(BOX_ENV.get("PYTHONHASHSEED"), "0")

    def test_java_heap_fixed_and_serial_gc(self):
        cmd = LANGS["java"].run_cmd
        xms = next(a for a in cmd if a.startswith("-Xms"))
        xmx = next(a for a in cmd if a.startswith("-Xmx"))
        self.assertEqual(xms[4:], xmx[4:])
        self.assertIn("-XX:+UseSerialGC", cmd)


@unittest.skipIf(PG, "SQLite migration")
class Migration(unittest.TestCase):
    def test_old_runs_table_gets_node_id(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "old.sqlite")
            from oj.store.db import SCHEMA
            old = SCHEMA.replace("hw_before_json TEXT, hw_after_json TEXT, extra_json TEXT,\n    node_id TEXT",
                                 "hw_before_json TEXT, hw_after_json TEXT, extra_json TEXT")
            self.assertNotEqual(old, SCHEMA)
            db = sqlite3.connect(p)
            db.executescript(old)
            db.commit()
            db.close()
            s = Store(p)
            cols = {r["name"] for r in s.db.execute("PRAGMA table_info(runs)")}
            s.db.close()
            self.assertIn("node_id", cols)


class WhatIf(unittest.TestCase):
    T0 = 1_000_000.0

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.s = Store(db_for(self, self.dir.name))
        self._data, cs.DATA = cs.DATA, Path(self.dir.name)
        self.prob = Problem("pa", "pa", 1000, 262144, tests=(TestCase("pa/t1", "pa", "t1", "", ""),
                                                             TestCase("pa/t2", "pa", "t2", "", "")))
        self.s.upsert_problem(self.prob)
        self.an = cs.create_user(self.s, "an", "password1")
        self.binh = cs.create_user(self.s, "binh", "password2")
        cs.create_contest(self.s, "c", "C", self.T0, 3600, {"A": "pa"}, submit_interval_s=0)
        for u in (self.an, self.binh):
            cs.register(self.s, "c", u)

    def tearDown(self):
        cs.DATA = self._data
        self.s.db.close()
        self.dir.cleanup()

    def judged(self, user, t, runs_by_test, verdict):
        """A submission judged by cpu_fixed: runs_by_test = {test: [cpu, ...]} in recorded order."""
        sid = cs.submit(self.s, "c", user, "A", "cpp", f"int main(){{}} // {user} {t}", now=self.T0 + t)["submission_id"]
        j = self.s.db.execute("SELECT id FROM jobs WHERE submission_id=?", (sid,)).fetchone()[0]
        self.s.start_job(j, "w")
        k = 0
        for test, cpus in runs_by_test.items():
            for c in cpus:
                k += 1
                self.s.add_run(run(c, k, submission_id=sid, test_id=test, run_id=f"{sid}-{k}", started_at=t + k,
                                   extra={"tl_ms": 1000, "tl_lang_mult": 1.0}, node_id="h:box1"), job_id=j)
        self.s.finish_job(j, verdict=verdict, worker_id="w")
        return sid

    def test_policy_change_moves_ranks(self):
        # an: TLE at minute 10 (first run 1.05 s over TL, second 0.95 s), then AC at minute 30
        # (two runs per test, as if an adaptive policy had judged them; cpu_fixed looks at the first only)
        a1 = self.judged(self.an, 600, {"pa/t1": [0.5, 0.5], "pa/t2": [1.05, 0.95]}, "TLE")
        self.judged(self.an, 1800, {"pa/t1": [0.5, 0.5], "pa/t2": [0.6, 0.6]}, "AC")
        # binh: AC at minute 20
        self.judged(self.binh, 1200, {"pa/t1": [0.4, 0.4], "pa/t2": [0.5, 0.5]}, "AC")
        load = lambda pid: self.prob
        same = cs.whatif(self.s, "c", "cpu_fixed", load=load)
        self.assertEqual(same["changed"], [])                          # replaying the live policy changes nothing
        actual = {r.name: r.rank for r in same["actual"]}
        self.assertEqual(actual["binh"], 1)                            # an: 30 min + 20 penalty > binh 20 min
        r = cs.whatif(self.s, "c", "best_of_k", {"k": 2}, load=load)
        self.assertEqual([(c["submission_id"], c["actual"], c["whatif"]) for c in r["changed"]], [(a1, "TLE", "AC")])
        ranks = {x.name: (x.rank, x.penalty_min) for x in r["rows"]}
        self.assertEqual(ranks["an"], (1, 10))                         # solved at minute 10, no penalty
        self.assertEqual(r["undecided"], 0)
        m = cs.whatif(self.s, "c", "median_of_k", {"k": 3}, load=load)   # wants 3 runs, 2 were recorded
        self.assertEqual(m["undecided"], 3)
        self.assertEqual({c["whatif"] for c in m["changed"]}, {"PENDING"})

    def test_retl_uses_current_limits(self):
        self.judged(self.an, 600, {"pa/t1": [0.5], "pa/t2": [0.7]}, "AC")
        load = lambda pid: self.prob
        self.assertEqual(cs.whatif(self.s, "c", "cpu_fixed", load=load, retl=True)["changed"], [])
        self.s.set_lang_limit("pa", "cpp", 600, "pass_x_mult")
        self.assertEqual(cs.whatif(self.s, "c", "cpu_fixed", load=load)["changed"], [])    # recorded TL: 1000 ms
        r = cs.whatif(self.s, "c", "cpu_fixed", load=load, retl=True)
        self.assertEqual([c["whatif"] for c in r["changed"]], ["TLE"])                 # 0.7 s > 600 ms

    def test_untested_test_is_undecided(self):
        # stop_on_fail: t1 TLE, t2 never ran; a laxer policy passes t1 but cannot know t2
        self.judged(self.an, 600, {"pa/t1": [1.2, 0.9]}, "TLE")
        r = cs.whatif(self.s, "c", "best_of_k", {"k": 2}, load=lambda pid: self.prob)
        self.assertEqual((r["changed"][0]["whatif"], r["undecided"]), ("PENDING", 1))


if __name__ == "__main__":
    unittest.main()
