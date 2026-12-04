#!/usr/bin/env python3
"""Measurement harness for OJ fairness study.
Backends: direct (perf + taskset) or isolate (perf + taskset + isolate --cg).
Each run -> one JSON line. Run order is shuffled across (program, condition).
  ./runner.py run   --config known.json --workdir . --reps 30 --out r.jsonl
  ./runner.py run   --backend isolate --config known.json --workdir . --reps 30 --out r_iso.jsonl
  ./runner.py summarize r.jsonl
"""
import argparse, glob, threading, hashlib, json, os, random, re, shutil, statistics as st, subprocess, sys, tempfile, time

# stall events: cycles with an outstanding L3 / L2 miss and no execution (memory waiting time, in core cycles)
# ref-cycles:u counts at the constant TSC rate (2.112 GHz here) only while unhalted in user mode -> true user time.
# (task-clock includes kernel time even with :u; found out on 03/12 after the evaluation run.)
# resource_stalls.sb = cycles stalled on a full store buffer; ocr.demand_rfo.l3_miss / offcore_requests.demand_rfo = share of
# stores (RFOs) that go to DRAM -> store-side memory time for bandwidth-bound streaming writes (added 03/12, T_norm3).
EVENTS = ("cycles:u,instructions:u,ref-cycles:u,task-clock,cpu_core/cycle_activity.stalls_l3_miss/u,"
          "cpu_core/resource_stalls.sb/u,cpu_core/ocr.demand_rfo.l3_miss/u,cpu_core/offcore_requests.demand_rfo/u")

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
        "platform_profile": rd("/sys/firmware/acpi/platform_profile"),
        "epp": rd(f"/sys/devices/system/cpu/cpu{cpu}/cpufreq/energy_performance_preference"),
    }

def core_temp_path(cpu):
    """coretemp hwmon file for the physical core that `cpu` belongs to."""
    cid = rd(f"/sys/devices/system/cpu/cpu{cpu}/topology/core_id")
    for lab in glob.glob("/sys/class/hwmon/hwmon*/temp*_label"):
        if rd(lab) == f"Core {cid}": return lab.replace("_label", "_input")
    return None

def pkg_temp_path():
    for z in glob.glob("/sys/class/thermal/thermal_zone*"):
        if rd(z + "/type") == "x86_pkg_temp": return z + "/temp"
    return None

RAPL = "/sys/class/powercap/intel-rapl:0/energy_uj"   # root-only by default; skipped if unreadable

PKG_PERF_STATUS = 0x613   # MSR_PKG_PERF_STATUS: cumulative time the package was throttled by RAPL (root only)

def rapl_throttle(cpu):
    msr_reader(cpu)
    fd = _MSR_FD.get(cpu)
    if fd is None: return None
    try: return int.from_bytes(os.pread(fd, 8, PKG_PERF_STATUS), "little") & 0xFFFFFFFF
    except OSError: return None

def counters(cpu):
    """Cumulative counters read before and after each run; the difference covers the run."""
    tt = f"/sys/devices/system/cpu/cpu{cpu}/thermal_throttle/"
    return {"core_thr_n": rd(tt + "core_throttle_count", int), "core_thr_ms": rd(tt + "core_throttle_total_time_ms", int),
            "pkg_thr_n": rd(tt + "package_throttle_count", int), "pkg_thr_ms": rd(tt + "package_throttle_total_time_ms", int),
            "rapl_uj": rd(RAPL, int), "rapl_thr": rapl_throttle(cpu), "t": time.perf_counter()}

# MSR_CORE_PERF_LIMIT_REASONS (0x64F), bits 0-15 = reasons active now. Names follow turbostat's decoder.
# Root-only; readable under Secure Boot "integrity" lockdown (writes are blocked, so the sticky log bits cannot be cleared).
LIMIT_MSR = 0x64F
LIMIT_BITS = {0: "PROCHOT", 1: "Thermal", 4: "Graphics", 5: "AutoHWP", 6: "VRTherm", 8: "Amps",
              9: "CorePwr", 10: "PL1", 11: "PL2", 12: "MultiCoreTurbo", 13: "Transitions"}

