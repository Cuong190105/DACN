PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS problems (
    id TEXT PRIMARY KEY, name TEXT, tl_ms INTEGER NOT NULL, ml_kb INTEGER NOT NULL, checker TEXT
);
CREATE TABLE IF NOT EXISTS testcases (
    id TEXT PRIMARY KEY, problem_id TEXT NOT NULL REFERENCES problems(id), idx TEXT NOT NULL,
    input_path TEXT, answer_path TEXT
);
CREATE TABLE IF NOT EXISTS languages (
    id TEXT PRIMARY KEY, name TEXT, version TEXT, compile_cmd TEXT, run_cmd TEXT, runtime_flags TEXT
);
CREATE TABLE IF NOT EXISTS submissions (
    id TEXT PRIMARY KEY, problem_id TEXT NOT NULL, language_id TEXT NOT NULL,
    source_sha1 TEXT, source_path TEXT,
    label TEXT, expected_class TEXT, note TEXT,          -- label/expected_class for experiment data
    created_at REAL
);
CREATE TABLE IF NOT EXISTS builds (
    submission_id TEXT PRIMARY KEY, ok INTEGER, build_dir TEXT, compile_s REAL, log TEXT, files_json TEXT, cmd_json TEXT,
    timed_out INTEGER NOT NULL DEFAULT 0          -- compile hit its time limit: redone, never reused (worker.ensure_build)
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, submission_id TEXT NOT NULL, profile TEXT, policy TEXT,
    policy_params_json TEXT, status TEXT NOT NULL DEFAULT 'queued',   -- queued/running/done/error
    verdict TEXT, error TEXT, created_at REAL, finished_at REAL,
    worker_id TEXT, lease_until REAL, attempts INTEGER NOT NULL DEFAULT 0, started_at REAL,
    user_id INTEGER, priority INTEGER NOT NULL DEFAULT 0,   -- higher first (contest > rejudge > experiments)
    fair_seq INTEGER NOT NULL DEFAULT 0,                    -- user's queued+running jobs at enqueue: round-robin
    suspect INTEGER NOT NULL DEFAULT 0,                     -- judged by a worker whose next canary check failed
    node_class TEXT,                                        -- only a worker of this class may take it (NULL: any)
    parent_job INTEGER                                      -- job whose borderline result this one re-decides
);
-- Append-only: every run is kept, verdicts are recomputed from these rows.
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY, submission_id TEXT NOT NULL, test_id TEXT NOT NULL, rep INTEGER,
    profile TEXT, backend TEXT, experiment_id TEXT, job_id INTEGER,
    order_idx INTEGER, seed INTEGER, started_at REAL,
    wall_s REAL, cpu_s REAL, cpu_user_s REAL, cpu_sys_s REAL, task_clock_ms REAL,
    cycles REAL, instructions REAL, pct_running REAL, mem_peak_kb INTEGER,
    exit_code INTEGER, signal INTEGER, sandbox_status TEXT, oom_killed INTEGER,
    output_sha1 TEXT, checker_ok INTEGER,
    hw_before_json TEXT, hw_after_json TEXT, extra_json TEXT,
    node_id TEXT                  -- worker that made the run (host:boxN); NULL for imported runs
);
CREATE INDEX IF NOT EXISTS runs_by_key ON runs(experiment_id, submission_id, test_id, profile, order_idx);
CREATE INDEX IF NOT EXISTS runs_by_job ON runs(job_id);
CREATE TRIGGER IF NOT EXISTS runs_no_update BEFORE UPDATE ON runs
BEGIN SELECT RAISE(ABORT, 'runs is append-only'); END;
CREATE TRIGGER IF NOT EXISTS runs_no_delete BEFORE DELETE ON runs
BEGIN SELECT RAISE(ABORT, 'runs is append-only'); END;

CREATE TABLE IF NOT EXISTS evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT, policy TEXT, policy_params_json TEXT,
    submission_id TEXT, test_id TEXT, profile TEXT, experiment_id TEXT, job_id INTEGER,
    trial INTEGER,                 -- replay: index of the judgement within the stored run sequence
    verdict TEXT, runs_used INTEGER, run_ids_json TEXT, tl_s REAL, confidence REAL, created_at REAL
);
CREATE INDEX IF NOT EXISTS eval_by_key ON evaluations(experiment_id, policy, submission_id, test_id);
CREATE TABLE IF NOT EXISTS experiments (
    id TEXT PRIMARY KEY, plan_yaml TEXT, seed INTEGER, started_at REAL, finished_at REAL,
    machine_info_json TEXT, notes TEXT
);

