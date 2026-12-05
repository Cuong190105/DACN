"""Judge health: canary programs, per-worker calibration, quarantine, and the TL scale between workers.

Why (oj_context.md §11-15): the same program can run 9-15% slower when the power limit (PL1) is active,
10-22% slower with background load, ~3x slower in a power-saving profile, and cloud machines of "the same type"
differ too. None of this is visible in a single verdict. A canary (a fixed program whose time on this worker is
known) is: run it now and then, compare with the worker's own baseline, and stop judging when it is off.

- calibrate(): n runs of each canary -> baseline median and rMAD for this worker (host:boxN).
- Health.check(): both canaries; a canary outside the band is re-run once (one slow run is noise, two is a
  state); the band is max(tolerance, 5 x the baseline rMAD).
- tl_scale(): how much slower this worker is than the reference worker (geometric mean over the canaries),
  clamped. One factor for every program is an approximation: compute-bound and memory-bound programs scale
  differently between machines (pilot H4: shift 0.81-1.25; node-pe-1, P vs E cores: 1.35-2.87 against a canary
  factor of 1.65), so a large or uneven factor is reported. The fix is identical judge machines, or re-deciding
  borderline results on the reference node type (worker.work: node_class, reference_class).
"""
from __future__ import annotations

import json
import math
import socket
import statistics as st
import time
from pathlib import Path

from ..config import DATA
from ..core.models import Limits, RunSpec
from ..lang.registry import compile_source, load_languages
from ..measure.hwstate import Sampler, hw_state
from ..store.db import Store

CANARIES = ("compute", "memory")
SRC = Path(__file__).parent / "canary_src"
# node-pe-1: E cores were 1.65x slower by the canaries; the old clamp (1.5) made more verdicts wrong (0.445 vs 0.347)
SCALE_MIN, SCALE_MAX = 0.4, 2.5
UNEVEN = 0.10           # compute and memory ratios differing by more than this: one scale factor is unreliable


def worker_key(prof: dict) -> str:
    return f"{socket.gethostname()}:" + (f"box{prof.get('box')}" if prof.get("backend") == "isolate" else "direct")


def rmad(xs: list[float]) -> float:
    m = st.median(xs)
    return 1.4826 * st.median(abs(x - m) for x in xs) / m if m else 0.0


class CanaryRunner:
    """Compiles the canaries once (in the compile box) and runs them with the worker's own backend, box and CPU,
    outside the `runs` table (they belong to no submission)."""

    def __init__(self, runner, compile_box: int | None):
        cpp = load_languages()["cpp"]
        self.runner, self.builds = runner, {}
        for name in CANARIES:
            b = compile_source(cpp, str(SRC / f"{name}.cpp"), str(DATA / "canary" / f"{name}-{compile_box}"), compile_box)
            if not b.ok:
                raise RuntimeError(f"canary {name} does not compile:\n{b.log}")
            self.builds[name] = b

    def run(self, name: str) -> tuple[float, dict]:
        b, r = self.builds[name], self.runner
        spec = RunSpec("canary", name, 0, b.cmd, b.files, None, Limits(10.0, 22.0, 262144, 1, 1024),
                       r.prof["name"], r.backend.name)
        before = hw_state(r.cpu)
        smp = Sampler(r.cpu if r.prof.get("sample", True) else None, 0.05)
        with smp:
            raw = r.backend.run(spec, False)
        if raw.sandbox_status is not None or raw.cpu_s is None:
            raise RuntimeError(f"canary {name} failed: {raw.sandbox_status} {raw.stderr_head}")
        return raw.cpu_s, {"before": before, "during": smp.result}


