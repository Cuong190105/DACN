"""Node types on a hybrid CPU: perf events per core type, box CPU pinning check, plan skip, routing of borderline
results to the reference node type. No isolate."""
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from oj.experiments.plan import Plan, skipped  # noqa: E402
from oj.lang.registry import Build, compile_source, load_languages  # noqa: E402
from oj.measure.perf import events, parse_perf  # noqa: E402
from oj.sandbox.isolate import box_cpus, check_box_cpu  # noqa: E402
from oj.store.db import Store  # noqa: E402
from oj.worker import worker as W  # noqa: E402
from oj.worker.health import tl_scale  # noqa: E402


class PerfEvents(unittest.TestCase):
    def test_default_unchanged(self):
        self.assertEqual(events(), "cycles:u,instructions:u,task-clock")

    def test_workload_events_per_core_type(self):
        self.assertIn("cpu_core/cycle_activity.stalls_l3_miss/u", events("core", True))
        self.assertIn("cpu_atom/mem_bound_stalls.load/u", events("atom", True))
        with self.assertRaises(ValueError):
            events("efficient")

    def test_parse_does_not_mix_ref_cycles_and_stalls_into_cycles(self):
        text = ("110881520,,cpu_atom/cycles/u,1000,99.00,,\n69126481,,cpu_atom/instructions/u,1000,99.00,,\n"
                "71554340,,cpu_atom/ref-cycles/u,1000,99.00,,\n5306790,,cpu_atom/mem_bound_stalls.load/u,1000,99.00,,\n"
                "62.53,msec,task-clock:u,62530000,100.00,,\n")
        r = parse_perf(text)
        self.assertEqual((r["cycles"], r["ref_cycles"], r["mem_stalls"]), (110881520, 71554340, 5306790))
        self.assertEqual(r["pct_running"], 99.0)


