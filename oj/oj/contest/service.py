"""Contest business rules. The CLI now and the web API later call these functions; they hold no I/O other
than the store and the source files, and take `now` as a parameter so the rules are testable.

A contest submission is an ordinary row of `submissions` (judged by the same worker and policies) plus a row
of `contest_submissions` (who, which problem label, when). Its result is the verdict of its LATEST job, so a
rejudge (a new job) replaces the old result without touching any recorded run."""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass

from ..config import DATA
from ..core.models import Submission
from ..lang.registry import load_languages
from ..store.db import Store
from . import scoreboard as sb
from .auth import hash_password, verify_password

PRIORITY_LIVE, PRIORITY_REJUDGE = 10, 5      # experiments and CLI jobs: 0
ROLES = ("contestant", "admin")


class ContestError(Exception):
    """A rule refused the request. `code` is stable (for the API); `retry_after` is set for the rate limit."""

    def __init__(self, code: str, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.code, self.retry_after = code, retry_after


@dataclass(frozen=True)
class Contest:
    id: str
    title: str
    start_at: float
    duration_s: float
    freeze_s: float
    penalty_s: float
    profile: str
    policy: str
    policy_params: dict
    languages: tuple[str, ...] | None
    submit_interval_s: float
    max_source_kb: int
    open_registration: bool
    finalized_at: float | None

    @property
    def end_at(self) -> float:
        return self.start_at + self.duration_s

    @property
    def freeze_at(self) -> float | None:
        """Contest second from which the public scoreboard is frozen, or None."""
        return self.duration_s - self.freeze_s if self.freeze_s > 0 else None

    def phase(self, now: float) -> str:
        if now < self.start_at:
            return "before"
        if now < self.end_at:
            return "frozen" if self.freeze_at is not None and now - self.start_at >= self.freeze_at else "running"
        return "finalized" if self.finalized_at else "ended"


# ---- users ---------------------------------------------------------------------------------------
def create_user(store: Store, username: str, password: str, role: str = "contestant",
                display_name: str | None = None) -> int:
    if role not in ROLES:
        raise ContestError("bad_role", f"role must be one of {ROLES}")
    if not username or not username.replace("_", "").replace("-", "").isalnum() or len(username) > 32:
        raise ContestError("bad_username", "username: 1-32 letters, digits, '-' or '_'")
    if len(password) < 8:
        raise ContestError("weak_password", "password must have at least 8 characters")
    if store.db.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
        raise ContestError("user_exists", f"user {username!r} exists")
    with store.db:
        return store.db.execute("INSERT INTO users(username, display_name, password_hash, role, created_at) "
                                "VALUES (?,?,?,?,?)", (username, display_name or username, hash_password(password),
                                                       role, time.time())).lastrowid


def authenticate(store: Store, username: str, password: str) -> dict | None:
    r = store.db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    if r is None:
        verify_password(password, hash_password("x" * 8))     # same work either way: no user enumeration by timing
        return None
    if r["disabled"] or not verify_password(password, r["password_hash"]):
        return None
    return {k: r[k] for k in ("id", "username", "display_name", "role")}


def user(store: Store, ref: int | str) -> dict:
    col = "id" if isinstance(ref, int) else "username"
    r = store.db.execute(f"SELECT id, username, display_name, role, disabled FROM users WHERE {col}=?", (ref,)).fetchone()
    if r is None:
        raise ContestError("no_user", f"no user {ref!r}")
    return dict(r)


# ---- contests ------------------------------------------------------------------------------------
def create_contest(store: Store, cid: str, title: str, start_at: float, duration_s: float,
                   problems: dict[str, str], freeze_s: float = 0, penalty_s: float = 1200, profile: str = "contest",
                   policy: str = "cpu_fixed", policy_params: dict | None = None, languages: list[str] | None = None,
                   submit_interval_s: float = 10, max_source_kb: int = 64, open_registration: bool = False) -> Contest:
    if store.db.execute("SELECT 1 FROM contests WHERE id=?", (cid,)).fetchone():
        raise ContestError("contest_exists", f"contest {cid!r} exists")
    if duration_s <= 0 or not 0 <= freeze_s < duration_s:
        raise ContestError("bad_times", "need duration > 0 and 0 <= freeze < duration")
    known = {r["id"] for r in store.db.execute("SELECT id FROM problems")}
    missing = [p for p in problems.values() if p not in known]
    if missing:
        raise ContestError("no_problem", f"problems not registered (oj init): {', '.join(missing)}")
    if languages:
        bad = [lang for lang in languages if lang not in load_languages()]
        if bad:
            raise ContestError("no_language", f"unknown languages: {', '.join(bad)}")
    with store.db:
        store.db.execute("INSERT INTO contests(id, title, start_at, duration_s, freeze_s, penalty_s, profile, policy, "
                         "policy_params_json, languages_json, submit_interval_s, max_source_kb, open_registration, "
                         "created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (cid, title, start_at, duration_s, freeze_s, penalty_s, profile, policy,
                          json.dumps(policy_params or {}), json.dumps(languages) if languages else None,
                          submit_interval_s, max_source_kb, int(open_registration), time.time()))
        store.db.executemany("INSERT INTO contest_problems VALUES (?,?,?)",
                             [(cid, lab, pid) for lab, pid in problems.items()])
    return contest(store, cid)


