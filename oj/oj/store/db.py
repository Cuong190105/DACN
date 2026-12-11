"""The store: SQLite (one machine) or PostgreSQL (OJ_DB=postgresql://..., several judge machines and web
replicas; see pg.py). `runs` is append-only (enforced by triggers)."""
from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

from ..config import DB_PATH
from ..core.models import Problem, RunRecord, Submission
from . import pg

SCHEMA = (Path(__file__).parent / "schema.sql").read_text()

RUN_COLS = ["run_id", "submission_id", "test_id", "rep", "profile", "backend", "experiment_id", "order_idx", "seed",
            "started_at", "wall_s", "cpu_s", "cpu_user_s", "cpu_sys_s", "task_clock_ms", "cycles", "instructions",
            "pct_running", "mem_peak_kb", "exit_code", "signal", "sandbox_status", "oom_killed", "output_sha1",
            "checker_ok", "node_id"]

# Columns added after a table first shipped (CREATE TABLE IF NOT EXISTS leaves existing tables as they were).
ADDED_COLUMNS = [("jobs", c, d) for c, d in (
    ("worker_id", "TEXT"), ("lease_until", "REAL"), ("attempts", "INTEGER NOT NULL DEFAULT 0"), ("started_at", "REAL"),
    ("user_id", "INTEGER"), ("priority", "INTEGER NOT NULL DEFAULT 0"), ("fair_seq", "INTEGER NOT NULL DEFAULT 0"),
    ("suspect", "INTEGER NOT NULL DEFAULT 0"), ("node_class", "TEXT"), ("parent_job", "INTEGER"))] + [
    ("runs", "node_id", "TEXT"), ("builds", "timed_out", "INTEGER NOT NULL DEFAULT 0")]


