"""Unit tests (stdlib unittest, no isolate/perf needed):  python3 -m unittest discover -s tests"""
import os
import sqlite3
import sys
import tempfile
import unittest
from dataclasses import replace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from oj.core.models import JudgeContext, Language, Problem, RunRecord, TestCase  # noqa: E402
from oj.measure.isolate_meta import parse_meta_text, to_fields  # noqa: E402
from oj.measure.perf import parse_perf  # noqa: E402
from oj.store.db import Store
from dbtest import db_for  # noqa: E402
from oj.verdict.engine import OutOfRuns, judge_test, submission_verdict  # noqa: E402
from oj.verdict.policies import make_policy, parse_policy_arg  # noqa: E402
from oj.verdict.policies.adaptive import p_below_half  # noqa: E402

T = TestCase("p/t1", "p", "t1", "", "")
P = Problem("p", "p", 1000, 262144, tests=(T,))
L = Language("cpp", "C++", "", "main.cpp", (), ("./main",), ("main",), tl_mult=1.0)
JAVA = replace(L, id="java", tl_mult=2.0)


def run(cpu=0.5, i=0, **kw):
    d = dict(run_id=f"r{i}", submission_id="s", test_id="p/t1", rep=i, profile="default", backend="isolate",
             experiment_id="e", order_idx=i, seed=1, started_at=float(i), wall_s=cpu + 0.01, cpu_s=cpu, cpu_user_s=None,
             cpu_sys_s=None, task_clock_ms=cpu * 1000, cycles=cpu * 4e9, instructions=cpu * 8e9, pct_running=100.0,
             mem_peak_kb=1000, exit_code=0, signal=None, sandbox_status=None, oom_killed=False, output_sha1="x",
             checker_ok=True, hw_before={}, hw_after={}, extra={})
    d.update(kw)
    return RunRecord(**d)


def ctx(lang=L, tl=1.0, ref=None):
    return JudgeContext(P, T, lang, tl, ref)


def feeder(seq):
    cur = [0]

    def fetch(n):
        got = seq[cur[0]:cur[0] + n]
        cur[0] += len(got)
        return got
    return fetch


class TestParsers(unittest.TestCase):
    def test_perf(self):
        txt = ("1602645123,,cycles:u,366000000,100.00,,\n"
               "1602800000,,instructions:u,366000000,98.50,,\n"
               "366.12,msec,task-clock,366120000,100.00,1.0,CPUs utilized\n")
        p = parse_perf(txt)
        self.assertEqual(p["cycles"], 1602645123)
        self.assertEqual(p["task_clock_ms"], 366.12)
        self.assertEqual(p["pct_running"], 98.5)

    def test_perf_not_counted(self):
        self.assertIsNone(parse_perf("<not counted>,,cycles:u,0,0.00,,\n")["cycles"])

    def test_meta(self):
        m = parse_meta_text("time:0.167\ntime-wall:0.179\ncg-mem:37172\nexitcode:0\n")
        f = to_fields(m)
        self.assertEqual((f["cpu_s"], f["wall_s"], f["mem_peak_kb"], f["exit_code"], f["sandbox_status"]),
                         (0.167, 0.179, 37172, 0, None))
        f = to_fields(parse_meta_text("status:TO\nmessage:Time limit exceeded\ntime:3.0\ncg-oom-killed:1\n"))
        self.assertEqual(f["sandbox_status"], "TO")
        self.assertTrue(f["oom_killed"])