_MSR_FD = {}
def msr_reader(cpu):
    """Opens /dev/cpu/N/msr once per process and reuses the descriptor (one fd per run leaked before)."""
    try:
        if cpu not in _MSR_FD: _MSR_FD[cpu] = os.open(f"/dev/cpu/{cpu}/msr", os.O_RDONLY)
        fd = _MSR_FD[cpu]
        os.pread(fd, 8, LIMIT_MSR)
        return lambda: int.from_bytes(os.pread(fd, 8, LIMIT_MSR), "little") & 0xFFFF
    except OSError:
        return None

class Sampler:
    """Samples core/package temperature and the cpufreq of `cpu` every `interval` s while a run is in progress."""
    def __init__(self, cpu, interval):
        self.cpu, self.interval = cpu, interval
        self.core_p, self.pkg_p = core_temp_path(cpu), pkg_temp_path()
        self.freq_p = f"/sys/devices/system/cpu/cpu{cpu}/cpufreq/scaling_cur_freq"
        self.msr = msr_reader(cpu)
    def __enter__(self):
        self.samples, self.stop = [], threading.Event()
        self.c0 = counters(self.cpu)
        self.th = threading.Thread(target=self._loop, daemon=True); self.th.start()
        return self
    def _loop(self):
        while not self.stop.is_set():
            self.samples.append((rd(self.core_p, int) if self.core_p else None, rd(self.pkg_p, int), rd(self.freq_p, int),
                                 self.msr() if self.msr else None))
            self.stop.wait(self.interval)
    def __exit__(self, *exc):
        self.stop.set(); self.th.join(); c1 = counters(self.cpu)
        d = lambda k: c1[k] - self.c0[k] if c1[k] is not None and self.c0[k] is not None else None
        col = lambda j: [x[j] for x in self.samples if x[j] is not None]
        ct, pt, fq = col(0), col(1), col(2)
        self.result = {
            "n_samples": len(self.samples),
            "core_temp_max_c": max(ct) / 1000 if ct else None, "core_temp_mean_c": mean(ct) / 1000 if ct else None,
            "pkg_temp_max_c": max(pt) / 1000 if pt else None,
            "freq_min_mhz": min(fq) / 1000 if fq else None, "freq_mean_mhz": mean(fq) / 1000 if fq else None,
            "core_thr_n": d("core_thr_n"), "core_thr_ms": d("core_thr_ms"),
            "pkg_thr_n": d("pkg_thr_n"), "pkg_thr_ms": d("pkg_thr_ms"),
            "rapl_thr_ticks": (d("rapl_thr") % (1 << 32)) if d("rapl_thr") is not None else None,
            "pkg_watts": d("rapl_uj") / 1e6 / (c1["t"] - self.c0["t"]) if d("rapl_uj") is not None and d("rapl_uj") >= 0 else None,
        }
        lim = col(3)
        if lim:   # fraction of samples in which each limit reason was active
            self.result["limit_frac"] = {n: round(sum(1 for v in lim if v >> b & 1) / len(lim), 3)
                                         for b, n in LIMIT_BITS.items() if any(v >> b & 1 for v in lim)}
        return False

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
        key = "stalls_sb" if "resource_stalls.sb" in ev else "rfo_l3miss" if "demand_rfo.l3_miss" in ev else \
              "rfo_all" if "offcore_requests.demand_rfo" in ev else "ref_cycles" if "ref-cycles" in ev else "stalls_l3" if "stalls_l3_miss" in ev else "stalls_l2" if "stalls_l2_miss" in ev else "cycles" if "cycles" in ev else "instructions" if "instructions" in ev else "task_clock_ms" if "task-clock" in ev else None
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

