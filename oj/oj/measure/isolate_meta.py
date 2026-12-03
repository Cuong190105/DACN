"""isolate --meta file parser."""
from __future__ import annotations


def parse_meta_text(text: str) -> dict[str, str]:
    m = {}
    for line in text.splitlines():
        if ":" in line:
            k, v = line.strip().split(":", 1)
            m[k] = v
    return m


def parse_meta(path: str) -> dict[str, str]:
    try:
        with open(path) as f:
            return parse_meta_text(f.read())
    except OSError:
        return {}


def to_fields(m: dict[str, str]) -> dict:
    """Typed subset used by RawRun."""
    f = lambda k, conv: conv(m[k]) if k in m and m[k] != "" else None
    return {
        "cpu_s": f("time", float),
        "wall_s": f("time-wall", float),
        "mem_peak_kb": f("cg-mem", int) or f("max-rss", int),
        "exit_code": f("exitcode", int),
        "signal": f("exitsig", int),
        "sandbox_status": m.get("status") or None,
        "oom_killed": m.get("cg-oom-killed") == "1",
    }