class Store:
    def __init__(self, path: str | Path | None = None, init: bool = True):
        """init=False skips the schema and migration (the web app opens one connection per request,
        after creating the schema once at startup)."""
        path = path or DB_PATH
        self.pg = pg.is_url(str(path))
        if self.pg:
            self.path = str(path)
            self.db = pg.PgConnection(self.path) if init else pg.pooled(self.path)
            if init:
                with self.db:                                       # one schema creation at a time
                    self.db.execute("SELECT pg_advisory_xact_lock(4242)")
                    self.db.executescript(pg.pg_schema(SCHEMA))
                    for table, col, decl in ADDED_COLUMNS:
                        decl = decl.replace("REAL", "DOUBLE PRECISION")
                        self.db.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {decl}")
            return
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # check_same_thread=False: the web tier opens a connection in one thread and uses it in another
        # (never concurrently: one connection per request)
        self.db = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        if init:
            self.db.execute("PRAGMA journal_mode=WAL")     # readers (status, web) do not block the workers
            self.db.executescript(SCHEMA)
            self._migrate()

    def _migrate(self):
        """Columns added after the first schema (CREATE TABLE IF NOT EXISTS leaves old tables as they were)."""
        with self.db:
            for table, col, decl in ADDED_COLUMNS:
                have = {r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")}
                if col not in have:
                    self.db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")

    def close(self):
        self.db.close()
        if self.pg:
            return
        # when run with sudo (MSR, no_turbo), hand the database back to the invoking user
        if os.geteuid() == 0 and os.environ.get("SUDO_UID"):
            for f in (self.path, *(Path(str(self.path) + x) for x in ("-journal", "-wal", "-shm"))):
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

    # ---- time limits per (problem, language) --------------------------------------------------
    def set_lang_limit(self, problem_id: str, language_id: str, tl_ms: int, method: str, margin: float | None = None,
                       details: dict | None = None):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO lang_limits VALUES (?,?,?,?,?,?,?)",
                            (problem_id, language_id, int(tl_ms), method, margin, json.dumps(details or {}), time.time()))

    def lang_limit(self, problem_id: str, language_id: str) -> dict | None:
        r = self.db.execute("SELECT * FROM lang_limits WHERE problem_id=? AND language_id=?",
                            (problem_id, language_id)).fetchone()
        return dict(r) if r else None

    def lang_limits(self, problem_id: str | None = None) -> list[dict]:
        q, a = "SELECT * FROM lang_limits", []
        if problem_id:
            q, a = q + " WHERE problem_id=?", [problem_id]
        return [dict(r) for r in self.db.execute(q + " ORDER BY problem_id, language_id", a)]

    def put_source(self, sha1: str, content: str):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO sources VALUES (?,?,?)", (sha1, content, time.time()))

    def source_text(self, sha1: str | None) -> str | None:
        r = sha1 and self.db.execute("SELECT content FROM sources WHERE sha1=?", (sha1,)).fetchone()
        return r[0] if r else None

    def submission(self, sid: str) -> Submission | None:
        r = self.db.execute("SELECT * FROM submissions WHERE id=?", (sid,)).fetchone()
        if not r:
            return None
        return Submission(r["id"], r["problem_id"], r["language_id"], r["source_path"], r["source_sha1"],
                          r["label"], r["expected_class"], r["note"])

    def submissions(self) -> list[Submission]:
        return [self.submission(r["id"]) for r in self.db.execute("SELECT id FROM submissions ORDER BY id")]

    def save_build(self, sid, ok, build_dir, compile_s, log, files, cmd, timed_out=False):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO builds (submission_id, ok, build_dir, compile_s, log, files_json, "
                            "cmd_json, timed_out) VALUES (?,?,?,?,?,?,?,?)",
                            (sid, int(ok), build_dir, compile_s, log, json.dumps(files), json.dumps(cmd), int(timed_out)))

    def build(self, sid):
        r = self.db.execute("SELECT * FROM builds WHERE submission_id=?", (sid,)).fetchone()
        if not r:
            return None
        return dict(r, files=json.loads(r["files_json"]), cmd=json.loads(r["cmd_json"]))

    # ---- jobs --------------------------------------------------------------------------------
    def add_job(self, sid, profile, policy, params, user_id: int | None = None, priority: int = 0,
                node_class: str | None = None, parent_job: int | None = None) -> int:
        """fair_seq = the user's jobs still queued or running: workers take every user's 1st pending job
        before anyone's 2nd, so one user submitting 20 times does not delay the others.
        node_class: only a worker of that class takes the job (borderline results re-decided on the reference
        node type, oj.worker.worker.work); parent_job: the job it re-decides."""
        with self.db:
            return self._insert_job(sid, profile, policy, params, user_id, priority, node_class, parent_job)

    def _insert_job(self, sid, profile, policy, params, user_id=None, priority=0, node_class=None,
                    parent_job=None) -> int:
        """add_job inside the caller's transaction (finish_and_route)."""
        seq = 0 if user_id is None else self.db.execute(
            "SELECT COUNT(*) FROM jobs WHERE user_id=? AND status IN ('queued','running')", (user_id,)).fetchone()[0]
        c = self.db.execute("INSERT INTO jobs(submission_id, profile, policy, policy_params_json, created_at, user_id, "
                            "priority, fair_seq, node_class, parent_job) VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (sid, profile, policy, json.dumps(params or {}), time.time(), user_id, priority, seq,
                             node_class, parent_job))
        return c.lastrowid

    @staticmethod
    def _claimable(t: float, node_class: str | None, defer_s: float) -> tuple[str, tuple]:
        """WHERE clause of claim_job. defer_s > 0: a job without a class is taken only once it has waited that long,
        so that an idle reference worker takes it first (work(route_defer_s))."""
        q = "(status='queued' OR (status='running' AND lease_until < ?)) AND "
        if defer_s > 0:
            return q + "(node_class = ? OR (node_class IS NULL AND created_at <= ?))", (t, node_class, t - defer_s)
        return q + "(node_class IS NULL OR node_class = ?)", (t, node_class)

    def claim_job(self, worker_id: str = "local", lease_s: float = 60, max_attempts: int = 3,
                  now: float | None = None, node_class: str | None = None, defer_s: float = 0.0) -> dict | None:
        """Atomically take the oldest queued job, or a running one whose lease expired (its worker died).
        A job whose lease expired `max_attempts` times is failed instead of retried forever (a submission
        that crashes the worker must not take the queue down with it). A job with a node_class goes only to a
        worker of that class; a worker without a class takes only jobs without one. defer_s: see _claimable."""
        if self.pg:
            return self._claim_pg(worker_id, lease_s, max_attempts, now, node_class, defer_s)
        while True:
            t = time.time() if now is None else now
            where, args = self._claimable(t, node_class, defer_s)
            self.db.execute("BEGIN IMMEDIATE")      # write lock first: two workers cannot pick the same row
            try:
                r = self.db.execute(f"SELECT * FROM jobs WHERE {where} "
                                    "ORDER BY priority DESC, fair_seq, id LIMIT 1", args).fetchone()
                if not r:
                    self.db.execute("COMMIT")
                    return None
                if r["attempts"] >= max_attempts:
                    self.db.execute("UPDATE jobs SET status='error', error=?, finished_at=? WHERE id=?",
                                    (f"lease expired {r['attempts']} times (worker {r['worker_id']} lost)", t, r["id"]))
                    self.db.execute("COMMIT")
                    continue
                self.db.execute("UPDATE jobs SET status='running', worker_id=?, lease_until=?, attempts=attempts+1, "
                                "started_at=? WHERE id=?", (worker_id, t + lease_s, t, r["id"]))
                self.db.execute("COMMIT")
                return dict(self.db.execute("SELECT * FROM jobs WHERE id=?", (r["id"],)).fetchone())
            except BaseException:
                self.db.execute("ROLLBACK")
                raise

    def _claim_pg(self, worker_id, lease_s, max_attempts, now, node_class=None, defer_s=0.0):
        """FOR UPDATE SKIP LOCKED: concurrent workers each lock a different row instead of queueing on one."""
        while True:
            t = time.time() if now is None else now
            where, args = self._claimable(t, node_class, defer_s)
            with self.db:
                r = self.db.execute(f"SELECT * FROM jobs WHERE {where} "
                                    "ORDER BY priority DESC, fair_seq, id LIMIT 1 FOR UPDATE SKIP LOCKED", args).fetchone()
                if not r:
                    return None
                if r["attempts"] >= max_attempts:
                    self.db.execute("UPDATE jobs SET status='error', error=?, finished_at=? WHERE id=?",
                                    (f"lease expired {r['attempts']} times (worker {r['worker_id']} lost)", t, r["id"]))
                    continue
                self.db.execute("UPDATE jobs SET status='running', worker_id=?, lease_until=?, attempts=attempts+1, "
                                "started_at=? WHERE id=?", (worker_id, t + lease_s, t, r["id"]))
                return dict(self.db.execute("SELECT * FROM jobs WHERE id=?", (r["id"],)).fetchone())

    def start_job(self, jid: int, worker_id: str = "cli", lease_s: float = 3600) -> bool:
        """Take one specific queued job (oj judge runs the job it just created, not the oldest one)."""
        t = time.time()
        with self.db:
            return self.db.execute("UPDATE jobs SET status='running', worker_id=?, lease_until=?, attempts=attempts+1, "
                                   "started_at=? WHERE id=? AND status='queued'", (worker_id, t + lease_s, t, jid)).rowcount == 1

    def heartbeat(self, jid: int, worker_id: str, lease_s: float = 60) -> bool:
        """Extends the lease. False = the job is no longer ours (lease expired and another worker took it)."""
        with self.db:
            return self.db.execute("UPDATE jobs SET lease_until=? WHERE id=? AND worker_id=? AND status='running'",
                                   (time.time() + lease_s, jid, worker_id)).rowcount == 1

    def finish_job(self, jid, verdict=None, error=None, worker_id: str | None = None) -> bool:
        """With worker_id, only the current owner can finish the job (a worker that lost its lease is ignored)."""
        with self.db:
            return self._finish(jid, verdict, error, worker_id)

    def _finish(self, jid, verdict, error, worker_id) -> bool:
        q = "UPDATE jobs SET status=?, verdict=?, error=?, finished_at=?, lease_until=NULL WHERE id=? AND status='running'"
        a = ["error" if error else "done", verdict, error, time.time(), jid]
        if worker_id is not None:
            q += " AND worker_id=?"
            a.append(worker_id)
        return self.db.execute(q, a).rowcount == 1

    def finish_and_route(self, jid, verdict, error, worker_id: str, route: dict) -> int | None:
        """Finishes a job whose result this node cannot settle and queues the job that re-decides it (route: the
        arguments of add_job), in one transaction. A worker that no longer owns the job (it stalled past its lease
        and another worker took the job over) does neither, so a job is routed at most once, and no reader sees the
        job finished without its successor queued. The new job's id, or None when the job was not this worker's."""
        with self.db:
            if not self._finish(jid, verdict, error, worker_id):
                return None
            return self._insert_job(**route)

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
        node = d.pop("node_id")
        return RunRecord(**d, hw_before=json.loads(r["hw_before_json"] or "{}"),
                         hw_after=json.loads(r["hw_after_json"] or "{}"), extra=json.loads(r["extra_json"] or "{}"),
                         node_id=node)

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
