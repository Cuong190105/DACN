"""isolate v2 (cgroup v2) backend. Lessons from oj_context.md §11:
- perf must run INSIDE the box (isolate is setuid root; perf outside only counts isolate itself),
  with --dir=/sys so it finds the hybrid cpu_core PMU.
- /etc is not mounted. Toolchain symlinks (/usr/bin/ld, /usr/bin/java -> /etc/alternatives/...) need
  /etc/alternatives, which is mounted read-only (it holds symlinks only, no configuration or secrets).
- CPU placement comes from the box cgroup cpuset (boxN.cpus); taskset outside is overridden.

Hardening (deployment with untrusted users):
- The worker's environment is NOT passed into the box (it may hold database URLs or cloud keys):
  only BOX_ENV is set.
- --fsize bounds every file the program writes, and stdout is read back with a cap.
- Compilation runs in its own box with memory, time, process and file-size limits.
- A box is used by one worker at a time: an flock on data/locks/box-N.lock, taken for the
  backend's lifetime, refuses a second worker on the same box (`--cleanup` would wipe its run)."""
from __future__ import annotations

import fcntl
import glob
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass

from ..config import DATA
from ..core.models import RawRun, RunSpec
from ..measure.isolate_meta import parse_meta, to_fields
from ..measure.perf import parse_perf_file, perf_prefix

# PYTHONHASHSEED=0: str/bytes hashing (set and dict layout, set iteration order) is the same on every run;
# with the default random seed a set-heavy program changes speed and even output order between runs.
BOX_ENV = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/tmp", "LANG": "C.UTF-8", "PYTHONHASHSEED": "0"}
MOUNTS = ["--dir=/etc/alternatives"]
INIT_WAIT_S = 120     # > the longest sandbox wall limit, so an orphaned run always ends first


def _env_args() -> list[str]:
    return [f"-E{k}={v}" for k, v in BOX_ENV.items()]


def read_capped(path: str, cap: int) -> bytes:
    try:
        with open(path, "rb") as f:
            return f.read(cap)
    except OSError:
        return b""


