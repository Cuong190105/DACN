"""Import JSONL produced by oj-lab/known/runner.py `judge` (e.g. pilot/r_pilot.jsonl) into the
store, so the measured data can be replayed with any policy. Segment B -> profile `turbo`,
N -> `controlled` (turbo off). Records are mapped field by field; nothing is recomputed."""
from __future__ import annotations

import glob
import json
import os
import uuid

from ..core.models import RunRecord, Submission
from ..store.db import Store
from ..worker.worker import file_sha1

SEG_PROFILE = {"B": "turbo", "N": "controlled"}
EXT = {"cpp": "cpp", "java": "java", "py": "py"}


def find_source(subs_dir: str, sub: dict) -> str:
    if sub["lang"] == "java":   # pilot naming: P1A.java for p1_java_A
        cand = os.path.join(subs_dir, f"{sub['problem'].upper()}{sub['variant']}.java")
    else:
        cand = os.path.join(subs_dir, f"{sub['sub']}.{EXT[sub['lang']]}")
    if not os.path.exists(cand):
        m = glob.glob(os.path.join(subs_dir, f"{sub['sub']}.*"))
        if not m:
            raise FileNotFoundError(f"source of {sub['sub']} not found in {subs_dir}")
        cand = m[0]
    return os.path.abspath(cand)


def import_runner_jsonl(store: Store, path: str, experiment_id: str, subs_dir: str, label: str = "pilot",
                        log=print) -> int:
    if store.runs(experiment_id=experiment_id):
        raise ValueError(f"experiment {experiment_id!r} already has runs (append-only store): pick a new id")
    rows = [json.loads(l) for l in open(path) if l.strip()]
    seen = set()
    for r in rows:
        if r["sub"] in seen:
            continue
        seen.add(r["sub"])
        src = find_source(subs_dir, r)
        store.add_submission(Submission(r["sub"], r["problem"], r["lang"], src, file_sha1(src), label=label,
                                        note=f"variant {r['variant']}"))
    store.add_experiment(experiment_id, f"imported from {os.path.abspath(path)}", None,
                         {"source": "oj-lab/known/runner.py judge"}, rows[0].get("note", ""))
    n = 0
    for r in rows:
        if "error" in r:
            continue
        m = r.get("isolate", {})
        pct = [r[k] for k in ("cycles_pct_running", "instructions_pct_running") if k in r]
        extra = {k: r[k] for k in ("segment", "seg_seq", "t_in_seg", "note", "cool_s", "cool_end_temp_c", "box",
                                   "stderr_head", "eff_ghz", "variant") if k in r}
        extra["isolate_meta"] = m
        rec = RunRecord(
            run_id=uuid.uuid4().hex, submission_id=r["sub"], test_id=f"{r['problem']}/{r['test']}", rep=r["i"],
            profile=SEG_PROFILE.get(r.get("segment"), r.get("segment", "?")), backend=r.get("backend", "isolate"),
            experiment_id=experiment_id, order_idx=r["i"], seed=None, started_at=r["ts"],
            wall_s=(r["iso_wall_ms"] / 1000) if r.get("iso_wall_ms") is not None else r.get("wall_s"),
            cpu_s=(r["iso_time_ms"] / 1000) if r.get("iso_time_ms") is not None else None,
            cpu_user_s=None, cpu_sys_s=None, task_clock_ms=r.get("task_clock_ms"), cycles=r.get("cycles"),
            instructions=r.get("instructions"), pct_running=min(pct) if pct else None,
            mem_peak_kb=r.get("cg_mem_kb"), exit_code=int(m["exitcode"]) if m.get("exitcode") else None,
            signal=int(m["exitsig"]) if m.get("exitsig") else None, sandbox_status=r.get("fail"),
            oom_killed=m.get("cg-oom-killed") == "1", output_sha1=r.get("stdout_sha1", ""),
            checker_ok=r.get("correct"), hw_before=r.get("hw_before", {}), hw_after=r.get("during", {}), extra=extra)
        store.add_run(rec)
        n += 1
    store.finish_experiment(experiment_id)
    log(f"imported {n} runs, {len(seen)} submissions into experiment {experiment_id}")
    return n