def calibrate(store: Store, run, key: str, n: int = 15, reference: bool = False, profile: str | None = None,
              log=print) -> dict:
    """run(name) -> (cpu_s, hw). One warm-up run per canary, then n measured runs."""
    out = {}
    for name in CANARIES:
        run(name)
        ts, hw = [], None
        for _ in range(n):
            t, hw = run(name)
            ts.append(t)
        med, rm = st.median(ts), rmad(ts)
        with store.db:
            store.db.execute("INSERT INTO worker_calibration(worker_key, canary, median_s, rmad, n, is_reference, profile, "
                             "hw_json, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                             (key, name, med, rm, n, int(reference), profile, json.dumps(hw), time.time()))
        out[name] = {"median_s": med, "rmad": rm}
        log(f"  {name:8s} median {med * 1000:7.1f} ms  rMAD {rm:.2%}  (n={n})")
    return out


def baseline(store: Store, key: str) -> dict[str, dict]:
    """Latest calibration of each canary for this worker."""
    out = {}
    for name in CANARIES:
        r = store.db.execute("SELECT median_s, rmad FROM worker_calibration WHERE worker_key=? AND canary=? "
                             "ORDER BY created_at DESC LIMIT 1", (key, name)).fetchone()
        if r:
            out[name] = {"median_s": r["median_s"], "rmad": r["rmad"] or 0.0}
    return out


def reference(store: Store) -> dict[str, dict]:
    """Latest reference calibration (whichever worker was calibrated with --reference)."""
    r = store.db.execute("SELECT worker_key FROM worker_calibration WHERE is_reference=1 "
                         "ORDER BY created_at DESC LIMIT 1").fetchone()
    return baseline(store, r["worker_key"]) if r else {}


def tl_scale(base: dict, ref: dict) -> tuple[float, dict]:
    """(scale, info). scale > 1: this worker is slower than the reference, so its TL is multiplied by scale."""
    ratios = {n: base[n]["median_s"] / ref[n]["median_s"] for n in CANARIES if n in base and n in ref}
    if not ratios:
        return 1.0, {"reason": "no reference or no baseline"}
    raw = math.exp(st.mean(math.log(v) for v in ratios.values()))
    scale = min(SCALE_MAX, max(SCALE_MIN, raw))
    info = {"ratios": ratios, "raw": raw, "clamped": scale != raw,
            "uneven": len(ratios) > 1 and max(ratios.values()) / min(ratios.values()) - 1 > UNEVEN}
    return scale, info


class Health:
    """Periodic canary checks against this worker's baseline. Without a baseline every check passes (and says so)."""

    def __init__(self, store: Store, run, key: str, worker_id: str, base: dict, tolerance: float = 0.05, log=print):
        self.store, self.run, self.key, self.wid, self.base, self.log = store, run, key, worker_id, base, log
        self.band = {n: max(tolerance, 5 * b["rmad"]) for n, b in base.items()}
        self.last_ok: float | None = None

    @property
    def enabled(self) -> bool:
        return bool(self.base)

    def _one(self, name: str) -> tuple[bool, float, dict]:
        t, hw = self.run(name)
        ratio = t / self.base[name]["median_s"]
        ok = abs(ratio - 1) <= self.band[name]
        with self.store.db:
            self.store.db.execute("INSERT INTO canary_runs(worker_key, worker_id, canary, cpu_s, ratio, ok, hw_json, "
                                  "created_at) VALUES (?,?,?,?,?,?,?,?)",
                                  (self.key, self.wid, name, t, ratio, int(ok), json.dumps(hw), time.time()))
        return ok, ratio, hw

    def check(self) -> tuple[bool, dict]:
        """(ok, ratios). On failure ratios also carries the machine state that may explain it."""
        if not self.enabled:
            self.last_ok = time.time()
            return True, {}
        ratios, ok_all, hw = {}, True, {}
        for name in self.base:
            ok, ratio, hw = self._one(name)
            if not ok:                              # confirm: one slow run is noise, two in a row is a state
                ok, ratio, hw = self._one(name)
            ratios[name] = round(ratio, 4)
            ok_all &= ok
        if not ok_all:
            b = (hw or {}).get("before", {})
            ratios["state"] = {k: b.get(k) for k in ("platform_profile", "epp", "ac_online", "no_turbo", "load1",
                                                      "temp_max_c")}
        if ok_all:
            self.last_ok = time.time()
        return ok_all, ratios

    def event(self, kind: str, detail: dict):
        with self.store.db:
            self.store.db.execute("INSERT INTO worker_events(worker_id, worker_key, kind, detail_json, created_at) "
                                  "VALUES (?,?,?,?,?)", (self.wid, self.key, kind, json.dumps(detail), time.time()))

    def mark_suspect(self, since: float | None) -> int:
        """Jobs this worker finished since its last good check: their timing may be wrong."""
        if since is None:
            return 0
        with self.store.db:
            return self.store.db.execute("UPDATE jobs SET suspect=1 WHERE worker_id=? AND finished_at >= ?",
                                         (self.wid, since)).rowcount
