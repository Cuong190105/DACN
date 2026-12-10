"""Hardware state before/during/after a run (ported from oj-lab/known/runner.py, where it was validated).
Every reader is optional: a missing file or permission yields None, never a failed run."""
from __future__ import annotations

import glob
import os
import statistics as st
import threading
import time

NO_TURBO = "/sys/devices/system/cpu/intel_pstate/no_turbo"
RAPL = "/sys/class/powercap/intel-rapl:0/energy_uj"   # root-only by default
# MSR_CORE_PERF_LIMIT_REASONS: bits 0-15 = reasons active now (names as in turbostat). Root-only.
LIMIT_MSR = 0x64F
LIMIT_BITS = {0: "PROCHOT", 1: "Thermal", 4: "Graphics", 5: "AutoHWP", 6: "VRTherm", 8: "Amps",
              9: "CorePwr", 10: "PL1", 11: "PL2", 12: "MultiCoreTurbo", 13: "Transitions"}


def rd(path, conv=str):
    try:
        with open(path) as f:
            return conv(f.read().strip())
    except Exception:
        return None


def _mean(x):
    return st.mean(x) if x else None


def hw_state(cpu: int | None) -> dict:
    temps = [v / 1000 for z in glob.glob("/sys/class/thermal/thermal_zone*/temp") if (v := rd(z, int)) is not None]
    c = 0 if cpu is None else cpu
    ac = [v for p in glob.glob("/sys/class/power_supply/A*/online") if (v := rd(p, int)) is not None]
    return {"no_turbo": rd(NO_TURBO, int),
            # power-saving profiles made programs ~3x slower (oj_context.md §14); on battery a laptop may
            # switch profile by itself (seen 04/12: performance -> balanced, canary x2)
            "platform_profile": rd("/sys/firmware/acpi/platform_profile"),
            "epp": rd(f"/sys/devices/system/cpu/cpu{c}/cpufreq/energy_performance_preference"),
            "ac_online": ac[0] if ac else None,
            "cur_khz": rd(f"/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq", int),
            "temp_max_c": max(temps) if temps else None,
            "load1": os.getloadavg()[0]}


def l2_peers(cpu: int | None) -> list[int]:
    """Other CPUs sharing this CPU's L2 (CPU 2 -> [3], its SMT sibling; CPU 12 -> [13, 14, 15], the E-core cluster).
    Their activity can evict a working set that fits in L2 (oj_context.md 15.14)."""
    if cpu is None:
        return []
    for d in sorted(glob.glob(f"/sys/devices/system/cpu/cpu{cpu}/cache/index*")):
        if rd(f"{d}/level", int) == 2:
            out = []
            for part in (rd(f"{d}/shared_cpu_list") or "").split(","):
                a, _, b = part.partition("-")
                if a.strip().isdigit():
                    out += range(int(a), int(b or a) + 1)
            return [c for c in out if c != cpu]
    return []


def cpu_ticks(cpus: list[int]) -> dict:
    """(busy, total) jiffies per CPU from /proc/stat; idle = idle + iowait. Empty dict when unreadable."""
    want, out = {f"cpu{c}": c for c in cpus}, {}
    try:
        with open("/proc/stat") as f:
            for line in f:
                p = line.split()
                if p and p[0] in want:
                    v = [int(x) for x in p[1:9]]
                    out[want[p[0]]] = (sum(v) - v[3] - v[4], sum(v))
    except Exception:
        return {}
    return out


def busy_between(a: dict, b: dict) -> dict:
    """Busy fraction per CPU between two cpu_ticks() readings (None when no tick elapsed)."""
    res = {}
    for c in a:
        if c in b:
            db, dt = b[c][0] - a[c][0], b[c][1] - a[c][1]
            res[str(c)] = round(db / dt, 3) if dt > 0 else None
    return res


def core_temp_path(cpu: int) -> str | None:
    cid = rd(f"/sys/devices/system/cpu/cpu{cpu}/topology/core_id")
    for lab in glob.glob("/sys/class/hwmon/hwmon*/temp*_label"):
        if rd(lab) == f"Core {cid}":
            return lab.replace("_label", "_input")
    return None


def pkg_temp_path() -> str | None:
    for z in glob.glob("/sys/class/thermal/thermal_zone*"):
        if rd(z + "/type") == "x86_pkg_temp":
            return z + "/temp"
    return None


def pkg_temp() -> float | None:
    p = pkg_temp_path()
    v = rd(p, int) if p else None
    return v / 1000 if v is not None else None


def rapl_uj() -> int | None:
    """Direct read as root, else through oj-hwd if it runs, else None."""
    v = rd(RAPL, int)
    if v is None:
        from .hwd import client
        c = client()
        v = c.rapl() if c else None
    return v