class BoxPinning(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp()
        os.write(fd, b"box_root = /x\nbox1.cpus = 2\nbox4.cpus = 12\n")
        os.close(fd)

    def tearDown(self):
        os.unlink(self.path)

    def test_box_cpus(self):
        self.assertEqual([box_cpus(b, self.path) for b in (1, 4, 9)], ["2", "12", None])

    def test_check(self):
        check_box_cpu(4, 12, self.path)
        check_box_cpu(9, None, self.path)                 # no CPU wanted: nothing to check
        with self.assertRaises(RuntimeError):
            check_box_cpu(9, 14, self.path)               # box without a cpus line would run anywhere
        with self.assertRaises(RuntimeError):
            check_box_cpu(1, 4, self.path)


class PlanSkip(unittest.TestCase):
    def test_skip_patterns(self):
        p = Plan("x", 1, ["node_p"], 1, skip=["e[12]_py_*/t2"])
        self.assertTrue(skipped(p, "e1_py_A", "t2"))
        self.assertFalse(skipped(p, "e1_py_A", "t1"))
        self.assertFalse(skipped(p, "e3_py_B", "t2"))



def _res(verdict, *ratios):
    return {"verdict": verdict, "tests": [{"test": f"t{i}", "verdict": "AC" if i < len(ratios) - 1 else verdict,
                                           "ratio": r} for i, r in enumerate(ratios)]}


class Routing(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.s = Store(os.path.join(self.dir.name, "oj.sqlite"))
        self.judged = []
        self._orig = W.judge_submission

    def tearDown(self):
        W.judge_submission = self._orig
        self.s.db.close()
        self.dir.cleanup()

    def fake(self, results):
        def judge(store, sid, *a, overrides=None, route_margin=None, **k):
            self.judged.append((sid, route_margin))
            return results[sid]
        W.judge_submission = judge

    def run_worker(self, cls, ref="P", rule="screen"):
        W.work(self.s, once=True, canary=False, node_class=cls, reference_class=ref, log=lambda *a: None,
               route_rule=rule, route_defer_s=0)

    def test_screen_rule(self):
        self.assertEqual(W.borderline_tests(_res("AC", 0.1, 0.2), None, "screen"), ["t0", "t1"])  # far AC too
        self.assertEqual(W.borderline_tests(_res("TLE", 0.2, 2.5), None, "screen"), ["t0", "t1"])
        self.assertEqual(W.borderline_tests(_res("WA", 0.9, 0.99), None, "screen"), [])  # settled here
        for v in ("RE", "MLE", "OLE"):
            self.assertEqual(W.borderline_tests(_res(v, 0.5), None, "screen"), [])
        self.assertEqual(W.borderline_tests({"verdict": "CE", "tests": []}, None, "screen"), [])
        self.assertEqual(W.borderline_tests({"verdict": "AC", "tests": []}, None, "screen"), ["AC"])
        self.assertEqual(W.route_kill_factor(None, "screen"), 0.0)

    def test_screen_node_sends_every_ac_and_tle(self):
        self.fake({"far_ac": _res("AC", 0.1, 0.3), "far_tle": _res("TLE", 0.2, 2.5), "wa": _res("WA", 0.2, 0.97),
                   "ce": {"verdict": "CE", "tests": []}})
        for sid in ("far_ac", "far_tle", "wa", "ce"):
            self.s.add_job(sid, "contest", "cpu_fixed", {})
        self.run_worker("E")
        self.assertEqual(self.judged, [("far_ac", None), ("far_tle", None), ("wa", None), ("ce", None)])
        routed = [r[0] for r in self.s.db.execute("SELECT submission_id FROM jobs WHERE node_class='P' ORDER BY id")]
        self.assertEqual(routed, ["far_ac", "far_tle"])

    def test_compile_timeout_is_not_settled_off_reference(self):
        ce_to = {"verdict": "CE", "tests": [], "compile_timeout": True}
        for margin, direction in ((None, "screen"), (0.2, "slower"), (0.2, "faster"), (0.3, "both")):
            self.assertEqual(W.borderline_tests(ce_to, margin, direction), ["compile timeout"])
        self.assertEqual(W.borderline_tests({"verdict": "CE", "tests": [], "compile_timeout": False}, None, "screen"),
                         [])

    def test_compile_timeout_on_E_is_redecided_on_P(self):
        self.fake({"ce_to": {"verdict": "CE", "tests": [], "compile_timeout": True}, "ce": {"verdict": "CE", "tests": []}})
        self.s.add_job("ce_to", "contest", "cpu_fixed", {})
        self.s.add_job("ce", "contest", "cpu_fixed", {})
        self.run_worker("E")
        routed = [dict(r) for r in self.s.db.execute("SELECT * FROM jobs WHERE node_class IS NOT NULL")]
        self.assertEqual([(r["submission_id"], r["node_class"]) for r in routed], [("ce_to", "P")])
        self.judged.clear()
        self.run_worker("P")                        # the reference settles its own compile timeout
        self.assertEqual(self.judged, [("ce_to", None)])
        row = self.s.db.execute("SELECT status, verdict FROM jobs WHERE id=?", (routed[0]["id"],)).fetchone()
        self.assertEqual(tuple(row), ("done", "CE"))
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 3)

    def test_unknown_route_rule(self):
        with self.assertRaises(ValueError):
            self.run_worker("E", rule="nope")

    def test_claim_respects_node_class(self):
        a = self.s.add_job("any", "contest", "cpu_fixed", {})
        p = self.s.add_job("forP", "contest", "cpu_fixed", {}, node_class="P")
        self.assertEqual(self.s.claim_job("e", node_class="E")["id"], a)
        self.assertIsNone(self.s.claim_job("e", node_class="E"))        # the P job is not for E
        self.assertIsNone(self.s.claim_job("x"))                        # nor for a worker without a class
        self.assertEqual(self.s.claim_job("p", node_class="P")["id"], p)

    def test_non_reference_worker_defers_new_jobs(self):
        a = self.s.add_job("any", "contest", "cpu_fixed", {})
        e = self.s.add_job("forE", "contest", "cpu_fixed", {}, node_class="E")
        self.assertEqual(self.s.claim_job("e", node_class="E", defer_s=2.0)["id"], e)   # its own class: at once
        self.assertIsNone(self.s.claim_job("e", node_class="E", defer_s=2.0))           # new: left to the reference
        self.assertEqual(self.s.claim_job("e", node_class="E", defer_s=2.0, now=time.time() + 3)["id"], a)
        # a job whose lease expired is taken at once (it is old by then)
        self.assertEqual(self.s.claim_job("e2", node_class="E", defer_s=2.0, now=time.time() + 120)["id"], a)

    def test_routing_worker_defers_by_default(self):
        self.fake({"any": _res("WA", 0.2)})
        self.s.add_job("any", "contest", "cpu_fixed", {})
        W.work(self.s, once=True, canary=False, node_class="E", reference_class="P", log=lambda *a: None)
        self.assertEqual(self.judged, [])                               # too new for E: an idle P would take it
        W.work(self.s, once=True, canary=False, node_class="P", reference_class="P", log=lambda *a: None)
        self.assertEqual(self.judged, [("any", None)])                  # the reference does not wait

    def test_finish_and_route_only_by_the_owner(self):
        """A worker that stalled past its lease, after another worker took the job over, neither finishes nor routes
        it: the job is routed once."""
        jid = self.s.add_job("near", "contest", "cpu_fixed", {})
        self.assertEqual(self.s.claim_job("w1", lease_s=60)["id"], jid)
        self.assertEqual(self.s.claim_job("w2", lease_s=60, now=time.time() + 120)["id"], jid)
        route = dict(sid="near", profile="contest", policy="cpu_fixed", params={}, priority=1, node_class="P",
                     parent_job=jid)
        self.assertIsNone(self.s.finish_and_route(jid, "AC", None, "w1", route))
        j2 = self.s.finish_and_route(jid, "AC", None, "w2", route)
        self.assertIsNotNone(j2)
        self.assertEqual([r[0] for r in self.s.db.execute("SELECT id FROM jobs WHERE parent_job=?", (jid,))], [j2])
        row = self.s.db.execute("SELECT status, verdict, worker_id FROM jobs WHERE id=?", (jid,)).fetchone()
        self.assertEqual(tuple(row), ("done", "AC", "w2"))

    def test_borderline_tests(self):
        self.assertEqual(W.borderline_tests(_res("AC", 0.2, 0.75), 0.3), ["t1"])
        self.assertEqual(W.borderline_tests(_res("TLE", 0.5, 1.29), 0.3), ["t1"])
        self.assertEqual(W.borderline_tests(_res("TLE", 0.5, 1.6), 0.3), [])
        self.assertEqual(W.borderline_tests(_res("WA", 0.99), 0.3), [])    # a wrong answer is not a timing matter
        self.assertEqual(W.borderline_tests({"verdict": "CE", "tests": []}, 0.3), [])

    def test_borderline_on_E_is_redecided_on_P(self):
        self.fake({"near": _res("AC", 0.3, 0.9), "far": _res("AC", 0.2, 0.4)})
        j_near = self.s.add_job("near", "contest", "cpu_fixed", {}, user_id=7)
        self.s.add_job("far", "contest", "cpu_fixed", {})
        self.run_worker("E", rule="margin")
        self.assertEqual(self.judged, [("near", 0.30), ("far", 0.30)])
        routed = [dict(r) for r in self.s.db.execute("SELECT * FROM jobs WHERE node_class IS NOT NULL")]
        self.assertEqual(len(routed), 1)
        r = routed[0]
        self.assertEqual((r["submission_id"], r["node_class"], r["parent_job"], r["status"], r["user_id"]),
                         ("near", "P", j_near, "queued", 7))
        # the submission's latest job is the routed one: the provisional E verdict is never the displayed result
        latest = self.s.db.execute("SELECT MAX(id) FROM jobs WHERE submission_id='near'").fetchone()[0]
        self.assertEqual(latest, r["id"])
        self.judged.clear()
        self.fake({"near": _res("TLE", 0.3, 1.05)})
        self.run_worker("P", rule="margin")                               # the reference decides, no further routing
        self.assertEqual(self.judged, [("near", None)])
        row = self.s.db.execute("SELECT status, verdict FROM jobs WHERE id=?", (r["id"],)).fetchone()
        self.assertEqual(tuple(row), ("done", "TLE"))
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 3)

    def test_one_sided_rules(self):
        self.assertEqual(W.borderline_tests(_res("TLE", 0.2, 2.5), 0.2, "slower"), ["t1"])   # any TLE on a slower node
        self.assertEqual(W.borderline_tests(_res("AC", 0.2, 0.85), 0.2, "slower"), ["t1"])
        self.assertEqual(W.borderline_tests(_res("AC", 0.2, 0.75), 0.2, "slower"), [])       # well inside: stands
        self.assertEqual(W.borderline_tests(_res("AC", 0.2, 0.3), 0.2, "faster"), ["t0", "t1"])
        self.assertEqual(W.borderline_tests(_res("TLE", 0.2, 1.3), 0.2, "faster"), ["t0"])  # far over: stands
        self.assertEqual(W.borderline_tests(_res("WA", 0.99), 0.2, "slower"), [])
        self.assertEqual((W.route_direction(1.64), W.route_direction(0.7), W.route_direction(1.0)),
                         ("slower", "faster", "both"))
        self.assertEqual(W.route_kill_factor(0.2, "slower"), 0.0)         # every TLE goes to the reference anyway
        self.assertAlmostEqual(W.route_kill_factor(0.2, "faster"), 1.32)
        self.assertEqual(W.route_kill_factor(None, "both"), 0.0)

    def test_slower_node_sends_every_tle(self):
        self.fake({"far_tle": _res("TLE", 0.2, 2.5), "fast_ac": _res("AC", 0.1, 0.5)})
        orig = W.route_direction
        W.route_direction = lambda scale: "slower"
        try:
            self.s.add_job("far_tle", "contest", "cpu_fixed", {})
            self.s.add_job("fast_ac", "contest", "cpu_fixed", {})
            self.run_worker("E", rule="margin")
        finally:
            W.route_direction = orig
        self.assertEqual(self.judged, [("far_tle", 0.20), ("fast_ac", 0.20)])
        routed = [r[0] for r in self.s.db.execute("SELECT submission_id FROM jobs WHERE node_class='P'")]
        self.assertEqual(routed, ["far_tle"])

    def test_no_routing_without_reference(self):
        self.fake({"near": _res("AC", 0.95)})
        self.s.add_job("near", "contest", "cpu_fixed", {})
        self.run_worker("E", ref=None)
        self.assertEqual(self.judged, [("near", None)])
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 1)

    def test_routing_worker_measures_past_the_band(self):
        from oj.core.models import Problem
        from oj.lang.registry import load_languages
        prob = Problem("x", "x", 1000, 262144)
        prof = {"sandbox_time_factor": 1.1, "sandbox_time_pad_s": 0.0}
        cpp = load_languages()["cpp"]
        self.assertAlmostEqual(W.sandbox_limits(prob, cpp, prof).time_s, 1.1)
        self.assertGreater(W.sandbox_limits(prob, cpp, prof, (1 + 0.3) * 1.1).time_s, 1.3)

    def test_scale_not_clamped_at_old_bound(self):
        s, info = tl_scale({"compute": {"median_s": 1.41}, "memory": {"median_s": 1.92}},
                           {"compute": {"median_s": 1.0}, "memory": {"median_s": 1.0}})
        self.assertAlmostEqual(s, (1.41 * 1.92) ** 0.5, places=6)
        self.assertTrue(info["uneven"] and not info["clamped"])