def contest(store: Store, cid: str) -> Contest:
    r = store.db.execute("SELECT * FROM contests WHERE id=?", (cid,)).fetchone()
    if r is None:
        raise ContestError("no_contest", f"no contest {cid!r}")
    return Contest(r["id"], r["title"], r["start_at"], r["duration_s"], r["freeze_s"], r["penalty_s"], r["profile"],
                   r["policy"], json.loads(r["policy_params_json"] or "{}"),
                   tuple(json.loads(r["languages_json"])) if r["languages_json"] else None,
                   r["submit_interval_s"], r["max_source_kb"], bool(r["open_registration"]), r["finalized_at"])


def problems(store: Store, cid: str) -> dict[str, str]:
    return {r["label"]: r["problem_id"] for r in
            store.db.execute("SELECT label, problem_id FROM contest_problems WHERE contest_id=? ORDER BY label", (cid,))}


def register(store: Store, cid: str, user_id: int, now: float | None = None) -> None:
    contest(store, cid)
    if user(store, user_id)["disabled"]:
        raise ContestError("user_disabled", "user is disabled")
    with store.db:
        store.db.execute("INSERT OR IGNORE INTO contest_participants VALUES (?,?,?)",
                         (cid, user_id, time.time() if now is None else now))


def is_registered(store: Store, cid: str, user_id: int) -> bool:
    return store.db.execute("SELECT 1 FROM contest_participants WHERE contest_id=? AND user_id=?",
                            (cid, user_id)).fetchone() is not None


def finalize(store: Store, cid: str, now: float | None = None) -> None:
    """Reveal the frozen results (after the contest, once rejudges are done)."""
    c = contest(store, cid)
    t = time.time() if now is None else now
    if t < c.end_at:
        raise ContestError("not_ended", "the contest has not ended")
    with store.db:
        store.db.execute("UPDATE contests SET finalized_at=? WHERE id=?", (t, cid))


