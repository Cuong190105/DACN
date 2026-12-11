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
    from .store.pg import redact
    print(f"DB {redact(str(store.path))}: {len(probs)} problems ({', '.join(probs)}), languages {', '.join(load_languages())}")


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


# ---- users and contests ------------------------------------------------------------------------------
def _when(s: str) -> float:
    """'now', '+15m' / '+2h' / '+30s' from now, or an ISO time (local) such as 2026-12-10T08:00."""
    import datetime as dt
    import time as _t
    if s == "now":
        return _t.time()
    if s.startswith("+"):
        return _t.time() + _dur(s[1:])
    return dt.datetime.fromisoformat(s).timestamp()


def _dur(s: str) -> float:
    """'5h', '90m', '45s', '1h30m' or plain seconds."""
    import re
    if re.fullmatch(r"\d+(\.\d+)?", s):
        return float(s)
    parts = re.findall(r"(\d+(?:\.\d+)?)([hms])", s)
    if not parts or "".join(n + u for n, u in parts) != s:
        raise argparse.ArgumentTypeError(f"bad duration {s!r} (e.g. 5h, 90m, 1h30m)")
    return sum(float(n) * {"h": 3600, "m": 60, "s": 1}[u] for n, u in parts)


def _contest_cmd(fn):
    """Turns ContestError into a one-line message and exit code 2."""
    def wrapped(a, store):
        from .contest.service import ContestError
        try:
            return fn(a, store)
        except ContestError as e:
            print(f"error [{e.code}]: {e}", file=sys.stderr)
            sys.exit(2)
    return wrapped


@_contest_cmd
def cmd_user_add(a, store):
    import getpass
    from .contest import service as cs
    pw = sys.stdin.readline().rstrip("\n") if a.password_stdin else getpass.getpass(f"password for {a.username}: ")
    uid = cs.create_user(store, a.username, pw, "admin" if a.admin else "contestant", a.display_name)
    print(f"user {a.username} (id {uid}, {'admin' if a.admin else 'contestant'})")


def cmd_user_list(a, store):
    for r in store.db.execute("SELECT id, username, display_name, role, disabled FROM users ORDER BY id"):
        print(f"{r['id']:4d} {r['username']:16s} {r['display_name']:24s} {r['role']:10s}" + (" disabled" if r["disabled"] else ""))


@_contest_cmd
def cmd_contest_create(a, store):
    from .contest import service as cs
    from .verdict.policies import NAMES, parse_policy_arg
    probs = dict(kv.split("=", 1) for kv in a.problems.split(","))
    pol, params = parse_policy_arg(a.policy)
    if pol not in NAMES:
        raise cs.ContestError("bad_policy", f"unknown policy {pol!r}; known: {', '.join(NAMES)}")
    c = cs.create_contest(store, a.id, a.title or a.id, _when(a.start), _dur(a.duration), probs,
                          freeze_s=_dur(a.freeze), penalty_s=_dur(a.penalty), profile=a.profile, policy=pol,
                          policy_params=params,
                          languages=a.languages.split(",") if a.languages else None,
                          submit_interval_s=a.interval, max_source_kb=a.max_source_kb, open_registration=a.open)
    import datetime as dt
    print(f"contest {c.id}: {dt.datetime.fromtimestamp(c.start_at):%Y-%m-%d %H:%M:%S} for {c.duration_s / 60:.0f} min, "
          f"freeze {c.freeze_s / 60:.0f} min, problems {', '.join(f'{k}={v}' for k, v in probs.items())}")


def cmd_contest_list(a, store):
    import datetime as dt
    import time as _t
    from .contest import service as cs
    for r in store.db.execute("SELECT id FROM contests ORDER BY start_at"):
        c = cs.contest(store, r["id"])
        print(f"{c.id:16s} {c.title[:30]:30s} {dt.datetime.fromtimestamp(c.start_at):%Y-%m-%d %H:%M} "
              f"{c.duration_s / 60:5.0f} min  {c.phase(_t.time())}")


