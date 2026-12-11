"""Worker: compile once, run tests through a backend, record raw runs, let the policy decide."""
from __future__ import annotations

import hashlib
import json
import os
import socket
import threading
import time
import uuid
from dataclasses import replace
from pathlib import Path

from ..config import DATA, profile as load_profile
from ..core.limits import resolve as resolve_tl
from ..core.models import JudgeContext, Limits, Problem, RunRecord, RunSpec, Submission, TestCase
from ..core.problems import check_output, load_problem
from ..lang.registry import compile_source, fill_run_cmd, load_languages
from ..measure.hwstate import Sampler, busy_between, cpu_ticks, hw_state, l2_peers
from ..sandbox.base import get_backend
from ..store.db import Store
from ..verdict.engine import judge_test, submission_verdict
from ..verdict.policies import make_policy

SANDBOX_TIME_FACTOR = 3.0   # research default: sandbox limit = 3 x the verdict threshold, so slow runs are measured
SANDBOX_TIME_PAD_S = 1.0
# Routing of results that depend on the node type to the reference node type (oj_context.md 15.10-15.12).
# symmetric band (node of unknown speed): a time within +-30% of the scaled limit is not a decision (node-pe-1: the
#   canary factor missed a program's own factor by > 30% in 13% of the cells). node-pe-2: not enough, programs were
#   up to 3x off the factor (hash tables on E cores 4.9x slower than on P, canaries 1.64x).
# one-sided (node slower than the reference, TL scale > 1): every TLE is re-decided, and every AC with a test at
#   >= (1 - 0.2) x the limit; only an AC well inside the limit stands. A node faster than the reference mirrors it.
#   Safe while no program is relatively faster on this node than the factor says by more than 1 - margin
#   (min E/P 1.34 vs k 1.64 x 0.8 = 1.32 on node-pe-1/2). Fixed after node-pe-2, confirmed or not by node-pe-3.
#   node-stress-2 (15.14) broke that premise: a 15 KB automaton ran on E only 0.68 x k slower than on P, and the
#   one-sided rule judged a should-be TLE as AC in half the draws. A threshold from latency canaries (r_min) passed
#   the registered test but one program sat 2.8% below it. Kept as route rule 'margin' to reproduce node-pe-1..3.
# screen (default): this node settles only the rejections that do not depend on time (WA, RE, MLE, OLE, CE); every
#   AC and TLE is decided on the reference. Right whatever the program's own speed ratio, as long as its output does
#   not depend on its own speed (not so for a program that reads the clock, e.g. stops a search near the TL: on a
#   slower node it may print a WA where the reference gives AC). Pass/fail (ICPC) only:
#   with several errors any of them may be the judgment (ICPC WF 2024 Judging Notes, item 3), so a WA found here
#   stands even if the reference would have stopped at an earlier TLE. Partial scoring per test would need every
#   test on the reference.
# Under every rule, a CE from a compile that hit its time limit is not settled off the reference: compile time
#   depends on the node too, and the TL scale does not cover it. The reference compiles again (ensure_build).
ROUTE_MARGIN = 0.30
ROUTE_MARGIN_ONE_SIDED = 0.20
ROUTE_RULES = ("screen", "margin")
TIMING_VERDICTS = ("AC", "TLE")


def route_direction(scale: float) -> str:
    """'slower' / 'faster' than the reference by its TL scale; 'both' when equal (no calibration)."""
    return "slower" if scale > 1 else "faster" if scale < 1 else "both"


def route_kill_factor(margin: float | None, direction: str) -> float:
    """Sandbox factor a routing worker needs: see past the band on the TLE side, unless every TLE is re-decided."""
    if not margin or direction in ("slower", "screen"):
        return 0.0
    return (1 + margin) * 1.1