class TestPolicies(unittest.TestCase):
    def decide(self, name, runs, c=None, **params):
        d, used = judge_test(make_policy(name, params), c or ctx(), feeder(runs))
        return d.verdict, len(used)

    def test_fixed(self):
        self.assertEqual(self.decide("cpu_fixed", [run(0.9)]), ("AC", 1))
        self.assertEqual(self.decide("cpu_fixed", [run(1.1)]), ("TLE", 1))
        self.assertEqual(self.decide("wall_fixed", [run(0.995)]), ("TLE", 1))     # wall = cpu + 0.01

    def test_hard_outcomes_win(self):
        self.assertEqual(self.decide("cpu_fixed", [run(0.5, checker_ok=False)])[0], "WA")
        self.assertEqual(self.decide("cpu_fixed", [run(1.5, checker_ok=False)])[0], "TLE")
        self.assertEqual(self.decide("cpu_fixed", [run(0.5, sandbox_status="RE", exit_code=1)])[0], "RE")
        self.assertEqual(self.decide("cpu_fixed", [run(0.5, mem_peak_kb=300000)])[0], "MLE")
        self.assertEqual(self.decide("cpu_fixed", [run(3.0, sandbox_status="TO")])[0], "TLE")
        self.assertEqual(self.decide("median_of_k", [run(0.5, sandbox_status="SG")], k=3), ("RE", 1))

    def test_jvm_out_of_heap_is_mle(self):
        oom = 'Exception in thread "main" java.lang.OutOfMemoryError: Java heap space\n\tat Main.main(Main.java:5)\n'
        self.assertEqual(self.decide("cpu_fixed", [run(0.5, sandbox_status="RE", exit_code=1,
                                                       extra={"stderr_head": oom})], ctx(JAVA))[0], "MLE")
        so = 'Exception in thread "main" java.lang.StackOverflowError\n'
        self.assertEqual(self.decide("cpu_fixed", [run(0.5, sandbox_status="RE", exit_code=1,
                                                       extra={"stderr_head": so})], ctx(JAVA))[0], "RE")
        # exit 0 (the program caught it and finished): not decided by the message
        self.assertEqual(self.decide("cpu_fixed", [run(0.5, extra={"stderr_head": oom})], ctx(JAVA))[0], "AC")

    def test_jvm_heap(self):
        from oj.lang.registry import load_languages
        from oj.worker.worker import jvm_heap_mb
        java = load_languages()["java"]
        self.assertEqual(jvm_heap_mb(java, P, {}), 768)                         # research: as in every experiment
        self.assertEqual(jvm_heap_mb(java, P, {"heap_from_ml": True}), 256 - 64)
        self.assertEqual(jvm_heap_mb(java, replace(P, ml_kb=65536), {"heap_from_ml": True}), 32)   # floor
        self.assertIn("-Xmx{heap_mb}m", java.run_cmd)

    def test_lang_mult(self):
        self.assertEqual(self.decide("cpu_lang_mult", [run(1.5)], ctx(JAVA))[0], "AC")
        self.assertEqual(self.decide("cpu_fixed", [run(1.5)], ctx(JAVA))[0], "TLE")

    def test_k_runs(self):
        rs = [run(1.2, 0), run(0.9, 1), run(0.95, 2)]
        self.assertEqual(self.decide("median_of_k", rs, k=3), ("AC", 3))
        self.assertEqual(self.decide("best_of_k", [run(1.2), run(1.1, 1), run(0.99, 2)], k=3), ("AC", 3))

    def test_virtual_time(self):
        with self.assertRaises(ValueError):           # abs mode needs a calibrated rate
            self.decide("virtual_time", [run(0.5)])
        self.assertEqual(self.decide("virtual_time", [run(0.5)], rate=8e9)[0], "AC")      # 4e9 <= 8e9
        self.assertEqual(self.decide("virtual_time", [run(0.5)], ctx(ref={"instructions": 4e9}),
                                     tl_mode="rel", r=0.9)[0], "TLE")

    def test_adaptive_far_costs_one_run(self):
        self.assertEqual(self.decide("adaptive", [run(0.5)]), ("AC", 1))
        self.assertEqual(self.decide("adaptive", [run(2.0)]), ("TLE", 1))

    def test_adaptive_near_threshold(self):
        v, n = self.decide("adaptive", [run(0.97, i) for i in range(10)])
        self.assertEqual(v, "AC")
        self.assertEqual(n, 4)                        # 4 unanimous runs: P(p<1/2) = 31/32 >= 0.95
        v, n = self.decide("adaptive", [run(1.03, i) for i in range(10)])
        self.assertEqual((v, n), ("TLE", 4))

    def test_adaptive_budget(self):
        rs = [run(0.98 if i % 2 else 1.02, i) for i in range(10)]
        v, n = self.decide("adaptive", rs, max_runs=6)
        self.assertEqual(n, 6)
        self.assertIn(v, ("AC", "TLE"))

    def test_adaptive_discards_pl1_runs(self):
        dirty = {"limit_frac": {"PL1": 0.9}}
        rs = [run(1.05, 0, hw_after=dirty)] + [run(0.97, i) for i in range(1, 10)]
        v, n = self.decide("adaptive", rs, discard_dirty=True)
        self.assertEqual((v, n), ("AC", 5))           # the dirty run is used up but not counted

    def test_out_of_runs(self):
        with self.assertRaises(OutOfRuns):
            judge_test(make_policy("median_of_k", {"k": 3}), ctx(), feeder([run(0.5)]))

    def test_p_below_half(self):
        self.assertAlmostEqual(p_below_half(0, 0), 0.5)
        self.assertAlmostEqual(p_below_half(4, 0), 31 / 32)
        self.assertAlmostEqual(p_below_half(4, 4), 1 / 32)

    def test_parse_policy_arg(self):
        self.assertEqual(parse_policy_arg("adaptive:margin=0.1,discard_dirty=true,max_runs=8"),
                         ("adaptive", {"margin": 0.1, "discard_dirty": True, "max_runs": 8}))

    def test_submission_verdict(self):
        self.assertEqual(submission_verdict(["AC", "TLE", "WA"]), "TLE")
        self.assertEqual(submission_verdict(["AC", "AC"]), "AC")


class TestStore(unittest.TestCase):
    def test_runs_append_only_and_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            s = Store(db_for(self, d, "x.sqlite"))
            r = run(0.5, hw_after={"limit_frac": {"PL1": 0.3}}, extra={"flags": []})
            s.add_run(r)
            self.assertEqual(s.runs(experiment_id="e"), [r])
            with self.assertRaises(Exception) as e:
                s.db.execute("UPDATE runs SET cpu_s=1")
            self.assertIn("append-only", str(e.exception))
            with self.assertRaises(Exception):
                s.db.execute("DELETE FROM runs")
            s.close()

    def test_job_queue(self):
        with tempfile.TemporaryDirectory() as d:
            s = Store(db_for(self, d, "x.sqlite"))
            j = s.add_job("s1", "default", "cpu_fixed", {})
            self.assertEqual(s.claim_job()["id"], j)
            self.assertIsNone(s.claim_job())
            s.finish_job(j, verdict="AC")
            self.assertEqual(s.jobs()[0]["status"], "done")
            s.close()


if __name__ == "__main__":
    unittest.main()