@_contest_cmd
def cmd_contest_register(a, store):
    from .contest import service as cs
    for name in a.users:
        cs.register(store, a.id, cs.user(store, name)["id"])
    print(f"registered {len(a.users)} user(s) for {a.id}")


@_contest_cmd
def cmd_contest_submit(a, store):
    from .contest import service as cs
    with open(a.source, encoding="utf-8", errors="replace") as f:
        r = cs.submit(store, a.id, cs.user(store, a.user)["id"], a.label, a.lang, f.read())
    print(f"submission {r['submission_id']}, job {r['job_id']} queued")


@_contest_cmd
def cmd_contest_subs(a, store):
    from .contest import service as cs
    uid = cs.user(store, a.user)["id"] if a.user else None
    for s in cs.submissions(store, a.id, uid):
        m, sec = divmod(int(s["contest_time_s"]), 60)
        print(f"{m:4d}:{sec:02d} {s['user']:16s} {s['label']:3s} {s['language']:5s} {s['result']:8s} {s['submission_id']}"
              + ("  (judge error)" if s["judge_error"] else ""))


@_contest_cmd
def cmd_contest_scoreboard(a, store):
    from .contest import scoreboard as sb, service as cs
    r = cs.scoreboard(store, a.id, admin_view=a.admin)
    note = " (frozen: last submissions shown as ?)" if r["frozen"] else ""
    print(f"{r['contest'].title}: {r['phase']}{note}")
    print(sb.render(r["rows"], r["labels"]))


@_contest_cmd
def cmd_contest_whatif(a, store):
    from .contest import scoreboard as sb, service as cs
    from .verdict.policies import parse_policy_arg
    pol, params = parse_policy_arg(a.policy)
    r = cs.whatif(store, a.id, pol, params, retl=a.retl)
    print(f"{r['contest'].title}: scoreboard if judged with {pol} {r['params']}"
          + (" and the current time limits" if a.retl else "") + " (from recorded runs, nothing re-run)")
    print(sb.render(r["rows"], r["labels"]))
    before = {x.user_id: x.rank for x in r["actual"]}
    moved = [(x.name, before[x.user_id], x.rank) for x in r["rows"] if before.get(x.user_id) != x.rank]
    print(f"\n{len(r['changed'])} submission result(s) change" + (":" if r["changed"] else ""))
    for c in r["changed"]:
        print(f"  {c['minute']:4d}' {c['user']:16s} {c['label']:3s} {c['actual']:>7s} -> {c['whatif']}")
    if moved:
        print("rank changes: " + ", ".join(f"{n} {a}->{b}" for n, a, b in moved))
    if r["undecided"]:
        print(f"{r['undecided']} submission(s) undecided (PENDING): the policy needs runs or tests that were not "
              "recorded; rejudge with it to know")


def cmd_limits_compute(a, store):
    from .worker.health import baseline, reference, tl_scale, worker_key
    from .worker.reflimits import compute
    from .worker.worker import Runner
    ov = {k: v for k, v in (("box", a.box), ("cpu", a.cpu), ("compile_box", a.compile_box)) if v is not None}
    scale = 1.0
    if not a.no_scale:
        key = worker_key(Runner(store, a.profile, ov).prof)
        scale, info = tl_scale(baseline(store, key), reference(store))
        print(f"worker {key}: TL scale {scale:.3f} ({info.get('reason') or 'vs reference worker'})")
    for pid in a.problems:
        print(f"{pid}:")
        compute(store, pid, a.profile, ov, a.lang.split(",") if a.lang else None, a.reps, a.mult, a.margin,
                save=not a.dry_run, tl_scale=scale)


def cmd_limits_show(a, store):
    from .core.limits import resolve
    from .core.problems import load_problems
    from .config import profile as load_profile
    prof = load_profile(a.profile)
    langs = load_languages()
    for p in load_problems().values():
        if a.problem and p.id not in a.problem:
            continue
        cells = []
        for lid, lang in langs.items():
            ms, _, src = resolve(store, p, lang, prof)
            cells.append(f"{lid} {ms} ms ({src})")
        print(f"{p.id:6s} " + "  ".join(cells))


