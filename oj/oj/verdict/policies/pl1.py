"""pl1_rerun: one run; a TLE measured while the power limit PL1 was active (MSR 0x64F, >= pl1_min of the
sampled time) is rerun once after a pause, and the rerun decides.

Evidence (oj_context.md §12-15): on a turbo machine under continuous load, PL1 slows every program by 9-15%;
judged at TL = 1.05 x its PL1-free time, 67-83% of PL1 runs were wrongful TLEs; replayed on stored runs, this rule
brought that to 3-8% with < 2 runs on average, in the pilot (exploration) and three registered confirmations.
In those replays the rerun was a run measured after >= 120 s of rest (the start of a segment). The wait used here
(wait_s, default 30 s, about the PL1 window tau = 28 s) was not tested: whether 30 s is enough is open. The wait
sleeps inside the job, holding the worker and its box; a deployment that needs the throughput should requeue the
test with a not-before time instead (not implemented). Needs the hardware sampler (profile `sample: true`,
MSR readable: root or oj hwd); without limit data it is the single-run policy."""
from __future__ import annotations

from ...core.models import Decision, JudgeContext, RunRecord
from ..base import finish, hard_outcome, threshold


def pl1_frac(run: RunRecord) -> float | None:
    lf = (run.hw_after or {}).get("limit_frac")
    return None if lf is None else lf.get("PL1", 0.0)


class Pl1Rerun:
    name = "pl1_rerun"

    def __init__(self, measure: str = "cpu", pl1_min: float = 0.5, wait_s: float = 30, lang_mult: bool = False, **params):
        self.measure, self.pl1_min, self.wait_s, self.lang_mult = measure, float(pl1_min), float(wait_s), bool(lang_mult)
        self.params = dict(params, measure=measure, pl1_min=self.pl1_min, wait_s=self.wait_s, lang_mult=self.lang_mult)

    def decide(self, runs: list[RunRecord], ctx: JudgeContext) -> Decision:
        if not runs:
            return Decision(None, need_more_runs=1)
        last = runs[-1]
        hard = hard_outcome(last, ctx)
        if hard:
            return Decision(hard)
        thr = threshold(ctx, self.params, self.measure, ctx.lang.tl_mult if self.lang_mult else 1.0)
        v = last.measure(self.measure)
        ok = v <= thr
        frac = pl1_frac(last)
        if not ok and len(runs) == 1 and frac is not None and frac >= self.pl1_min:
            return Decision(None, need_more_runs=1, detail={"value": v, "threshold": thr, "pl1": frac,
                                                            "rule": "pl1_rerun", "wait_s": self.wait_s})
        return Decision(finish(last, ok), detail={"value": v, "threshold": thr, "pl1": frac, "runs": len(runs)})
