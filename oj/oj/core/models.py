"""Data types shared by every module. No logic beyond small derived properties."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class TestCase:
    id: str                 # "<problem>/<idx>", e.g. "p1/t1"
    problem_id: str
    idx: str
    input_path: str
    answer_path: str


@dataclass(frozen=True)
class Problem:
    id: str
    name: str
    tl_ms: int              # verdict threshold (applied by the policy, never by the sandbox)
    ml_kb: int
    checker: str = "tokens"
    tests: tuple[TestCase, ...] = ()
    ol_kb: int = 65536          # output limit: any file the program writes (stdout included)
    lang_tl_ms: tuple[tuple[str, int], ...] = ()   # problem.yaml `limits: {java: 2500}`; lang_limits table wins


@dataclass(frozen=True)
class Language:
    id: str
    name: str
    version: str
    source_name: str            # file name the source is saved as before compiling, e.g. main.cpp
    compile_cmd: tuple[str, ...]  # empty = interpreted; {src} {out_dir} are substituted
    run_cmd: tuple[str, ...]      # run inside the box; {main} filled in at compile time, {heap_mb} at run time
    artifacts: tuple[str, ...]    # glob(s) in the build dir copied into the box
    procs: int = 1
    mem_extra_kb: int = 0       # sandbox headroom (JVM reserves more than it uses)
    runtime_flags: tuple[str, ...] = ()
    tl_mult: float = 1.0        # hand-set multiplier for the cpu_lang_mult baseline
    compile_mem_kb: int = 1048576   # limits of the compile box (compilers run on untrusted input)
    compile_procs: int = 32
    heap_mb: int | None = None      # JVM heap for {heap_mb}: research profiles (768 MB in every experiment)
    heap_reserve_mb: int = 0        # profiles with heap_from_ml: heap = memory limit - this (worker.jvm_heap_mb)


@dataclass(frozen=True)
class Limits:
    """Sandbox limits. Must be WIDER than the verdict thresholds so programs finish and
    their real cost is measured; the policy applies TL/ML afterwards."""
    time_s: float
    wall_s: float
    mem_kb: int
    procs: int
    fsize_kb: int = 65536       # isolate --fsize: larger writes get SIGXFSZ (verdict OLE)


@dataclass(frozen=True)
class RunSpec:
    submission_id: str
    test_id: str
    rep: int
    cmd: tuple[str, ...]
    files: dict[str, str]       # name in box -> host path
    stdin_path: str | None
    limits: Limits
    profile: str
    backend: str                # "isolate" | "direct"


@dataclass(frozen=True)
class RawRun:
    """What a sandbox backend returns: measurements only, no judgement."""
    wall_s: float | None = None          # wall time measured by the sandbox (isolate time-wall)
    cpu_s: float | None = None           # user+sys (isolate `time`)
    cpu_user_s: float | None = None
    cpu_sys_s: float | None = None
    mem_peak_kb: int | None = None
    exit_code: int | None = None
    signal: int | None = None
    sandbox_status: str | None = None    # None = OK; isolate: RE/SG/TO/XX
    oom_killed: bool = False
    stdout: bytes = b""
    stderr_head: str = ""
    extra: dict[str, Any] = field(default_factory=dict)   # perf, isolate meta, ...


@dataclass(frozen=True)
class RunRecord:
    """One immutable row of the `runs` table."""
    run_id: str
    submission_id: str
    test_id: str
    rep: int
    profile: str
    backend: str
    experiment_id: str | None
    order_idx: int
    seed: int | None
    started_at: float
    wall_s: float | None
    cpu_s: float | None
    cpu_user_s: float | None
    cpu_sys_s: float | None
    task_clock_ms: float | None
    cycles: float | None
    instructions: float | None
    pct_running: float | None
    mem_peak_kb: int | None
    exit_code: int | None
    signal: int | None
    sandbox_status: str | None
    oom_killed: bool
    output_sha1: str
    checker_ok: bool | None
    hw_before: dict
    hw_after: dict
    extra: dict
    node_id: str | None = None      # worker that made the run (host:boxN, as in worker_calibration)

    def measure(self, name: str) -> float | None:
        """Cost of the run in the unit a policy asks for."""
        return {"cpu": self.cpu_s, "wall": self.wall_s, "cycles": self.cycles,
                "instructions": self.instructions,
                "task_clock": None if self.task_clock_ms is None else self.task_clock_ms / 1000}[name]

    @property
    def clean(self) -> bool:
        """False if the hardware counters were multiplexed/migrated (% running < 99)."""
        return self.pct_running is None or self.pct_running >= 99


@dataclass(frozen=True)
class Submission:
    id: str
    problem_id: str
    language_id: str
    source_path: str
    source_sha1: str
    label: str | None = None
    expected_class: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class JudgeContext:
    """Everything a policy may look at besides the runs."""
    problem: Problem
    test: TestCase
    lang: Language
    tl_s: float                 # threshold actually applied (problem TL, or an override during replay)
    ref: dict | None = None     # per-measure reference medians of this (submission, test), for tl_mode=rel


VERDICTS = ("AC", "WA", "TLE", "MLE", "OLE", "RE")


@dataclass
class Decision:
    verdict: str | None             # AC/WA/TLE/MLE/RE, or None = not sure yet
    need_more_runs: int = 0         # adaptive rejudging: ask for k more runs
    confidence: float | None = None
    detail: dict = field(default_factory=dict)