def _counters(cpu: int) -> dict:
    tt = f"/sys/devices/system/cpu/cpu{cpu}/thermal_throttle/"
    return {"core_thr_n": rd(tt + "core_throttle_count", int), "core_thr_ms": rd(tt + "core_throttle_total_time_ms", int),
            "pkg_thr_n": rd(tt + "package_throttle_count", int), "pkg_thr_ms": rd(tt + "package_throttle_total_time_ms", int),
            "rapl_uj": rapl_uj(), "t": time.perf_counter()}


_MSR_FD: dict[int, int] = {}


def msr_reader(cpu: int):
    """Reader of the limit-reason MSR of `cpu`: direct (root; the fd is opened once per process, one fd
    per run leaked in an old runner), else through the oj-hwd daemon (worker without root), else None."""
    try:
        if cpu not in _MSR_FD:
            _MSR_FD[cpu] = os.open(f"/dev/cpu/{cpu}/msr", os.O_RDONLY)
        fd = _MSR_FD[cpu]
        os.pread(fd, 8, LIMIT_MSR)
        return lambda: int.from_bytes(os.pread(fd, 8, LIMIT_MSR), "little") & 0xFFFF
    except OSError:
        pass
    from .hwd import client
    c = client()
    if c is not None and c.limits(cpu) is not None:
        return lambda: c.limits(cpu)
    return None


class Sampler:
    """Samples temperature, cpufreq and the limit-reason MSR of `cpu` while a run is in progress.
    With cpu=None (unpinned profile) it does nothing: the readings would belong to another core."""

    def __init__(self, cpu: int | None, interval_s: float):
        self.cpu, self.interval = cpu, interval_s
        self.result: dict = {}
        if cpu is not None:
            self.core_p, self.pkg_p = core_temp_path(cpu), pkg_temp_path()
            self.freq_p = f"/sys/devices/system/cpu/cpu{cpu}/cpufreq/scaling_cur_freq"
            self.msr = msr_reader(cpu)

    def __enter__(self):
        if self.cpu is None:
            return self
        self.samples, self.stop = [], threading.Event()
        self.c0 = _counters(self.cpu)
        self.th = threading.Thread(target=self._loop, daemon=True)
        self.th.start()
        return self

    def _loop(self):
        while not self.stop.is_set():
            self.samples.append((rd(self.core_p, int) if self.core_p else None, rd(self.pkg_p, int) if self.pkg_p else None,
                                 rd(self.freq_p, int), self.msr() if self.msr else None))
            self.stop.wait(self.interval)

    def __exit__(self, *exc):
        if self.cpu is None:
            return False
        self.stop.set()
        self.th.join()
        c1 = _counters(self.cpu)
        d = lambda k: c1[k] - self.c0[k] if c1[k] is not None and self.c0[k] is not None else None
        col = lambda j: [x[j] for x in self.samples if x[j] is not None]
        ct, pt, fq, lim = col(0), col(1), col(2), col(3)
        e = d("rapl_uj")
        self.result = {
            "n_samples": len(self.samples),
            "core_temp_max_c": max(ct) / 1000 if ct else None,
            "pkg_temp_max_c": max(pt) / 1000 if pt else None,
            "freq_mean_mhz": _mean(fq) / 1000 if fq else None,
            "core_thr_ms": d("core_thr_ms"), "pkg_thr_ms": d("pkg_thr_ms"),
            "pkg_watts": e / 1e6 / (c1["t"] - self.c0["t"]) if e is not None and e >= 0 else None,
        }
        if lim:
            self.result["limit_frac"] = {n: round(sum(1 for v in lim if v >> b & 1) / len(lim), 3)
                                         for b, n in LIMIT_BITS.items() if any(v >> b & 1 for v in lim)}
        self.result.update(hw_state(self.cpu))
        return False


def set_no_turbo(value: int) -> None:
    if rd(NO_TURBO, int) == value:
        return
    with open(NO_TURBO, "w") as f:
        f.write(str(value))


def cool_down(cool_to: float, cool_min: float, cool_max: float, log=print) -> dict:
    """Idle until the package is below cool_to °C and at least cool_min s have passed,
    so the PL1 running-average power (τ ≈ 28 s) has decayed too."""
    t0 = time.time()
    while time.time() - t0 < cool_max:
        T = pkg_temp()
        if (T is None or T <= cool_to) and time.time() - t0 >= cool_min:
            break
        log(f"  cooling: {T}°C, {time.time() - t0:.0f}s")
        time.sleep(min(10, max(0.5, cool_min)))
    return {"cool_s": round(time.time() - t0, 1), "cool_end_temp_c": pkg_temp()}