# ---- submissions ---------------------------------------------------------------------------------
def submit(store: Store, cid: str, user_id: int, label: str, lang_id: str, source: str,
           now: float | None = None) -> dict:
    """Checks every rule, stores the source, queues a job. Returns {submission_id, job_id}."""
    t = time.time() if now is None else now
    c = contest(store, cid)
    u = user(store, user_id)
    admin = u["role"] == "admin"
    if u["disabled"]:
        raise ContestError("user_disabled", "user is disabled")
    if not admin:                        # admins may test-submit at any time; they are not ranked
        if t < c.start_at:
            raise ContestError("not_started", "the contest has not started")
        if t >= c.end_at:
            raise ContestError("ended", "the contest has ended")
        if not is_registered(store, cid, user_id):
            if not c.open_registration:
                raise ContestError("not_registered", "not registered for this contest")
            register(store, cid, user_id, t)
    probs = problems(store, cid)
    if label not in probs:
        raise ContestError("no_problem", f"no problem {label!r} in this contest")
    langs = load_languages()
    if lang_id not in langs or (c.languages and lang_id not in c.languages):
        raise ContestError("bad_language", f"language {lang_id!r} not allowed")
    data = source.encode()
    if len(data) > c.max_source_kb * 1024:
        raise ContestError("source_too_large", f"source larger than {c.max_source_kb} KB")
    if not data.strip():
        raise ContestError("empty_source", "empty source")
    if not admin:
        last = store.db.execute("SELECT MAX(submitted_at) FROM contest_submissions WHERE contest_id=? AND user_id=?",
                                (cid, user_id)).fetchone()[0]
        if last is not None and t - last < c.submit_interval_s:
            wait = c.submit_interval_s - (t - last)
            raise ContestError("rate_limited", f"wait {wait:.0f} s before submitting again", retry_after=wait)
    sha = hashlib.sha1(data).hexdigest()
    ext = langs[lang_id].source_name.rsplit(".", 1)[-1]
    path = DATA / "sources" / f"{sha}.{ext}"          # content-addressed: identical sources stored once
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(data)
    store.put_source(sha, source)
    sid = f"{cid}-{uuid.uuid4().hex[:12]}"           # unique per submission, even for identical code
    store.add_submission(Submission(sid, probs[label], lang_id, str(path), sha, note=f"contest {cid} user {user_id}"))
    with store.db:
        store.db.execute("INSERT INTO contest_submissions VALUES (?,?,?,?,?)", (sid, cid, user_id, label, t))
    jid = store.add_job(sid, c.profile, c.policy, c.policy_params, user_id=user_id, priority=PRIORITY_LIVE)
    return {"submission_id": sid, "job_id": jid}


_STATUS_SQL = """
SELECT cs.submission_id, cs.user_id, cs.label, cs.submitted_at, s.language_id, j.status AS job_status, j.verdict,
       j.id AS job_id, u.username, u.role
FROM contest_submissions cs JOIN submissions s ON s.id = cs.submission_id JOIN users u ON u.id = cs.user_id
LEFT JOIN jobs j ON j.id = (SELECT MAX(id) FROM jobs WHERE submission_id = cs.submission_id)
WHERE cs.contest_id = ?"""


def _result(job_status: str | None, verdict: str | None) -> str:
    """Latest job -> displayed result. A judge error stays pending (it needs a rejudge, not a penalty)."""
    if job_status == "done" and verdict:
        return verdict
    return "PENDING"


def submissions(store: Store, cid: str, user_id: int | None = None) -> list[dict]:
    q, a = _STATUS_SQL, [cid]
    if user_id is not None:
        q += " AND cs.user_id = ?"
        a.append(user_id)
    c = contest(store, cid)
    out = []
    for r in store.db.execute(q + " ORDER BY cs.submitted_at, cs.submission_id", a):
        out.append({"submission_id": r["submission_id"], "user": r["username"], "label": r["label"],
                    "language": r["language_id"], "contest_time_s": r["submitted_at"] - c.start_at,
                    "result": _result(r["job_status"], r["verdict"]),
                    "judge_error": r["job_status"] == "error"})
    return out


def compile_log(store: Store, submission_id: str, viewer_id: int) -> str | None:
    """Only the submitter (or an admin) may read it."""
    r = store.db.execute("SELECT user_id FROM contest_submissions WHERE submission_id=?", (submission_id,)).fetchone()
    if r is None:
        raise ContestError("no_submission", "no such submission")
    if r["user_id"] != viewer_id and user(store, viewer_id)["role"] != "admin":
        raise ContestError("forbidden", "not your submission")
    b = store.build(submission_id)
    return b["log"] if b and not b["ok"] else None