def sandbox_limits(problem: Problem, lang, prof: dict | None = None, min_factor: float = 0.0) -> Limits:
    """Research profiles let a slow run finish (3 x TL + 1 s) to measure its real cost. A contest profile
    (sandbox_time_factor ~1.1) kills it just past the threshold: a TLE then costs ~TL, not 3 x TL.
    min_factor: a routing worker must see past its borderline band (a run killed inside it decides nothing)."""
    prof = prof or {}
    factor = max(min_factor, float(prof.get("sandbox_time_factor", SANDBOX_TIME_FACTOR)))
    pad = float(prof.get("sandbox_time_pad_s", SANDBOX_TIME_PAD_S))
    t = problem.tl_ms / 1000 * max(1.0, lang.tl_mult) * factor + pad
    return Limits(time_s=t, wall_s=2 * t + 2, mem_kb=problem.ml_kb * 2 + lang.mem_extra_kb, procs=lang.procs,
                  fsize_kb=problem.ol_kb)


def compile_box_for(prof: dict) -> int | None:
    """Box used to compile: profile `compile_box`, else run box + 100. The direct backend (measurement
    only, trusted sources) compiles on the host."""
    if prof.get("backend") != "isolate":
        return None
    return int(prof.get("compile_box", int(prof.get("box", 1)) + 100))


def build_usable(b: dict | None) -> bool:
    """Whether this worker can reuse a stored build. Not a compile that hit its time limit (it depends on the node's
    speed and load). Its directory must exist here and, for a good build, every artifact too: workers on several
    machines share the database, and a machine whose own compile failed keeps an empty directory at the same path
    after another machine stored the good build."""
    if not b or b.get("timed_out") or not Path(b["build_dir"]).exists():
        return False
    return not b["ok"] or (bool(b["files"]) and all(Path(p).exists() for p in b["files"].values()))


def ensure_build(store: Store, sub: Submission, langs, compile_box: int | None = None) -> dict:
    """The submission's build: compiled once, then reused by every worker that shares the database and the build
    directory (build_usable). A compile that hit its time limit is never reused, so a worker that needs the build
    (the reference, after a non-reference node routed that CE) compiles again."""
    b = store.build(sub.id)
    if build_usable(b):
        return b
    src = Path(sub.source_path)
    if not src.exists():        # submitted through another machine (path is theirs): the DB has the text
        text = store.source_text(sub.source_sha1)
        if text is None:
            raise FileNotFoundError(f"source of {sub.id} is neither at {sub.source_path} nor in the database")
        src = DATA / "sources" / src.name
        src.parent.mkdir(parents=True, exist_ok=True)
        if not src.exists():
            src.write_text(text)
    lang = langs[sub.language_id]
    bdir = str(DATA / "builds" / sub.id)
    res = compile_source(lang, str(src), bdir, compile_box)
    store.save_build(sub.id, res.ok, bdir, res.compile_s, res.log, res.files, list(res.cmd), timed_out=res.timed_out)
    return store.build(sub.id)


def jvm_heap_mb(lang, problem: Problem, prof: dict) -> int | None:
    """JVM heap for {heap_mb} in a run command (languages.yaml). Research profiles: the language's fixed heap_mb.
    A profile with heap_from_ml (contest): the problem's memory limit minus heap_reserve_mb, at least 32 MB."""
    if prof.get("heap_from_ml"):
        return max(32, problem.ml_kb // 1024 - lang.heap_reserve_mb)
    return lang.heap_mb


class Runner:
    """Executes RunSpecs for one profile and turns RawRuns into RunRecords."""

    def __init__(self, store: Store, profile_name: str, overrides: dict | None = None):
        self.store = store
        self.prof = {**load_profile(profile_name), **(overrides or {})}
        self.backend = get_backend(self.prof["backend"], self.prof)
        self.cpu = self.prof.get("cpu")
        self.perf = bool(self.prof.get("perf", True))
        self.langs = load_languages()
        from .health import worker_key
        self.node_id = worker_key(self.prof)

    def command(self, sub: Submission, problem: Problem, build: dict) -> tuple[tuple[str, ...], int | None]:
        """The build's command with the JVM heap filled in, and that heap (None: the command has no {heap_mb})."""
        cmd = tuple(build["cmd"])
        if not any("{heap_mb}" in c for c in cmd):
            return cmd, None
        heap = jvm_heap_mb(self.langs[sub.language_id], problem, self.prof)
        return fill_run_cmd(cmd, heap), heap

    def execute(self, sub: Submission, test: TestCase, problem: Problem, build: dict, limits: Limits, *,
                rep: int, experiment_id=None, order_idx=0, seed=None, job_id=None, extra=None) -> RunRecord:
        cmd, heap = self.command(sub, problem, build)
        spec = RunSpec(sub.id, test.id, rep, cmd, dict(build["files"]), test.input_path or None,
                       limits, self.prof["name"], self.backend.name)
        before = hw_state(self.cpu)
        exp_nt = self.prof.get("expect_no_turbo")
        flags = []
        if exp_nt is not None and before.get("no_turbo") is not None and before["no_turbo"] != exp_nt:
            flags.append("turbo_mismatch")
        # sample: false (contest profiles) skips the sampler thread; hw_before is still recorded
        smp = Sampler(self.cpu if self.prof.get("sample", True) else None, float(self.prof.get("sample_ms", 50)) / 1000)
        peers = l2_peers(self.cpu)          # busy share of the CPUs sharing this CPU's L2, over the run
        ticks0 = cpu_ticks(peers)
        t0 = time.time()
        with smp:
            raw = self.backend.run(spec, self.perf)
        peers_busy = busy_between(ticks0, cpu_ticks(peers))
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
                   "stderr_head": raw.stderr_head, "flags": flags, "l2_peers_busy": peers_busy,
                   **({"heap_mb": heap} if heap else {}), **(extra or {})},
            node_id=self.node_id)
        self.store.add_run(rec, job_id=job_id)
        if self.prof.get("cooldown_s"):
            time.sleep(float(self.prof["cooldown_s"]))
        return rec