class CompileTimeoutBuild(unittest.TestCase):
    """A compile that hit its time limit is flagged, stored, and compiled again instead of reused. No isolate."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.s = Store(os.path.join(self.dir.name, "oj.sqlite"))
        self._data, self._compile = W.DATA, W.compile_source
        W.DATA = Path(self.dir.name)                # builds go to the temporary directory, not data/builds
        src = os.path.join(self.dir.name, "main.cpp")
        with open(src, "w") as f:
            f.write("int main(){}\n")
        self.sub = W.new_submission(self.s, "p1", "cpp", src, sid="ct")
        self.langs = load_languages()
        self.calls = []

    def tearDown(self):
        W.DATA, W.compile_source = self._data, self._compile
        self.s.db.close()
        self.dir.cleanup()

    def stub(self, *builds):
        it = iter(builds)

        def compile_stub(lang, src, bdir, box):
            self.calls.append(bdir)
            os.makedirs(bdir, exist_ok=True)
            b = next(it)
            for name in b.files:                        # a good build leaves its artifacts in the build directory
                Path(bdir, name).write_text("")
            return replace(b, files={name: os.path.join(bdir, name) for name in b.files})
        W.compile_source = compile_stub

    def test_timed_out_build_is_compiled_again(self):
        self.stub(Build(False, {}, (), 30.0, "[compilation timed out]", timed_out=True),
                  Build(True, {"main": "/x/main"}, ("./main",), 0.5, ""))
        b = W.ensure_build(self.s, self.sub, self.langs)              # e.g. on an E core
        self.assertEqual((b["ok"], b["timed_out"]), (0, 1))
        b = W.ensure_build(self.s, self.sub, self.langs)              # the reference, after routing
        self.assertEqual((b["ok"], b["timed_out"]), (1, 0))
        W.ensure_build(self.s, self.sub, self.langs)                  # a good build is reused
        self.assertEqual(len(self.calls), 2)

    def test_build_without_its_artifacts_here_is_compiled_again(self):
        """Machines share the database: one whose own compile timed out keeps an empty directory at the build's path,
        so a good build stored by another machine is compiled again here instead of run without its files."""
        self.stub(Build(True, {"main": ""}, ("./main",), 0.5, ""), Build(True, {"main": ""}, ("./main",), 0.5, ""))
        b = W.ensure_build(self.s, self.sub, self.langs)
        os.remove(b["files"]["main"])                                 # the directory is here, the binary is not
        b = W.ensure_build(self.s, self.sub, self.langs)
        self.assertTrue(os.path.exists(b["files"]["main"]))
        self.assertEqual(len(self.calls), 2)
        self.assertTrue(W.build_usable(b))
        self.assertFalse(W.build_usable(dict(b, files={})))           # a good build with no artifacts is not usable

    def test_other_compile_errors_are_reused(self):
        self.stub(Build(False, {}, (), 0.2, "main.cpp:1: error"))
        for _ in range(2):
            b = W.ensure_build(self.s, self.sub, self.langs)
        self.assertEqual((b["ok"], b["timed_out"], len(self.calls)), (0, 0, 1))

    def test_host_compile_timeout_is_flagged(self):
        lang = replace(self.langs["cpp"], compile_cmd=("sleep", "5"))
        t0 = time.time()
        b = compile_source(lang, self.sub.source_path, os.path.join(self.dir.name, "b1"), None, timeout=0.1)
        self.assertLess(time.time() - t0, 3)
        self.assertEqual((b.ok, b.timed_out), (False, True))
        b = compile_source(replace(lang, compile_cmd=("false",)), self.sub.source_path,
                           os.path.join(self.dir.name, "b2"), None)
        self.assertEqual((b.ok, b.timed_out), (False, False))

    def test_old_builds_table_gets_the_column(self):
        path = os.path.join(self.dir.name, "old.sqlite")
        db = sqlite3.connect(path)
        db.execute("CREATE TABLE builds (submission_id TEXT PRIMARY KEY, ok INTEGER, build_dir TEXT, compile_s REAL, "
                   "log TEXT, files_json TEXT, cmd_json TEXT)")
        db.execute("INSERT INTO builds VALUES ('old', 0, '/x', 0.1, 'error', '{}', '[]')")
        db.commit()
        db.close()
        s = Store(path)
        try:
            self.assertEqual(s.build("old")["timed_out"], 0)
            s.save_build("new", False, "/y", 30.0, "[compilation timed out]", {}, [], timed_out=True)
            self.assertEqual(s.build("new")["timed_out"], 1)
        finally:
            s.db.close()


if __name__ == "__main__":
    unittest.main()
