"""`oj limits compute`: time limit per (problem, language) from reference solutions (see oj.core.limits).

Each reference is compiled and run `reps` times on every test with the judging profile (contest: turbo off,
pinned CPU). Its cost is the median CPU time on its slowest test. The runs are stored like any experiment
(experiment `limits-<problem>-<time>`, submissions `ref-...`), so the choice can be checked later.

The limit is stored in reference-worker units: measured on a worker with TL scale s (canary calibration,
oj.worker.health), times are divided by s, and every worker multiplies the limit by its own scale.
"""
from __future__ import annotations

import hashlib
import statistics as st
import time
from pathlib import Path

from ..config import PROBLEMS
from ..core.limits import choose_limit
from ..core.models import Submission
from ..core.problems import load_problem
from ..lang.registry import load_languages
from ..store.db import Store
from .worker import Runner, compile_box_for, ensure_build, sandbox_limits

KINDS = ("pass", "tle")


def references(problem_id: str, root: Path | None = None) -> dict[str, dict[str, list[Path]]]:
    """{lang: {"pass": [...], "tle": [...]}} from problems/<id>/refs/<lang>/<kind>/*."""
    base = (root or PROBLEMS) / problem_id / "refs"
    out: dict[str, dict[str, list[Path]]] = {}
    if not base.is_dir():
        return out
    for ld in sorted(p for p in base.iterdir() if p.is_dir()):
        kinds = {k: sorted(f for f in (ld / k).iterdir() if f.is_file()) for k in KINDS if (ld / k).is_dir()}
        if kinds.get("pass"):
            out[ld.name] = {k: kinds.get(k, []) for k in KINDS}
    return out


def _cost(runner: Runner, store: Store, sub: Submission, problem, lang, reps: int, eid: str, kind: str,
          log) -> tuple[float | None, list[str]]:
    """Median CPU on the slowest test; problems found (wrong answer, crash)."""
    build = ensure_build(store, sub, load_languages(), compile_box_for(runner.prof))
    if not build["ok"]:
        return None, [f"compile error: {build['log'][-300:]}"]
    # wide sandbox: a TLE reference should be measured, not killed at the contest limit
    limits = sandbox_limits(problem, lang, {"sandbox_time_factor": 5.0, "sandbox_time_pad_s": 2.0})
    worst, issues, order = 0.0, [], 0
    for test in problem.tests:
        cpu = []
        for rep in range(reps):
            r = runner.execute(sub, test, problem, build, limits, rep=rep, experiment_id=eid, order_idx=order)
            order += 1
            if r.sandbox_status == "TO":
                cpu.append(limits.time_s)                       # killed: at least this slow
            elif r.sandbox_status is not None or r.checker_ok is False:
                issues.append(f"{test.id}: {r.sandbox_status or 'wrong answer'}")
                break
            else:
                cpu.append(r.cpu_s)
        if cpu:
            m = st.median(cpu)
            worst = max(worst, m)
            log(f"    {test.id:8s} median {m * 1000:8.1f} ms  (n={len(cpu)})")
    return worst, issues


def compute(store: Store, problem_id: str, profile: str = "contest", overrides: dict | None = None,
            langs: list[str] | None = None, reps: int = 5, mult: float = 2.0, margin: float = 0.1,
            save: bool = True, tl_scale: float = 1.0, log=print) -> dict[str, dict]:
    problem = load_problem(problem_id)
    all_langs = load_languages()
    refs = references(problem_id)
    if not refs:
        raise FileNotFoundError(f"no reference solutions under problems/{problem_id}/refs/<lang>/pass/")
    runner = Runner(store, profile, overrides)
    eid = f"limits-{problem_id}-{time.strftime('%Y%m%d-%H%M%S')}"
    store.add_experiment(eid, "", None, {"profile": profile, "node": runner.node_id, "tl_scale": tl_scale},
                         notes=f"oj limits compute {problem_id}")
    out = {}
    for lid, kinds in refs.items():
        if langs and lid not in langs:
            continue
        if lid not in all_langs:
            log(f"  {lid}: unknown language, skipped")
            continue
        lang = all_langs[lid]
        times: dict[str, list[float]] = {"pass": [], "tle": []}
        per_ref, problems_found = {}, []
        for kind in KINDS:
            for f in kinds[kind]:
                text = f.read_bytes()
                sha = hashlib.sha1(text).hexdigest()
                sid = f"ref-{problem_id}-{lid}-{kind}-{f.stem}-{sha[:8]}"
                sub = Submission(sid, problem_id, lid, str(f.resolve()), sha, label="ref",
                                 expected_class="should_pass" if kind == "pass" else "should_tle")
                store.add_submission(sub)
                log(f"  {lid} {kind:4s} {f.name}")
                cost, issues = _cost(runner, store, sub, problem, lang, reps, eid, kind, log)
                if issues:
                    problems_found.append(f"{kind}/{f.name}: {'; '.join(issues)}")
                    if kind == "pass":
                        continue                                # a broken passing reference cannot set the limit
                if cost is not None:
                    c = cost / tl_scale
                    times[kind].append(c)
                    per_ref[f"{kind}/{f.name}"] = round(c, 4)
        if not times["pass"]:
            log(f"  {lid}: no usable passing reference ({problems_found}); not set")
            out[lid] = {"error": problems_found}
            continue
        res = choose_limit(times["pass"], times["tle"], mult=mult, margin=margin)
        res.update(refs=per_ref, problems=problems_found, profile=profile, node=runner.node_id, tl_scale=tl_scale,
                   reps=reps, experiment=eid)
        out[lid] = res
        log(f"  => {lid}: TL {res['tl_ms']} ms ({res['method']}; slowest pass {res['max_pass_s'] * 1000:.0f} ms"
            + (f", fastest TLE {res['min_tle_s'] * 1000:.0f} ms" if res["min_tle_s"] else "") + ")"
            + (f"  WARNING: {res['warning']}" if res["warning"] else ""))
        if save:
            store.set_lang_limit(problem_id, lid, res["tl_ms"], res["method"], margin, res)
    store.finish_experiment(eid)
    return out
