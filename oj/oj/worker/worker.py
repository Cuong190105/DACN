"""Worker: compile once, run tests through a backend, record raw runs, let the policy decide."""
from __future__ import annotations

import hashlib
import json
import os
import time
import uuid

from ..config import DATA, profile as load_profile
from ..core.models import JudgeContext, Limits, Problem, RunRecord, RunSpec, Submission, TestCase
from ..core.problems import check_output, load_problem
from ..lang.registry import compile_source, load_languages
from ..measure.hwstate import Sampler, hw_state
from ..sandbox.base import get_backend
from ..store.db import Store
from ..verdict.engine import judge_test, submission_verdict
from ..verdict.policies import make_policy

SANDBOX_TIME_FACTOR = 3.0   # sandbox limit = 3 x the verdict threshold, so slow runs are still measured


def sandbox_limits(problem: Problem, lang) -> Limits:
    t = problem.tl_ms / 1000 * max(1.0, lang.tl_mult) * SANDBOX_TIME_FACTOR + 1.0
    return Limits(time_s=t, wall_s=2 * t + 2, mem_kb=problem.ml_kb * 2 + lang.mem_extra_kb, procs=lang.procs)


def ensure_build(store: Store, sub: Submission, langs) -> dict:
    b = store.build(sub.id)
    if b:
        return b
    lang = langs[sub.language_id]
    bdir = str(DATA / "builds" / sub.id)
    res = compile_source(lang, sub.source_path, bdir)
    store.save_build(sub.id, res.ok, bdir, res.compile_s, res.log, res.files, list(res.cmd))
    return store.build(sub.id)


class Runner:
    """Executes RunSpecs for one profile and turns RawRuns into RunRecords."""

    def __init__(self, store: Store, profile_name: str):
        self.store = store
        self.prof = load_profile(profile_name)
        self.backend = get_backend(self.prof["backend"], self.prof)
        self.cpu = self.prof.get("cpu")
        self.perf = bool(self.prof.get("perf", True))

    def execute(self, sub: Submission, test: TestCase, problem: Problem, build: dict, limits: Limits, *,
                rep: int, experiment_id=None, order_idx=0, seed=None, job_id=None, extra=None) -> RunRecord:
        spec = RunSpec(sub.id, test.id, rep, tuple(build["cmd"]), dict(build["files"]), test.input_path or None,
                       limits, self.prof["name"], self.backend.name)
        before = hw_state(self.cpu)
        exp_nt = self.prof.get("expect_no_turbo")
        flags = []
        if exp_nt is not None and before.get("no_turbo") is not None and before["no_turbo"] != exp_nt:
            flags.append("turbo_mismatch")
        smp = Sampler(self.cpu, float(self.prof.get("sample_ms", 50)) / 1000)
        t0 = time.time()
        with smp:
            raw = self.backend.run(spec, self.perf)
        ok = None
        if raw.sandbox_status is None and test.answer_path:
            ok = check_output(problem.checker, raw.stdout, test.answer_path)
        x = raw.extra
        rec = RunRecord(
            run_id=uuid.uuid4().hex, submission_id=sub.id, test_id=test.id, rep=rep, profile=self.prof["name"],
            backend=self.backend.name, experiment_id=experiment_id, order_idx=order_idx, seed=seed, started_at=t0,
            wall_s=raw.wall_s, cpu_s=raw.cpu_s, cpu_user_s=raw.cpu_user_s, cpu_sys_s=raw.cpu_sys_s,
            task_clock_ms=x.get("task_clock_ms"), cycles=x.get("cycles"), instructions=x.get("instructions"),
            pct_running=x.get("pct_running"), mem_peak_kb=raw.mem_peak_kb, exit_code=raw.exit_code, signal=raw.signal,
            sandbox_status=raw.sandbox_status, oom_killed=raw.oom_killed,
            output_sha1=hashlib.sha1(raw.stdout).hexdigest(), checker_ok=ok,
            hw_before=before, hw_after=smp.result,
            extra={**{k: v for k, v in x.items() if k not in ("cycles", "instructions", "task_clock_ms", "pct_running")},
                   "stderr_head": raw.stderr_head, "flags": flags, **(extra or {})})
        self.store.add_run(rec, job_id=job_id)
        if self.prof.get("cooldown_s"):
            time.sleep(float(self.prof["cooldown_s"]))
        return rec


