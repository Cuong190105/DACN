"""Contest layer: ICPC scoreboard (pure), contest rules, fair queue, auth. No isolate needed."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from oj.contest import scoreboard as sb, service as cs  # noqa: E402
from oj.contest.auth import hash_password, verify_password  # noqa: E402
from oj.core.models import Problem, TestCase  # noqa: E402
from oj.store.db import Store
from dbtest import db_for  # noqa: E402

E = sb.Entry


def cells(rows):
    return {r.name: r for r in rows}


class Scoreboard(unittest.TestCase):
    U = {1: "an", 2: "binh", 3: "chi"}

    def test_penalty_counts_rejections_before_first_ac_only(self):
        rows = cells(sb.standings([
            E(1, "A", 100, sb.REJECTED), E(1, "A", 200, sb.CE), E(1, "A", 300, sb.REJECTED),
            E(1, "A", 659, sb.AC),                       # minute 10 (floored)
            E(1, "A", 900, sb.REJECTED),                 # after AC: ignored
            E(2, "A", 60, sb.AC), E(2, "B", 120, sb.REJECTED),   # B unsolved: no penalty
        ], self.U, ["A", "B"]))
        self.assertEqual((rows["an"].solved, rows["an"].penalty_min), (1, 10 + 2 * 20))
        self.assertEqual(rows["an"].cells["A"].attempts, 3)
        self.assertEqual((rows["binh"].solved, rows["binh"].penalty_min), (1, 1))
        self.assertTrue(rows["binh"].cells["A"].first)
        self.assertEqual([r.name for r in sb.standings([E(2, "A", 60, sb.AC)], self.U, ["A"])][:1], ["binh"])

    def test_ranking_and_ties(self):
        rows = sb.standings([E(1, "A", 600, sb.AC), E(2, "A", 600, sb.AC), E(3, "A", 60, sb.REJECTED)],
                            self.U, ["A"])
        self.assertEqual([(r.name, r.rank) for r in rows], [("an", 1), ("binh", 1), ("chi", 3)])
        rows = sb.standings([E(1, "A", 60, sb.AC), E(1, "B", 3000, sb.AC),      # 2 solved, pen 51
                             E(2, "A", 600, sb.AC), E(2, "B", 2460, sb.AC)],    # 2 solved, pen 51, last AC earlier
                            self.U, ["A", "B"])
        self.assertEqual([(r.name, r.penalty_min, r.rank) for r in rows][:2], [("binh", 51, 1), ("an", 51, 2)])

    def test_pending_is_not_penalised(self):
        r = cells(sb.standings([E(1, "A", 10, sb.PENDING), E(1, "A", 20, sb.REJECTED)], self.U, ["A"]))["an"]
        self.assertEqual((r.cells["A"].pending, r.cells["A"].rejected, r.penalty_min), (1, 1, 0))

    def test_freeze_hides_late_results_until_reveal(self):
        es = [E(1, "A", 100, sb.AC), E(2, "A", 3700, sb.AC), E(3, "A", 3800, sb.REJECTED)]
        pub = cells(sb.standings(es, self.U, ["A"], freeze_at=3600, reveal=False))
        self.assertTrue(pub["an"].cells["A"].solved)
        self.assertEqual((pub["binh"].solved, pub["binh"].cells["A"].pending), (0, 1))
        self.assertEqual((pub["chi"].cells["A"].rejected, pub["chi"].cells["A"].pending), (0, 1))
        full = cells(sb.standings(es, self.U, ["A"], freeze_at=3600, reveal=True))
        self.assertEqual((full["binh"].solved, full["chi"].cells["A"].rejected), (1, 1))

    def test_render(self):
        txt = sb.render(sb.standings([E(1, "A", 125, sb.AC), E(2, "A", 5, sb.REJECTED)], self.U, ["A"]), ["A"])
        self.assertIn("+ 2*", txt)
        self.assertIn("-1", txt)


class Auth(unittest.TestCase):
    def test_hash_roundtrip(self):
        h = hash_password("correct horse")
        self.assertTrue(verify_password("correct horse", h))
        self.assertFalse(verify_password("wrong", h))
        self.assertFalse(verify_password("x", "garbage"))
        self.assertNotEqual(h, hash_password("correct horse"))    # salted


class Rules(unittest.TestCase):
    T0 = 1_000_000.0

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.s = Store(db_for(self, self.dir.name))
        self._data, cs.DATA = cs.DATA, Path(self.dir.name)          # sources go to the temp dir
        for pid in ("pa", "pb"):
            self.s.upsert_problem(Problem(pid, pid, 1000, 262144, tests=(TestCase(f"{pid}/t1", pid, "t1", "", ""),)))
        self.admin = cs.create_user(self.s, "admin", "adminpass", "admin")
        self.an = cs.create_user(self.s, "an", "password1")
        self.binh = cs.create_user(self.s, "binh", "password2")
        self.c = cs.create_contest(self.s, "c1", "Test", self.T0, 3600, {"A": "pa", "B": "pb"}, freeze_s=600,
                                   languages=["cpp", "py"], submit_interval_s=10, max_source_kb=1)
        cs.register(self.s, "c1", self.an)
        cs.register(self.s, "c1", self.binh)

    def tearDown(self):
        cs.DATA = self._data
        self.s.db.close()
        self.dir.cleanup()

    def sub(self, uid, label="A", lang="cpp", src="int main(){}", t=60):
        return cs.submit(self.s, "c1", uid, label, lang, src, now=self.T0 + t)

    def finish(self, sid, verdict):
        j = self.s.db.execute("SELECT MAX(id) FROM jobs WHERE submission_id=?", (sid,)).fetchone()[0]
        self.s.start_job(j, "test")
        self.s.finish_job(j, verdict=verdict)

    def err(self, code, fn, *a, **kw):
        with self.assertRaises(cs.ContestError) as cm:
            fn(*a, **kw)
        self.assertEqual(cm.exception.code, code)
        return cm.exception

    def test_time_window_registration_and_limits(self):
        self.err("not_started", self.sub, self.an, t=-1)
        self.err("ended", self.sub, self.an, t=3600)
        outsider = cs.create_user(self.s, "chi", "password3")
        self.err("not_registered", self.sub, outsider)
        self.err("no_problem", self.sub, self.an, label="Z")
        self.err("bad_language", self.sub, self.an, lang="java")
        self.err("source_too_large", self.sub, self.an, src="x" * 2000)
        self.sub(self.an, t=60)
        e = self.err("rate_limited", self.sub, self.an, t=65)
        self.assertAlmostEqual(e.retry_after, 5)
        self.sub(self.an, t=71)
        self.sub(self.admin, t=-500)            # admins may test before the start

    def test_identical_code_from_two_users_are_two_submissions(self):
        a, b = self.sub(self.an), self.sub(self.binh)
        self.assertNotEqual(a["submission_id"], b["submission_id"])
        self.assertEqual(len(cs.submissions(self.s, "c1")), 2)
        self.assertEqual(len(list((cs.DATA / "sources").iterdir())), 1)      # source stored once

    def test_scoreboard_from_jobs_freeze_rejudge_finalize(self):
        a1 = self.sub(self.an, "A", t=300)["submission_id"]
        a2 = self.sub(self.an, "A", t=600)["submission_id"]
        b1 = self.sub(self.binh, "A", t=3300)["submission_id"]       # in the freeze (last 600 s)
        self.finish(a1, "WA")
        self.finish(a2, "AC")
        self.finish(b1, "AC")
        adm = self.sub(self.admin, "B", t=100)["submission_id"]
        self.finish(adm, "AC")
        pub = cs.scoreboard(self.s, "c1", now=self.T0 + 3400)
        self.assertTrue(pub["frozen"])
        rows = cells(pub["rows"])
        self.assertNotIn("admin", rows)                                  # admins are not ranked
        self.assertEqual((rows["an"].solved, rows["an"].penalty_min), (1, 10 + 20))
        self.assertEqual((rows["binh"].solved, rows["binh"].cells["A"].pending), (0, 1))
        self.assertEqual(cells(cs.scoreboard(self.s, "c1", admin_view=True)["rows"])["binh"].solved, 1)
        # rejudge: the new job decides; while it runs the submission is pending
        self.assertEqual(cs.rejudge(self.s, "c1", submission_ids=[a1]), 1)
        self.assertEqual(cells(cs.scoreboard(self.s, "c1", admin_view=True)["rows"])["an"].cells["A"].pending, 1)
        self.finish(a1, "AC")
        self.assertEqual(cells(cs.scoreboard(self.s, "c1", admin_view=True)["rows"])["an"].penalty_min, 5)
        self.err("not_ended", cs.finalize, self.s, "c1", now=self.T0 + 100)
        cs.finalize(self.s, "c1", now=self.T0 + 4000)
        fin = cs.scoreboard(self.s, "c1", now=self.T0 + 4000)
        self.assertFalse(fin["frozen"])
        self.assertEqual(cells(fin["rows"])["binh"].solved, 1)
        self.assertEqual(fin["phase"], "finalized")

    def test_judge_error_is_pending_not_penalty(self):
        sid = self.sub(self.an)["submission_id"]
        j = self.s.db.execute("SELECT id FROM jobs WHERE submission_id=?", (sid,)).fetchone()[0]
        self.s.start_job(j, "w")
        self.s.finish_job(j, error="boom")
        s = cs.submissions(self.s, "c1")[0]
        self.assertEqual((s["result"], s["judge_error"]), ("PENDING", True))
        self.assertEqual(cs.rejudge(self.s, "c1", only_errors=True), 1)

    def test_compile_log_only_for_owner_or_admin(self):
        sid = self.sub(self.an)["submission_id"]
        self.s.save_build(sid, False, "/x", 0.1, "main.cpp:1: error", {}, [])
        self.assertIn("error", cs.compile_log(self.s, sid, self.an))
        self.assertIn("error", cs.compile_log(self.s, sid, self.admin))
        self.err("forbidden", cs.compile_log, self.s, sid, self.binh)

    def test_fair_queue_round_robin(self):
        """an floods 4 submissions, then binh submits once: binh is judged second, not fifth."""
        for i in range(4):
            self.sub(self.an, t=60 + 11 * i)
        self.sub(self.binh, t=200)
        order = []
        while (j := self.s.claim_job("w")) is not None:
            order.append(j["user_id"])
            self.s.finish_job(j["id"], verdict="AC", worker_id="w")
        self.assertEqual(order, [self.an, self.binh, self.an, self.an, self.an])

    def test_live_jobs_before_experiments_and_rejudges(self):
        self.s.add_job("exp", "default", "cpu_fixed", {})                    # priority 0
        sid = self.sub(self.an)["submission_id"]
        cs.rejudge(self.s, "c1", submission_ids=[sid])                       # priority 5
        live = self.sub(self.binh)["submission_id"]                          # priority 10
        got = [self.s.claim_job("w")["submission_id"] for _ in range(3)]
        self.assertEqual(got[0], sid)          # an's original live job (queued first, priority 10)
        self.assertEqual(got[1], live)
        self.assertEqual(got[2], sid)          # the rejudge, before the experiment job

    def test_auth_and_user_rules(self):
        self.assertEqual(cs.authenticate(self.s, "an", "password1")["role"], "contestant")
        self.assertIsNone(cs.authenticate(self.s, "an", "nope"))
        self.assertIsNone(cs.authenticate(self.s, "ghost", "password1"))
        self.err("user_exists", cs.create_user, self.s, "an", "password9")
        self.err("weak_password", cs.create_user, self.s, "dung", "short")
        self.err("bad_username", cs.create_user, self.s, "a b", "password9")


if __name__ == "__main__":
    unittest.main()