def run_isolate(prog, workdir, box, use_perf):
    """perf runs INSIDE the box: isolate is setuid root, and the kernel detaches the
    caller's perf counters on a setuid exec, so perf outside only sees isolate itself.
    CPU placement comes from the box's cgroup cpuset (boxN.cpus in isolate config),
    which overrides any taskset applied outside."""
    base = ["isolate", "--cg", "-b", str(box)]
    subprocess.run(base + ["--cleanup"], capture_output=True)
    boxdir = subprocess.run(base + ["--init"], capture_output=True, text=True, check=True).stdout.strip() + "/box"
    try:
        for f in prog["files"]: shutil.copy(os.path.join(workdir, f), boxdir)
        if prog.get("stdin"): shutil.copy(os.path.join(workdir, prog["stdin"]), os.path.join(boxdir, "in.txt"))
        meta = tempfile.mktemp(suffix=".meta")
        cmd0 = list(prog["cmd"])
        # /etc is not mounted in the box, so /usr/bin/java -> /etc/alternatives/... dangles: use the real path.
        if not cmd0[0].startswith("./") and not os.path.isabs(cmd0[0]): cmd0[0] = shutil.which(cmd0[0]) or cmd0[0]
        if os.path.isabs(cmd0[0]): cmd0[0] = os.path.realpath(cmd0[0])
        if use_perf:   # perf needs /sys to find the hybrid cpu_core PMU
            cmd0 = [os.path.realpath(shutil.which("perf")), "stat", "--cputype", "core", "--no-scale", "-x,", "-e", EVENTS, "-o", "perf.txt", "--"] + cmd0
        cmd = base + ["-M", meta, "--dir=/sys", "--full-env", "-p64", "-t", str(prog.get("tl", 30)), "-w", str(prog.get("wl", 60)),
                      "--cg-mem=%d" % prog.get("mem_kb", 2000000), "--stdout=out.txt", "--stderr=err.txt"] + (["--stdin=in.txt"] if prog.get("stdin") else []) + ["--run", "--"] + cmd0
        t0 = time.perf_counter()
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        wall = time.perf_counter() - t0
        if p.returncode == 2:
            raise RuntimeError(f"isolate internal error: {p.stderr.strip()[:300]}")
        m = parse_meta(meta)
        rdb = lambda n: open(os.path.join(boxdir, n), "rb").read() if os.path.exists(os.path.join(boxdir, n)) else b""
        out = rdb("out.txt")
        res = {"wall_s": wall, "exit": p.returncode, "stdout_sha1": hashlib.sha1(out).hexdigest()[:12], "isolate": m,
               "box": box, "fail": m.get("status"), "stderr_head": rdb("err.txt")[:300].decode(errors="replace")}
        if m.get("time"): res["iso_time_ms"] = float(m["time"]) * 1000
        if m.get("time-wall"): res["iso_wall_ms"] = float(m["time-wall"]) * 1000
        if m.get("cg-mem"): res["cg_mem_kb"] = int(m["cg-mem"])
        if prog.get("expected"):   # token-wise comparison, as a standard checker does
            res["correct"] = out.split() == open(os.path.join(workdir, prog["expected"]), "rb").read().split()
        if use_perf: res.update(parse_perf(os.path.join(boxdir, "perf.txt")))
        if os.path.exists(meta): os.remove(meta)
        return res
    finally:
        subprocess.run(base + ["--cleanup"], capture_output=True)

def one_run(a, p, cname, cpu, extra):
    st0 = hw_state(a.cpu)
    smp = Sampler(a.cpu, a.sample_ms / 1000)
    try:
        with smp:
            r = run_isolate(p, a.workdir, a.box if cname == "pinned" else a.box_unpinned, not a.no_perf) if a.backend == "isolate" else run_direct(p, a.workdir, cpu, not a.no_perf)
    except Exception as e:
        r = {"error": repr(e)}
    if hasattr(smp, "result"): r["during"] = smp.result
    r.update({"prog": p["name"], "cond": cname, "backend": a.backend, "hw_before": st0, "ts": time.time()})
    r.update(extra)
    if r.get("cycles") and r.get("task_clock_ms"): r["eff_ghz"] = r["cycles"] / (r["task_clock_ms"] * 1e6)
    return r

