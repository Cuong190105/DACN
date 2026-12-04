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
    submission_id TEXT PRIMARY KEY, ok INTEGER, build_dir TEXT, compile_s REAL, log TEXT, files_json TEXT, cmd_json TEXT
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, submission_id TEXT NOT NULL, profile TEXT, policy TEXT,
    policy_params_json TEXT, status TEXT NOT NULL DEFAULT 'queued',   -- queued/running/done/error
    verdict TEXT, error TEXT, created_at REAL, finished_at REAL,
    worker_id TEXT, lease_until REAL, attempts INTEGER NOT NULL DEFAULT 0, started_at REAL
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
    hw_before_json TEXT, hw_after_json TEXT, extra_json TEXT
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
