"""oj-hwd: a tiny root daemon that answers READ-ONLY hardware queries over a Unix socket, so the worker
(which runs untrusted programs) does not need root.

It can read exactly two things and nothing else: the limit-reason MSR (0x64F) of a CPU and the RAPL
package energy counter. No writes, no arbitrary MSR or path: a compromised worker gains nothing more.

  sudo python3 -m oj hwd --group oj          # socket /run/oj-hwd.sock, mode 0660, group oj
  (see scripts/oj-hwd.service for systemd)

Protocol: one request per line, one reply per line; "-" = unavailable.
  limits <cpu>   ->  bits 0-15 of MSR_CORE_PERF_LIMIT_REASONS, decimal
  rapl           ->  package energy in µJ
"""
from __future__ import annotations

import grp
import os
import socket
import socketserver
import threading
from typing import Callable

LIMIT_MSR = 0x64F
RAPL = "/sys/class/powercap/intel-rapl:0/energy_uj"
DEFAULT_SOCK = os.environ.get("OJ_HWD_SOCK", "/run/oj-hwd.sock")


def _read_limits(cpu: int, _fds: dict = {}) -> int | None:  # noqa: B006 (per-process fd cache)
    try:
        if cpu not in _fds:
            _fds[cpu] = os.open(f"/dev/cpu/{cpu}/msr", os.O_RDONLY)
        return int.from_bytes(os.pread(_fds[cpu], 8, LIMIT_MSR), "little") & 0xFFFF
    except OSError:
        return None


def _read_rapl() -> int | None:
    try:
        with open(RAPL) as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def answer(line: str, limits: Callable[[int], int | None] = _read_limits,
           rapl: Callable[[], int | None] = _read_rapl, ncpu: int | None = None) -> str:
    """Pure request -> reply mapping (also what the tests exercise)."""
    p = line.split()
    v = None
    if len(p) == 2 and p[0] == "limits" and p[1].isdigit() and int(p[1]) < (ncpu or os.cpu_count() or 1):
        v = limits(int(p[1]))
    elif p == ["rapl"]:
        v = rapl()
    return "-" if v is None else str(v)


class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        for raw in self.rfile:
            if len(raw) > 64:
                return
            self.wfile.write((answer(raw.decode(errors="replace"), **self.server.readers) + "\n").encode())


class _Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def serve(sock_path: str = DEFAULT_SOCK, group: str | None = None, readers: dict | None = None,
          ready: threading.Event | None = None) -> None:
    if os.path.exists(sock_path):
        os.remove(sock_path)
    srv = _Server(sock_path, _Handler)
    srv.readers = readers or {}
    os.chmod(sock_path, 0o660 if group else 0o600)
    if group:
        os.chown(sock_path, -1, grp.getgrnam(group).gr_gid)
    if ready:
        ready.set()
    try:
        srv.serve_forever()
    finally:
        srv.server_close()
        if os.path.exists(sock_path):
            os.remove(sock_path)


class HwdClient:
    """Persistent connection; every failure degrades to None (a measurement never fails a run)."""

    def __init__(self, sock_path: str = DEFAULT_SOCK):
        self.path = sock_path
        self.lock = threading.Lock()
        self.s = None
        self.f = None

    def available(self) -> bool:
        return self._ask("rapl") is not None or self._ask("limits 0") is not None

    def _ask(self, req: str) -> int | None:
        with self.lock:
            for _ in range(2):          # one reconnect if the daemon restarted
                try:
                    if self.s is None:
                        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                        self.s.settimeout(1.0)
                        self.s.connect(self.path)
                        self.f = self.s.makefile("rwb")
                    self.f.write((req + "\n").encode())
                    self.f.flush()
                    r = self.f.readline().decode().strip()
                    return None if r in ("", "-") else int(r)
                except (OSError, ValueError):
                    self.close()
            return None

    def limits(self, cpu: int) -> int | None:
        return self._ask(f"limits {cpu}")

    def rapl(self) -> int | None:
        return self._ask("rapl")

    def close(self):
        try:
            if self.s:
                self.s.close()
        finally:
            self.s = self.f = None


_CLIENT: HwdClient | None = None


def client() -> HwdClient | None:
    """Shared client if the daemon's socket exists, else None."""
    global _CLIENT
    if _CLIENT is None and os.path.exists(DEFAULT_SOCK):
        _CLIENT = HwdClient(DEFAULT_SOCK)
    return _CLIENT
