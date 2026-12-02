#!/usr/bin/env python3
"""Measurement harness for OJ fairness study.
Backends: direct (perf + taskset) or isolate (perf + taskset + isolate --cg).
Each run -> one JSON line. Run order is shuffled across (program, condition).
  ./runner.py run   --config known.json --workdir . --reps 30 --out r.jsonl
  ./runner.py run   --backend isolate --config known.json --workdir . --reps 30 --out r_iso.jsonl
  ./runner.py summarize r.jsonl
"""
import argparse, glob, hashlib, json, os, random, re, shutil, statistics as st, subprocess, sys, tempfile, time

EVENTS = "cycles:u,instructions:u,task-clock"

def rd(path, conv=str):
    try:
        with open(path) as f: return conv(f.read().strip())
    except Exception: return None

def hw_state(cpu):
    temps = []
    for z in glob.glob("/sys/class/thermal/thermal_zone*/temp"):
        v = rd(z, int)
        if v is not None: temps.append(v / 1000)
    return {
        "no_turbo": rd("/sys/devices/system/cpu/intel_pstate/no_turbo", int),
        "cur_khz": rd(f"/sys/devices/system/cpu/cpu{cpu}/cpufreq/scaling_cur_freq", int),
        "temp_max_c": max(temps) if temps else None,
    }

def parse_perf(path):
    out = {}
    try: lines = open(path).read().splitlines()
    except Exception: return out
    for l in lines:
        p = l.split(",")
        if len(p) < 5 or l.startswith("#"): continue
        ev = p[2]
        try: val = float(p[0])
        except ValueError: val = None          # "<not counted>"
        key = "cycles" if "cycles" in ev else "instructions" if "instructions" in ev else "task_clock_ms" if "task-clock" in ev else None
        if key:
            out[key] = val
            if key != "task_clock_ms":
                try: out[key + "_pct_running"] = float(p[4])
                except ValueError: pass
    return out

def parse_meta(path):
    m = {}
    try:
        for l in open(path):
            if ":" in l:
                k, v = l.strip().split(":", 1); m[k] = v
    except Exception: pass
    return m

def run_direct(prog, workdir, cpu, use_perf):
    cmd = list(prog["cmd"])
    if cpu is not None: cmd = ["taskset", "-c", str(cpu)] + cmd
    pf = tempfile.mktemp(suffix=".perf")
    if use_perf:
        cmd = ["perf", "stat", "--cputype", "core", "--no-scale", "-x,", "-e", EVENTS, "-o", pf, "--"] + cmd
    t0 = time.perf_counter()
    p = subprocess.run(cmd, cwd=workdir, capture_output=True, text=True, timeout=prog.get("timeout", 120))
    wall = time.perf_counter() - t0
    if p.returncode != 0:
        raise RuntimeError(f"exit {p.returncode}: {p.stderr.strip()[:300]}")
    res = {"wall_s": wall, "exit": p.returncode, "stdout_sha1": hashlib.sha1(p.stdout.encode()).hexdigest()[:12]}
    if use_perf: res.update(parse_perf(pf))
    if os.path.exists(pf): os.remove(pf)
    return res

def run_isolate(prog, workdir, cpu, use_perf, box):
    base = ["isolate", "--cg", "-b", str(box)]
    boxdir = subprocess.run(base + ["--init"], capture_output=True, text=True, check=True).stdout.strip() + "/box"
    try:
        for f in prog["files"]: shutil.copy(os.path.join(workdir, f), boxdir)
        meta = tempfile.mktemp(suffix=".meta"); pf = tempfile.mktemp(suffix=".perf")
        cmd0 = list(prog["cmd"])
        if not cmd0[0].startswith("./") and not os.path.isabs(cmd0[0]): cmd0[0] = shutil.which(cmd0[0]) or cmd0[0]
        iso = base + ["-M", meta, "--full-env", "-p64", "-t", str(prog.get("tl", 30)), "-w", str(prog.get("wl", 60)),
                      "--cg-mem=%d" % prog.get("mem_kb", 2000000), "--stdout=out.txt", "--stderr=err.txt", "--run", "--"] + cmd0
        cmd = (["taskset", "-c", str(cpu)] if cpu is not None else []) + iso
        if use_perf:
            cmd = ["perf", "stat", "--cputype", "core", "--no-scale", "-x,", "-e", EVENTS, "-o", pf, "--"] + cmd
        t0 = time.perf_counter()
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        wall = time.perf_counter() - t0
        if p.returncode == 2:
            raise RuntimeError(f"isolate internal error: {p.stderr.strip()[:300]}")
        m = parse_meta(meta)
        out = open(os.path.join(boxdir, "out.txt"), "rb").read() if os.path.exists(os.path.join(boxdir, "out.txt")) else b""
        res = {"wall_s": wall, "exit": p.returncode, "stdout_sha1": hashlib.sha1(out).hexdigest()[:12], "isolate": m}
        if use_perf: res.update(parse_perf(pf))
        for f in (meta, pf):
            if os.path.exists(f): os.remove(f)
        return res
    finally:
        subprocess.run(base + ["--cleanup"], capture_output=True)