def cmd_limits_set(a, store):
    store.set_lang_limit(a.problem, a.lang, a.ms, "manual")
    print(f"{a.problem}/{a.lang}: TL {a.ms} ms (manual)")


def cmd_limits_clear(a, store):
    with store.db:
        n = store.db.execute("DELETE FROM lang_limits WHERE problem_id=?" + (" AND language_id=?" if a.lang else ""),
                             (a.problem, a.lang) if a.lang else (a.problem,)).rowcount
    print(f"{n} limit(s) removed")


@_contest_cmd
def cmd_contest_rejudge(a, store):
    from .contest import service as cs
    from .verdict.policies import parse_policy_arg
    pol, params = parse_policy_arg(a.policy) if a.policy else (None, None)
    n = cs.rejudge(store, a.id, a.label, a.submission or None, a.only_errors, a.suspect, a.borderline, pol, params)
    print(f"{n} submission(s) queued for rejudging")


@_contest_cmd
def cmd_contest_borderline(a, store):
    from .contest import service as cs
    rows = cs.borderline(store, a.id, a.margin)
    for b in rows:
        print(f"{b['submission_id']:22s} {b['user']:16s} {b['label']:3s} {b['verdict']:4s} {b['test']:8s} {b['ratio']:.3f} x TL")
    print(f"{len(rows)} submission(s) within ±{a.margin:.0%} of TL"
          + (f"; rejudge: oj contest rejudge {a.id} --borderline {a.margin} --policy adaptive:margin={a.margin}" if rows else ""))


@_contest_cmd
def cmd_contest_finalize(a, store):
    from .contest import service as cs
    cs.finalize(store, a.id)
    print(f"{a.id}: results revealed")


def cmd_web(a):
    try:
        import uvicorn
    except ImportError:
        sys.exit("the web app needs fastapi + uvicorn: use the venv (.venv/bin/python -m oj web), see README")
    if a.db:
        os.environ["OJ_DB"] = str(a.db)             # worker processes build the app from the environment
    # N processes: the GIL limits one process to ~one core of Python (templates, JSON, scrypt at login).
    # Per-process state: scoreboard cache and login throttle (with N processes, up to N x 5 tries per window).
    uvicorn.run("oj.web.app:app_from_env", factory=True, workers=a.workers, host=a.host, port=a.port,
                proxy_headers=True, forwarded_allow_ips=a.trusted_proxy, log_level=a.log_level)


def cmd_hwd(a):
    from .measure.hwd import serve
    if os.geteuid() != 0:
        print("note: not root, MSR and RAPL reads will answer '-'", file=sys.stderr)
    print(f"oj-hwd on {a.socket}" + (f" (group {a.group})" if a.group else " (mode 0600)"))
    serve(a.socket, a.group)


def cmd_worker(a, store):
    from .worker.worker import work
    ov = {k: v for k, v in (("box", a.box), ("cpu", a.cpu), ("compile_box", a.compile_box)) if v is not None}
    if a.route_margin is not None and a.route_rule != "margin":
        raise SystemExit("--route-margin applies only with --route-rule margin")
    work(store, once=a.once, worker_id=a.id, overrides=ov, lease_s=a.lease, max_attempts=a.max_attempts,
         health_profile=a.profile, canary=not a.no_canary, canary_every_jobs=a.canary_every,
         canary_interval_s=a.canary_interval, tolerance=a.tolerance, scale_tl=not a.no_scale,
         node_class=a.node_class, reference_class=a.reference_class, route_margin=a.route_margin,
         route_rule=a.route_rule, route_defer_s=a.route_defer)


