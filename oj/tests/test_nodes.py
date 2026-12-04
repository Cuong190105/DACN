"""Node types on a hybrid CPU: perf events per core type, box CPU pinning check, plan skip. No isolate."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from oj.experiments.plan import Plan, skipped  # noqa: E402
from oj.measure.perf import events, parse_perf  # noqa: E402
from oj.sandbox.isolate import box_cpus, check_box_cpu  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