class BoxLock:
    """Exclusive, process-lifetime lock on one isolate box."""

    def __init__(self, box: int):
        d = DATA / "locks"
        d.mkdir(parents=True, exist_ok=True)
        self.path = d / f"box-{box}.lock"
        self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(self.fd)
            raise RuntimeError(f"isolate box {box} is in use by another worker ({self.path})") from None
        os.ftruncate(self.fd, 0)
        os.write(self.fd, str(os.getpid()).encode())

    def release(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


_LOCKS: dict[int, BoxLock] = {}


def lock_box(box: int) -> None:
    """Idempotent within a process (the worker and the compiler of one process share a lock per box)."""
    if box not in _LOCKS:
        _LOCKS[box] = BoxLock(box)


@dataclass
class CompileResult:
    ok: bool
    log: str
    time_s: float | None
    status: str | None           # isolate status: None = OK, RE/SG/TO/XX
    oom_killed: bool


ISOLATE_CONFIG = os.environ.get("ISOLATE_CONFIG_FILE", "/usr/local/etc/isolate")


def box_cpus(box: int, path: str = ISOLATE_CONFIG) -> str | None:
    """boxN.cpus from the isolate config; None if the box has no cpus line or the file cannot be read."""
    try:
        with open(path) as f:
            for line in f:
                k, _, v = line.partition("=")
                if k.strip() == f"box{box}.cpus":
                    return v.strip()
    except OSError:
        return None
    return None


def check_box_cpu(box: int, cpu, path: str = ISOLATE_CONFIG) -> None:
    """A profile that names a CPU must run in a box pinned to exactly that CPU: without a boxN.cpus line the box
    runs wherever the scheduler puts it (on a hybrid CPU possibly another core type), silently."""
    if cpu is None or not os.path.exists(path):
        return
    got = box_cpus(box, path)
    if got != str(cpu):
        raise RuntimeError(f"profile wants CPU {cpu} but {path} has box{box}.cpus = {got}: "
                           f"add 'box{box}.cpus = {cpu}' (root) or change the profile")


class IsolateBackend:
    name = "isolate"

    def __init__(self, box: int = 1, perf_cputype: str = "core", perf_workload: bool = False):
        self.box = box
        self.perf_args = (perf_cputype, perf_workload)
        self.base = ["isolate", "--cg", "-b", str(box)]
        lock_box(box)

    def _resolve(self, cmd: list[str]) -> list[str]:
        c0 = cmd[0]
        if not c0.startswith("./") and not os.path.isabs(c0):
            c0 = shutil.which(c0) or c0
        if os.path.isabs(c0):
            c0 = os.path.realpath(c0)
        return [c0] + cmd[1:]

    def _init(self, wait_s: float = INIT_WAIT_S) -> str:
        """If a previous worker on this box was killed, its `isolate --run` child survives (setuid: the kernel
        drops PR_SET_PDEATHSIG on exec) and holds the box until its own wall limit; wait for it."""
        t0 = time.monotonic()
        while True:
            subprocess.run(self.base + ["--cleanup"], capture_output=True)
            init = subprocess.run(self.base + ["--init"], capture_output=True, text=True)
            if init.returncode == 0:
                return init.stdout.strip() + "/box"
            if "in use" not in init.stderr or time.monotonic() - t0 > wait_s:
                raise RuntimeError(f"isolate --init failed: {init.stderr.strip()[:300]}")
            time.sleep(0.5)

    def _cleanup(self):
        subprocess.run(self.base + ["--cleanup"], capture_output=True)

    def run(self, spec: RunSpec, perf: bool = True) -> RawRun:
        boxdir = self._init()
        fd, meta = tempfile.mkstemp(suffix=".meta")
        os.close(fd)
        try:
            for name, src in spec.files.items():
                shutil.copy(src, os.path.join(boxdir, name))
            if spec.stdin_path:
                shutil.copy(spec.stdin_path, os.path.join(boxdir, "in.txt"))
            cmd = self._resolve(list(spec.cmd))
            if perf:
                cmd = perf_prefix("perf.txt", *self.perf_args) + cmd
            lim = spec.limits
            procs = lim.procs + 2 if perf else lim.procs     # perf itself forks the program
            iso = self.base + ["-M", meta, *MOUNTS, *_env_args(), f"-p{procs}",
                               "-t", f"{lim.time_s:.3f}", "-w", f"{lim.wall_s:.3f}", f"--cg-mem={lim.mem_kb}",
                               f"--fsize={lim.fsize_kb}", "--stdout=out.txt", "--stderr=err.txt"]
            if perf:
                iso.append("--dir=/sys")     # hybrid PMU lookup; only when counters are wanted
            if spec.stdin_path:
                iso.append("--stdin=in.txt")
            p = subprocess.run(iso + ["--run", "--"] + cmd, capture_output=True, text=True,
                               timeout=lim.wall_s * 2 + 30)
            if p.returncode == 2:
                raise RuntimeError(f"isolate internal error: {p.stderr.strip()[:300]}")
            m = parse_meta(meta)
            extra: dict = {"isolate_meta": m, "box": self.box}
            if perf:
                extra.update(parse_perf_file(os.path.join(boxdir, "perf.txt")))
            f = to_fields(m)
            out = os.path.join(boxdir, "out.txt")
            # CPython ignores SIGXFSZ (the write fails with EFBIG and the program exits non-zero),
            # so the output limit is also detected by the size of stdout itself
            if os.path.exists(out) and os.path.getsize(out) >= lim.fsize_kb * 1024:
                extra["output_limit"] = True
            return RawRun(stdout=read_capped(out, lim.fsize_kb * 1024),
                          stderr_head=read_capped(os.path.join(boxdir, "err.txt"), 500).decode(errors="replace"),
                          extra=extra, **f)
        finally:
            self._cleanup()
            if os.path.exists(meta):
                os.remove(meta)

    def compile(self, cmd: list[str], src_files: dict[str, str], artifacts: tuple[str, ...], out_dir: str, *,
                mem_kb: int, procs: int, time_s: float = 30, wall_s: float = 60, fsize_kb: int = 262144,
                log_cap: int = 4000) -> CompileResult:
        """Runs `cmd` (paths relative to the box) on the given sources inside the box and copies the files
        matching `artifacts` to out_dir. Only the compiler's own output is returned as log."""
        boxdir = self._init()
        fd, meta = tempfile.mkstemp(suffix=".meta")
        os.close(fd)
        try:
            for name, src in src_files.items():
                shutil.copy(src, os.path.join(boxdir, name))
            iso = self.base + ["-M", meta, *MOUNTS, *_env_args(), f"-p{procs}", "-t", f"{time_s:.3f}",
                               "-w", f"{wall_s:.3f}", f"--cg-mem={mem_kb}", f"--fsize={fsize_kb}",
                               "--stdout=compile.log", "--stderr-to-stdout"]
            p = subprocess.run(iso + ["--run", "--"] + self._resolve(list(cmd)), capture_output=True, text=True,
                               timeout=wall_s * 2 + 30)
            if p.returncode == 2:
                raise RuntimeError(f"isolate internal error: {p.stderr.strip()[:300]}")
            m = parse_meta(meta)
            raw = read_capped(os.path.join(boxdir, "compile.log"), 1 << 20).decode(errors="replace")
            f = to_fields(m)
            ok = f["sandbox_status"] is None and f["exit_code"] == 0
            if not ok:
                why = ("compiler exceeded the memory limit" if f["oom_killed"] else
                       "compilation timed out" if f["sandbox_status"] == "TO" else
                       "compiler output exceeded the file-size limit" if f["signal"] == 25 else None)
                if why:
                    raw += f"\n[{why}]"
            os.makedirs(out_dir, exist_ok=True)
            for pat in artifacts if ok else ():
                for a in glob.glob(os.path.join(boxdir, pat)):
                    shutil.copy(a, os.path.join(out_dir, os.path.basename(a)))
            return CompileResult(ok, raw[-log_cap:], f["cpu_s"], f["sandbox_status"], f["oom_killed"])
        finally:
            self._cleanup()
            if os.path.exists(meta):
                os.remove(meta)
