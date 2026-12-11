"""Language registry: compile a source once, produce the files and command to run in the box."""
from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from ..config import CONFIG, load_yaml
from ..core.models import Language


def load_languages(path: Path | None = None) -> dict[str, Language]:
    raw = load_yaml(path or CONFIG / "languages.yaml")["languages"]
    out = {}
    for lid, d in raw.items():
        out[lid] = Language(
            id=lid, name=d["name"], version=str(d.get("version", "")), source_name=d["source_name"],
            compile_cmd=tuple(d.get("compile_cmd") or ()), run_cmd=tuple(d["run_cmd"]),
            artifacts=tuple(d.get("artifacts") or ()), procs=int(d.get("procs", 1)),
            mem_extra_kb=int(d.get("mem_extra_kb", 0)), runtime_flags=tuple(d.get("runtime_flags") or ()),
            tl_mult=float(d.get("tl_mult", 1.0)), compile_mem_kb=int(d.get("compile_mem_kb", 1048576)),
            compile_procs=int(d.get("compile_procs", 32)),
            heap_mb=int(d["heap_mb"]) if d.get("heap_mb") is not None else None,
            heap_reserve_mb=int(d.get("heap_reserve_mb", 0)))
    return out


@dataclass
class Build:
    ok: bool
    files: dict[str, str]       # name in box -> host path
    cmd: tuple[str, ...]
    compile_s: float
    log: str
    timed_out: bool = False     # the compiler hit the time limit: depends on the node's speed and load


def fill_run_cmd(cmd, heap_mb: int | None) -> tuple[str, ...]:
    """A build's command with its run-time placeholder filled in: {heap_mb}, the JVM heap (worker.jvm_heap_mb). A
    command without it (C++, Python, Java builds stored before it existed: -Xmx768m literally) is returned as is."""
    if not any("{heap_mb}" in c for c in cmd):
        return tuple(cmd)
    if heap_mb is None:
        raise ValueError(f"{cmd[0]}: the run command has {{heap_mb}} but no heap size was given")
    return tuple(c.replace("{heap_mb}", str(heap_mb)) for c in cmd)


def java_main_class(src: str) -> str:
    m = re.search(r"public\s+(?:final\s+)?class\s+(\w+)", src)
    return m.group(1) if m else "Main"


def compile_source(lang: Language, source_path: str, build_dir: str, box: int | None, timeout: float = 30) -> Build:
    """Compiles an untrusted source. With `box`, the compiler runs inside that isolate box (limits from the
    language: compile_mem_kb, compile_procs; `timeout` s of CPU, 2x as wall); the only host-side step is
    copying files. box=None runs the compiler on the host: for measurement experiments with trusted
    sources only. Compile time never counts towards the verdict."""
    os.makedirs(build_dir, exist_ok=True)
    text = Path(source_path).read_text(errors="replace")
    main = java_main_class(text) if lang.id == "java" else "main"
    src_name = f"{main}.java" if lang.id == "java" else lang.source_name
    t0 = time.perf_counter()
    if box is not None:
        from ..sandbox.isolate import IsolateBackend
        if lang.compile_cmd:
            cmd = [c.format(src=src_name, out=".", main=main) for c in lang.compile_cmd]
        else:   # interpreted, no check: the box still copies the source out as the artifact
            cmd = ["/bin/true"]
        r = IsolateBackend(box).compile(cmd, {src_name: source_path}, lang.artifacts, build_dir,
                                        mem_kb=lang.compile_mem_kb, procs=lang.compile_procs,
                                        time_s=timeout, wall_s=2 * timeout)
        dt, log = time.perf_counter() - t0, r.log
        if not r.ok:
            return Build(False, {}, (), dt, log, timed_out=r.status == "TO")   # TO: CPU or wall limit
    else:
        src = os.path.join(build_dir, src_name)
        shutil.copy(source_path, src)
        log = ""
        if lang.compile_cmd:
            cmd = [c.format(src=src, out=build_dir, main=main) for c in lang.compile_cmd]
            try:
                p = subprocess.run(cmd, capture_output=True, text=True, timeout=2 * timeout)
            except subprocess.TimeoutExpired:
                return Build(False, {}, (), time.perf_counter() - t0, "compile timeout", timed_out=True)
            log = (p.stdout + p.stderr)[-4000:]
            if p.returncode != 0:
                return Build(False, {}, (), time.perf_counter() - t0, log)
        dt = time.perf_counter() - t0
    files = {}
    for pat in lang.artifacts:
        for f in glob.glob(os.path.join(build_dir, pat)):
            files[os.path.basename(f)] = f
    if not files:
        return Build(False, {}, (), dt, log + f"\nno artifacts matching {lang.artifacts}")
    cmd = tuple(c.replace("{main}", main) for c in lang.run_cmd)     # {heap_mb} stays: filled in per run (Runner)
    return Build(True, files, cmd, dt, log)
