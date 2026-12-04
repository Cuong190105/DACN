"""oj — command line.

  oj init                                   create the DB, register problems and languages
  oj submit p1 cpp sol.cpp [--profile default --policy cpu_fixed]   queue a job
  oj worker [--once]                        process queued jobs
  oj judge  p1 cpp sol.cpp [--policy adaptive:margin=0.1]           submit and judge now
  oj status                                 recent jobs
  oj experiment run plans/x.yaml [--check]  (sudo if a profile sets no_turbo)
  oj experiment list
  oj import-jsonl ../oj-lab/pilot/r_pilot.jsonl --experiment pilot-20261203 --subs ../oj-lab/pilot/subs
  oj replay  --experiment E --policy cpu_fixed --policy median_of_k:k=3 [--save]
  oj analyze --experiment E --policy cpu_fixed --tl rel --r 0.95,1.05 --ref-profile turbo
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter

import yaml

from .analysis.metrics import per_case, summarize
from .analysis.report import print_summary
from .core.problems import load_problems
from .experiments.plan import load_plan, policy_specs
from .experiments.replay import reference_medians, replay
from .lang.registry import load_languages
from .store.db import Store
from .verdict.policies import parse_policy_arg


def cmd_init(a, store):
    probs = load_problems()
    for p in probs.values():
        store.upsert_problem(p)
    for lang in load_languages().values():
        store.upsert_language(lang)
    print(f"DB {store.path}: {len(probs)} problems ({', '.join(probs)}), languages {', '.join(load_languages())}")


def cmd_problems(a, store):
    for p in load_problems().values():
        print(f"{p.id:6s} {p.name:24s} TL={p.tl_ms}ms ML={p.ml_kb}KB tests={','.join(t.idx for t in p.tests)}")


def _policy(a):
    return parse_policy_arg(a.policy)


def cmd_submit(a, store):
    from .worker.worker import new_submission
    sub = new_submission(store, a.problem, a.lang, a.source, a.id, label=a.label, expected_class=a.expected)
    if a.no_job:
        print(f"submission {sub.id} registered (no job)")
        return
    name, params = _policy(a)
    jid = store.add_job(sub.id, a.profile, name, params)
    print(f"submission {sub.id}, job {jid} queued")


def cmd_judge(a, store):
    from .worker.worker import judge_submission, new_submission
    sub = new_submission(store, a.problem, a.lang, a.source, a.id, label=a.label, expected_class=a.expected)
    name, params = _policy(a)
    jid = store.add_job(sub.id, a.profile, name, params)
    store.start_job(jid, "cli")
    print(f"{sub.id} ({a.lang}) on {a.problem}, profile {a.profile}, policy {a.policy}")
    try:
        r = judge_submission(store, sub.id, a.profile, name, params, job_id=jid)
        store.finish_job(jid, verdict=r["verdict"])
        print(f"=> {r['verdict']}")
    except Exception as e:
        store.finish_job(jid, error=repr(e))
        raise


def cmd_hwd(a):
    from .measure.hwd import serve
    if os.geteuid() != 0:
        print("note: not root, MSR and RAPL reads will answer '-'", file=sys.stderr)
    print(f"oj-hwd on {a.socket}" + (f" (group {a.group})" if a.group else " (mode 0600)"))
    serve(a.socket, a.group)


def cmd_worker(a, store):
    from .worker.worker import work
    ov = {k: v for k, v in (("box", a.box), ("cpu", a.cpu), ("compile_box", a.compile_box)) if v is not None}
    work(store, once=a.once, worker_id=a.id, overrides=ov, lease_s=a.lease, max_attempts=a.max_attempts)


def cmd_status(a, store):
    for j in store.jobs(a.n):
        print(f"{j['id']:4d} {j['status']:8s} {j['verdict'] or '':4s} {j['submission_id']:24s} {j['profile']:10s} "
              f"{j['policy']} {j['error'] or ''}")


def cmd_exp_run(a, store):
    from .experiments.run import run_plan
    run_plan(store, load_plan(a.plan), check_only=a.check)


def cmd_exp_list(a, store):
    for e in store.experiments():
        print(f"{e['id']:28s} runs={e['n_runs']:6d} notes={e['notes'] or ''}")


def cmd_import(a, store):
    from .experiments.importer import import_runner_jsonl
    import_runner_jsonl(store, a.file, a.experiment, a.subs)


def _replay_rows(a, store):
    pols = [parse_policy_arg(p) for p in a.policy]
    if not pols:   # fall back to the policies listed in the experiment's plan
        row = store.db.execute("SELECT plan_yaml FROM experiments WHERE id=?", (a.experiment,)).fetchone()
        try:
            pols = policy_specs((yaml.safe_load(row["plan_yaml"]) or {}).get("policies") or []) if row else []
        except (yaml.YAMLError, AttributeError):
            pols = []
        if not pols:
            sys.exit("give at least one --policy (the experiment's plan lists none)")
    r_values = [float(x) for x in a.r.split(",")] if a.tl == "rel" else None
    if a.tl == "rel" and not a.ref_profile:
        sys.exit("--tl rel needs --ref-profile")
    return replay(store, a.experiment, pols, profiles=a.profile or None, tl_mode=a.tl, r_values=r_values,
                  ref_profile=a.ref_profile, persist=getattr(a, "save", False))


def cmd_replay(a, store):
    rows = _replay_rows(a, store)
    c = Counter((x["policy"], x["r"], x["profile"], x["verdict"]) for x in rows)
    runs = Counter()
    trials = Counter()
    for x in rows:
        runs[(x["policy"], x["r"], x["profile"])] += x["runs_used"]
        trials[(x["policy"], x["r"], x["profile"])] += 1
    print(f"{'policy':44s} {'r':>5s} {'profile':10s} {'trials':>6s} {'runs/trial':>10s}  verdicts")
    for k in sorted(trials, key=lambda k: tuple(str(x) for x in k)):
        vs = " ".join(f"{v}={n}" for (p, r, pr, v), n in sorted(c.items()) if (p, r, pr) == k)
        print(f"{k[0][:44]:44s} {'' if k[1] is None else f'{k[1]:.2f}':>5s} {k[2]:10s} {trials[k]:6d} {runs[k] / trials[k]:10.2f}  {vs}")
    if a.save:
        print(f"saved {len(rows)} evaluations")
    if a.json:
        with open(a.json, "w") as f:
            json.dump(rows, f)
        print(f"wrote {a.json}")


def cmd_analyze(a, store):
    rows = _replay_rows(a, store)
    oracle = None
    if a.tl == "abs":
        if not a.ref_profile:
            sys.exit("--tl abs needs --ref-profile for the oracle (reference median CPU time)")
        oracle = {k: v.get("cpu") for k, v in reference_medians(store.runs(experiment_id=a.experiment), a.ref_profile).items()}
    cases = per_case(rows, oracle, band=a.band)
    print_summary(summarize(cases))
    if a.cases:
        print(f"\n{'policy':30s} {'r':>5s} {'profile':10s} {'submission':14s} {'test':6s} {'n':>3s} {'p_tle':>6s} {'rho':>6s} {'runs':>5s} {'cls':12s} mis")
        for c in cases:
            r = "" if c["r"] is None else f"{c['r']:.2f}"
            mis = "" if c["mis"] is None else f"{c['mis']:.2f}"
            print(f"{c['policy'][:30]:30s} {r:>5s} {c['profile']:10s} {c['submission_id']:14s} {c['test_id']:6s} "
                  f"{c['n']:3d} {c['p_tle']:6.2f} {c['rho']:6.3f} {c['runs']:5.2f} {c['cls'] or '':12s} {mis}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="oj", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", help="SQLite file (default data/oj.sqlite, or $OJ_DB)")
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("init").set_defaults(f=cmd_init)
    sp.add_parser("problems").set_defaults(f=cmd_problems)
    for nm, fn in (("submit", cmd_submit), ("judge", cmd_judge)):
        p = sp.add_parser(nm)
        p.add_argument("problem"); p.add_argument("lang"); p.add_argument("source")
        p.add_argument("--id"); p.add_argument("--label"); p.add_argument("--expected", help="expected class (experiment data)")
        p.add_argument("--profile", default="default"); p.add_argument("--policy", default="cpu_fixed")
        if nm == "submit":
            p.add_argument("--no-job", action="store_true", help="only register (for experiment plans)")
        p.set_defaults(f=fn)
    p = sp.add_parser("worker", help="process queued jobs; run one per box to judge in parallel")
    p.add_argument("--once", action="store_true", help="exit when the queue is empty")
    p.add_argument("--id", help="worker id (default host:pid:boxN)")
    p.add_argument("--box", type=int, help="isolate box for runs (overrides the job's profile)")
    p.add_argument("--cpu", type=int, help="CPU of that box (boxN.cpus in the isolate config), for the sampler")
    p.add_argument("--compile-box", type=int, help="isolate box for compiling (default box + 100)")
    p.add_argument("--lease", type=float, default=60, help="job lease in s, renewed every lease/3 (default 60)")
    p.add_argument("--max-attempts", type=int, default=3, help="fail a job whose lease expired this many times")
    p.set_defaults(f=cmd_worker)
    p = sp.add_parser("hwd", help="root daemon for read-only MSR/RAPL queries (the worker then needs no root)")
    p.add_argument("--socket", default=os.environ.get("OJ_HWD_SOCK", "/run/oj-hwd.sock")); p.add_argument("--group", help="group allowed to connect (e.g. oj)")
    p.set_defaults(f=cmd_hwd, nodb=True)
    p = sp.add_parser("status"); p.add_argument("-n", type=int, default=20); p.set_defaults(f=cmd_status)
    ex = sp.add_parser("experiment").add_subparsers(dest="sub", required=True)
    p = ex.add_parser("run"); p.add_argument("plan"); p.add_argument("--check", action="store_true"); p.set_defaults(f=cmd_exp_run)
    ex.add_parser("list").set_defaults(f=cmd_exp_list)
    p = sp.add_parser("import-jsonl"); p.add_argument("file"); p.add_argument("--experiment", required=True)
    p.add_argument("--subs", required=True, help="directory with the submissions' sources"); p.set_defaults(f=cmd_import)
    for nm, fn in (("replay", cmd_replay), ("analyze", cmd_analyze)):
        p = sp.add_parser(nm)
        p.add_argument("--experiment", required=True)
        p.add_argument("--policy", action="append", default=[], help="name[:k=v,...], repeatable")
        p.add_argument("--profile", action="append", help="only these profiles (repeatable)")
        p.add_argument("--tl", choices=["abs", "rel"], default="abs", help="abs: problem TL; rel: r x reference median")
        p.add_argument("--r", default="0.90,0.95,1.00,1.05,1.10")
        p.add_argument("--ref-profile", help="profile whose medians define the reference / oracle")
        if nm == "replay":
            p.add_argument("--save", action="store_true", help="store evaluations in the DB")
            p.add_argument("--json", help="write all judgements to this file")
        else:
            p.add_argument("--band", type=float, default=0.02, help="oracle borderline band (±)")
            p.add_argument("--cases", action="store_true", help="also print one line per (submission, test)")
        p.set_defaults(f=fn)
    a = ap.parse_args(argv)
    if getattr(a, "nodb", False):
        return a.f(a)
    store = Store(a.db)
    try:
        a.f(a, store)
    finally:
        store.close()


if __name__ == "__main__":
    main()
