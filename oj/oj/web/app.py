"""Web tier: JSON API under /api and server-rendered pages, both thin layers over oj.contest.service.

  python3 -m oj web --host 127.0.0.1 --port 8000          (needs the venv: fastapi, uvicorn, python-multipart)

The web process never runs submissions: it writes jobs, the workers judge them. It can therefore run on a
different machine (or several), and a worker crash never takes the site down.
"""
from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..config import DB_PATH, PROBLEMS, profile as load_profile
from ..contest import service as cs
from ..core.limits import resolve as resolve_tl
from ..core.problems import load_problem
from ..lang.registry import load_languages
from ..store.db import Store
from .cache import ScoreboardCache
from .security import (COOKIE, SECURITY_HEADERS, SESSION_TTL_S, LoginThrottle, create_session, delete_session,
                       same_origin, session_user)

HERE = Path(__file__).parent
MAX_BODY = 512 * 1024            # any request; sources are further limited by the contest (max_source_kb)

STATUS = {"no_contest": 404, "no_user": 404, "no_submission": 404, "no_problem": 404,
          "not_registered": 403, "forbidden": 403, "user_disabled": 403,
          "not_started": 409, "ended": 409, "not_ended": 409, "user_exists": 409, "contest_exists": 409,
          "rate_limited": 429}


def tl_text(tl: dict[str, int], langs: dict) -> str:
    """'1000 ms' when every language has the same limit, else 'C++ 1000 ms, Java 2000 ms, Python 3000 ms'."""
    by_ms: dict[int, list[str]] = {}
    for k, ms in tl.items():
        by_ms.setdefault(ms, []).append(langs[k].name)
    if len(by_ms) <= 1:
        return f"{next(iter(by_ms))} ms" if by_ms else ""
    return ", ".join(f"{'/'.join(names)} {ms} ms" for ms, names in sorted(by_ms.items()))


# ---- request models -------------------------------------------------------------------------------
class LoginIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)


class SubmitIn(BaseModel):
    label: str = Field(max_length=8)
    language: str = Field(max_length=16)
    source: str


class RejudgeIn(BaseModel):
    label: str | None = None
    submission_ids: list[str] | None = None
    only_errors: bool = False


