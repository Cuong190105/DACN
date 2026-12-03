"""Adaptive rejudging (main proposal, first version).

Question answered: is the MEDIAN cost of this program on this test <= threshold?
- One run far from the threshold (outside ±margin) decides immediately: most submissions cost 1 run.
- Near the threshold, keep running. With k of n runs over the threshold and a uniform prior on
  p = P(run > threshold), P(p < 1/2 | data) = P(Binomial(n+1, 1/2) >= k+1)  (Beta-Binomial identity).
  Stop with AC when that is >= 1-eps, with TLE when <= eps.
- At max_runs without certainty: majority (median rule), confidence reported.
- discard_dirty: runs with % running < 99 or PL1 active > pl1_max of the time are not used as
  evidence (they still count towards runs_used and the budget).

The margin should come from measured noise (pilot W90: ~18% turbo on, ~2% turbo off)."""
from __future__ import annotations

import statistics as st
from math import comb

from ...core.models import Decision, JudgeContext, RunRecord
from ..base import finish, hard_outcome, is_dirty, threshold


def p_below_half(n: int, k: int) -> float:
    """Posterior P(p < 1/2) with p ~ Beta(k+1, n-k+1)."""
    m = n + 1
    return sum(comb(m, j) for j in range(k + 1, m + 1)) / 2 ** m


class Adaptive:
    name = "adaptive"

    def __init__(self, measure="cpu", margin=0.10, eps=0.05, max_runs=10, discard_dirty=False, pl1_max=0.5,
                 lang_mult=False, **params):
        self.measure, self.margin, self.eps, self.max_runs = measure, float(margin), float(eps), int(max_runs)
        self.discard_dirty, self.pl1_max, self.lang_mult = bool(discard_dirty), float(pl1_max), bool(lang_mult)
        self.params = dict(params, measure=measure, margin=self.margin, eps=self.eps, max_runs=self.max_runs,
                           discard_dirty=self.discard_dirty, pl1_max=self.pl1_max, lang_mult=self.lang_mult)

    def decide(self, runs: list[RunRecord], ctx: JudgeContext) -> Decision:
        if not runs:
            return Decision(None, need_more_runs=1)
        hard = hard_outcome(runs[0], ctx)
        if hard:
            return Decision(hard)
        thr = threshold(ctx, self.params, self.measure, ctx.lang.tl_mult if self.lang_mult else 1.0)
        good = [r for r in runs if not (self.discard_dirty and is_dirty(r, self.pl1_max))]
        vals = [r.measure(self.measure) for r in good]
        if any(v is None for v in vals):
            raise ValueError(f"adaptive: measure {self.measure!r} missing")
        det = {"threshold": thr, "n_used": len(vals), "n_dirty": len(runs) - len(good)}
        if len(vals) == 1 and len(runs) == 1:
            v = vals[0]
            if v < thr * (1 - self.margin):
                return Decision(finish(good[0], True), confidence=None, detail={**det, "value": v, "rule": "far"})
            if v > thr * (1 + self.margin):
                return Decision("TLE", confidence=None, detail={**det, "value": v, "rule": "far"})
        if vals:
            n, k = len(vals), sum(1 for v in vals if v > thr)
            pb = p_below_half(n, k)
            if pb >= 1 - self.eps:
                return Decision(finish(good[0], True), confidence=pb, detail={**det, "rule": "seq", "k_over": k})
            if pb <= self.eps:
                return Decision("TLE", confidence=1 - pb, detail={**det, "rule": "seq", "k_over": k})
        if len(runs) < self.max_runs:
            return Decision(None, need_more_runs=1, detail=det)
        if not vals:                                   # every run dirty: fall back to all of them
            good, vals = runs, [r.measure(self.measure) for r in runs]
        n, k = len(vals), sum(1 for v in vals if v > thr)
        pb = p_below_half(n, k)
        ok = st.median(vals) <= thr
        return Decision(finish(good[0], ok), confidence=pb if ok else 1 - pb, detail={**det, "rule": "budget", "k_over": k})