def judge_submission(store: Store, sub_id: str, profile_name: str = "default", policy_name: str = "cpu_fixed",
                     policy_params: dict | None = None, job_id: int | None = None, log=print) -> dict:
    langs = load_languages()
    sub = store.submission(sub_id)
    if sub is None:
        raise KeyError(f"no submission {sub_id!r}")
    problem = load_problem(sub.problem_id)
    lang = langs[sub.language_id]
    build = ensure_build(store, sub, langs)
    if not build["ok"]:
        log(f"{sub.id}: compile error\n{build['log'][-1500:]}")
        return {"verdict": "CE", "tests": []}
    policy = make_policy(policy_name, policy_params)
    runner = Runner(store, profile_name)
    limits = sandbox_limits(problem, lang)
    results = []
    for test in problem.tests:
        ctx = JudgeContext(problem, test, lang, problem.tl_ms / 1000)
        reps = iter(range(10_000))
        fetch = lambda n: [runner.execute(sub, test, problem, build, limits, rep=next(reps), job_id=job_id)
                           for _ in range(n)]
        d, used = judge_test(policy, ctx, fetch)
        store.add_evaluations([{"policy": policy.name, "policy_params_json": json.dumps(policy.params),
                                "submission_id": sub.id, "test_id": test.id, "profile": profile_name, "job_id": job_id,
                                "verdict": d.verdict, "runs_used": len(used), "run_ids_json": json.dumps([r.run_id for r in used]),
                                "tl_s": ctx.tl_s, "confidence": d.confidence, "created_at": time.time()}])
        cpu = [r.cpu_s for r in used if r.cpu_s is not None]
        log(f"  {test.id:8s} {d.verdict:4s} runs={len(used)} cpu={'/'.join(f'{c * 1000:.0f}' for c in cpu)}ms "
            f"TL={problem.tl_ms}ms mem={used[0].mem_peak_kb}KB" + (f" flags={used[0].extra['flags']}" if used[0].extra.get("flags") else ""))
        results.append({"test": test.id, "verdict": d.verdict, "runs": len(used), "detail": d.detail})
    v = submission_verdict([r["verdict"] for r in results])
    return {"verdict": v, "tests": results}


def work(store: Store, once: bool = False, poll_s: float = 1.0, log=print):
    """Process queued jobs (single worker by design: concurrency is itself a noise factor)."""
    while True:
        job = store.claim_job()
        if job is None:
            if once:
                return
            time.sleep(poll_s)
            continue
        log(f"job {job['id']}: {job['submission_id']} profile={job['profile']} policy={job['policy']}")
        try:
            r = judge_submission(store, job["submission_id"], job["profile"], job["policy"],
                                 json.loads(job["policy_params_json"] or "{}"), job_id=job["id"], log=log)
            store.finish_job(job["id"], verdict=r["verdict"])
            log(f"job {job['id']}: {r['verdict']}")
        except Exception as e:  # keep the worker alive; the job records the error
            store.finish_job(job["id"], error=repr(e))
            log(f"job {job['id']}: ERROR {e!r}")


def file_sha1(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha1(f.read()).hexdigest()


def new_submission(store: Store, problem_id: str, lang_id: str, source: str, sid: str | None = None, **meta) -> Submission:
    src = os.path.abspath(source)
    sha = file_sha1(src)
    sub = Submission(sid or f"{problem_id}-{lang_id}-{sha[:8]}", problem_id, lang_id, src, sha,
                     meta.get("label"), meta.get("expected_class"), meta.get("note"))
    load_problem(problem_id)            # fail early on an unknown problem
    if lang_id not in load_languages():
        raise KeyError(f"unknown language {lang_id!r}")
    store.add_submission(sub)
    return store.submission(sub.id)