def cmd_calibrate(a, store):
    from .worker.health import CanaryRunner, calibrate, reference, tl_scale, worker_key
    from .worker.worker import Runner, compile_box_for
    ov = {k: v for k, v in (("box", a.box), ("cpu", a.cpu), ("compile_box", a.compile_box)) if v is not None}
    r = Runner(store, a.profile, ov)
    key = worker_key(r.prof)
    print(f"calibrating {key} (profile {a.profile}, {a.n} runs per canary" + (", REFERENCE" if a.reference else "") + ")")
    base = calibrate(store, CanaryRunner(r, compile_box_for(r.prof)).run, key, a.n, a.reference, a.profile)
    if not a.reference:
        scale, info = tl_scale(base, reference(store))
        print(f"TL scale vs reference: {scale:.3f} {info}")


def cmd_health(a, store):
    import datetime as dt
    fmt = lambda t: dt.datetime.fromtimestamp(t).strftime("%m-%d %H:%M:%S") if t else "-"
    print("calibrations (latest per worker and canary):")
    for r in store.db.execute("SELECT worker_key, canary, median_s, rmad, n, is_reference, created_at t "
                              "FROM worker_calibration w WHERE created_at = (SELECT MAX(created_at) FROM "
                              "worker_calibration x WHERE x.worker_key = w.worker_key AND x.canary = w.canary) "
                              "ORDER BY worker_key, canary"):
        print(f"  {r['worker_key']:24s} {r['canary']:8s} {r['median_s'] * 1000:7.1f} ms  rMAD {r['rmad']:.2%}  n={r['n']}"
              f"{'  reference' if r['is_reference'] else ''}  {fmt(r['t'])}")
    print("latest canary checks:")
    for r in store.db.execute("SELECT worker_key, canary, ratio, ok, created_at FROM canary_runs ORDER BY id DESC LIMIT ?", (a.n,)):
        print(f"  {fmt(r['created_at'])} {r['worker_key']:24s} {r['canary']:8s} x{r['ratio']:.3f} {'ok' if r['ok'] else 'OFF'}")
    print("worker events:")
    for r in store.db.execute("SELECT worker_id, kind, detail_json, created_at FROM worker_events ORDER BY id DESC LIMIT ?", (a.n,)):
        print(f"  {fmt(r['created_at'])} {r['worker_id']:28s} {r['kind']:10s} {r['detail_json'][:90]}")
    n = store.db.execute("SELECT COUNT(*) FROM jobs WHERE suspect=1").fetchone()[0]
    print(f"suspect jobs: {n}" + (" (oj contest rejudge <id> --suspect)" if n else ""))
    rows = store.db.execute("SELECT node_class, status, COUNT(*) n FROM jobs WHERE node_class IS NOT NULL "
                            "GROUP BY node_class, status ORDER BY node_class, status").fetchall()
    if rows:        # borderline results routed to the reference node type; queued ones wait for such a worker
        print("routed jobs: " + ", ".join(f"{r['node_class']} {r['status']} {r['n']}" for r in rows))