def progress(r, head):
    d = r.get("during", {})
    lim = ",".join(f"{k}:{v:.0%}" for k, v in d.get("limit_frac", {}).items())
    print(f"{head} {r['prog']:14s} {r['cond']:9s} tc={r.get('task_clock_ms') or 0:7.1f} eff={r.get('eff_ghz') or 0:.2f} "
          f"Tmax={d.get('core_temp_max_c')} thr_ms={d.get('core_thr_ms')} W={d.get('pkg_watts') or 0:.1f} {lim}", flush=True)

def chown_out(path):
    """When run with sudo (needed for the MSR), hand the output back to the invoking user."""
    if os.geteuid() == 0 and os.environ.get("SUDO_UID"):
        os.chown(path, int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"]))

def cmd_run(a):
    progs = json.load(open(a.config))
    conds = [("pinned", a.cpu), ("unpinned", None)] if a.conds == "both" else [(a.conds, a.cpu if a.conds == "pinned" else None)]
    plan = [(p, c) for p in progs for c in conds for _ in range(a.reps)]
    random.Random(a.seed).shuffle(plan)
    bad = 0
    with open(a.out, "a") as fo:
        for i, (p, (cname, cpu)) in enumerate(plan):
            r = one_run(a, p, cname, cpu, {"i": i})
            fo.write(json.dumps(r) + "\n"); fo.flush()
            bad = bad + 1 if "error" in r else 0
            if bad >= 5: sys.exit(f"5 consecutive failed runs, stopping. Last error: {r['error']}")
            progress(r, f"[{i+1}/{len(plan)}]")
            if a.cooldown: time.sleep(a.cooldown)
    chown_out(a.out)

NO_TURBO = "/sys/devices/system/cpu/intel_pstate/no_turbo"
def set_turbo(on):
    if rd(NO_TURBO, int) == (0 if on else 1): return
    with open(NO_TURBO, "w") as f: f.write("0" if on else "1")

def pkg_temp():
    p = pkg_temp_path()
    return rd(p, int) / 1000 if p else None

def cool_down(a):
    """Idle until the package is below --cool-to C, then at least --cool-min s more in total,
    so that the running-average power (PL1 window ~28 s) has decayed as well."""
    t0 = time.time()
    while time.time() - t0 < a.cool_max:
        T = pkg_temp()
        if (T is None or T <= a.cool_to) and time.time() - t0 >= a.cool_min: break
        print(f"  cooling: {T}°C, {time.time() - t0:.0f}s", flush=True)
        time.sleep(10)
    return {"cool_s": round(time.time() - t0, 1), "cool_end_temp_c": pkg_temp()}

def cmd_blocks(a):
    """Controlled blocks: each block runs its programs round-robin (pinned) for a fixed duration,
    with a cool-down before every block. --order gives the block sequence, e.g. ABBA."""
    progs = {p["name"]: p for p in json.load(open(a.config))}
    blocks = {}
    for spec in a.block:   # NAME=prog1,prog2:seconds[:noturbo]
        name, rest = spec.split("=", 1); parts = rest.split(":")
        plist, dur, opts = parts[0], parts[1], parts[2:]
        for x in plist.split(","):
            if x not in progs: sys.exit(f"unknown program {x!r} in block {name}")
        if any(o not in ("noturbo",) for o in opts): sys.exit(f"unknown block option in {spec!r}")
        blocks[name] = (plist.split(","), float(dur), "noturbo" in opts)
    if any(nt for _, _, nt in blocks.values()) and not os.access(NO_TURBO, os.W_OK):
        sys.exit("a block uses :noturbo, which needs root (run with sudo)")
    for b in a.order:
        if b not in blocks: sys.exit(f"block {b!r} in --order is not defined")
    if msr_reader(a.cpu) is None: print("note: MSR 0x64F not readable (run with sudo to record limit reasons)", flush=True)
    if not os.access(RAPL, os.R_OK): print("note: RAPL not readable, no power figures", flush=True)
    i = bad = 0
    turbo0 = rd(NO_TURBO, int)
    try:
      with open(a.out, "a") as fo:
        for seq, b in enumerate(a.order):
            plist, dur, nt = blocks[b]
            print(f"== block {seq+1}/{len(a.order)}: {b} = {','.join(plist)} for {dur:.0f}s, turbo {'OFF' if nt else 'on'}", flush=True)
            set_turbo(not nt)   # set before cooling, so the idle period is the same for both settings
            cool = cool_down(a)
            t0 = time.time(); k = 0
            while time.time() - t0 < dur:
                p = progs[plist[k % len(plist)]]; k += 1
                r = one_run(a, p, "pinned", a.cpu, {"i": i, "block": b, "block_seq": seq, "t_in_block": round(time.time() - t0, 2), "note": a.note, **cool})
                i += 1
                fo.write(json.dumps(r) + "\n"); fo.flush()
                bad = bad + 1 if "error" in r else 0
                if bad >= 5: sys.exit(f"5 consecutive failed runs, stopping. Last error: {r['error']}")
                progress(r, f"[{b}{seq} {r['t_in_block']:6.1f}s]")
    finally:
        if turbo0 is not None and rd(NO_TURBO, int) != turbo0:
            set_turbo(turbo0 == 0); print(f"restored no_turbo={turbo0}", flush=True)
        chown_out(a.out)

def cmd_blocksum(a):
    rows = [json.loads(l) for l in open(a.file) if l.strip()]
    rows = [r for r in rows if "block" in r and "error" not in r]
    bins = [0] + [float(x) for x in a.bins.split(",")]
    print(f"{'block':5s} {'seq':>3s} {'prog':14s} " + " ".join(f"{f'{lo:.0f}-{hi:.0f}s':>22s}" for lo, hi in zip(bins, bins[1:])))
    print(f"{'':24s}" + " ".join(f"{'n  tc_med  slow  PL1%':>22s}" for _ in bins[1:]))
    base = {}
    for (b, seq) in sorted({(r["block"], r["block_seq"]) for r in rows}, key=lambda x: x[1]):
        for pr in sorted({r["prog"] for r in rows if r["block_seq"] == seq}):
            s = [r for r in rows if r["block_seq"] == seq and r["prog"] == pr]
            # "slow" = more than --slow-pct above the fastest-decile time of this program across the whole file
            # baseline per (program, turbo setting): turbo-off runs are ~2.6x slower and must not be judged against turbo-on ones
            ntk = s[0]["hw_before"].get("no_turbo")
            if (pr, ntk) not in base:
                allt = sorted(r["task_clock_ms"] for r in rows if r["prog"] == pr and r["hw_before"].get("no_turbo") == ntk and r.get("task_clock_ms"))
                base[(pr, ntk)] = allt[len(allt) // 10]
            cells = []
            for lo, hi in zip(bins, bins[1:]):
                c = [r for r in s if lo <= r["t_in_block"] < hi and r.get("task_clock_ms")]
                pl1 = [r["during"]["limit_frac"].get("PL1", 0) for r in c if "limit_frac" in r.get("during", {})]
                slow = sum(1 for r in c if r["task_clock_ms"] > base[(pr, ntk)] * (1 + a.slow_pct / 100))
                cells.append(f"{len(c):3d} {med([r['task_clock_ms'] for r in c]):7.1f} {slow:3d}/{len(c):<3d} {mean(pl1) * 100 if pl1 else NAN:5.1f}")
            nt = {r["hw_before"].get("no_turbo") for r in s}
            print(f"{b + ('/T0' if nt == {1} else ''):5s} {seq:3d} {pr:14s} " + " ".join(f"{x:>22s}" for x in cells))
    print(f"\nslow = task-clock > {a.slow_pct}% above the program's 10th-percentile time (same turbo setting); /T0 = turbo off; PL1% = mean share of samples with the PL1 limit active")

def judge_plan(cfg):
    plan = []
    for sub in cfg["submissions"]:
        for t in sub.get("tests") or cfg["tests"][sub["problem"]]:
            td = sub.get("testdir", "tests")
            p = dict(sub, name=sub["id"], test=t, stdin=f"{td}/{sub['problem']}_{t}.in", expected=f"{td}/{sub['problem']}_{t}.out",
                     mem_kb=cfg.get("mem_kb", 1048576), tl=cfg.get("tl", 60), wl=cfg.get("wl", 120))
            plan.append(p)
    return plan

def cmd_judge(a):
    """Pilot judging: every (submission, test) `--reps` times per segment, shuffled, pinned, in isolate.
    --order is a sequence of B (turbo on) and N (turbo off) segments, with a cool-down before each.
    Only measurements and correctness are recorded; time limits and verdicts are applied offline."""
    cfg = json.load(open(a.config)); plan0 = judge_plan(cfg)
    if a.check:   # one run each, current settings: correctness and rough time
        for p in plan0:
            r = run_isolate(p, a.workdir, a.box, False)
            print(f"{p['id']:12s} {p['test']} {r.get('fail') or 'OK':3s} correct={r.get('correct')} time={r.get('iso_time_ms')}ms mem={r.get('cg_mem_kb')}KB {r.get('stderr_head','')[:80]}", flush=True)
        return
    for c in a.order:
        if c not in "BNP": sys.exit("--order may contain only B (turbo on), N (turbo off), P (turbo on, paced)")
    if "N" in a.order and not os.access(NO_TURBO, os.W_OK): sys.exit("N segments need root (run with sudo)")
    if msr_reader(a.cpu) is None: print("note: MSR 0x64F not readable (run with sudo to record limit reasons)", flush=True)
    prof = rd("/sys/firmware/acpi/platform_profile")
    if prof != "performance" and not a.any_profile:
        sys.exit(f"platform profile is {prof!r}, all earlier data used 'performance' (powerprofilesctl set performance), or pass --any-profile")
    turbo0 = rd(NO_TURBO, int); i = bad = 0
    try:
      with open(a.out, "a") as fo:
        for seq, seg in enumerate(a.order):
            plan = [p for p in plan0 for _ in range(a.reps)]
            random.Random(f"{a.seed}-{seq}").shuffle(plan)
            print(f"== segment {seq+1}/{len(a.order)}: {seg}: turbo {'OFF' if seg == 'N' else 'on'}{f', paced x{a.pace}' if seg == 'P' else ''}, {len(plan)} runs", flush=True)
            set_turbo(seg != "N"); cool = cool_down(a); t0 = time.time()
            for k, p in enumerate(plan):
                extra = {"i": i, "segment": seg, "seg_seq": seq, "t_in_seg": round(time.time() - t0, 2), "note": a.note,
                         "sub": p["id"], "problem": p["problem"], "lang": p["lang"], "variant": p["variant"], "test": p["test"], **cool}
                r = one_run(a, p, "pinned", a.cpu, extra); i += 1
                if seg == "P":   # pacing: idle for pace x the run's wall time, keeping the average power below PL1
                    r["pace_sleep_s"] = a.pace * r.get("wall_s", 0); time.sleep(r["pace_sleep_s"])
                fo.write(json.dumps(r) + "\n"); fo.flush()
                bad = bad + 1 if "error" in r or r.get("fail") else 0
                if bad >= 5: sys.exit(f"5 consecutive failed runs, stopping. Last: {r.get('error') or r.get('fail')} {r.get('stderr_head', '')[:200]}")
                if k % 10 == 0 or r.get("fail") or r.get("correct") is False:
                    print(f"[{seg}{seq} {k+1}/{len(plan)} {r['t_in_seg']:6.0f}s] {p['id']:12s} {p['test']} tc={r.get('iso_time_ms')} "
                          f"correct={r.get('correct')} fail={r.get('fail')} PL1={r.get('during', {}).get('limit_frac', {}).get('PL1')}", flush=True)
    finally:
        if turbo0 is not None and rd(NO_TURBO, int) != turbo0:
            set_turbo(turbo0 == 0); print(f"restored no_turbo={turbo0}", flush=True)
        chown_out(a.out)

def cmd_pilotsum(a):
    rows = [json.loads(l) for l in open(a.file) if l.strip()]
    bad = [r for r in rows if "error" in r or r.get("fail") or r.get("correct") is False]
    rows = [r for r in rows if r not in bad]
    print(f"{len(rows)} good runs, {len(bad)} failed/wrong" + (f"; first: {bad[0].get('sub')} {bad[0].get('error') or bad[0].get('fail')} correct={bad[0].get('correct')}" if bad else ""))
    print(f"{'sub':12s} {'test':4s} {'seg':3s} {'n':>3s} {'cpu_med':>8s} {'cpu_CV%':>7s} {'wall_CV%':>8s} {'cyc_CV%':>7s} {'ins_CV%':>7s} {'PL1%':>5s} {'thr%':>5s}")
    for key in sorted({(r["sub"], r["test"], r["segment"]) for r in rows}):
        s = [r for r in rows if (r["sub"], r["test"], r["segment"]) == key]
        g = lambda k: [r[k] for r in s if r.get(k)]
        pl1 = [r["during"]["limit_frac"].get("PL1", 0) for r in s if "limit_frac" in r.get("during", {})]
        thr = [(r["during"].get("core_thr_ms") or 0) / r["iso_time_ms"] for r in s if r.get("iso_time_ms")]
        print(f"{key[0]:12s} {key[1]:4s} {key[2]:3s} {len(s):3d} {med(g('iso_time_ms')):8.0f} {cv(g('iso_time_ms')):7.2f} {cv(g('iso_wall_ms')):8.2f} "
              f"{cv(g('cycles')):7.2f} {cv(g('instructions')):7.2f} {mean(pl1) * 100 if pl1 else NAN:5.1f} {mean(thr) * 100 if thr else NAN:5.1f}")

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
    print(f"{'prog':14s} {'cond':9s} {'n':>3s} {'tc_med':>8s} {'tc_CV%':>7s} {'cyc_CV%':>8s} {'ins_CV%':>8s} {'effGHz':>7s} {'low%run':>7s} {'outputs':>7s} {'fail':>4s} {'iso_ms':>7s} {'iso_CV%':>7s}")
    for pr, cd in keys:
        s = [r for r in rows if r["prog"] == pr and r["cond"] == cd and "error" not in r]
        for r in s:
            if not r.get("task_clock_ms"): r["task_clock_ms"] = r.get("iso_time_ms") or r["wall_s"] * 1000
        g = lambda k: [r[k] for r in s if r.get(k)]
        low = sum(1 for r in s if min(r.get("cycles_pct_running", 100), r.get("instructions_pct_running", 100)) < 99)
        print(f"{pr:14s} {cd:9s} {len(s):3d} {med(g('task_clock_ms')):8.1f} {cv(g('task_clock_ms')):7.2f} {cv(g('cycles')):8.2f} {cv(g('instructions')):8.2f} {mean(g('eff_ghz')):7.2f} {low:7d} {len({r['stdout_sha1'] for r in s}):7d} {sum(1 for r in s if r.get('fail')):4d} {med(g('iso_time_ms')):7.1f} {cv(g('iso_time_ms')):7.2f}")
    if any("during" in r for r in rows):
        print(f"\nDuring-run (core of CPU under test): {'prog':14s} {'cond':9s} {'Tmax_med':>8s} {'fMin_med':>8s} {'thr_runs':>8s} {'tc_thr':>7s} {'tc_ok':>7s} {'W_med':>6s}")
        for pr, cd in keys:
            s = [r for r in rows if r["prog"] == pr and r["cond"] == cd and "error" not in r and "during" in r]
            g = lambda k, ss=s: [r["during"][k] for r in ss if r["during"].get(k) is not None]
            thr = [r for r in s if (r["during"].get("core_thr_ms") or 0) + (r["during"].get("pkg_thr_ms") or 0) > 0]
            ok = [r for r in s if r not in thr]
            tcm = lambda ss: med([r["task_clock_ms"] for r in ss])
            print(f"{'':36s}{pr:14s} {cd:9s} {med(g('core_temp_max_c')):8.1f} {med(g('freq_min_mhz')):8.0f} {len(thr):4d}/{len(s):<3d} {tcm(thr):7.1f} {tcm(ok):7.1f} {med(g('pkg_watts')):6.1f}")
    err = [r for r in rows if "error" in r]
    if err: print(f"\n{len(err)} runs failed, first: {err[0]['error']}")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="c", required=True)
    r = sp.add_parser("run"); r.add_argument("--config", required=True); r.add_argument("--workdir", default=".")
    r.add_argument("--reps", type=int, default=30); r.add_argument("--out", required=True)
    r.add_argument("--backend", choices=["direct", "isolate"], default="direct"); r.add_argument("--cpu", type=int, default=2)
    r.add_argument("--conds", choices=["pinned", "unpinned", "both"], default="pinned"); r.add_argument("--seed", type=int, default=1)
    r.add_argument("--box", type=int, default=1, help="isolate box for pinned runs; its boxN.cpus must equal --cpu")
    r.add_argument("--box-unpinned", type=int, default=9, help="isolate box with no boxN.cpus line"); r.add_argument("--cooldown", type=float, default=0)
    r.add_argument("--no-perf", action="store_true")
    r.add_argument("--sample-ms", type=float, default=50, help="temperature/frequency sampling interval during a run"); r.set_defaults(f=cmd_run)
    b = sp.add_parser("blocks", help="controlled blocks with cool-down, e.g. --block A=cpp_cpuloop:180 --block B=cpp_cpuloop,java_alloc:180 --order ABBA")
    b.add_argument("--config", required=True); b.add_argument("--workdir", default="."); b.add_argument("--out", required=True)
    b.add_argument("--block", action="append", required=True, help="NAME=prog1,prog2:seconds (repeatable)")
    b.add_argument("--order", required=True, help="block sequence, e.g. ABBA")
    b.add_argument("--cool-to", type=float, default=55, help="package temperature (C) to wait for before each block")
    b.add_argument("--cool-min", type=float, default=120, help="minimum idle seconds before each block (PL1 window decay)")
    b.add_argument("--cool-max", type=float, default=600)
    b.add_argument("--backend", choices=["direct", "isolate"], default="isolate"); b.add_argument("--cpu", type=int, default=2)
    b.add_argument("--box", type=int, default=1); b.add_argument("--box-unpinned", type=int, default=9)
    b.add_argument("--no-perf", action="store_true"); b.add_argument("--sample-ms", type=float, default=50)
    b.add_argument("--note", default="", help="free-text run conditions stored in every record, e.g. fan=on")
    b.set_defaults(f=cmd_blocks)
    j = sp.add_parser("judge", help="pilot judging, e.g. --config ../pilot/pilot.json --workdir ../pilot --reps 10 --order BNNB")
    j.add_argument("--config", required=True); j.add_argument("--workdir", required=True); j.add_argument("--out")
    j.add_argument("--reps", type=int, default=10, help="runs of every (submission, test) per segment")
    j.add_argument("--order", default="BNNB"); j.add_argument("--seed", type=int, default=1)
    j.add_argument("--check", action="store_true", help="one run each with current settings, print correctness and exit")
    j.add_argument("--cool-to", type=float, default=55); j.add_argument("--cool-min", type=float, default=120); j.add_argument("--cool-max", type=float, default=600)
    j.add_argument("--backend", default="isolate", choices=["isolate"]); j.add_argument("--cpu", type=int, default=2)
    j.add_argument("--box", type=int, default=1); j.add_argument("--box-unpinned", type=int, default=9)
    j.add_argument("--no-perf", action="store_true"); j.add_argument("--sample-ms", type=float, default=50); j.add_argument("--note", default="")
    j.add_argument("--any-profile", action="store_true", help="allow a power profile other than performance")
    j.add_argument("--pace", type=float, default=1.0, help="P segments: sleep pace x wall time after each run")
    j.set_defaults(f=cmd_judge)
    ps = sp.add_parser("pilotsum"); ps.add_argument("file"); ps.set_defaults(f=cmd_pilotsum)
    bs = sp.add_parser("blocksum"); bs.add_argument("file"); bs.add_argument("--bins", default="60,120,180,240")
    bs.add_argument("--slow-pct", type=float, default=1.5); bs.set_defaults(f=cmd_blocksum)
    s = sp.add_parser("summarize"); s.add_argument("file"); s.set_defaults(f=cmd_summarize)
    a = ap.parse_args(); a.f(a)
