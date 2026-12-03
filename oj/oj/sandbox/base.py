from __future__ import annotations

from typing import Protocol

from ..core.models import RawRun, RunSpec


class Backend(Protocol):
    name: str

    def run(self, spec: RunSpec, perf: bool) -> RawRun: ...


def get_backend(name: str, profile: dict) -> Backend:
    if name == "isolate":
        from .isolate import IsolateBackend
        return IsolateBackend(box=int(profile.get("box", 1)))
    if name == "direct":
        from .direct import DirectBackend
        return DirectBackend(cpu=profile.get("cpu"))
    raise ValueError(f"unknown backend {name!r}")
