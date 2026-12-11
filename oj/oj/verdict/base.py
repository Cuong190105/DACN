"""Policy interface and the non-time part of a verdict, shared by every policy.

A policy is a PURE function of stored runs: same runs + same params -> same Decision.
Only the time dimension differs between policies; RE/MLE/WA are decided identically."""
from __future__ import annotations

import statistics as st
from typing import Callable, Protocol

from ..core.models import Decision, JudgeContext, RunRecord

SIGXFSZ = 25    # sent by the kernel when a write exceeds the sandbox file-size limit (isolate --fsize)
JVM_OOM = "java.lang.OutOfMemoryError"  # the JVM ran out of the heap it was given (languages.yaml heap_mb)


class Policy(Protocol):
    name: str
    params: dict

    def decide(self, runs: list[RunRecord], ctx: JudgeContext) -> Decision: ...


def hard_outcome(run: RunRecord, ctx: JudgeContext) -> str | None:
    """Verdict that does not depend on a time threshold, or None.
    Sandbox TO (killed at the WIDE sandbox limit) is TLE under any policy."""
    if run.sandbox_status == "XX":
        raise RuntimeError(f"sandbox internal error in run {run.run_id}")
    if run.sandbox_status == "TO":
        return "TLE"
    if run.signal == SIGXFSZ or (run.extra or {}).get("output_limit"):
        return "OLE"
    if run.oom_killed or (run.mem_peak_kb is not None and run.mem_peak_kb > ctx.problem.ml_kb):
        return "MLE"
    if run.exit_code not in (None, 0) and JVM_OOM in ((run.extra or {}).get("stderr_head") or ""):
        return "MLE"        # heap sized from the memory limit (contest profiles): out of heap = out of memory
    if run.sandbox_status in ("RE", "SG") or (run.exit_code not in (None, 0)):
        return "RE"
    return None


def finish(run: RunRecord, time_ok: bool) -> str:
    """Time verdict first (a program over TL is TLE whatever it printed), then WA."""
    if not time_ok:
        return "TLE"
    return "WA" if run.checker_ok is False else "AC"


def is_dirty(run: RunRecord, pl1_max: float = 0.5) -> bool:
    """A run whose measurement is suspect: counters multiplexed, or the PL1 power limit was
    active most of the time (the cross-submission slowdown measured in oj_context.md §11)."""
    if not run.clean:
        return True
    lf = (run.hw_after or {}).get("limit_frac") or {}
    return lf.get("PL1", 0) > pl1_max


def threshold(ctx: JudgeContext, params: dict, measure: str, mult: float = 1.0) -> float:
    """tl_mode=abs: problem TL (s) x mult, converted by `rate` (units/s) for counter measures.
    tl_mode=rel: r x the reference median of the same measure (replay of near-threshold cases)."""
    if params.get("tl_mode", "abs") == "rel":
        ref = (ctx.ref or {}).get(measure)
        if ref is None:
            raise ValueError(f"tl_mode=rel needs a reference value of {measure!r}")
        return float(params["r"]) * ref * mult
    rate = 1.0
    if measure in ("cycles", "instructions"):
        if params.get("rate") is None:
            raise ValueError(f"measure {measure!r} with tl_mode=abs needs `rate` (units per second of the "
                             "reference config, calibrated on a reference solution)")
        rate = float(params["rate"])
    return ctx.tl_s * mult * rate


AGG: dict[str, Callable[[list[float]], float]] = {"min": min, "median": st.median, "max": max, "mean": st.mean}
