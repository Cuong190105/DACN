"""perf stat wrapper and parser. Always --no-scale (scaled counts were off by up to ±5%).

Hybrid CPU (i5-1240P): a P-core counts only on the cpu_core PMU, an E-core only on cpu_atom (the other PMU
reports <not counted>), so the profile names the core type of its CPU (`perf_cputype: core | atom`).
`perf_workload: true` adds the workload counters (oj_context.md 15.3/15.5):
  ref_cycles  ref-cycles:u, counted at a fixed reference rate and only in user mode -> user time
  mem_stalls  cycles stalled on memory: cpu_core cycle_activity.stalls_l3_miss, cpu_atom mem_bound_stalls.load
              (different definitions: compare the stall share s = mem_stalls/cycles within one core type)
"""
from __future__ import annotations

import os
import shutil

EVENTS = "cycles:u,instructions:u,task-clock"
STALLS = {"core": "cycle_activity.stalls_l3_miss", "atom": "mem_bound_stalls.load"}


def events(cputype: str = "core", workload: bool = False) -> str:
    if cputype not in STALLS:
        raise ValueError(f"perf_cputype must be one of {sorted(STALLS)}, not {cputype!r}")
    if not workload:
        return EVENTS
    pmu = f"cpu_{cputype}"
    return f"{pmu}/cycles/u,{pmu}/instructions/u,{pmu}/ref-cycles/u,{pmu}/{STALLS[cputype]}/u,task-clock"


def perf_prefix(out_file: str, cputype: str = "core", workload: bool = False) -> list[str]:
    perf = shutil.which("perf")
    if not perf:
        raise RuntimeError("perf not found")
    return [os.path.realpath(perf), "stat", "--cputype", cputype, "--no-scale", "-x,", "-e", events(cputype, workload),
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
        key = ("ref_cycles" if "ref-cycles" in ev
               else "mem_stalls" if any(x in ev for x in STALLS.values())
               else "cycles" if "cycles" in ev else "instructions" if "instructions" in ev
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
