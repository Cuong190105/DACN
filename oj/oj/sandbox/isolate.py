"""isolate v2 (cgroup v2) backend. Lessons from oj_context.md §11:
- perf must run INSIDE the box (isolate is setuid root; perf outside only counts isolate itself),
  with --dir=/sys so it finds the hybrid cpu_core PMU.
- /etc is not mounted: resolve /usr/bin/java -> /etc/alternatives/... with realpath.
- CPU placement comes from the box cgroup cpuset (boxN.cpus); taskset outside is overridden."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile

from ..core.models import RawRun, RunSpec
from ..measure.isolate_meta import parse_meta, to_fields
from ..measure.perf import parse_perf_file, perf_prefix


class IsolateBackend:
    name = "isolate"

    def __init__(self, box: int = 1):
        self.box = box
        self.base = ["isolate", "--cg", "-b", str(box)]

    def _resolve(self, cmd: list[str]) -> list[str]:
        c0 = cmd[0]
        if not c0.startswith("./") and not os.path.isabs(c0):
            c0 = shutil.which(c0) or c0
        if os.path.isabs(c0):
            c0 = os.path.realpath(c0)
        return [c0] + cmd[1:]

    def run(self, spec: RunSpec, perf: bool = True) -> RawRun:
        subprocess.run(self.base + ["--cleanup"], capture_output=True)
        init = subprocess.run(self.base + ["--init"], capture_output=True, text=True)
        if init.returncode != 0:
            raise RuntimeError(f"isolate --init failed: {init.stderr.strip()[:300]}")
        boxdir = init.stdout.strip() + "/box"
        fd, meta = tempfile.mkstemp(suffix=".meta")
        os.close(fd)
        try:
            for name, src in spec.files.items():
                shutil.copy(src, os.path.join(boxdir, name))
            if spec.stdin_path:
                shutil.copy(spec.stdin_path, os.path.join(boxdir, "in.txt"))
            cmd = self._resolve(list(spec.cmd))
            if perf:
                cmd = perf_prefix("perf.txt") + cmd
            lim = spec.limits
            procs = lim.procs + 2 if perf else lim.procs     # perf itself forks the program
            iso = self.base + ["-M", meta, "--dir=/sys", "--full-env", f"-p{procs}",
                               "-t", f"{lim.time_s:.3f}", "-w", f"{lim.wall_s:.3f}", f"--cg-mem={lim.mem_kb}",
                               "--stdout=out.txt", "--stderr=err.txt"]
            if spec.stdin_path:
                iso.append("--stdin=in.txt")
            p = subprocess.run(iso + ["--run", "--"] + cmd, capture_output=True, text=True,
                               timeout=lim.wall_s * 2 + 30)
            if p.returncode == 2:
                raise RuntimeError(f"isolate internal error: {p.stderr.strip()[:300]}")
            m = parse_meta(meta)
            read = lambda n: open(os.path.join(boxdir, n), "rb").read() if os.path.exists(os.path.join(boxdir, n)) else b""
            extra: dict = {"isolate_meta": m, "box": self.box}
            if perf:
                extra.update(parse_perf_file(os.path.join(boxdir, "perf.txt")))
            f = to_fields(m)
            return RawRun(stdout=read("out.txt"), stderr_head=read("err.txt")[:500].decode(errors="replace"),
                          extra=extra, **f)
        finally:
            subprocess.run(self.base + ["--cleanup"], capture_output=True)
            if os.path.exists(meta):
                os.remove(meta)
