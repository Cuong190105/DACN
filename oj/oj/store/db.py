"""SQLite store. `runs` is append-only (enforced by triggers)."""
from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

from ..config import DB_PATH
from ..core.models import Problem, RunRecord, Submission

SCHEMA = (Path(__file__).parent / "schema.sql").read_text()

RUN_COLS = ["run_id", "submission_id", "test_id", "rep", "profile", "backend", "experiment_id", "order_idx", "seed",
            "started_at", "wall_s", "cpu_s", "cpu_user_s", "cpu_sys_s", "task_clock_ms", "cycles", "instructions",
            "pct_running", "mem_peak_kb", "exit_code", "signal", "sandbox_status", "oom_killed", "output_sha1",
            "checker_ok"]


class Store:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path or DB_PATH)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()
        # when run with sudo (MSR, no_turbo), hand the database back to the invoking user
        if os.geteuid() == 0 and os.environ.get("SUDO_UID"):
            for f in (self.path, Path(str(self.path) + "-journal")):
                if f.exists():
                    os.chown(f, int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"]))

    # ---- problems / submissions -------------------------------------------------------------
    def upsert_problem(self, p: Problem):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO problems VALUES (?,?,?,?,?)", (p.id, p.name, p.tl_ms, p.ml_kb, p.checker))
            for t in p.tests:
                self.db.execute("INSERT OR REPLACE INTO testcases VALUES (?,?,?,?,?)",
                                (t.id, t.problem_id, t.idx, t.input_path, t.answer_path))

    def upsert_language(self, lang):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO languages VALUES (?,?,?,?,?,?)",
                            (lang.id, lang.name, lang.version, json.dumps(lang.compile_cmd), json.dumps(lang.run_cmd),
                             json.dumps(lang.runtime_flags)))

    def add_submission(self, s: Submission, replace: bool = False):
        verb = "INSERT OR REPLACE" if replace else "INSERT OR IGNORE"
        with self.db:
            self.db.execute(f"{verb} INTO submissions VALUES (?,?,?,?,?,?,?,?,?)",
                            (s.id, s.problem_id, s.language_id, s.source_sha1, s.source_path, s.label,
                             s.expected_class, s.note, time.time()))

    def submission(self, sid: str) -> Submission | None:
        r = self.db.execute("SELECT * FROM submissions WHERE id=?", (sid,)).fetchone()
        if not r:
            return None
        return Submission(r["id"], r["problem_id"], r["language_id"], r["source_path"], r["source_sha1"],
                          r["label"], r["expected_class"], r["note"])

    def submissions(self) -> list[Submission]:
        return [self.submission(r["id"]) for r in self.db.execute("SELECT id FROM submissions ORDER BY id")]

    def save_build(self, sid, ok, build_dir, compile_s, log, files, cmd):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO builds VALUES (?,?,?,?,?,?,?)",
                            (sid, int(ok), build_dir, compile_s, log, json.dumps(files), json.dumps(cmd)))

    def build(self, sid):
        r = self.db.execute("SELECT * FROM builds WHERE submission_id=?", (sid,)).fetchone()
        if not r:
            return None
        return dict(r, files=json.loads(r["files_json"]), cmd=json.loads(r["cmd_json"]))

    # ---- jobs --------------------------------------------------------------------------------
    def add_job(self, sid, profile, policy, params) -> int:
        with self.db:
            c = self.db.execute("INSERT INTO jobs(submission_id, profile, policy, policy_params_json, created_at) VALUES (?,?,?,?,?)",
                                (sid, profile, policy, json.dumps(params or {}), time.time()))
            return c.lastrowid

    def claim_job(self) -> dict | None:
        """Atomically take the oldest queued job (single machine, but safe with several workers)."""
        with self.db:
            r = self.db.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
            if not r:
                return None
            n = self.db.execute("UPDATE jobs SET status='running' WHERE id=? AND status='queued'", (r["id"],)).rowcount
            return dict(r) if n else None

    def finish_job(self, jid, verdict=None, error=None):
        with self.db:
            self.db.execute("UPDATE jobs SET status=?, verdict=?, error=?, finished_at=? WHERE id=?",
                            ("error" if error else "done", verdict, error, time.time(), jid))

    def jobs(self, limit=50):
        return [dict(r) for r in self.db.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (limit,))]

    # ---- runs (append-only) --------------------------------------------------------------------
    def add_run(self, rec: RunRecord, job_id: int | None = None):
        vals = [getattr(rec, c) for c in RUN_COLS]
        vals[RUN_COLS.index("oom_killed")] = int(rec.oom_killed)
        vals[RUN_COLS.index("checker_ok")] = None if rec.checker_ok is None else int(rec.checker_ok)
        cols = RUN_COLS + ["job_id", "hw_before_json", "hw_after_json", "extra_json"]
        with self.db:
            self.db.execute(f"INSERT INTO runs({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                            vals + [job_id, json.dumps(rec.hw_before), json.dumps(rec.hw_after), json.dumps(rec.extra)])

    def add_runs(self, recs: list[RunRecord]):
        for r in recs:
            self.add_run(r)

    @staticmethod
    def _rec(r) -> RunRecord:
        d = {c: r[c] for c in RUN_COLS}
        d["oom_killed"] = bool(d["oom_killed"])
        d["checker_ok"] = None if d["checker_ok"] is None else bool(d["checker_ok"])
        return RunRecord(**d, hw_before=json.loads(r["hw_before_json"] or "{}"),
                         hw_after=json.loads(r["hw_after_json"] or "{}"), extra=json.loads(r["extra_json"] or "{}"))

    def runs(self, experiment_id=None, submission_id=None, test_id=None, profile=None, job_id=None) -> list[RunRecord]:
        q, a = "SELECT * FROM runs WHERE 1=1", []
        for col, v in (("experiment_id", experiment_id), ("submission_id", submission_id), ("test_id", test_id),
                       ("profile", profile), ("job_id", job_id)):
            if v is not None:
                q += f" AND {col}=?"
                a.append(v)
        return [self._rec(r) for r in self.db.execute(q + " ORDER BY order_idx, started_at", a)]

    def next_order_idx(self, experiment_id) -> int:
        r = self.db.execute("SELECT MAX(order_idx) FROM runs WHERE experiment_id IS ?", (experiment_id,)).fetchone()[0]
        return 0 if r is None else r + 1

    # ---- evaluations / experiments ------------------------------------------------------------
    def add_evaluations(self, rows: list[dict]):
        cols = ["policy", "policy_params_json", "submission_id", "test_id", "profile", "experiment_id", "job_id",
                "trial", "verdict", "runs_used", "run_ids_json", "tl_s", "confidence", "created_at"]
        with self.db:
            self.db.executemany(f"INSERT INTO evaluations({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                                [[r.get(c) for c in cols] for r in rows])

    def add_experiment(self, eid, plan_yaml, seed, machine_info, notes=""):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO experiments(id, plan_yaml, seed, started_at, machine_info_json, notes) VALUES (?,?,?,?,?,?)",
                            (eid, plan_yaml, seed, time.time(), json.dumps(machine_info), notes))

    def finish_experiment(self, eid):
        with self.db:
            self.db.execute("UPDATE experiments SET finished_at=? WHERE id=?", (time.time(), eid))

    def experiments(self):
        return [dict(r) for r in self.db.execute(
            "SELECT e.id, e.started_at, e.finished_at, e.notes, (SELECT COUNT(*) FROM runs r WHERE r.experiment_id=e.id) n_runs "
            "FROM experiments e ORDER BY started_at")]
