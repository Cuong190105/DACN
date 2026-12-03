"""Baselines: one run or k runs aggregated, compared with a fixed threshold.

wall_fixed     wall <= TL, 1 run
cpu_fixed      user+sys <= TL, 1 run (isolate default)
cpu_lang_mult  cpu <= TL x hand-set language multiplier
virtual_time   instructions (or cycles) <= TL x rate
best_of_k      min of k runs;  median_of_k: median of k runs
"""
from __future__ import annotations

from ...core.models import Decision, JudgeContext, RunRecord
from ..base import AGG, finish, hard_outcome, threshold


class KRunThreshold:
    def __init__(self, name: str, measure: str = "cpu", k: int = 1, agg: str = "median",
                 lang_mult: bool = False, **params):
        self.name = name
        self.measure, self.k, self.agg, self.lang_mult = measure, int(k), agg, lang_mult
        self.params = dict(params, measure=measure, k=self.k, agg=agg, lang_mult=lang_mult)

    def decide(self, runs: list[RunRecord], ctx: JudgeContext) -> Decision:
        if not runs:    # one run first: a crash/WA needs no repetition
            return Decision(None, need_more_runs=1)
        hard = hard_outcome(runs[0], ctx)
        if hard:
            return Decision(hard, confidence=None)
        if len(runs) < self.k:
            return Decision(None, need_more_runs=self.k - len(runs))
        use = runs[: self.k]
        vals = [r.measure(self.measure) for r in use]
        if any(v is None for v in vals):
            raise ValueError(f"{self.name}: measure {self.measure!r} missing in some runs")
        thr = threshold(ctx, self.params, self.measure, ctx.lang.tl_mult if self.lang_mult else 1.0)
        v = AGG[self.agg](vals)
        return Decision(finish(use[0], v <= thr), detail={"value": v, "threshold": thr})


def make(name: str, params: dict):
    p = dict(params)
    presets = {
        "wall_fixed": dict(measure="wall", k=1),
        "cpu_fixed": dict(measure="cpu", k=1),
        "cpu_lang_mult": dict(measure="cpu", k=1, lang_mult=True),
        "virtual_time": dict(measure="instructions", k=1),
        "best_of_k": dict(measure="cpu", k=3, agg="min"),
        "median_of_k": dict(measure="cpu", k=3, agg="median"),
    }
    return KRunThreshold(name, **{**presets[name], **p})