def cmd_run(a):
    progs = json.load(open(a.config))
    conds = [("pinned", a.cpu), ("unpinned", None)] if a.conds == "both" else [(a.conds, a.cpu if a.conds == "pinned" else None)]
    plan = [(p, c) for p in progs for c in conds for _ in range(a.reps)]
    random.Random(a.seed).shuffle(plan)
    with open(a.out, "a") as fo:
        for i, (p, (cname, cpu)) in enumerate(plan):
            st0 = hw_state(a.cpu)
            try:
                r = run_isolate(p, a.workdir, cpu, not a.no_perf, a.box) if a.backend == "isolate" else run_direct(p, a.workdir, cpu, not a.no_perf)
            except Exception as e:
                r = {"error": repr(e)}
            r.update({"i": i, "prog": p["name"], "cond": cname, "backend": a.backend, "hw_before": st0, "ts": time.time()})
            if r.get("cycles") and r.get("task_clock_ms"): r["eff_ghz"] = r["cycles"] / (r["task_clock_ms"] * 1e6)
            fo.write(json.dumps(r) + "\n"); fo.flush()
            print(f"[{i+1}/{len(plan)}] {p['name']:14s} {cname:9s} wall={r.get('wall_s', 0):.3f}s tc={r.get('task_clock_ms')} eff={r.get('eff_ghz')}", flush=True)
            if a.cooldown: time.sleep(a.cooldown)

NAN = float("nan")
def cv(x): return st.stdev(x) / st.mean(x) * 100 if len(x) > 1 else NAN
def med(x): return st.median(x) if x else NAN
def mean(x): return st.mean(x) if x else NAN

def cmd_summarize(a):
    rows = [json.loads(l) for l in open(a.file) if l.strip()]
    keys = sorted({(r["prog"], r["cond"]) for r in rows if "error" not in r})
    for pr, cd in sorted({(r["prog"], r["cond"]) for r in rows if "error" in r} - set(keys)):
        e = next(r for r in rows if r["prog"] == pr and r["cond"] == cd and "error" in r)
        print(f"ALL RUNS FAILED: {pr} {cd}: {e['error'][:200]}")
    print(f"{'prog':14s} {'cond':9s} {'n':>3s} {'tc_med':>8s} {'tc_CV%':>7s} {'cyc_CV%':>8s} {'ins_CV%':>8s} {'effGHz':>7s} {'low%run':>7s} {'outputs':>7s}")
    for pr, cd in keys:
        s = [r for r in rows if r["prog"] == pr and r["cond"] == cd and "error" not in r]
        for r in s:
            r.setdefault("task_clock_ms", r["wall_s"] * 1000)
        g = lambda k: [r[k] for r in s if r.get(k)]
        low = sum(1 for r in s if min(r.get("cycles_pct_running", 100), r.get("instructions_pct_running", 100)) < 99)
        print(f"{pr:14s} {cd:9s} {len(s):3d} {med(g('task_clock_ms')):8.1f} {cv(g('task_clock_ms')):7.2f} {cv(g('cycles')):8.2f} {cv(g('instructions')):8.2f} {mean(g('eff_ghz')):7.2f} {low:7d} {len({r['stdout_sha1'] for r in s}):7d}")
    err = [r for r in rows if "error" in r]
    if err: print(f"\n{len(err)} runs failed, first: {err[0]['error']}")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="c", required=True)
    r = sp.add_parser("run"); r.add_argument("--config", required=True); r.add_argument("--workdir", default=".")
    r.add_argument("--reps", type=int, default=30); r.add_argument("--out", required=True)
    r.add_argument("--backend", choices=["direct", "isolate"], default="direct"); r.add_argument("--cpu", type=int, default=2)
    r.add_argument("--conds", choices=["pinned", "unpinned", "both"], default="pinned"); r.add_argument("--seed", type=int, default=1)
    r.add_argument("--box", type=int, default=0); r.add_argument("--cooldown", type=float, default=0)
    r.add_argument("--no-perf", action="store_true"); r.set_defaults(f=cmd_run)
    s = sp.add_parser("summarize"); s.add_argument("file"); s.set_defaults(f=cmd_summarize)
    a = ap.parse_args(); a.f(a)