def create_app(db_path: str | Path | None = None, cookie_secure: bool | None = None) -> FastAPI:
    db_path = db_path or DB_PATH
    Store(db_path).close()                      # create / migrate the schema once
    secure = os.environ.get("OJ_COOKIE_SECURE", "0") == "1" if cookie_secure is None else cookie_secure
    app = FastAPI(title="oj", version="0.2", description="Online judge (ICPC contests) — API")
    app.state.db_path, app.state.cache, app.state.throttle = db_path, ScoreboardCache(), LoginThrottle()
    templates = Jinja2Templates(directory=str(HERE / "templates"))
    templates.env.filters["mmss"] = lambda s: f"{int(s) // 60}:{int(s) % 60:02d}"
    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")

    # ---- middleware ----------------------------------------------------------------------------------
    # Admission control: at most `inflight` requests per process do work at once; the others wait on the event
    # loop (not in a thread) and get 503 after `queue_s`. Kept below the thread pool (40) and the PostgreSQL
    # pool (OJ_PG_POOL, 40), so that a thread never waits for a connection while holding up the threads the
    # connection holders need - without it 300 simultaneous logins stalled until the pool timed out.
    inflight = asyncio.Semaphore(int(os.environ.get("OJ_WEB_INFLIGHT", "32")))
    queue_s = float(os.environ.get("OJ_WEB_QUEUE_S", "15"))

    @app.middleware("http")
    async def guard(request: Request, call_next):
        n = request.headers.get("content-length")
        if n and n.isdigit() and int(n) > MAX_BODY:
            return PlainTextResponse("request too large", status_code=413)
        if request.url.path.startswith("/static/"):
            return await call_next(request)
        try:
            await asyncio.wait_for(inflight.acquire(), queue_s)
        except TimeoutError:
            return JSONResponse({"error": "overloaded", "message": "server busy, retry"}, status_code=503,
                                headers={"Retry-After": "2"})
        try:
            resp = await call_next(request)         # (a streamed body, e.g. SSE, continues after the release)
        finally:
            inflight.release()
        for k, v in SECURITY_HEADERS.items():
            resp.headers.setdefault(k, v)
        if request.url.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    try:
        from psycopg_pool import PoolTimeout

        @app.exception_handler(PoolTimeout)
        async def overloaded(request: Request, e: Exception):
            return JSONResponse({"error": "overloaded", "message": "server busy, retry"}, status_code=503,
                                headers={"Retry-After": "2"})
    except ImportError:
        pass

    @app.exception_handler(cs.ContestError)
    async def contest_error(request: Request, e: cs.ContestError):
        code = STATUS.get(e.code, 422)
        headers = {"Retry-After": str(int(e.retry_after) + 1)} if e.retry_after else None
        if request.url.path.startswith("/api/"):
            return JSONResponse({"error": e.code, "message": str(e)}, status_code=code, headers=headers)
        return templates.TemplateResponse(request, "error.html", {"user": None, "code": code, "message": str(e)},
                                          status_code=code, headers=headers)

    # ---- dependencies --------------------------------------------------------------------------------
    async def get_store():
        """Connect in a worker thread (a pooled connection may have to wait), release on the event loop.
        A sync generator would release in a worker thread too: with every thread blocked waiting for a
        connection, no thread is left to give one back, and the server stalls (load test, 300 logins at once)."""
        s = await run_in_threadpool(Store, app.state.db_path, False)
        try:
            yield s
        finally:
            s.db.close()

    def token_of(request: Request) -> tuple[str | None, bool]:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            return auth[7:].strip(), False
        return request.cookies.get(COOKIE), True

    def current_user(request: Request, store: Store = Depends(get_store)) -> dict | None:
        token, by_cookie = token_of(request)
        u = session_user(store, token)
        if u and by_cookie and request.method not in ("GET", "HEAD", "OPTIONS") and not same_origin(
                request.headers.get("origin"), request.headers.get("referer"), request.headers.get("host")):
            raise HTTPException(403, "cross-site request refused")
        return u

    def need_user(u: dict | None = Depends(current_user)) -> dict:
        if u is None:
            raise HTTPException(401, "login required")
        return u

    def need_admin(u: dict = Depends(need_user)) -> dict:
        if u["role"] != "admin":
            raise HTTPException(403, "admins only")
        return u

    # ---- helpers ---------------------------------------------------------------------------------
    def contest_info(store: Store, cid: str, u: dict | None) -> dict:
        c = cs.contest(store, cid)
        now = time.time()
        started = now >= c.start_at or (u and u["role"] == "admin")
        langs = {k: v for k, v in load_languages().items() if not c.languages or k in c.languages}
        probs = []
        if started:                                  # problems stay secret until the start
            prof = load_profile(c.profile)
            for lab, pid in cs.problems(store, cid).items():
                p = load_problem(pid)
                # the limit each language is judged with (lang_limits > problem.yaml > TL x tl_mult in contest profiles)
                tl = {k: resolve_tl(store, p, lang, prof)[0] for k, lang in langs.items()}
                probs.append({"label": lab, "id": pid, "name": p.name, "tl_ms": p.tl_ms, "lang_tl_ms": tl,
                              "tl_text": tl_text(tl, langs), "ml_mb": p.ml_kb // 1024})
        allowed = [{"id": k, "name": v.name} for k, v in langs.items()]
        return {"id": c.id, "title": c.title, "start_at": c.start_at, "end_at": c.end_at, "now": now,
                "phase": c.phase(now), "freeze_s": c.freeze_s, "penalty_min": c.penalty_s / 60,
                "problems": probs, "languages": allowed, "max_source_kb": c.max_source_kb,
                "submit_interval_s": c.submit_interval_s,
                "registered": bool(u and cs.is_registered(store, cid, u["id"])),
                "open_registration": c.open_registration}

    def statement(store: Store, cid: str, label: str, u: dict | None) -> tuple[dict, str]:
        info = contest_info(store, cid, u)
        p = next((p for p in info["problems"] if p["label"] == label), None)
        if p is None:
            raise HTTPException(404, "no such problem (or the contest has not started)")
        f = PROBLEMS / p["id"] / "statement.md"
        return p, f.read_text(encoding="utf-8") if f.exists() else "(no statement)"

    def can_see(store: Store, sid: str, u: dict) -> dict:
        r = store.db.execute("SELECT contest_id, user_id FROM contest_submissions WHERE submission_id=?", (sid,)).fetchone()
        if r is None or (r["user_id"] != u["id"] and u["role"] != "admin"):
            raise HTTPException(404, "no such submission")
        return dict(r)

    def submission_detail(store: Store, sid: str, u: dict) -> dict:
        r = can_see(store, sid, u)
        s = next(x for x in cs.submissions(store, r["contest_id"]) if x["submission_id"] == sid)
        src = store.submission(sid)
        s["contest"] = r["contest_id"]
        s["compile_log"] = cs.compile_log(store, sid, u["id"]) if s["result"] == "CE" else None
        text = store.source_text(src.source_sha1) if src else None
        if text is None and src and Path(src.source_path).exists():
            text = Path(src.source_path).read_text(errors="replace")
        s["source"] = text or ""
        return s

    def login_or_throttle(store: Store, request: Request, username: str, password: str) -> tuple[dict, str]:
        ip = request.client.host if request.client else "?"
        keys = [f"u:{username.lower()}", f"ip:{ip}"]
        wait = app.state.throttle.retry_after(keys)
        if wait > 0:
            raise cs.ContestError("rate_limited", f"too many failed logins, wait {wait:.0f} s", retry_after=wait)
        u = cs.authenticate(store, username, password)
        if u is None:
            app.state.throttle.failed(keys)
            raise HTTPException(401, "wrong username or password")
        app.state.throttle.succeeded(keys[0])
        return u, create_session(store, u["id"])

    def set_cookie(resp, token: str):
        resp.set_cookie(COOKIE, token, max_age=int(SESSION_TTL_S), httponly=True, samesite="lax", secure=secure)

    # ==== JSON API ====================================================================================
    @app.post("/api/login", tags=["auth"])
    def api_login(body: LoginIn, request: Request, store: Store = Depends(get_store)):
        u, token = login_or_throttle(store, request, body.username, body.password)
        resp = JSONResponse({"token": token, "user": u})
        set_cookie(resp, token)
        return resp

    @app.post("/api/logout", tags=["auth"])
    def api_logout(request: Request, store: Store = Depends(get_store), u: dict = Depends(need_user)):
        delete_session(store, token_of(request)[0])
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(COOKIE)
        return resp

    @app.get("/api/me", tags=["auth"])
    def api_me(u: dict = Depends(need_user)):
        return u

    @app.get("/api/contests", tags=["contest"])
    def api_contests(store: Store = Depends(get_store)):
        now = time.time()
        return [{"id": c.id, "title": c.title, "start_at": c.start_at, "end_at": c.end_at, "phase": c.phase(now)}
                for c in (cs.contest(store, r["id"]) for r in store.db.execute("SELECT id FROM contests ORDER BY start_at"))]

    @app.get("/api/contests/{cid}", tags=["contest"])
    def api_contest(cid: str, store: Store = Depends(get_store), u: dict | None = Depends(current_user)):
        return contest_info(store, cid, u)

    @app.get("/api/contests/{cid}/problems/{label}", tags=["contest"])
    def api_statement(cid: str, label: str, store: Store = Depends(get_store), u: dict | None = Depends(current_user)):
        p, text = statement(store, cid, label, u)
        return {**p, "statement": text}

    @app.post("/api/contests/{cid}/register", tags=["contest"])
    def api_register(cid: str, store: Store = Depends(get_store), u: dict = Depends(need_user)):
        if not cs.contest(store, cid).open_registration and u["role"] != "admin":
            raise cs.ContestError("forbidden", "registration is closed; ask the organisers")
        cs.register(store, cid, u["id"])
        return {"ok": True}

    @app.post("/api/contests/{cid}/submissions", status_code=201, tags=["submission"])
    def api_submit(cid: str, body: SubmitIn, store: Store = Depends(get_store), u: dict = Depends(need_user)):
        return cs.submit(store, cid, u["id"], body.label, body.language, body.source)

    @app.get("/api/contests/{cid}/submissions", tags=["submission"])
    def api_subs(cid: str, user: str | None = None, store: Store = Depends(get_store), u: dict = Depends(need_user)):
        """Own submissions; admins see everyone's (or ?user=name)."""
        if u["role"] == "admin":
            return cs.submissions(store, cid, cs.user(store, user)["id"] if user else None)
        return cs.submissions(store, cid, u["id"])

    @app.get("/api/submissions/{sid}", tags=["submission"])
    def api_sub(sid: str, store: Store = Depends(get_store), u: dict = Depends(need_user)):
        return submission_detail(store, sid, u)

    @app.get("/api/contests/{cid}/scoreboard", tags=["scoreboard"])
    def api_scoreboard(cid: str, full: bool = False, store: Store = Depends(get_store),
                       u: dict | None = Depends(current_user)):
        """Public (frozen) view; `full=true` shows hidden results to admins."""
        return Response(app.state.cache.get_bytes(store, cid, admin_view=full and bool(u and u["role"] == "admin")),
                        media_type="application/json")

    @app.get("/api/contests/{cid}/scoreboard/stream", tags=["scoreboard"])
    async def api_stream(cid: str, request: Request):
        """Server-sent events: one `update` event whenever the scoreboard may have changed."""
        def ver():
            s = Store(app.state.db_path, init=False)
            try:
                return app.state.cache.version(s, cid)
            finally:
                s.db.close()
        await run_in_threadpool(ver)                    # 404 before the stream starts if the contest is unknown

        async def events():
            last, beat = None, time.monotonic()
            while not await request.is_disconnected():
                v = await run_in_threadpool(ver)
                if v != last:
                    last = v
                    yield f"event: update\ndata: {v[1] or 0}\n\n"
                elif time.monotonic() - beat > 15:
                    beat = time.monotonic()
                    yield ": keep-alive\n\n"
                await asyncio.sleep(2)
        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/api/contests/{cid}/rejudge", tags=["admin"])
    def api_rejudge(cid: str, body: RejudgeIn, store: Store = Depends(get_store), u: dict = Depends(need_admin)):
        return {"queued": cs.rejudge(store, cid, body.label, body.submission_ids, body.only_errors)}

    @app.post("/api/contests/{cid}/finalize", tags=["admin"])
    def api_finalize(cid: str, store: Store = Depends(get_store), u: dict = Depends(need_admin)):
        cs.finalize(store, cid)
        return {"ok": True}

    @app.get("/api/queue", tags=["admin"])
    def api_queue(store: Store = Depends(get_store), u: dict = Depends(need_admin)):
        return queue_stats(store, app.state.cache)

    @app.get("/healthz", include_in_schema=False)
    def healthz(store: Store = Depends(get_store)):
        store.db.execute("SELECT 1").fetchone()
        return {"ok": True}

    # ==== pages =======================================================================================
    def page(request, name, u, status_code=200, **ctx):
        return templates.TemplateResponse(request, name, {"user": u, **ctx}, status_code=status_code)

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def home(request: Request, store: Store = Depends(get_store), u: dict | None = Depends(current_user)):
        return page(request, "home.html", u, contests=api_contests(store))

    @app.get("/login", response_class=HTMLResponse, include_in_schema=False)
    def login_page(request: Request, u: dict | None = Depends(current_user)):
        return page(request, "login.html", u, error=None)

    @app.post("/login", include_in_schema=False)
    def login_post(request: Request, username: str = Form(max_length=64), password: str = Form(max_length=256),
                   store: Store = Depends(get_store)):
        try:
            _, token = login_or_throttle(store, request, username, password)
        except HTTPException as e:
            return page(request, "login.html", None, status_code=e.status_code, error=e.detail)
        resp = RedirectResponse("/", status_code=303)
        set_cookie(resp, token)
        return resp

    @app.post("/logout", include_in_schema=False)
    def logout_post(request: Request, store: Store = Depends(get_store), u: dict | None = Depends(current_user)):
        delete_session(store, token_of(request)[0])
        resp = RedirectResponse("/", status_code=303)
        resp.delete_cookie(COOKIE)
        return resp

    @app.get("/c/{cid}", response_class=HTMLResponse, include_in_schema=False)
    def contest_page(cid: str, request: Request, store: Store = Depends(get_store),
                     u: dict | None = Depends(current_user), error: str | None = None, ok: str | None = None):
        return page(request, "contest.html", u, c=contest_info(store, cid, u), error=error, ok=ok)

    @app.post("/c/{cid}/submit", include_in_schema=False)
    async def submit_post(cid: str, request: Request, label: str = Form(max_length=8),
                          language: str = Form(max_length=16), source: str = Form(""), file: UploadFile | None = None,
                          u: dict = Depends(need_user)):
        if file is not None and file.filename:
            source = (await file.read(MAX_BODY)).decode("utf-8", errors="replace")

        def do():
            s = Store(app.state.db_path, init=False)
            try:
                return cs.submit(s, cid, u["id"], label, language, source)
            finally:
                s.db.close()
        try:
            await run_in_threadpool(do)
        except cs.ContestError as e:
            s = Store(app.state.db_path, init=False)
            try:
                info = contest_info(s, cid, u)
            finally:
                s.db.close()
            return page(request, "contest.html", u, status_code=STATUS.get(e.code, 422), c=info, error=str(e), ok=None)
        return RedirectResponse(f"/c/{cid}/submissions", status_code=303)

    @app.get("/c/{cid}/p/{label}", response_class=HTMLResponse, include_in_schema=False)
    def problem_page(cid: str, label: str, request: Request, store: Store = Depends(get_store),
                     u: dict | None = Depends(current_user)):
        p, text = statement(store, cid, label, u)
        return page(request, "problem.html", u, c=contest_info(store, cid, u), p=p, text=text)

    @app.get("/c/{cid}/submissions", response_class=HTMLResponse, include_in_schema=False)
    def subs_page(cid: str, request: Request, store: Store = Depends(get_store), u: dict = Depends(need_user)):
        subs = cs.submissions(store, cid, None if u["role"] == "admin" else u["id"])
        return page(request, "submissions.html", u, c=contest_info(store, cid, u), subs=subs[::-1],
                    pending=any(s["result"] == "PENDING" for s in subs))

    @app.get("/s/{sid}", response_class=HTMLResponse, include_in_schema=False)
    def sub_page(sid: str, request: Request, store: Store = Depends(get_store), u: dict = Depends(need_user)):
        return page(request, "submission.html", u, s=submission_detail(store, sid, u))

    @app.get("/c/{cid}/scoreboard", response_class=HTMLResponse, include_in_schema=False)
    def board_page(cid: str, request: Request, full: bool = False, store: Store = Depends(get_store),
                   u: dict | None = Depends(current_user)):
        admin = full and bool(u and u["role"] == "admin")
        return page(request, "scoreboard.html", u, c=contest_info(store, cid, u),
                    b=app.state.cache.get(store, cid, admin_view=admin), full=admin)

    @app.get("/c/{cid}/scoreboard/table", response_class=HTMLResponse, include_in_schema=False)
    def board_fragment(cid: str, request: Request, full: bool = False, store: Store = Depends(get_store),
                       u: dict | None = Depends(current_user)):
        admin = full and bool(u and u["role"] == "admin")
        return page(request, "_board.html", u, b=app.state.cache.get(store, cid, admin_view=admin))

    @app.get("/c/{cid}/admin", response_class=HTMLResponse, include_in_schema=False)
    def admin_page(cid: str, request: Request, store: Store = Depends(get_store), u: dict = Depends(need_admin),
                   msg: str | None = None):
        return page(request, "admin.html", u, c=contest_info(store, cid, u), subs=cs.submissions(store, cid)[::-1],
                    q=queue_stats(store, app.state.cache), msg=msg)

    @app.post("/c/{cid}/admin/rejudge", include_in_schema=False)
    def admin_rejudge(cid: str, label: str = Form(""), submission_id: str = Form(""), only_errors: str = Form(""),
                      store: Store = Depends(get_store), u: dict = Depends(need_admin)):
        n = cs.rejudge(store, cid, label or None, [submission_id] if submission_id else None, bool(only_errors))
        return RedirectResponse(f"/c/{cid}/admin?msg={n}+submission(s)+queued+for+rejudging", status_code=303)

    @app.post("/c/{cid}/admin/finalize", include_in_schema=False)
    def admin_finalize(cid: str, store: Store = Depends(get_store), u: dict = Depends(need_admin)):
        cs.finalize(store, cid)
        return RedirectResponse(f"/c/{cid}/admin?msg=results+revealed", status_code=303)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, e: HTTPException):
        if request.url.path.startswith("/api/"):
            return JSONResponse({"error": "http", "message": e.detail}, status_code=e.status_code)
        if e.status_code == 401:
            return RedirectResponse("/login", status_code=303)
        return templates.TemplateResponse(request, "error.html", {"user": None, "code": e.status_code,
                                                                  "message": e.detail}, status_code=e.status_code)

    return app


def app_from_env() -> FastAPI:
    """For `uvicorn --factory` with several processes: settings come from the environment (OJ_DB, OJ_HOME,
    OJ_COOKIE_SECURE)."""
    return create_app(os.environ.get("OJ_DB") or DB_PATH)


def queue_stats(store: Store, cache: ScoreboardCache | None = None) -> dict:
    """What an operator watches during a contest: backlog, judge latency, workers, errors."""
    now = time.time()
    q = {r["status"]: r["n"] for r in store.db.execute("SELECT status, COUNT(*) n FROM jobs GROUP BY status")}
    oldest = store.db.execute("SELECT MIN(created_at) FROM jobs WHERE status='queued'").fetchone()[0]
    lat = [r[0] for r in store.db.execute("SELECT finished_at - created_at FROM jobs WHERE status='done' "
                                          "AND finished_at > ? ORDER BY finished_at", (now - 600,))]
    workers = [dict(r) for r in store.db.execute(
        "SELECT worker_id, COUNT(*) jobs, MAX(finished_at) last_finished FROM jobs WHERE finished_at > ? "
        "AND worker_id IS NOT NULL GROUP BY worker_id ORDER BY worker_id", (now - 600,))]
    lat.sort()
    pct = lambda f: round(lat[min(len(lat) - 1, int(f * len(lat)))], 2) if lat else None
    return {"queued": q.get("queued", 0), "running": q.get("running", 0), "done": q.get("done", 0),
            "error": q.get("error", 0), "oldest_queued_s": round(now - oldest, 1) if oldest else 0,
            "latency_10min_s": {"p50": pct(.5), "p95": pct(.95), "n": len(lat)}, "workers_10min": workers,
            "scoreboard_computations": cache.computed if cache else None}
