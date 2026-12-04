"""Experiment plan (YAML):

    id: eval-1
    seed: 1
    note: fan=on
    submissions: all            # or a list of ids, or glob patterns like "p2_*"
    skip: ["e[12]_py_*/t2"]     # optional: (submission/test) patterns left out
    segments: [turbo, controlled, controlled, turbo]   # profile per segment (here BNNB)
    reps: 10                    # runs of every (submission, test) per segment, shuffled within the segment
    cool: {to: 55, min: 120, max: 600}
    policies:                   # used by `oj replay` / `oj analyze` when none are given
      - cpu_fixed
      - {name: median_of_k, k: 3}
"""
from __future__ import annotations

import fnmatch
import random
from dataclasses import dataclass, field

import yaml


@dataclass
class Plan:
    id: str
    seed: int
    segments: list[str]
    reps: int
    submissions: list[str] | str = "all"
    note: str = ""
    cool: dict = field(default_factory=lambda: {"to": 55, "min": 120, "max": 600})
    policies: list = field(default_factory=list)
    skip: list = field(default_factory=list)
    raw: str = ""


def load_plan(path: str) -> Plan:
    text = open(path).read()
    y = yaml.safe_load(text)
    return Plan(id=str(y["id"]), seed=int(y.get("seed", 1)), segments=list(y["segments"]), reps=int(y.get("reps", 10)),
                submissions=y.get("submissions", "all"), note=str(y.get("note", "")),
                cool={"to": 55, "min": 120, "max": 600, **(y.get("cool") or {})}, policies=y.get("policies") or [],
                skip=list(y.get("skip") or []), raw=text)


def skipped(plan: Plan, submission_id: str, test_idx: str) -> bool:
    return any(fnmatch.fnmatch(f"{submission_id}/{test_idx}", pat) for pat in plan.skip)


def select(ids: list[str], spec) -> list[str]:
    if spec == "all":
        return list(ids)
    out = []
    for pat in spec:
        m = [i for i in ids if fnmatch.fnmatch(i, pat)]
        if not m:
            raise KeyError(f"no submission matches {pat!r}")
        out += [i for i in m if i not in out]
    return out


def segment_order(items: list, reps: int, seed: int, seq: int) -> list:
    """Every item `reps` times, shuffled with a seed per segment (reproducible)."""
    plan = [x for x in items for _ in range(reps)]
    random.Random(f"{seed}-{seq}").shuffle(plan)
    return plan


def policy_specs(lst) -> list[tuple[str, dict]]:
    out = []
    for p in lst:
        if isinstance(p, str):
            from ..verdict.policies import parse_policy_arg
            out.append(parse_policy_arg(p))
        else:
            d = dict(p)
            out.append((d.pop("name"), d))
    return out
