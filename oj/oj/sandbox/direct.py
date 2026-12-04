"""Direct backend: taskset + perf, NO isolation. For measurement experiments only."""
from __future__ import annotations

import os
import resource
import shutil
import subprocess
import tempfile
import time

from ..core.models import RawRun, RunSpec
from ..measure.perf import parse_perf_file, perf_prefix


class DirectBackend:
    name = "direct"

    def __init__(self, cpu: int | None = 2, perf_cputype: str = "core", perf_workload: bool = False):
        self.cpu = cpu
        self.perf_args = (perf_cputype, perf_workload)

    def run(self, spec: RunSpec, perf: bool = True) -> RawRun:
        work = tempfile.mkdtemp(prefix="oj-direct-")
        try:
            for name, src in spec.files.items():
                shutil.copy(src, os.path.join(work, name))
            cmd = list(spec.cmd)
            if self.cpu is not None:
                cmd = ["taskset", "-c", str(self.cpu)] + cmd
            pf = os.path.join(work, ".perf.txt")
            if perf:
                cmd = perf_prefix(pf, *self.perf_args) + cmd
            stdin = open(spec.stdin_path, "rb") if spec.stdin_path else subprocess.DEVNULL
            r0 = resource.getrusage(resource.RUSAGE_CHILDREN)
            t0 = time.perf_counter()
            status = None
            try:
                p = subprocess.run(cmd, cwd=work, stdin=stdin, capture_output=True, timeout=spec.limits.wall_s)
                out, err, rc = p.stdout, p.stderr, p.returncode
            except subprocess.TimeoutExpired as e:
                out, err, rc, status = e.stdout or b"", e.stderr or b"", None, "TO"
            finally:
                if spec.stdin_path:
                    stdin.close()
            wall = time.perf_counter() - t0
            r1 = resource.getrusage(resource.RUSAGE_CHILDREN)
            us, ss = r1.ru_utime - r0.ru_utime, r1.ru_stime - r0.ru_stime
            sig = -rc if rc is not None and rc < 0 else None
            if status is None and rc:
                status = "SG" if sig else "RE"
            extra = parse_perf_file(pf) if perf else {}
            return RawRun(wall_s=wall, cpu_s=us + ss, cpu_user_s=us, cpu_sys_s=ss,
                          mem_peak_kb=r1.ru_maxrss,   # max over all children so far: upper bound only
                          exit_code=rc if rc is not None and rc >= 0 else None, signal=sig,
                          sandbox_status=status, stdout=out, stderr_head=err[:500].decode(errors="replace"), extra=extra)
        finally:
            shutil.rmtree(work, ignore_errors=True)
