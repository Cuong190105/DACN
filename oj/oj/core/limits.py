"""Time limit per (problem, language).

Fairness, second level (oj_context.md §3): with perfect measurement, within each language a solution of the
right complexity must pass and one of the wrong complexity must fail. A hand-set multiplier per language
(Java x2, Python x3) is a convention, and pilot H4 showed it does not even keep its meaning across machine
configurations. Here the limit comes from reference solutions in that language:

    problems/<id>/refs/<lang>/pass/*   must be accepted        (right complexity)
    problems/<id>/refs/<lang>/tle/*    should exceed the limit (wrong complexity), optional

choose_limit(): P = slowest passing reference (its slowest test), T = fastest TLE reference. The limit is
P x mult (the usual "2-3 x the slowest judge solution"), but at least P x (1 + margin) and, when TLE references
exist, at most T / (1 + margin). If no limit separates them, the passing solutions win (a correct solution
must not get TLE) and the result says so.

Which limit a judgement uses (resolve()): lang_limits row > problem.yaml `limits:` > problem TL x language
multiplier (profiles with tl_lang_fallback, i.e. contests) > problem TL (research profiles, as before).
"""
from __future__ import annotations

import math
from dataclasses import replace

from .models import Language, Problem


def choose_limit(pass_s: list[float], tle_s: list[float] | None = None, mult: float = 2.0, margin: float = 0.1,
                 round_ms: int = 10) -> dict:
    if not pass_s:
        raise ValueError("at least one passing reference is needed")
    p = max(pass_s)
    lo = p * (1 + margin)
    want = max(lo, p * mult)
    out = {"max_pass_s": p, "min_tle_s": None, "separable": None, "warning": None}
    if tle_s:
        t = min(tle_s)
        hi = t / (1 + margin)
        out.update(min_tle_s=t, separable=lo <= hi)
        if lo > hi:
            want, method = lo, "inseparable"
            out["warning"] = (f"fastest TLE reference ({t * 1000:.0f} ms) is within {margin:.0%} of the slowest "
                              f"passing one ({p * 1000:.0f} ms): the limit keeps the passing ones")
        elif want > hi:
            want, method = hi, "capped_by_tle"
        else:
            method = "pass_x_mult"
    else:
        method = "pass_x_mult"
    out.update(tl_ms=int(math.ceil(want * 1000 / round_ms) * round_ms), method=method, mult=mult, margin=margin)
    return out


def resolve(store, problem: Problem, lang: Language, prof: dict | None = None) -> tuple[int, Language, str]:
    """(tl_ms, language to judge with, source). When the limit already is per language, the returned
    language has tl_mult = 1, so that cpu_lang_mult does not multiply it a second time."""
    row = store.lang_limit(problem.id, lang.id) if store is not None else None
    if row:
        return int(row["tl_ms"]), replace(lang, tl_mult=1.0), "lang_limits"
    own = dict(problem.lang_tl_ms)
    if lang.id in own:
        return int(own[lang.id]), replace(lang, tl_mult=1.0), "problem.yaml"
    if (prof or {}).get("tl_lang_fallback"):
        return int(round(problem.tl_ms * lang.tl_mult)), replace(lang, tl_mult=1.0), "lang_mult"
    return problem.tl_ms, lang, "problem"
