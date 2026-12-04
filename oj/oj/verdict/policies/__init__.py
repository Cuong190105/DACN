"""Policy registry: name + params -> policy object."""
from __future__ import annotations

from . import adaptive, fixed, pl1

FIXED = ("wall_fixed", "cpu_fixed", "cpu_lang_mult", "virtual_time", "best_of_k", "median_of_k")
NAMES = FIXED + ("adaptive", "pl1_rerun")


def make_policy(name: str, params: dict | None = None):
    params = dict(params or {})
    if name in FIXED:
        return fixed.make(name, params)
    if name == "adaptive":
        return adaptive.Adaptive(**params)
    if name == "pl1_rerun":
        return pl1.Pl1Rerun(**params)
    raise KeyError(f"unknown policy {name!r}; known: {', '.join(NAMES)}")


def parse_policy_arg(s: str) -> tuple[str, dict]:
    """'median_of_k:k=5,measure=wall' -> ('median_of_k', {'k': 5, 'measure': 'wall'})"""
    name, _, rest = s.partition(":")
    params = {}
    for kv in filter(None, rest.split(",")):
        k, _, v = kv.partition("=")
        for conv in (int, float):
            try:
                v = conv(v)
                break
            except ValueError:
                pass
        else:
            v = {"true": True, "false": False}.get(v.lower(), v)
        params[k.strip()] = v
    return name, params
