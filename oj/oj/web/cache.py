"""Scoreboard cache. In the last hour of a contest hundreds of browsers watch the scoreboard while
submissions peak; recomputing the standings for every viewer would put the web tier on the judges' database.

Version of a contest = (number of submissions, latest job id, latest job finish time): it changes exactly when
some result can change. The version itself is memoised for `ttl_s`, so N viewers (or N SSE streams) cost one
small query per second, and the standings are computed once per (version, view)."""
from __future__ import annotations

import json
import threading
import time

from ..contest import service as cs
from ..store.db import Store

VERSION_SQL = ("SELECT COUNT(DISTINCT cs.submission_id), MAX(j.id), MAX(j.finished_at) FROM contest_submissions cs "
               "LEFT JOIN jobs j ON j.submission_id = cs.submission_id WHERE cs.contest_id = ?")


class ScoreboardCache:
    def __init__(self, ttl_s: float = 1.0, max_entries: int = 64):
        self.ttl, self.max = ttl_s, max_entries
        self.versions: dict[str, tuple[float, tuple]] = {}
        self.boards: dict[tuple, dict] = {}
        self.raw: dict[tuple, bytes] = {}          # the JSON text, serialised once per version
        self.lock = threading.Lock()
        self.computed = 0           # for tests and the /api/stats endpoint

    def version(self, store: Store, cid: str, now: float | None = None) -> tuple:
        t = time.monotonic()
        with self.lock:
            hit = self.versions.get(cid)
            if hit and t - hit[0] < self.ttl:
                return hit[1]
        c = cs.contest(store, cid)
        wall = time.time() if now is None else now
        frozen = c.freeze_at is not None and wall - c.start_at >= c.freeze_at   # freeze start changes the public view
        v = (*store.db.execute(VERSION_SQL, (cid,)).fetchone(), c.finalized_at, frozen, c.phase(wall))
        with self.lock:
            self.versions[cid] = (t, v)
        return v

    def get(self, store: Store, cid: str, admin_view: bool, now: float | None = None) -> dict:
        key = (cid, admin_view, self.version(store, cid, now))
        with self.lock:
            if key in self.boards:
                return self.boards[key]
        board = board_json(cs.scoreboard(store, cid, admin_view=admin_view, now=now))
        with self.lock:
            self.computed += 1
            if len(self.boards) >= self.max:
                self.boards.pop(next(iter(self.boards)))
            self.boards[key] = board
        return board


    def get_bytes(self, store: Store, cid: str, admin_view: bool, now: float | None = None) -> bytes:
        """The scoreboard as JSON bytes. Re-encoding 300 rows for every poll cost ~15 ms of CPU per request
        (load test), more than everything else the request does."""
        key = (cid, admin_view, self.version(store, cid, now))
        with self.lock:
            hit = self.raw.get(key)
        if hit is None:
            hit = json.dumps(self.get(store, cid, admin_view, now), separators=(",", ":"), ensure_ascii=False).encode()
            with self.lock:
                if len(self.raw) >= self.max:
                    self.raw.pop(next(iter(self.raw)))
                self.raw[key] = hit
        return hit


def board_json(r: dict) -> dict:
    c = r["contest"]
    return {
        "contest": c.id, "title": c.title, "phase": r["phase"], "frozen": r["frozen"], "labels": r["labels"],
        "rows": [{"rank": x.rank, "user_id": x.user_id, "name": x.name, "solved": x.solved, "penalty": x.penalty_min,
                  "cells": {lab: {"solved": cell.solved, "time": cell.time_min, "attempts": cell.attempts,
                                  "rejected": cell.rejected, "pending": cell.pending, "first": cell.first}
                            for lab, cell in x.cells.items()}}
                 for x in r["rows"]],
    }