def cmd_status(a, store):
    for j in store.jobs(a.n):
        # node: the class a routed job is reserved for, and the job whose result it re-decides
        node = f"->{j['node_class']} (job {j['parent_job']})" if j.get("node_class") else ""
        print(f"{j['id']:4d} {j['status']:8s} {j['verdict'] or '':4s} {j['submission_id']:24s} {j['profile']:10s} "
              f"{j['policy']:10s} {node:16s} {j['worker_id'] or ''} {j['error'] or ''}")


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
    ap.add_argument("--db", help="SQLite file or postgresql:// URL (default data/oj.sqlite, or $OJ_DB)")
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
    p.add_argument("--profile", default="contest", help="profile for canary checks (default contest)")
    p.add_argument("--no-canary", action="store_true", help="no health checks")
    p.add_argument("--canary-every", type=int, default=25, help="check after this many jobs (default 25)")
    p.add_argument("--canary-interval", type=float, default=300, help="and at least every this many s (default 300)")
    p.add_argument("--tolerance", type=float, default=0.05, help="canary band, at least ±this (default 0.05)")
    p.add_argument("--no-scale", action="store_true", help="do not scale TL by this worker's speed vs the reference")
    p.add_argument("--node-class", help="this worker's node type (e.g. P, E): it also takes jobs routed to that type")
    p.add_argument("--reference-class", help="node type that decides timing results (the one TL was set on)")
    p.add_argument("--route-rule", choices=("screen", "margin"), default="screen",
                   help="screen (default): settle only WA/RE/MLE/OLE/CE here, re-decide every AC and TLE on the "
                        "reference (pass/fail scoring). margin: the one-sided rule of node-pe-1..3, NOT safe "
                        "(node-stress-2), only to reproduce those experiments")
    p.add_argument("--route-margin", type=float, default=None,
                   help="with --route-rule margin: one-sided band on a slower/faster node (default 0.20), "
                        "±band on a node of unknown speed (default 0.30)")
    p.add_argument("--route-defer", type=float, default=2.0,
                   help="a non-reference worker leaves a new job to the reference workers for this many s, so an "
                        "idle reference judges it once instead of both nodes (default 2; 0: take it at once)")
    p.set_defaults(f=cmd_worker)
    p = sp.add_parser("calibrate", help="measure this worker's canary baseline (once per machine and box)")
    p.add_argument("--box", type=int); p.add_argument("--cpu", type=int); p.add_argument("--compile-box", type=int)
    p.add_argument("--profile", default="contest"); p.add_argument("--n", type=int, default=15)
    p.add_argument("--reference", action="store_true", help="this worker defines TL (others are scaled to it)")
    p.set_defaults(f=cmd_calibrate)
    p = sp.add_parser("health", help="calibrations, canary checks, quarantines, suspect jobs")
    p.add_argument("-n", type=int, default=10); p.set_defaults(f=cmd_health)
    p = sp.add_parser("web", help="web UI and JSON API (docs at /docs)")
    p.add_argument("--host", default="127.0.0.1"); p.add_argument("--port", type=int, default=8000)
    p.add_argument("--trusted-proxy", default="127.0.0.1", help="reverse proxy allowed to set X-Forwarded-For")
    p.add_argument("--workers", type=int, default=1, help="web processes (use PostgreSQL with more than 1-2)")
    p.add_argument("--log-level", default="info")
    p.set_defaults(f=cmd_web, nodb=True)
    p = sp.add_parser("hwd", help="root daemon for read-only MSR/RAPL queries (the worker then needs no root)")
    p.add_argument("--socket", default=os.environ.get("OJ_HWD_SOCK", "/run/oj-hwd.sock")); p.add_argument("--group", help="group allowed to connect (e.g. oj)")
    p.set_defaults(f=cmd_hwd, nodb=True)
    ls = sp.add_parser("limits", help="time limit per (problem, language)").add_subparsers(dest="sub", required=True)
    p = ls.add_parser("compute", help="from reference solutions problems/<id>/refs/<lang>/{pass,tle}/*")
    p.add_argument("problems", nargs="+"); p.add_argument("--lang", help="only these languages, comma-separated")
    p.add_argument("--profile", default="contest"); p.add_argument("--reps", type=int, default=5)
    p.add_argument("--mult", type=float, default=2.0, help="TL = slowest passing reference x mult (default 2)")
    p.add_argument("--margin", type=float, default=0.1, help="min distance to passing / TLE references (default 10%%)")
    p.add_argument("--box", type=int); p.add_argument("--cpu", type=int); p.add_argument("--compile-box", type=int)
    p.add_argument("--no-scale", action="store_true", help="do not convert to reference-worker units")
    p.add_argument("--dry-run", action="store_true", help="measure and print, do not store")
    p.set_defaults(f=cmd_limits_compute)
    p = ls.add_parser("show", help="the limit each (problem, language) is judged with, and where it comes from")
    p.add_argument("problem", nargs="*"); p.add_argument("--profile", default="contest")
    p.set_defaults(f=cmd_limits_show)
    p = ls.add_parser("set"); p.add_argument("problem"); p.add_argument("lang"); p.add_argument("ms", type=int)
    p.set_defaults(f=cmd_limits_set)
    p = ls.add_parser("clear"); p.add_argument("problem"); p.add_argument("lang", nargs="?")
    p.set_defaults(f=cmd_limits_clear)
    us = sp.add_parser("user", help="contest users").add_subparsers(dest="sub", required=True)
    p = us.add_parser("add"); p.add_argument("username"); p.add_argument("--display-name")
    p.add_argument("--admin", action="store_true"); p.add_argument("--password-stdin", action="store_true")
    p.set_defaults(f=cmd_user_add)
    us.add_parser("list").set_defaults(f=cmd_user_list)
    cs_ = sp.add_parser("contest", help="ICPC-style contests").add_subparsers(dest="sub", required=True)
    p = cs_.add_parser("create"); p.add_argument("id"); p.add_argument("--title")
    p.add_argument("--start", required=True, help="now, +15m, or ISO time e.g. 2026-12-10T08:00")
    p.add_argument("--duration", required=True, help="e.g. 5h, 90m"); p.add_argument("--freeze", default="0")
    p.add_argument("--penalty", default="20m"); p.add_argument("--problems", required=True, help="A=p1,B=p2,...")
    p.add_argument("--profile", default="contest"); p.add_argument("--policy", default="cpu_fixed")
    p.add_argument("--languages", help="allowed language ids, comma-separated (default all)")
    p.add_argument("--interval", type=float, default=10, help="min seconds between a user's submissions")
    p.add_argument("--max-source-kb", type=int, default=64); p.add_argument("--open", action="store_true",
                                                                           help="anyone may join by submitting")
    p.set_defaults(f=cmd_contest_create)
    cs_.add_parser("list").set_defaults(f=cmd_contest_list)
    p = cs_.add_parser("register"); p.add_argument("id"); p.add_argument("users", nargs="+")
    p.set_defaults(f=cmd_contest_register)
    p = cs_.add_parser("submit"); p.add_argument("id"); p.add_argument("user"); p.add_argument("label")
    p.add_argument("lang"); p.add_argument("source"); p.set_defaults(f=cmd_contest_submit)
    p = cs_.add_parser("subs"); p.add_argument("id"); p.add_argument("--user"); p.set_defaults(f=cmd_contest_subs)
    p = cs_.add_parser("scoreboard"); p.add_argument("id"); p.add_argument("--admin", action="store_true",
                                                                         help="show results hidden by the freeze")
    p.set_defaults(f=cmd_contest_scoreboard)
    p = cs_.add_parser("whatif", help="scoreboard under another policy, replayed from the recorded runs")
    p.add_argument("id"); p.add_argument("policy", help="e.g. median_of_k:k=3 or pl1_rerun")
    p.add_argument("--retl", action="store_true", help="use the time limits in force now (oj limits), not the recorded ones")
    p.set_defaults(f=cmd_contest_whatif)
    p = cs_.add_parser("rejudge"); p.add_argument("id"); p.add_argument("--label")
    p.add_argument("--submission", action="append"); p.add_argument("--only-errors", action="store_true")
    p.add_argument("--suspect", action="store_true", help="judged by a worker that then failed its canary check")
    p.add_argument("--borderline", type=float, metavar="MARGIN", help="within ±MARGIN of TL, e.g. 0.05")
    p.add_argument("--policy", help="override, e.g. adaptive:margin=0.05,max_runs=7 for borderline cases")
    p.set_defaults(f=cmd_contest_rejudge)
    p = cs_.add_parser("borderline", help="submissions within ±margin of the time limit")
    p.add_argument("id"); p.add_argument("--margin", type=float, default=0.05); p.set_defaults(f=cmd_contest_borderline)
    p = cs_.add_parser("finalize"); p.add_argument("id"); p.set_defaults(f=cmd_contest_finalize)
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
