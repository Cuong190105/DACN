"""Contest load test for the web tier: N contestants log in at the start (login storm), then for `duration`
seconds each one polls the scoreboard and their own submissions every `poll` s and submits now and then
(exponential inter-arrival, mean `submit_every` s). Reports latency percentiles and errors per operation.

    # once: users lt0001..ltNNNN and contest `load` (needs OJ_DB or --db; creating users runs scrypt N times)
    .venv/bin/python scripts/loadtest.py setup --db <sqlite file or postgresql://...> --users 300
    # then, against a running `oj web`:
    .venv/bin/python scripts/loadtest.py run --base http://127.0.0.1:8000 --users 300 --duration 60 --out r.json

The client is one asyncio process; check that it is not the bottleneck (its CPU is printed at the end).
Judging is not part of this test: submissions only queue jobs (run workers separately to measure throughput).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import resource
import statistics as st
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

SRC = "#include <cstdio>\nint main(){int n;scanf(\"%d\",&n);printf(\"0 0\\n\");}\n"   # WA, compiles fast


def pw(prefix, i):
    return f"{prefix}-pass-{i:04d}"


def setup(a):
    from oj.contest import service as cs
    from oj.core.problems import load_problems
    from oj.store.db import Store
    s = Store(a.db)
    for p in load_problems().values():
        s.upsert_problem(p)
    t0 = time.time()
    uids = []
    for i in range(1, a.users + 1):
        name = f"{a.prefix}{i:04d}"
        r = s.db.execute("SELECT id FROM users WHERE username=?", (name,)).fetchone()
        uids.append(r[0] if r else cs.create_user(s, name, pw(a.prefix, i)))
    if not s.db.execute("SELECT 1 FROM contests WHERE id=?", (a.contest,)).fetchone():
        cs.create_contest(s, a.contest, "Load test", time.time() - 60, 5 * 3600, {"A": "p1", "B": "p2", "C": "p3"},
                          submit_interval_s=10)
    for u in uids:
        if not cs.is_registered(s, a.contest, u):
            cs.register(s, a.contest, u)
    print(f"{len(uids)} users, contest {a.contest} ready ({time.time() - t0:.1f} s)")
    s.close()


class Stats:
    def __init__(self):
        self.lat: dict[str, list[float]] = {}
        self.err: dict[str, dict[str, int]] = {}

    def add(self, op, dt, status):
        if 200 <= status < 300:
            self.lat.setdefault(op, []).append(dt)
        else:
            e = self.err.setdefault(op, {})
            e[str(status)] = e.get(str(status), 0) + 1

    def summary(self, wall):
        out = {}
        for op in sorted(set(self.lat) | set(self.err)):
            xs = sorted(self.lat.get(op, []))
            q = lambda f: round(1000 * xs[min(len(xs) - 1, int(f * len(xs)))], 1) if xs else None
            n_err = sum(self.err.get(op, {}).values())
            out[op] = {"ok": len(xs), "errors": self.err.get(op, {}), "err_rate": round(n_err / max(1, len(xs) + n_err), 4),
                       "rps": round(len(xs) / wall, 1), "p50_ms": q(.5), "p95_ms": q(.95), "p99_ms": q(.99),
                       "max_ms": round(1000 * xs[-1], 1) if xs else None,
                       "mean_ms": round(1000 * st.mean(xs), 1) if xs else None}
        return out


async def req(client, stats, op, method, url, **kw):
    t = time.perf_counter()
    try:
        r = await client.request(method, url, **kw)
        status = r.status_code
    except Exception as e:                                  # timeouts, refused connections
        r, status = None, type(e).__name__
        stats.err.setdefault(op, {}).setdefault(status, 0)
        stats.err[op][status] += 1
        return None
    stats.add(op, time.perf_counter() - t, status)
    return r


async def contestant(i, a, client, stats, token, stop_at):
    h = {"Authorization": f"Bearer {token}"}
    rnd = random.Random(i)
    next_sub = time.monotonic() + rnd.expovariate(1 / a.submit_every)
    await asyncio.sleep(rnd.uniform(0, a.poll))             # spread the polls
    while time.monotonic() < stop_at:
        await req(client, stats, "scoreboard", "GET", f"/api/contests/{a.contest}/scoreboard")
        await req(client, stats, "my_subs", "GET", f"/api/contests/{a.contest}/submissions", headers=h)
        if time.monotonic() >= next_sub:
            await req(client, stats, "submit", "POST", f"/api/contests/{a.contest}/submissions", headers=h,
                      json={"label": rnd.choice("ABC"), "language": "cpp", "source": SRC + f"// {i} {time.time()}\n"})
            next_sub = time.monotonic() + max(a.min_interval, rnd.expovariate(1 / a.submit_every))
        await asyncio.sleep(a.poll * rnd.uniform(0.8, 1.2))


async def drive(a, ids, start_at):
    """One client process: contestants `ids`. Returns (stats, login wall, steady wall)."""
    import httpx
    stats = Stats()
    limits = httpx.Limits(max_connections=a.connections, max_keepalive_connections=a.connections)
    async with httpx.AsyncClient(base_url=a.base, limits=limits, timeout=a.timeout) as client:
        await asyncio.sleep(max(0.0, start_at - time.time()))        # all processes start the storm together
        t0 = time.perf_counter()
        rs = await asyncio.gather(*(req(client, stats, "login", "POST", "/api/login",
                                        json={"username": f"{a.prefix}{i:04d}", "password": pw(a.prefix, i)})
                                    for i in ids))
        login_wall = time.perf_counter() - t0
        tokens = [(i, r.json()["token"]) for i, r in zip(ids, rs) if r is not None and r.status_code == 200]
        t1 = time.perf_counter()
        stop_at = time.monotonic() + a.duration
        await asyncio.gather(*(contestant(i, a, client, stats, tok, stop_at) for i, tok in tokens))
        wall = time.perf_counter() - t1
    ru = resource.getrusage(resource.RUSAGE_SELF)
    return stats.lat, stats.err, login_wall, wall, len(tokens), ru.ru_utime + ru.ru_stime


def _child(args):
    a, ids, start_at = args
    return asyncio.run(drive(a, ids, start_at))


def run(a):
    """`procs` client processes (one asyncio process saturates its core at a few hundred requests/s)."""
    from multiprocessing import Pool
    ids = list(range(1, a.users + 1))
    parts = [ids[k::a.procs] for k in range(a.procs)]
    start_at = time.time() + 2
    with Pool(a.procs) as pool:
        res = pool.map(_child, [(a, p, start_at) for p in parts])
    stats = Stats()
    for lat, err, *_ in res:
        for op, xs in lat.items():
            stats.lat.setdefault(op, []).extend(xs)
        for op, e in err.items():
            for k, n in e.items():
                stats.err.setdefault(op, {})[k] = stats.err.get(op, {}).get(k, 0) + n
    login_wall, wall = max(r[2] for r in res), max(r[3] for r in res)
    print(f"login storm: {sum(r[4] for r in res)}/{a.users} in {login_wall:.1f} s", file=sys.stderr)
    out = {"base": a.base, "users": a.users, "duration_s": a.duration, "poll_s": a.poll,
           "submit_every_s": a.submit_every, "login_storm_s": round(login_wall, 2), "steady_wall_s": round(wall, 1),
           "procs": a.procs, "client_cpu_s": [round(r[5], 1) for r in res], "label": a.label, "ops": stats.summary(wall)}
    out["ops"].get("login", {}).update(rps=round(len(stats.lat.get("login", [])) / login_wall, 1))
    total = sum(v["ok"] for k, v in out["ops"].items() if k != "login")
    out["steady_rps"] = round(total / wall, 1)
    print(json.dumps(out, indent=1))
    if a.out:
        with open(a.out, "a") as f:
            f.write(json.dumps(out) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("setup"); p.add_argument("--db", default=os.environ.get("OJ_DB"))
    p.add_argument("--users", type=int, default=200); p.add_argument("--contest", default="load")
    p.add_argument("--prefix", default="lt")
    p = sp.add_parser("run"); p.add_argument("--base", default="http://127.0.0.1:8000")
    p.add_argument("--users", type=int, default=200); p.add_argument("--contest", default="load")
    p.add_argument("--prefix", default="lt"); p.add_argument("--duration", type=float, default=60)
    p.add_argument("--poll", type=float, default=5, help="seconds between a contestant's polls")
    p.add_argument("--submit-every", type=float, default=120, help="mean seconds between a contestant's submissions")
    p.add_argument("--min-interval", type=float, default=11, help="(the contest's rate limit is 10 s)")
    p.add_argument("--connections", type=int, default=200); p.add_argument("--timeout", type=float, default=30)
    p.add_argument("--label", default=""); p.add_argument("--out")
    p.add_argument("--procs", type=int, default=1, help="client processes")
    a = ap.parse_args()
    if a.cmd == "setup":
        setup(a)
    else:
        run(a)


if __name__ == "__main__":
    main()
