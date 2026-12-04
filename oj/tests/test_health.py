"""#5: canary health, TL scale, pl1_rerun, borderline/suspect rejudging. Unit part needs no isolate."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from oj.contest import service as cs  # noqa: E402
from oj.core.models import Problem, TestCase  # noqa: E402
from oj.store.db import Store
from dbtest import db_for  # noqa: E402
from oj.verdict.engine import judge_test  # noqa: E402
from oj.verdict.policies import make_policy  # noqa: E402
from oj.worker import health as hl  # noqa: E402
from test_core import ctx, feeder, run  # noqa: E402


def cal(c, m, rm=0.005):
    return {"compute": {"median_s": c, "rmad": rm}, "memory": {"median_s": m, "rmad": rm}}


class Scale(unittest.TestCase):
    def test_scale(self):
        self.assertEqual(hl.tl_scale(cal(.2, .5), {})[0], 1.0)                   # no reference
        s, info = hl.tl_scale(cal(.24, .6), cal(.2, .5))
        self.assertAlmostEqual(s, 1.2)
        self.assertFalse(info["uneven"])
        s, info = hl.tl_scale(cal(.2, .7), cal(.2, .5))                           # memory much slower only
        self.assertTrue(info["uneven"])
        self.assertEqual(hl.tl_scale(cal(.6, 1.5), cal(.2, .5))[0], hl.SCALE_MAX)  # clamped
        self.assertTrue(hl.tl_scale(cal(.6, 1.5), cal(.2, .5))[1]["clamped"])


class FakeHealth(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.s = Store(db_for(self, self.dir.name))
        self.seq = []

    def tearDown(self):
        self.s.db.close()
        self.dir.cleanup()

    def h(self, base, tol=0.05):
        return hl.Health(self.s, lambda name: (self.seq.pop(0) if self.seq else base[name]["median_s"], {}),
                         "host:box1", "w", base, tol, log=lambda *a: None)

    def test_one_slow_run_is_noise_two_is_a_state(self):
        h = self.h(cal(.2, .5))
        self.assertTrue(h.check()[0])
        self.seq = [.25]                       # compute slow once, the confirmation is fine
        self.assertTrue(h.check()[0])
        self.seq = [.25, .25]                  # slow twice in a row
        ok, ratios = h.check()
        self.assertFalse(ok)
        self.assertAlmostEqual(ratios["compute"], 1.25)
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM canary_runs WHERE ok=0").fetchone()[0], 3)

    def test_band_widens_with_noisy_baseline(self):
        h = self.h(cal(.2, .5, rm=0.03))       # noisy machine: band 15%, not 5%
        self.seq = [.226, .226]
        self.assertTrue(h.check()[0])

    def test_no_baseline_disables(self):
        h = self.h({})
        self.assertFalse(h.enabled)
        self.assertTrue(h.check()[0])

    def test_mark_suspect_since_last_good_check(self):
        old = self.s.add_job("s_old", "contest", "cpu_fixed", {})
        new = self.s.add_job("s_new", "contest", "cpu_fixed", {})
        for j, t in ((old, 100.0), (new, 300.0)):
            self.s.db.execute("UPDATE jobs SET status='done', worker_id='w', finished_at=? WHERE id=?", (t, j))
        self.s.db.commit()
        h = self.h(cal(.2, .5))
        self.assertEqual(h.mark_suspect(200.0), 1)
        self.assertEqual([r["id"] for r in self.s.db.execute("SELECT id FROM jobs WHERE suspect=1")], [new])


def pl1run(cpu, i, pl1=None):
    return run(cpu, i, hw_after={} if pl1 is None else {"limit_frac": {"PL1": pl1}})


class Pl1Policy(unittest.TestCase):
    def test_rerun_only_for_tle_under_pl1(self):
        p = make_policy("pl1_rerun", {})
        d = p.decide([pl1run(1.1, 0, pl1=0.9)], ctx())
        self.assertEqual((d.verdict, d.detail["wait_s"]), (None, 30))
        self.assertEqual(p.decide([pl1run(1.1, 0, .9), pl1run(0.95, 1, 0.0)], ctx()).verdict, "AC")
        self.assertEqual(p.decide([pl1run(1.1, 0, .9), pl1run(1.08, 1, 0.0)], ctx()).verdict, "TLE")
        self.assertEqual(p.decide([pl1run(1.1, 0, pl1=0.1)], ctx()).verdict, "TLE")      # PL1 not the cause
        self.assertEqual(p.decide([pl1run(1.1, 0)], ctx()).verdict, "TLE")              # no MSR data: single run
        self.assertEqual(p.decide([pl1run(0.9, 0, pl1=1.0)], ctx()).verdict, "AC")

    def test_engine_sleeps_live_only(self):
        p, waited = make_policy("pl1_rerun", {"wait_s": 7}), []
        seq = [pl1run(1.1, 0, .9), pl1run(0.9, 1, 0.0)]
        d, used = judge_test(p, ctx(), feeder(seq), sleep=waited.append)
        self.assertEqual((d.verdict, len(used), waited), ("AC", 2, [7.0]))
        d, _ = judge_test(p, ctx(), feeder(seq))                                        # replay: no sleep
        self.assertEqual(d.verdict, "AC")


class Rejudging(unittest.TestCase):
    T0 = 1_000_000.0

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.s = Store(db_for(self, self.dir.name))
        self._data, cs.DATA = cs.DATA, Path(self.dir.name)
        self.s.upsert_problem(Problem("pa", "pa", 1000, 262144, tests=(TestCase("pa/t1", "pa", "t1", "", ""),)))
        self.u = cs.create_user(self.s, "an", "password1")
        cs.create_contest(self.s, "c", "C", self.T0, 3600, {"A": "pa"}, submit_interval_s=0)
        cs.register(self.s, "c", self.u)

    def tearDown(self):
        cs.DATA = self._data
        self.s.db.close()
        self.dir.cleanup()

    def judged(self, cpu, verdict, t):
        sid = cs.submit(self.s, "c", self.u, "A", "cpp", f"int main(){{}} // {t}", now=self.T0 + t)["submission_id"]
        j = self.s.db.execute("SELECT id FROM jobs WHERE submission_id=?", (sid,)).fetchone()[0]
        self.s.start_job(j, "w")
        r = run(cpu, int(t), submission_id=sid, run_id=f"run{t}")
        self.s.add_run(r, job_id=j)
        self.s.add_evaluations([{"policy": "cpu_fixed", "submission_id": sid, "test_id": "pa/t1", "job_id": j,
                                 "verdict": verdict, "runs_used": 1, "run_ids_json": f'["run{t}"]', "tl_s": 1.0}])
        self.s.finish_job(j, verdict=verdict, worker_id="w")
        return sid, j

    def test_borderline_and_adaptive_rejudge(self):
        far, _ = self.judged(0.50, "AC", 10)
        near_ac, _ = self.judged(0.97, "AC", 20)
        near_tle, _ = self.judged(1.04, "TLE", 30)
        self.judged(1.30, "TLE", 40)
        b = cs.borderline(self.s, "c", 0.05)
        self.assertEqual({x["submission_id"] for x in b}, {near_ac, near_tle})
        n = cs.rejudge(self.s, "c", borderline_margin=0.05, policy="adaptive", policy_params={"margin": 0.05})
        self.assertEqual(n, 2)
        pols = [r["policy"] for r in self.s.db.execute("SELECT policy FROM jobs WHERE status='queued'")]
        self.assertEqual(pols, ["adaptive", "adaptive"])
        self.assertNotIn(far, [r["submission_id"] for r in self.s.db.execute("SELECT submission_id FROM jobs WHERE status='queued'")])

    def test_suspect_rejudge(self):
        a, ja = self.judged(0.5, "AC", 10)
        self.judged(0.5, "AC", 20)
        self.s.db.execute("UPDATE jobs SET suspect=1 WHERE id=?", (ja,))
        self.s.db.commit()
        self.assertEqual(cs.rejudge(self.s, "c", suspect=True), 1)


def isolate_ok():
    if not shutil.which("isolate"):
        return False
    r = subprocess.run(["isolate", "--cg", "-b", "152", "--init"], capture_output=True)
    subprocess.run(["isolate", "--cg", "-b", "152", "--cleanup"], capture_output=True)
    return r.returncode == 0


@unittest.skipUnless(isolate_ok(), "isolate not usable here")
class LiveCanary(unittest.TestCase):
    """Real canaries in box 152: calibration is self-consistent, and a worker whose baseline says it should be
    much faster than it is quarantines itself instead of judging."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dir.name, "l.sqlite")
        self.s = Store(self.db)
        self.ov = {"box": 152, "cpu": None, "compile_box": 252}

    def tearDown(self):
        self.s.db.close()
        self.dir.cleanup()

    def test_calibrate_check_and_quarantine(self):
        from oj.worker.worker import Runner, compile_box_for, work
        r = Runner(self.s, "contest", self.ov)
        key = hl.worker_key(r.prof)
        cr = hl.CanaryRunner(r, compile_box_for(r.prof))
        base = hl.calibrate(self.s, cr.run, key, n=3, log=lambda *a: None)
        self.assertGreater(base["compute"]["median_s"], 0.02)
        h = hl.Health(self.s, cr.run, key, "w", hl.baseline(self.s, key), tolerance=0.25, log=lambda *a: None)
        self.assertTrue(h.check()[0], "canary should match its own fresh baseline within ±25%")
        # pretend the baseline was 2x faster: the worker must refuse to judge
        with self.s.db:
            self.s.db.execute("UPDATE worker_calibration SET median_s = median_s / 2")
        j = self.s.add_job("x", "contest", "cpu_fixed", {})
        logs = []
        work(self.s, once=True, overrides=self.ov, worker_id="wq", log=logs.append)
        self.assertEqual(self.s.db.execute("SELECT status FROM jobs WHERE id=?", (j,)).fetchone()[0], "queued")
        self.assertIn("quarantine", [r[0] for r in self.s.db.execute("SELECT kind FROM worker_events")])
        self.assertTrue(any("QUARANTINED" in l for l in logs))


if __name__ == "__main__":
    unittest.main()
