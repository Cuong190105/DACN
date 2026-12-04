"""Drives a policy: asks for runs until it decides. The same loop serves live judging (fetch =
run the program again) and offline replay (fetch = next stored run in recorded order)."""
from __future__ import annotations

from typing import Callable

from ..core.models import Decision, JudgeContext, RunRecord

Fetch = Callable[[int], list[RunRecord]]


class OutOfRuns(Exception):
    """Replay: the stored sequence ended before the policy decided."""


def judge_test(policy, ctx: JudgeContext, fetch: Fetch, budget: int = 50,
               sleep: Callable[[float], None] | None = None) -> tuple[Decision, list[RunRecord]]:
    """`sleep` (live judging only) honours a policy's request to pause before the next run (detail.wait_s,
    e.g. let the power limit reset); replay passes none, the stored runs already are what they are."""
    runs: list[RunRecord] = []
    d = policy.decide(runs, ctx)
    while d.verdict is None:
        want = max(1, d.need_more_runs)
        if sleep and d.detail.get("wait_s"):
            sleep(float(d.detail["wait_s"]))
        if len(runs) + want > budget:
            raise RuntimeError(f"{policy.name}: budget of {budget} runs exceeded")
        got = fetch(want)
        if len(got) < want:
            raise OutOfRuns()
        runs.extend(got)
        d = policy.decide(runs, ctx)
    return d, runs


ORDER = ("AC", "WA", "TLE", "MLE", "OLE", "RE")


def submission_verdict(test_verdicts: list[str]) -> str:
    """First failing test in test order decides, as usual in OJs."""
    for v in test_verdicts:
        if v != "AC":
            return v
    return "AC"