-- ---- Contest layer (ICPC-style). Plain SQL that also runs on PostgreSQL (except AUTOINCREMENT).
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE, display_name TEXT,
    password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'contestant',      -- contestant / admin
    disabled INTEGER NOT NULL DEFAULT 0, created_at REAL
);
CREATE TABLE IF NOT EXISTS contests (
    id TEXT PRIMARY KEY, title TEXT, start_at REAL NOT NULL, duration_s REAL NOT NULL,
    freeze_s REAL NOT NULL DEFAULT 0,            -- scoreboard frozen for the last freeze_s seconds
    penalty_s REAL NOT NULL DEFAULT 1200,        -- per rejected attempt before the first AC
    profile TEXT NOT NULL DEFAULT 'contest', policy TEXT NOT NULL DEFAULT 'cpu_fixed', policy_params_json TEXT,
    languages_json TEXT,                         -- allowed language ids; NULL = all
    submit_interval_s REAL NOT NULL DEFAULT 10,  -- per-user rate limit
    max_source_kb INTEGER NOT NULL DEFAULT 64,
    open_registration INTEGER NOT NULL DEFAULT 0,
    finalized_at REAL,                           -- set when the frozen results are revealed
    created_at REAL
);
CREATE TABLE IF NOT EXISTS contest_problems (
    contest_id TEXT NOT NULL REFERENCES contests(id), label TEXT NOT NULL,
    problem_id TEXT NOT NULL REFERENCES problems(id), PRIMARY KEY (contest_id, label)
);
CREATE TABLE IF NOT EXISTS contest_participants (
    contest_id TEXT NOT NULL REFERENCES contests(id), user_id INTEGER NOT NULL REFERENCES users(id),
    registered_at REAL, PRIMARY KEY (contest_id, user_id)
);
CREATE TABLE IF NOT EXISTS contest_submissions (
    submission_id TEXT PRIMARY KEY REFERENCES submissions(id), contest_id TEXT NOT NULL REFERENCES contests(id),
    user_id INTEGER NOT NULL REFERENCES users(id), label TEXT NOT NULL, submitted_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS cs_by_contest ON contest_submissions(contest_id, submitted_at);
CREATE INDEX IF NOT EXISTS cs_by_user ON contest_submissions(contest_id, user_id, submitted_at);
CREATE INDEX IF NOT EXISTS jobs_by_sub ON jobs(submission_id);
-- Time limit per (problem, language), from reference solutions (oj limits compute) or set by hand.
-- tl_ms is in reference-worker units: a worker multiplies it by its own tl_scale.
CREATE TABLE IF NOT EXISTS lang_limits (
    problem_id TEXT NOT NULL, language_id TEXT NOT NULL, tl_ms INTEGER NOT NULL,
    method TEXT, margin REAL, details_json TEXT, computed_at REAL,
    PRIMARY KEY (problem_id, language_id)
);
-- Contest sources, so that a judge on another machine can fetch them (the files under data/sources are a cache).
CREATE TABLE IF NOT EXISTS sources (sha1 TEXT PRIMARY KEY, content TEXT NOT NULL, created_at REAL);
-- Web sessions: only a SHA-256 of the token is stored (a leaked database does not leak live sessions).
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
    created_at REAL NOT NULL, expires_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_by_user ON sessions(user_id);

-- ---- Judge health: canary baselines, canary checks, worker state changes.
-- A worker is identified for calibration by host:boxN (stable across restarts), not by its process id.
CREATE TABLE IF NOT EXISTS worker_calibration (
    id INTEGER PRIMARY KEY AUTOINCREMENT, worker_key TEXT NOT NULL, canary TEXT NOT NULL,
    median_s REAL NOT NULL, rmad REAL, n INTEGER, is_reference INTEGER NOT NULL DEFAULT 0,
    profile TEXT, hw_json TEXT, created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS calib_by_key ON worker_calibration(worker_key, canary, created_at);
CREATE TABLE IF NOT EXISTS canary_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, worker_key TEXT NOT NULL, worker_id TEXT, canary TEXT NOT NULL,
    cpu_s REAL, ratio REAL, ok INTEGER, hw_json TEXT, created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS canary_by_key ON canary_runs(worker_key, created_at);
CREATE TABLE IF NOT EXISTS worker_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, worker_id TEXT, worker_key TEXT, kind TEXT NOT NULL,  -- start/quarantine/resume/stop
    detail_json TEXT, created_at REAL NOT NULL
);
