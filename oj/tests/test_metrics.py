"""Bootstrap CIs in oj.analysis.metrics: resampling cases one by one vs whole submissions."""
import math
import os
import random
import statistics as st
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from oj.analysis.metrics import bootstrap_ci, summarize  # noqa: E402
from oj.analysis.report import print_summary  # noqa: E402


class BootstrapCI(unittest.TestCase):
    def test_per_value_path_unchanged(self):
        vals = [0.0, 0.5, 0.5, 1.0, 0.25, 0.75, 0.1]
        rng = random.Random(0)
        ms = sorted(st.mean(rng.choices(vals, k=len(vals))) for _ in range(2000))
        self.assertEqual(bootstrap_ci(vals), (ms[50], ms[1949]))

    def test_singleton_clusters_match_per_value(self):
        vals = [0.0, 0.5, 0.5, 1.0, 0.25]
        a = bootstrap_ci(vals)
        b = bootstrap_ci(vals, clusters=list(range(len(vals))))
        self.assertAlmostEqual(a[0], b[0])
        self.assertAlmostEqual(a[1], b[1])

    def test_cluster_wider_when_tests_of_a_submission_agree(self):
        # 6 submissions x 10 tests, every test of a submission has the same value:
        # per-case resampling sees 60 values, the cluster bootstrap only 6 submissions
        vals, subs = [], []
        for i, v in enumerate([0.0, 0.0, 0.1, 0.4, 0.5, 0.5]):
            vals += [v] * 10
            subs += [f"s{i}"] * 10
        lo_c, hi_c = bootstrap_ci(vals)
        lo_s, hi_s = bootstrap_ci(vals, clusters=subs)
        self.assertLess(lo_s, st.mean(vals))
        self.assertGreater(hi_s, st.mean(vals))
        self.assertGreater(hi_s - lo_s, 2 * (hi_c - lo_c))

    def test_one_value_or_one_cluster_gives_nan(self):
        self.assertTrue(all(math.isnan(x) for x in bootstrap_ci([0.3])))
        self.assertTrue(all(math.isnan(x) for x in bootstrap_ci([0.1, 0.2, 0.3], clusters=["a", "a", "a"])))

    def test_clusters_need_one_id_per_value(self):
        with self.assertRaises(ValueError):
            bootstrap_ci([0.1, 0.2], clusters=["a"])


class Summarize(unittest.TestCase):
    @staticmethod
    def case(sid, tid, rho, mis):
        return {"policy": "p", "r": 1.05, "profile": "x", "lang": "cpp", "submission_id": sid, "test_id": tid,
                "rho": rho, "mis": mis, "runs": 1.0}

    def test_counts_submissions_and_reports_both_cis(self):
        cases = [self.case(f"s{i}", f"t{j}", rho=0.1 * i, mis=None if j == 0 else float(i % 2))
                 for i in range(4) for j in range(5)]
        (s,) = summarize(cases)
        self.assertEqual((s["cases"], s["subs"]), (20, 4))
        for k in ("rho_ci", "rho_ci_sub", "mis_ci", "mis_ci_sub"):
            self.assertLessEqual(s[k][0], s[k][1])
        self.assertGreater(s["rho_ci_sub"][1] - s["rho_ci_sub"][0], s["rho_ci"][1] - s["rho_ci"][0])
        lines = []
        print_summary([s], out=lines.append)
        self.assertIn("subs", lines[0])
        self.assertIn("bootstrap over submissions", lines[-1])


if __name__ == "__main__":
    unittest.main()
