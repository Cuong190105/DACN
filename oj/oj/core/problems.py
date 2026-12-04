"""problems/<id>/problem.yaml loader.

    name: Sieve
    tl_ms: 1000
    ml_kb: 262144
    checker: tokens
    tests:
      - {idx: t1, input: tests/t1.in, answer: tests/t1.out}
"""
from __future__ import annotations

import os
from pathlib import Path

from ..config import PROBLEMS, load_yaml
from .models import Problem, TestCase


def load_problem(pid: str, root: Path | None = None) -> Problem:
    d = (root or PROBLEMS) / pid
    y = load_yaml(d / "problem.yaml")
    tests = tuple(TestCase(id=f"{pid}/{t['idx']}", problem_id=pid, idx=str(t["idx"]),
                           input_path=str((d / t["input"]).resolve()) if t.get("input") else "",
                           answer_path=str((d / t["answer"]).resolve()) if t.get("answer") else "")
                  for t in y.get("tests", []))
    return Problem(id=pid, name=y.get("name", pid), tl_ms=int(y["tl_ms"]), ml_kb=int(y["ml_kb"]),
                   checker=y.get("checker", "tokens"), tests=tests,
                   ol_kb=int(y.get("ol_kb", 65536)),
                   lang_tl_ms=tuple(sorted((str(k), int(v)) for k, v in (y.get("limits") or {}).items())))


def load_problems(root: Path | None = None) -> dict[str, Problem]:
    r = root or PROBLEMS
    return {p: load_problem(p, r) for p in sorted(os.listdir(r)) if (r / p / "problem.yaml").exists()}


def check_output(checker: str, output: bytes, answer_path: str) -> bool:
    """Token-wise comparison, as a standard checker does."""
    if checker != "tokens":
        raise NotImplementedError(f"checker {checker!r}")
    with open(answer_path, "rb") as f:
        return output.split() == f.read().split()
