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
            tl_mult=float(d.get("tl_mult", 1.0)))
    return out


@dataclass
class Build:
    ok: bool
    files: dict[str, str]       # name in box -> host path
    cmd: tuple[str, ...]
    compile_s: float
    log: str


def java_main_class(src: str) -> str:
    m = re.search(r"public\s+(?:final\s+)?class\s+(\w+)", src)
    return m.group(1) if m else "Main"


def compile_source(lang: Language, source_path: str, build_dir: str, timeout: float = 60) -> Build:
    """Compiles outside the sandbox (trusted toolchain, untrusted input file only).
    Compile time is measured separately and never counts towards the verdict."""
    os.makedirs(build_dir, exist_ok=True)
    text = Path(source_path).read_text(errors="replace")
    main = java_main_class(text) if lang.id == "java" else "main"
    src_name = f"{main}.java" if lang.id == "java" else lang.source_name
    src = os.path.join(build_dir, src_name)
    shutil.copy(source_path, src)
    t0 = time.perf_counter()
    log = ""
    if lang.compile_cmd:
        cmd = [c.format(src=src, out=build_dir, main=main) for c in lang.compile_cmd]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return Build(False, {}, (), time.perf_counter() - t0, "compile timeout")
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
    cmd = tuple(c.format(main=main) for c in lang.run_cmd)
    return Build(True, files, cmd, dt, log)
