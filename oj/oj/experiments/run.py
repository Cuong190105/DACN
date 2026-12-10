"""Run an experiment plan through the same core as judging (replaces oj-lab/known/runner.py `judge`).
Only measurements and correctness are stored; verdicts come later from `oj replay`."""
from __future__ import annotations

import os
import platform
import signal
import subprocess
import time

from ..config import profile as load_profile
from ..core.problems import load_problem
from ..lang.registry import load_languages
from ..measure.hwstate import NO_TURBO, cool_down, hw_state, msr_reader, rd, set_no_turbo
from ..store.db import Store
from ..worker.worker import Runner, compile_box_for, ensure_build, sandbox_limits
from .plan import Plan, segment_order, select, skipped


def machine_info() -> dict:
    def sh(c):
        try:
            return subprocess.run(c, capture_output=True, text=True, timeout=5).stdout.strip()
        except Exception:
            return None
    return {"node": platform.node(), "kernel": platform.release(), "python": platform.python_version(),
            "cpu": next((l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name")), None),
            "isolate": sh(["isolate", "--version"]), "no_turbo": rd(NO_TURBO, int)}


def power_ok() -> str | None:
    """Why the machine is not in a measurable power state, or None. Power-saving profiles made programs ~3x slower
    and on battery the laptop switched performance -> balanced by itself (oj_context.md 14, 04/12)."""
    hw = hw_state(None)
    if hw.get("platform_profile") not in (None, "performance"):
        return f"platform profile is {hw['platform_profile']!r}, not 'performance'"
    if hw.get("ac_online") == 0:
        return "on battery: plug in the charger"
    return None


def run_plan(store: Store, plan: Plan, check_only: bool = False, log=print) -> None:
    n_old = 0 if check_only else store.next_order_idx(plan.id)
    if n_old:   # a rerun would append a second, interleaved copy (pilot-repeat-1: aborted try + full run)
        raise RuntimeError(f"experiment {plan.id!r} already has {n_old} runs: change `id:` in the plan")
    langs = load_languages()
    subs = [store.submission(s) for s in select([s.id for s in store.submissions()], plan.submissions)]
    items = []
    cbox = compile_box_for(load_profile(plan.segments[0]))
    for sub in subs:
        b = ensure_build(store, sub, langs, cbox)
        if not b["ok"]:
            raise RuntimeError(f"{sub.id} does not compile:\n{b['log'][-800:]}")
        prob = load_problem(sub.problem_id)
        for t in prob.tests:
            if skipped(plan, sub.id, t.idx):
                continue
            items.append((sub, t, prob, b, sandbox_limits(prob, langs[sub.language_id])))
    profs = {p: load_profile(p) for p in plan.segments}
    if check_only:      # one run each on every profile of the plan, current settings, NOT stored in the experiment
        for seg in dict.fromkeys(plan.segments):
            r = Runner(store, seg)
            log(f"== {seg} ({r.node_id})")
            for sub, t, prob, b, lim in items:
                rec = r.execute(sub, t, prob, b, lim, rep=0, experiment_id=f"{plan.id}#check")
                log(f"{sub.id:14s} {t.id:8s} status={rec.sandbox_status or 'OK':3s} correct={rec.checker_ok} "
                    f"cpu={rec.cpu_s and rec.cpu_s * 1000:.0f}ms mem={rec.mem_peak_kb}KB pct_running={rec.pct_running} "
                    f"{rec.extra.get('stderr_head', '')[:80]}")
        return
    needs_root = any(p.get("set_no_turbo") is not None for p in profs.values())
    if needs_root and not os.access(NO_TURBO, os.W_OK):
        raise PermissionError("a segment profile sets no_turbo: run with sudo")
    if any(p.get("cpu") is not None for p in profs.values()) and msr_reader(next(p["cpu"] for p in profs.values() if p.get("cpu") is not None)) is None:
        log("note: MSR 0x64F not readable (run with sudo to record limit reasons)")
    if (why := power_ok()):
        raise RuntimeError(f"not starting: {why}")
    store.add_experiment(plan.id, plan.raw, plan.seed, machine_info(), plan.note)
    turbo0 = rd(NO_TURBO, int)
    def _term(signum, frame):            # kill/systemctl stop: raise, so the finally below restores no_turbo
        raise KeyboardInterrupt(f"signal {signum}")
    prev_term = signal.signal(signal.SIGTERM, _term)
    order_idx = store.next_order_idx(plan.id)
    bad = 0
    try:
        for seq, seg in enumerate(plan.segments):
            prof = profs[seg]
            order = segment_order(items, plan.reps, plan.seed, seq)
            log(f"== segment {seq + 1}/{len(plan.segments)}: profile {seg}, {len(order)} runs")
            if prof.get("set_no_turbo") is not None:
                set_no_turbo(int(prof["set_no_turbo"]))
            cool = cool_down(plan.cool["to"], plan.cool["min"], plan.cool["max"], log)
            if (why := power_ok()):     # stop rather than store runs in another power state (finally restores no_turbo)
                raise RuntimeError(f"stopped before segment {seq + 1}: {why}")
            runner = Runner(store, seg)
            t0 = time.time()
            for k, (sub, t, prob, b, lim) in enumerate(order):
                rec = runner.execute(sub, t, prob, b, lim, rep=k, experiment_id=plan.id, order_idx=order_idx, seed=plan.seed,
                                     extra={"segment": seg, "seg_seq": seq, "t_in_seg": round(time.time() - t0, 2),
                                            "note": plan.note, **cool})
                order_idx += 1
                bad = bad + 1 if rec.sandbox_status or rec.checker_ok is False else 0
                if bad >= 5:
                    raise RuntimeError(f"5 consecutive failed runs; last {sub.id} {t.id} {rec.sandbox_status} {rec.extra.get('stderr_head', '')[:200]}")
                if k % 10 == 0 or rec.sandbox_status or rec.checker_ok is False:
                    pl1 = (rec.hw_after.get("limit_frac") or {}).get("PL1")
                    log(f"[{seg} {k + 1}/{len(order)} {time.time() - t0:6.0f}s] {sub.id:14s} {t.idx} "
                        f"cpu={rec.cpu_s and rec.cpu_s * 1000:.0f}ms ok={rec.checker_ok} st={rec.sandbox_status} PL1={pl1}")
        store.finish_experiment(plan.id)
    finally:
        if turbo0 is not None and rd(NO_TURBO, int) != turbo0:
            set_no_turbo(turbo0)
            log(f"restored no_turbo={turbo0}")
        signal.signal(signal.SIGTERM, prev_term)
