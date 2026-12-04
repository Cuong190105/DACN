"""ICPC scoreboard as a pure function of the contest's submissions (no database, no clock).

Rules (ICPC World Finals style):
- A problem is solved at its first AC. Its time is the contest minute of that AC (seconds floored to minutes).
- Penalty of a solved problem = its time + penalty per rejected attempt BEFORE the first AC.
  Compile errors and submissions still being judged are not counted. Anything after the first AC is ignored.
- Unsolved problems add no penalty. Rank: more solved, then less penalty, then earlier last AC; teams equal on
  all three share the rank.
- Freeze: for public viewers, submissions made in the last `freeze` part of the contest are shown as pending
  (their number is visible, not their result) until the contest is finalized.
"""
from __future__ import annotations

from dataclasses import dataclass, field

AC, REJECTED, CE, PENDING, FROZEN = "AC", "REJ", "CE", "PENDING", "FROZEN"


@dataclass(frozen=True)
class Entry:
    user_id: int
    label: str
    t: float            # seconds since contest start
    status: str         # AC / REJ / CE / PENDING


@dataclass
class Cell:
    solved: bool = False
    time_min: int | None = None       # contest minute of the first AC
    rejected: int = 0                 # counted attempts before the first AC
    pending: int = 0                  # being judged, or hidden by the freeze
    first: bool = False               # first team to solve this problem

    @property
    def attempts(self) -> int:
        return self.rejected + (1 if self.solved else 0)


@dataclass
class Row:
    user_id: int
    name: str
    rank: int = 0
    solved: int = 0
    penalty_min: int = 0
    last_ac_min: int = 0
    cells: dict[str, Cell] = field(default_factory=dict)


def standings(entries: list[Entry], users: dict[int, str], labels: list[str], penalty_s: float = 1200,
              freeze_at: float | None = None, reveal: bool = True) -> list[Row]:
    """users: id -> display name (every participant appears, also with no submission).
    freeze_at: contest second from which results are hidden unless reveal=True."""
    hide = freeze_at is not None and not reveal
    rows = {u: Row(u, n, cells={lab: Cell() for lab in labels}) for u, n in users.items()}
    first_ac: dict[str, tuple[float, int]] = {}
    for e in sorted(entries, key=lambda e: e.t):
        row = rows.get(e.user_id)
        if row is None or e.label not in row.cells:
            continue
        c = row.cells[e.label]
        if c.solved:
            continue
        status = FROZEN if hide and e.t >= freeze_at else e.status
        if status == AC:
            c.solved, c.time_min = True, int(e.t // 60)
            if e.label not in first_ac or e.t < first_ac[e.label][0]:
                first_ac[e.label] = (e.t, e.user_id)
        elif status == REJECTED:
            c.rejected += 1
        elif status in (PENDING, FROZEN):
            c.pending += 1
    for lab, (_, u) in first_ac.items():
        rows[u].cells[lab].first = True
    pen_min = penalty_s / 60
    for r in rows.values():
        solved = [c for c in r.cells.values() if c.solved]
        r.solved = len(solved)
        r.penalty_min = int(sum(c.time_min + pen_min * c.rejected for c in solved))
        r.last_ac_min = max((c.time_min for c in solved), default=0)
    key = lambda r: (-r.solved, r.penalty_min, r.last_ac_min)
    out = sorted(rows.values(), key=lambda r: (*key(r), r.name))
    for i, r in enumerate(out):
        r.rank = out[i - 1].rank if i and key(out[i - 1]) == key(r) else i + 1
    return out


def render(rows: list[Row], labels: list[str]) -> str:
    """Plain-text table: per problem '+n (min)' solved after n rejections, '-n' rejected, '?k' pending; '*' first."""
    def cell(c: Cell) -> str:
        if c.solved:
            s = f"+{c.rejected or ''} {c.time_min}" + ("*" if c.first else "")
        elif c.rejected:
            s = f"-{c.rejected}"
        else:
            s = ""
        return (s + (f" ?{c.pending}" if c.pending else "")).strip() or "."
    head = f"{'#':>3s} {'name':16s} {'=':>3s} {'pen':>5s} " + " ".join(f"{lab:>9s}" for lab in labels)
    lines = [head]
    for r in rows:
        lines.append(f"{r.rank:3d} {r.name[:16]:16s} {r.solved:3d} {r.penalty_min:5d} "
                     + " ".join(f"{cell(r.cells[lab]):>9s}" for lab in labels))
    return "\n".join(lines)
