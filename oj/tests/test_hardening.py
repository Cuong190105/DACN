"""Unit tests for the queue (leases), contest limits, output limit and the hwd protocol. No isolate needed."""
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from dataclasses import replace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from oj.core.models import Problem  # noqa: E402
from oj.measure import hwd  # noqa: E402
from oj.store.db import Store
from dbtest import PG, db_for  # noqa: E402
from oj.verdict.base import hard_outcome  # noqa: E402
from oj.worker.worker import compile_box_for, sandbox_limits  # noqa: E402
from test_core import JAVA, L, ctx, run  # noqa: E402


class TmpStore(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = db_for(self, self.dir.name)
        self.s = Store(self.path)

    def tearDown(self):
        self.s.db.close()
        self.dir.cleanup()


class Leases(TmpStore):
    def test_lease_expiry_hands_job_to_another_worker(self):
        j = self.s.add_job("sub", "contest", "cpu_fixed", {})
        a = self.s.claim_job("w1", lease_s=10, now=1000)
        self.assertEqual((a["id"], a["worker_id"], a["attempts"]), (j, "w1", 1))
        self.assertIsNone(self.s.claim_job("w2", lease_s=10, now=1005))      # lease still valid
        b = self.s.claim_job("w2", lease_s=10, now=1011)                     # w1 presumed dead
        self.assertEqual((b["id"], b["worker_id"], b["attempts"]), (j, "w2", 2))
        self.assertFalse(self.s.heartbeat(j, "w1"))                          # w1 woke up: not its job
        self.assertFalse(self.s.finish_job(j, verdict="AC", worker_id="w1"))
        self.assertTrue(self.s.heartbeat(j, "w2"))
        self.assertTrue(self.s.finish_job(j, verdict="WA", worker_id="w2"))
        self.assertEqual(self.s.jobs()[0]["verdict"], "WA")

    def test_poison_job_fails_after_max_attempts(self):
        j = self.s.add_job("sub", "contest", "cpu_fixed", {})
        k = self.s.add_job("sub2", "contest", "cpu_fixed", {})
        t = 1000
        for _ in range(2):
            self.assertEqual(self.s.claim_job("w", lease_s=1, max_attempts=2, now=t)["id"], j)
            t += 2
        nxt = self.s.claim_job("w", lease_s=1, max_attempts=2, now=t)     # j failed, k is next
        self.assertEqual(nxt["id"], k)
        row = {r["id"]: r for r in self.s.jobs()}[j]
        self.assertEqual(row["status"], "error")
        self.assertIn("lease expired 2 times", row["error"])

    def test_start_job_takes_the_named_job(self):
        self.s.add_job("old", "default", "cpu_fixed", {})
        j = self.s.add_job("new", "default", "cpu_fixed", {})
        self.assertTrue(self.s.start_job(j, "cli"))
        self.assertFalse(self.s.start_job(j, "cli"))
        self.assertEqual(self.s.claim_job("w")["submission_id"], "old")

    @unittest.skipIf(PG, "SQLite migration")
    def test_migrates_old_jobs_table(self):
        p = os.path.join(self.dir.name, "old.sqlite")
        db = sqlite3.connect(p)
        db.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, submission_id TEXT NOT NULL, profile TEXT, "
                   "policy TEXT, policy_params_json TEXT, status TEXT NOT NULL DEFAULT 'queued', verdict TEXT, error TEXT, "
                   "created_at REAL, finished_at REAL)")
        db.execute("INSERT INTO jobs(submission_id) VALUES ('s')")
        db.commit()
        db.close()
        s = Store(p)
        self.assertEqual(s.claim_job("w")["attempts"], 1)
        s.db.close()

    def test_two_workers_never_claim_the_same_job(self):
        for i in range(40):
            self.s.add_job(f"s{i}", "contest", "cpu_fixed", {})
        got, lock = [], threading.Lock()

        def worker(name):
            st = Store(self.path)
            while (j := st.claim_job(name)) is not None:
                with lock:
                    got.append(j["id"])
            st.db.close()
        ts = [threading.Thread(target=worker, args=(f"w{i}",)) for i in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sorted(got), list(range(1, 41)))


class ContestLimits(unittest.TestCase):
    P = Problem("p", "p", 1000, 262144, ol_kb=1024)

    def test_research_vs_contest_sandbox_time(self):
        self.assertAlmostEqual(sandbox_limits(self.P, L).time_s, 4.0)              # 3 x TL + 1 s
        c = {"sandbox_time_factor": 1.1, "sandbox_time_pad_s": 0.2}
        self.assertAlmostEqual(sandbox_limits(self.P, L, c).time_s, 1.3)
        self.assertAlmostEqual(sandbox_limits(self.P, JAVA, c).time_s, 2.4)         # x tl_mult 2
        self.assertEqual(sandbox_limits(self.P, L, c).fsize_kb, 1024)

    def test_compile_box(self):
        self.assertEqual(compile_box_for({"backend": "isolate", "box": 3}), 103)
        self.assertEqual(compile_box_for({"backend": "isolate", "box": 3, "compile_box": 7}), 7)
        self.assertIsNone(compile_box_for({"backend": "direct"}))


class OutputLimit(unittest.TestCase):
    def test_sigxfsz_and_size_flag_are_ole(self):
        self.assertEqual(hard_outcome(run(signal=25, sandbox_status="SG", exit_code=None), ctx()), "OLE")
        # CPython: SIGXFSZ ignored, write fails, exit code 1 -> still OLE thanks to the size flag
        self.assertEqual(hard_outcome(run(exit_code=1, sandbox_status="RE", extra={"output_limit": True}), ctx()), "OLE")
        self.assertEqual(hard_outcome(run(exit_code=1, sandbox_status="RE"), ctx()), "RE")


class Hwd(unittest.TestCase):
    def test_answer_only_whitelisted_requests(self):
        f = {"limits": lambda c: 1 << 10 if c == 2 else None, "rapl": lambda: 123, "ncpu": 16}
        self.assertEqual(hwd.answer("limits 2", **f), "1024")
        self.assertEqual(hwd.answer("limits 3", **f), "-")
        self.assertEqual(hwd.answer("limits 99", **f), "-")             # no such CPU
        self.assertEqual(hwd.answer("rapl", **f), "123")
        for bad in ("limits -1", "limits 2 3", "read 0x1a0", "limits ../../etc", ""):
            self.assertEqual(hwd.answer(bad, **f), "-")

    def test_socket_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            sock, ready = os.path.join(d, "hwd.sock"), threading.Event()
            readers = {"limits": lambda c: 7, "rapl": lambda: 42}
            threading.Thread(target=hwd.serve, args=(sock, None, readers, ready), daemon=True).start()
            ready.wait(5)
            c = hwd.HwdClient(sock)
            self.assertEqual((c.limits(2), c.rapl(), c.limits(2)), (7, 42, 7))
            self.assertEqual(oct(os.stat(sock).st_mode & 0o777), "0o600")
            c.close()
        self.assertIsNone(hwd.HwdClient("/nonexistent.sock").rapl())     # daemon down: degrade, not fail


if __name__ == "__main__":
    unittest.main()
