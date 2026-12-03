"""perf stat wrapper and parser. Always --no-scale (scaled counts were off by up to ±5%) and
--cputype core (hybrid i5-1240P: P-core PMU cpu_core)."""
from __future__ import annotations

import os
import shutil

EVENTS = "cycles:u,instructions:u,task-clock"


def perf_prefix(out_file: str) -> list[str]:
    perf = shutil.which("perf")
    if not perf:
        raise RuntimeError("perf not found")
    return [os.path.realpath(perf), "stat", "--cputype", "core", "--no-scale", "-x,", "-e", EVENTS,
            "-o", out_file, "--"]


def parse_perf(text: str) -> dict:
    """CSV lines: value,unit,event,run_time,pct_running,..."""
    out: dict = {}
    for line in text.splitlines():
        p = line.split(",")
        if len(p) < 5 or line.startswith("#"):
            continue
        ev = p[2]
        try:
            val = float(p[0])
        except ValueError:      # "<not counted>" / "<not supported>"
            val = None
        key = ("cycles" if "cycles" in ev else "instructions" if "instructions" in ev
               else "task_clock_ms" if "task-clock" in ev else None)
        if not key:
            continue
        out[key] = val
        if key != "task_clock_ms":
            try:
                out[key + "_pct_running"] = float(p[4])
            except ValueError:
                pass
    pcts = [out[k] for k in ("cycles_pct_running", "instructions_pct_running") if k in out]
    if pcts:
        out["pct_running"] = min(pcts)
    return out


def parse_perf_file(path: str) -> dict:
    try:
        with open(path) as f:
            return parse_perf(f.read())
    except OSError:
        return {}