def borderline(store: Store, cid: str, margin: float = 0.05) -> list[dict]:
    """Submissions whose latest judging had a test within ±margin of the time limit (AC or TLE): the verdicts a
    second judging is most likely to flip (oj_context.md: rho is highest there). Uses the recorded evaluations
    (threshold actually applied, after any per-worker scale) and the runs they used."""
    out = []
    for r in store.db.execute(_STATUS_SQL, [cid]):
        if r["job_status"] != "done" or r["verdict"] not in ("AC", "TLE"):
            continue
        for e in store.db.execute("SELECT test_id, verdict, tl_s, run_ids_json FROM evaluations WHERE job_id=?",
                                  (r["job_id"],)):
            ids = json.loads(e["run_ids_json"] or "[]")
            if not ids or not e["tl_s"] or e["verdict"] not in ("AC", "TLE"):
                continue
            q = f"SELECT cpu_s FROM runs WHERE run_id IN ({','.join('?' * len(ids))})"
            vals = sorted(x["cpu_s"] for x in store.db.execute(q, ids) if x["cpu_s"] is not None)
            if not vals:
                continue
            ratio = vals[len(vals) // 2] / e["tl_s"]
            if abs(ratio - 1) <= margin:
                out.append({"submission_id": r["submission_id"], "user": r["username"], "label": r["label"],
                            "verdict": r["verdict"], "test": e["test_id"], "ratio": round(ratio, 4)})
                break
    return out


def rejudge(store: Store, cid: str, label: str | None = None, submission_ids: list[str] | None = None,
            only_errors: bool = False, suspect: bool = False, borderline_margin: float | None = None,
            policy: str | None = None, policy_params: dict | None = None) -> int:
    """Queues a new job for each selected submission; its result replaces the old one when done.
    suspect: judged by a worker whose next canary check failed. borderline_margin: within ±margin of TL
    (see borderline()); these are best rejudged with more runs, e.g. policy='adaptive'."""
    c = contest(store, cid)
    q, a = _STATUS_SQL, [cid]
    if label:
        q += " AND cs.label = ?"
        a.append(label)
    near = {b["submission_id"] for b in borderline(store, cid, borderline_margin)} if borderline_margin else None
    sus = {x[0] for x in store.db.execute("SELECT submission_id FROM jobs WHERE suspect=1")} if suspect else None
    rows = [r for r in store.db.execute(q, a)
            if (not submission_ids or r["submission_id"] in submission_ids)
            and (not only_errors or r["job_status"] == "error")
            and (near is None or r["submission_id"] in near)
            and (sus is None or r["submission_id"] in sus)]
    pol = policy or c.policy
    params = policy_params if policy_params is not None else ({} if policy else c.policy_params)
    for r in rows:
        store.add_job(r["submission_id"], c.profile, pol, params, user_id=r["user_id"], priority=PRIORITY_REJUDGE)
    return len(rows)


def _replay_job(store: Store, sid: str, job: dict, policy, langs: dict, probs: dict, load, retl: bool = False) -> str:
    """Verdict of one judged submission under `policy`, from the runs its job recorded. PENDING when the
    recorded runs do not settle it: the policy wants more runs than were made, or a test was never run
    (the first failing test stopped the original judgement, and under this policy it passes)."""
    from dataclasses import replace
    from ..config import profile as load_profile
    from ..core.limits import resolve as resolve_tl
    from ..core.models import JudgeContext
    from ..verdict.engine import OutOfRuns, judge_test
    sub = store.submission(sid)
    if sub.problem_id not in probs:
        probs[sub.problem_id] = load(sub.problem_id)
    prob = probs[sub.problem_id]
    lang = langs[sub.language_id]
    by_test: dict[str, list] = {}
    for r in store.runs(job_id=job["id"]):
        by_test.setdefault(r.test_id, []).append(r)
    for test in prob.tests:
        seq = by_test.get(test.id)
        if not seq:
            return "PENDING"
        x = seq[0].extra
        if "tl_ms" in x and not retl:                      # recorded at judging time (same threshold as live)
            tl_ms, use_lang = x["tl_ms"], replace(lang, tl_mult=x.get("tl_lang_mult", lang.tl_mult))
        else:                                              # runs recorded before thresholds were stored
            try:
                prof = load_profile(job["profile"])
            except KeyError:
                prof = {}
            tl_ms, use_lang, _ = resolve_tl(store, prob, lang, prof)
            tl_ms = round(tl_ms * float(x.get("tl_scale", 1.0)))
        ctx = JudgeContext(prob, test, use_lang, tl_ms / 1000)
        cur = [0]

        def fetch(n, seq=seq):
            got = seq[cur[0]:cur[0] + n]
            cur[0] += len(got)
            return got
        try:
            d, _ = judge_test(policy, ctx, fetch, budget=10**6)   # running out = OutOfRuns
        except OutOfRuns:
            return "PENDING"
        if d.verdict != "AC":
            return d.verdict
    return "AC"


def whatif(store: Store, cid: str, policy_name: str, params: dict | None = None, load=None,
           retl: bool = False) -> dict:
    """The scoreboard if every judged submission had been decided by another policy, from the runs already
    recorded (nothing is run; oj_architecture.md §15 step 3). Final view (no freeze). retl: judge with the time
    limits in force now (e.g. after `oj limits compute`) instead of those recorded at judging time. Returns the new rows, the
    actual rows, the submissions whose result changes, and how many could not be decided from the stored runs."""
    from ..core.problems import load_problem
    from ..verdict.policies import make_policy
    load = load or load_problem
    c = contest(store, cid)
    labels = list(problems(store, cid))
    users = {r["id"]: r["display_name"] for r in store.db.execute(
        "SELECT u.id, u.display_name FROM contest_participants p JOIN users u ON u.id = p.user_id "
        "WHERE p.contest_id=? AND u.role='contestant'", (cid,))}
    policy = make_policy(policy_name, dict(params or {}))
    langs, probs = load_languages(), {}
    status = lambda res: {"AC": sb.AC, "CE": sb.CE, "PENDING": sb.PENDING}.get(res, sb.REJECTED)
    old_e, new_e, changed, undecided = [], [], [], 0
    for r in store.db.execute(_STATUS_SQL, [cid]):
        if r["role"] != "contestant" or r["submitted_at"] >= c.end_at:
            continue
        old = _result(r["job_status"], r["verdict"])
        new = old
        if old not in ("PENDING", "CE") and r["job_id"] is not None:
            job = dict(store.db.execute("SELECT * FROM jobs WHERE id=?", (r["job_id"],)).fetchone())
            new = _replay_job(store, r["submission_id"], job, policy, langs, probs, load, retl)
            if new == "PENDING":
                undecided += 1
        t = r["submitted_at"] - c.start_at
        old_e.append(sb.Entry(r["user_id"], r["label"], t, status(old)))
        new_e.append(sb.Entry(r["user_id"], r["label"], t, status(new)))
        if new != old:
            changed.append({"submission_id": r["submission_id"], "user": r["username"], "label": r["label"],
                            "minute": int(t // 60), "actual": old, "whatif": new})
    return {"contest": c, "labels": labels, "policy": policy_name, "params": policy.params, "retl": retl,
            "rows": sb.standings(new_e, users, labels, c.penalty_s, None, True),
            "actual": sb.standings(old_e, users, labels, c.penalty_s, None, True),
            "changed": changed, "undecided": undecided}


def scoreboard(store: Store, cid: str, admin_view: bool = False, now: float | None = None) -> dict:
    """Public view: frozen part hidden until finalize. Admin view: everything. Admins are never ranked."""
    c = contest(store, cid)
    t = time.time() if now is None else now
    labels = list(problems(store, cid))
    users = {r["id"]: r["display_name"] for r in store.db.execute(
        "SELECT u.id, u.display_name FROM contest_participants p JOIN users u ON u.id = p.user_id "
        "WHERE p.contest_id=? AND u.role='contestant'", (cid,))}
    status_map = {"AC": sb.AC, "CE": sb.CE, "PENDING": sb.PENDING}
    entries = []
    for r in store.db.execute(_STATUS_SQL, [cid]):
        if r["role"] != "contestant" or r["submitted_at"] >= c.end_at:
            continue
        res = _result(r["job_status"], r["verdict"])
        entries.append(sb.Entry(r["user_id"], r["label"], r["submitted_at"] - c.start_at,
                                status_map.get(res, sb.REJECTED)))
    reveal = admin_view or c.finalized_at is not None
    rows = sb.standings(entries, users, labels, c.penalty_s, c.freeze_at, reveal)
    return {"contest": c, "phase": c.phase(t), "labels": labels, "rows": rows,
            "frozen": c.freeze_at is not None and not reveal and t - c.start_at >= c.freeze_at}