def judge_submission(store: Store, sub_id: str, profile_name: str = "default", policy_name: str = "cpu_fixed",
                     policy_params: dict | None = None, job_id: int | None = None, log=print,
                     overrides: dict | None = None, route_margin: float | None = None,
                     route_dir: str = "both") -> dict:
    """overrides: per-worker profile keys (box, cpu, compile_box), so N workers share one profile.
    route_margin, route_dir: this worker's results near TL are re-decided elsewhere (work()); unless every TLE is
    (route_dir 'slower'), runs may go past (1 + margin) x TL, so a time outside the band is measured, not cut off.
    Each test result carries `ratio`: median CPU time of its runs / TL."""
    langs = load_languages()
    sub = store.submission(sub_id)
    if sub is None:
        raise KeyError(f"no submission {sub_id!r}")
    problem = load_problem(sub.problem_id)
    lang = langs[sub.language_id]
    runner = Runner(store, profile_name, overrides)
    build = ensure_build(store, sub, langs, compile_box_for(runner.prof))
    if not build["ok"]:
        log(f"{sub.id}: compile error\n{build['log'][-1500:]}")
        return {"verdict": "CE", "tests": [], "compile_log": build["log"], "compile_timeout": bool(build.get("timed_out"))}
    policy = make_policy(policy_name, policy_params)
    # per-worker TL scale from canary calibration (oj.worker.health): a slower worker gets a proportionally larger TL
    scale = float(runner.prof.get("tl_scale", 1.0))
    # TL for this (problem, language): oj.core.limits.resolve (lang_limits > problem.yaml > multiplier > problem)
    tl_ms, lang, tl_source = resolve_tl(store, problem, lang, runner.prof)
    eff_ms = int(round(tl_ms * scale))
    scaled = replace(problem, tl_ms=eff_ms)
    limits = sandbox_limits(scaled, lang, runner.prof, route_kill_factor(route_margin, route_dir))
    stop_on_fail = bool(runner.prof.get("stop_on_fail", False))
    # recorded with every run, so that a replay (what-if scoreboard) judges with the same threshold
    run_extra = {"tl_ms": eff_ms, "tl_source": tl_source, "tl_lang_mult": lang.tl_mult}
    if scale != 1.0:
        run_extra["tl_scale"] = scale
    results = []
    for i, test in enumerate(problem.tests):
        ctx = JudgeContext(problem, test, lang, eff_ms / 1000)
        reps = iter(range(10_000))
        fetch = lambda n: [runner.execute(sub, test, problem, build, limits, rep=next(reps), job_id=job_id,
                                          extra=run_extra) for _ in range(n)]
        d, used = judge_test(policy, ctx, fetch, sleep=time.sleep)
        store.add_evaluations([{"policy": policy.name, "policy_params_json": json.dumps(policy.params),
                                "submission_id": sub.id, "test_id": test.id, "profile": profile_name, "job_id": job_id,
                                "verdict": d.verdict, "runs_used": len(used), "run_ids_json": json.dumps([r.run_id for r in used]),
                                "tl_s": ctx.tl_s, "confidence": d.confidence, "created_at": time.time()}])
        cpu = [r.cpu_s for r in used if r.cpu_s is not None]
        log(f"  {test.id:8s} {d.verdict:4s} runs={len(used)} cpu={'/'.join(f'{c * 1000:.0f}' for c in cpu)}ms "
            f"TL={eff_ms}ms ({tl_source}) mem={used[0].mem_peak_kb}KB" + (f" flags={used[0].extra['flags']}" if used[0].extra.get("flags") else ""))
        ratio = sorted(cpu)[len(cpu) // 2] / ctx.tl_s if cpu and ctx.tl_s else None
        results.append({"test": test.id, "verdict": d.verdict, "runs": len(used), "detail": d.detail, "ratio": ratio})
        if stop_on_fail and d.verdict != "AC":
            # ICPC-style: the first failing test decides; the remaining tests are not run
            results += [{"test": t.id, "verdict": "SKIPPED", "runs": 0, "detail": {}} for t in problem.tests[i + 1:]]
            break
    v = submission_verdict([r["verdict"] for r in results if r["verdict"] != "SKIPPED"])
    return {"verdict": v, "tests": results}


def borderline_tests(result: dict, margin: float, direction: str = "both") -> list[str]:
    """Tests whose verdict this node cannot settle, so it is re-decided on the reference node type (node-pe-1/2: the
    cost ratio between two programs itself shifts between P and E cores, by up to 3x against the canary factor).
    both: time within +-margin of TL. slower (this node is slower than the reference): every TLE, and an AC at
    >= (1 - margin) x TL. faster: every AC, and a TLE at <= (1 + margin) x TL. Any judged test counts, not only the
    failing one: a test passed by a hair here may fail on the reference.
    screen: the result's verdict decides, not each test: an AC or TLE is not settled here (its AC/TLE tests are
    listed), any other verdict is.
    Every direction: a CE from a compile that hit its time limit is not settled here (['compile timeout'])."""
    if result.get("compile_timeout"):
        return ["compile timeout"]
    if direction == "screen":
        if result.get("verdict") not in TIMING_VERDICTS:
            return []
        return [t["test"] for t in result.get("tests", []) if t["verdict"] in TIMING_VERDICTS] or [result["verdict"]]

    def unsettled(t):
        x, v = t.get("ratio"), t["verdict"]
        if v not in ("AC", "TLE"):
            return False
        if direction == "slower":
            return v == "TLE" or (x is not None and x >= 1 - margin)
        if direction == "faster":
            return v == "AC" or (x is not None and x <= 1 + margin)
        return x is not None and abs(x - 1) <= margin
    return [t["test"] for t in result.get("tests", []) if unsettled(t)]


class Heartbeat:
    """Extends the job lease from a background thread (own DB connection) while the job is judged, so a
    long compile or a slow test does not let the lease expire. `lost` is set if another worker took over."""

    def __init__(self, db_path, jid: int, worker_id: str, lease_s: float):
        self.args = (db_path, jid, worker_id, lease_s)
        self.stop, self.lost = threading.Event(), False
        self.th = threading.Thread(target=self._loop, daemon=True)

    def _loop(self):
        db_path, jid, wid, lease_s = self.args
        st = Store(db_path, init=False)
        try:
            while not self.stop.wait(lease_s / 3):
                if not st.heartbeat(jid, wid, lease_s):
                    self.lost = True
                    return
        finally:
            st.db.close()

    def __enter__(self):
        self.th.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.th.join()
        return False


def default_worker_id(box: int | None) -> str:
    return f"{socket.gethostname()}:{os.getpid()}" + (f":box{box}" if box is not None else "")


def work(store: Store, once: bool = False, poll_s: float = 1.0, log=print, worker_id: str | None = None,
         overrides: dict | None = None, lease_s: float = 60, max_attempts: int = 3, health_profile: str = "contest",
         canary: bool = True, canary_every_jobs: int = 25, canary_interval_s: float = 300, tolerance: float = 0.05,
         scale_tl: bool = True, quarantine_poll_s: float = 30, node_class: str | None = None,
         reference_class: str | None = None, route_margin: float | None = None, route_rule: str = "screen",
         route_defer_s: float = 2.0):
    """Process queued jobs. Several workers may share the database, each with its own box (and CPU):
    concurrency on one machine is itself a noise factor, so research runs keep one worker.

    Health (oj.worker.health): with a calibration for this worker (oj calibrate), canaries run at start, every
    `canary_every_jobs` jobs and every `canary_interval_s` s. A failed check quarantines the worker (no job is
    claimed; the jobs it finished since its last good check are marked suspect) until a check passes again.

    Node types (oj_context.md 15.10): a worker of `node_class` takes jobs without a class and jobs of its class.
    When it is not the `reference_class`, a result this node cannot settle is not published (borderline_tests).
    route_rule 'screen' (default): every AC and TLE is not settled here. 'margin' (node-pe-1..3 only, not safe:
    oj_context.md 15.14): one-sided when its TL scale says it is slower or faster than the reference, a +-band
    otherwise. A job for the
    reference class is queued first (the contestant sees PENDING, never the provisional verdict) and its result
    replaces this one. Without a reference worker running, such jobs wait. route_margin None: the default for the
    direction (ROUTE_MARGIN_ONE_SIDED or ROUTE_MARGIN). route_defer_s: a non-reference worker takes a new job without a
    class only after it has waited this long, so an idle reference worker takes it first (an AC or TLE judged here is
    judged again on the reference: both nodes' time, and a later verdict); jobs of its own class and jobs whose lease
    expired are taken at once."""
    from .health import CanaryRunner, Health, baseline, reference, tl_scale, worker_key
    overrides = dict(overrides or {})
    wid = worker_id or default_worker_id(overrides.get("box"))
    if overrides.get("box") is not None:      # take the box locks now: a clash fails at start, not mid-job
        from ..sandbox.isolate import lock_box
        lock_box(int(overrides["box"]))
        lock_box(int(overrides.get("compile_box", int(overrides["box"]) + 100)))
    routing = bool(node_class and reference_class and node_class != reference_class)
    health, scale = None, 1.0
    if canary:
        hr = Runner(store, health_profile, overrides)
        key = worker_key(hr.prof)
        base = baseline(store, key)
        health = Health(store, CanaryRunner(hr, compile_box_for(hr.prof)).run, key, wid, base, tolerance, log)
        if not base:
            log(f"worker {wid}: no calibration for {key} (run `oj calibrate`): no health checks, TL scale 1")
        elif scale_tl:
            scale, info = tl_scale(base, reference(store))
            if "ratios" in info:
                log(f"worker {wid}: TL scale {scale:.3f} vs reference (canary ratios "
                    + ", ".join(f"{k} {v:.3f}" for k, v in info["ratios"].items()) + ")")
                if (info["clamped"] or info["uneven"] or abs(scale - 1) > 0.15) and not routing:
                    log(f"worker {wid}: WARNING this worker differs from the reference by more than one TL factor "
                        "can correct (compute- and memory-bound programs scale differently); use identical machines "
                        "or give it a --node-class with a --reference-class, so borderline results are re-decided")
                if info["clamped"]:
                    log(f"worker {wid}: WARNING TL scale clamped from {info['raw']:.3f}: outside the range a factor "
                        "can be trusted at all")
    overrides["tl_scale"] = scale
    if route_rule not in ROUTE_RULES:
        raise ValueError(f"route_rule {route_rule!r}: one of {', '.join(ROUTE_RULES)}")
    if route_rule == "screen":
        route_dir, route_margin = "screen", None
    else:
        route_dir = route_direction(scale)
        if route_margin is None:
            route_margin = ROUTE_MARGIN if route_dir == "both" else ROUTE_MARGIN_ONE_SIDED
    if routing:
        rule = {"screen": "WA/RE/MLE/OLE/CE settled here, every AC and every TLE",
                "both": f"results within ±{route_margin or 0:.0%} of TL",
                "slower": f"every TLE and every AC at >= {1 - (route_margin or 0):.0%} of TL",
                "faster": f"every AC and every TLE at <= {1 + (route_margin or 0):.0%} of TL"}[route_dir]
        log(f"worker {wid}: node class {node_class}, reference {reference_class}, rule {route_rule}"
            + (f" ({route_dir} than the reference)" if route_rule == "margin" else "")
            + f": {rule} re-decided on {reference_class}")
        if route_rule == "margin":
            log(f"worker {wid}: WARNING route rule 'margin' is not safe: a program can run on this node relatively "
                "faster than the margin allows (node-stress-2: a should-be TLE judged AC). Use it only to reproduce "
                "the node-pe experiments; contests use the default rule 'screen'")
    log(f"worker {wid} started" + (f" ({overrides})" if overrides else ""))
    if health:
        health.event("start", {"overrides": overrides, "calibrated": health.enabled, "node_class": node_class,
                               "reference_class": reference_class, "route_margin": route_margin if routing else None,
                               "route_dir": route_dir if routing else None,
                               "route_rule": route_rule if routing else None})
    jobs_since, last_check, quarantined = 0, 0.0, False
    while True:
        if health and health.enabled and (quarantined or jobs_since >= canary_every_jobs or last_check == 0
                                          or time.time() - last_check >= canary_interval_s):
            ok, ratios = health.check()
            last_check, jobs_since = time.time(), 0
            if not ok:
                if not quarantined:
                    n = health.mark_suspect(health.last_ok)
                    health.event("quarantine", {"ratios": ratios, "suspect_jobs": n})
                    log(f"worker {wid}: canary off its baseline {ratios}: QUARANTINED, {n} recent job(s) marked suspect")
                quarantined = True
                if once:
                    return
                time.sleep(quarantine_poll_s)
                continue
            if quarantined:
                health.event("resume", {"ratios": ratios})
                log(f"worker {wid}: canary back to baseline {ratios}: resuming")
                quarantined = False
        job = store.claim_job(wid, lease_s, max_attempts, node_class=node_class,
                              defer_s=route_defer_s if routing else 0.0)
        if job is None:
            if once:
                return
            time.sleep(poll_s)
            continue
        jobs_since += 1
        log(f"job {job['id']}: {job['submission_id']} profile={job['profile']} policy={job['policy']} "
            f"attempt={job['attempts']}")
        with Heartbeat(store.path, job["id"], wid, lease_s) as hb:
            try:
                r = judge_submission(store, job["submission_id"], job["profile"], job["policy"],
                                     json.loads(job["policy_params_json"] or "{}"), job_id=job["id"], log=log,
                                     overrides=overrides, route_margin=route_margin if routing else None,
                                     route_dir=route_dir)
                verdict, error = r["verdict"], None
            except Exception as e:  # keep the worker alive; the job records the error
                verdict, error, r = None, repr(e), {}
        near = borderline_tests(r, route_margin, route_dir) if routing and not hb.lost else []
        if hb.lost:
            done = False
        elif near:      # one transaction: routed once, and the latest job is the pending one, never this verdict
            j2 = store.finish_and_route(job["id"], verdict, error, wid, dict(
                sid=job["submission_id"], profile=job["profile"], policy=job["policy"],
                params=json.loads(job["policy_params_json"] or "{}"), user_id=job["user_id"],
                priority=job["priority"] + 1, node_class=reference_class, parent_job=job["id"]))
            done = j2 is not None
            if done:
                log(f"job {job['id']}: {verdict} on {node_class} not settled here ({', '.join(near)}): "
                    f"job {j2} re-decides it on {reference_class}")
        else:
            done = store.finish_job(job["id"], verdict=verdict, error=error, worker_id=wid)
        if not done:
            log(f"job {job['id']}: lease lost, result discarded (another worker owns it)")
        else:
            log(f"job {job['id']}: {verdict or 'ERROR ' + str(error)}")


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
