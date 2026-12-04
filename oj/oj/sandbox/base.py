from __future__ import annotations

from typing import Protocol

from ..core.models import RawRun, RunSpec


class Backend(Protocol):
    name: str

    def run(self, spec: RunSpec, perf: bool) -> RawRun: ...


def get_backend(name: str, profile: dict) -> Backend:
    if name == "isolate":
        from .isolate import IsolateBackend, check_box_cpu
        check_box_cpu(int(profile.get("box", 1)), profile.get("cpu"))
        return IsolateBackend(box=int(profile.get("box", 1)), perf_cputype=profile.get("perf_cputype", "core"),
                              perf_workload=bool(profile.get("perf_workload", False)))
    if name == "direct":
        from .direct import DirectBackend
        return DirectBackend(cpu=profile.get("cpu"), perf_cputype=profile.get("perf_cputype", "core"),
                             perf_workload=bool(profile.get("perf_workload", False)))
    raise ValueError(f"unknown backend {name!r}")
