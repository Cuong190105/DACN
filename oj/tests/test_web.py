"""Web tier: API, pages, sessions, CSRF, throttling, cache. Needs the venv (fastapi, httpx); skipped otherwise.
   .venv/bin/python -m unittest discover -s tests"""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

try:
    from fastapi.testclient import TestClient
    HAVE = True
except ImportError:
    HAVE = False

from oj.contest import service as cs  # noqa: E402
from oj.core.problems import load_problems  # noqa: E402
from oj.store.db import Store
from dbtest import db_for  # noqa: E402

CPP = "#include <cstdio>\nint main(){puts(\"0 0\");}\n"


@unittest.skipUnless(HAVE, "fastapi/httpx not installed (use the venv)")
class Web(unittest.TestCase):
    def setUp(self):
        from oj.web.app import create_app
        self.dir = tempfile.TemporaryDirectory()
        db = db_for(self, self.dir.name)
        s = Store(db)
        for p in load_problems().values():
            s.upsert_problem(p)
        self._data, cs.DATA = cs.DATA, Path(self.dir.name)
        self.admin = cs.create_user(s, "admin", "adminpass", "admin")
        self.an = cs.create_user(s, "an", "password1", display_name="<script>alert(1)</script>")
        self.binh = cs.create_user(s, "binh", "password2")
        now = time.time()
        cs.create_contest(s, "live", "Live", now - 60, 3600, {"A": "p1", "B": "p2"}, submit_interval_s=30)
        cs.create_contest(s, "later", "Later", now + 3600, 3600, {"A": "p1"})
        for u in (self.an, self.binh):
            cs.register(s, "live", u)
        cs.register(s, "later", self.an)
        s.close()
        self.db = db
        self.app = create_app(db)
        self.app.state.cache.ttl = 0                     # see every change immediately in tests
        self.c = TestClient(self.app)

    def tearDown(self):
        cs.DATA = self._data
        self.dir.cleanup()

    def login(self, name, pw):
        r = self.c.post("/api/login", json={"username": name, "password": pw})
        self.assertEqual(r.status_code, 200, r.text)
        return {"Authorization": f"Bearer {r.json()['token']}"}

    # ---- auth ------------------------------------------------------------------------------------
    def test_login_and_throttle(self):
        self.assertEqual(self.c.get("/api/me").status_code, 401)
        h = self.login("an", "password1")
        self.assertEqual(self.c.get("/api/me", headers=h).json()["username"], "an")
        for _ in range(5):
            self.assertEqual(self.c.post("/api/login", json={"username": "binh", "password": "x"}).status_code, 401)
        r = self.c.post("/api/login", json={"username": "binh", "password": "password2"})
        self.assertEqual(r.status_code, 429)                  # even the right password, until the window passes
        self.assertIn("Retry-After", r.headers)
        self.c.post("/api/logout", headers=h)
        self.assertEqual(self.c.get("/api/me", headers=h).status_code, 401)

    def test_session_token_not_stored_in_clear(self):
        h = self.login("an", "password1")
        token = h["Authorization"].split()[1]
        s = Store(self.db, init=False)
        self.assertIsNone(s.db.execute("SELECT 1 FROM sessions WHERE token_hash=?", (token,)).fetchone())
        s.db.close()

    # ---- contest rules through the API ---------------------------------------------------------------
    def test_problems_hidden_before_start(self):
        h = self.login("an", "password1")
        self.assertEqual(self.c.get("/api/contests/later", headers=h).json()["problems"], [])
        self.assertEqual(self.c.get("/api/contests/later/problems/A", headers=h).status_code, 404)
        ha = self.login("admin", "adminpass")
        self.assertEqual(len(self.c.get("/api/contests/later", headers=ha).json()["problems"]), 1)
        st = self.c.get("/api/contests/live/problems/A", headers=h).json()
        self.assertIn("số nguyên tố", st["statement"])

    def test_time_limit_per_language(self):
        """The contest shows the limit each language is judged with (contest profile: problem TL x tl_mult)."""
        from oj.lang.registry import load_languages
        java = load_languages()["java"]
        h = self.login("an", "password1")
        p = self.c.get("/api/contests/live", headers=h).json()["problems"][0]
        self.assertEqual(p["lang_tl_ms"]["java"], round(p["tl_ms"] * java.tl_mult))
        self.assertEqual(p["lang_tl_ms"]["cpp"], p["tl_ms"])
        self.assertIn(f"Java {p['lang_tl_ms']['java']} ms", p["tl_text"])
        self.c.post("/login", data={"username": "an", "password": "password1"})
        self.assertIn(p["tl_text"], self.c.get("/c/live/p/A").text)
        self.assertIn(p["tl_text"], self.c.get("/c/live").text)

    def test_submit_rate_limit_and_errors(self):
        h = self.login("an", "password1")
        r = self.c.post("/api/contests/live/submissions", headers=h, json={"label": "A", "language": "cpp", "source": CPP})
        self.assertEqual(r.status_code, 201, r.text)
        r = self.c.post("/api/contests/live/submissions", headers=h, json={"label": "A", "language": "cpp", "source": CPP})
        self.assertEqual((r.status_code, r.json()["error"]), (429, "rate_limited"))
        self.assertIn("Retry-After", r.headers)
        hb = self.login("binh", "password2")
        r = self.c.post("/api/contests/later/submissions", headers=hb, json={"label": "A", "language": "cpp", "source": CPP})
        self.assertEqual(r.json()["error"], "not_started")
        r = self.c.post("/api/contests/live/submissions", headers=hb, json={"label": "Z", "language": "cpp", "source": CPP})
        self.assertEqual(r.status_code, 404)
        self.c.cookies.clear()          # (login set a cookie too; with it, this would be refused as cross-site: 403)
        self.assertEqual(self.c.post("/api/contests/live/submissions", json={"label": "A", "language": "cpp",
                                                                            "source": CPP}).status_code, 401)

    def test_users_see_only_their_submissions(self):
        h, hb, ha = self.login("an", "password1"), self.login("binh", "password2"), self.login("admin", "adminpass")
        sid = self.c.post("/api/contests/live/submissions", headers=h,
                          json={"label": "A", "language": "cpp", "source": CPP}).json()["submission_id"]
        self.assertEqual(len(self.c.get("/api/contests/live/submissions", headers=h).json()), 1)
        self.assertEqual(self.c.get("/api/contests/live/submissions", headers=hb).json(), [])
        self.assertEqual(self.c.get(f"/api/submissions/{sid}", headers=hb).status_code, 404)
        self.assertEqual(self.c.get(f"/api/submissions/{sid}", headers=h).json()["source"], CPP)
        self.assertEqual(len(self.c.get("/api/contests/live/submissions", headers=ha).json()), 1)
        self.assertEqual(self.c.post("/api/contests/live/rejudge", headers=h, json={}).status_code, 403)
        self.assertEqual(self.c.post("/api/contests/live/rejudge", headers=ha, json={}).json()["queued"], 1)

    def test_scoreboard_cache_recomputes_only_on_change(self):
        h = self.login("an", "password1")
        c0 = self.app.state.cache.computed
        b = self.c.get("/api/contests/live/scoreboard").json()
        self.c.get("/api/contests/live/scoreboard")
        self.assertEqual(self.app.state.cache.computed, c0 + 1)
        self.assertEqual([r["solved"] for r in b["rows"]], [0, 0])
        sid = self.c.post("/api/contests/live/submissions", headers=h,
                          json={"label": "A", "language": "cpp", "source": CPP}).json()["submission_id"]
        self.assertEqual(self.c.get("/api/contests/live/scoreboard").json()["rows"][0]["cells"]["A"]["pending"]
                         + self.c.get("/api/contests/live/scoreboard").json()["rows"][1]["cells"]["A"]["pending"], 1)
        s = Store(self.db, init=False)
        j = s.db.execute("SELECT id FROM jobs WHERE submission_id=?", (sid,)).fetchone()[0]
        s.start_job(j)
        s.finish_job(j, verdict="AC")
        s.db.close()
        b = self.c.get("/api/contests/live/scoreboard").json()
        self.assertEqual(self.app.state.cache.computed, c0 + 3)       # one for the pending state, one for AC
        self.assertEqual(b["rows"][0]["solved"], 1)

    # ---- browser flow, CSRF, headers, escaping -------------------------------------------------------
    def test_browser_login_submit_and_csrf(self):
        r = self.c.get("/c/live/submissions", follow_redirects=False)
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/login"))
        r = self.c.post("/login", data={"username": "an", "password": "password1"}, follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertIn("httponly", r.headers["set-cookie"].lower())
        self.assertIn("samesite=lax", r.headers["set-cookie"].lower())
        form = {"label": "A", "language": "cpp", "source": CPP}
        r = self.c.post("/c/live/submit", data=form, follow_redirects=False)          # cookie, no Origin
        self.assertEqual(r.status_code, 403)
        r = self.c.post("/c/live/submit", data=form, headers={"Origin": "https://evil.example"}, follow_redirects=False)
        self.assertEqual(r.status_code, 403)
        r = self.c.post("/c/live/submit", data=form, headers={"Origin": "http://testserver"}, follow_redirects=False)
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/c/live/submissions"))
        page = self.c.get("/c/live/submissions").text
        self.assertIn("PENDING", page)
        r = self.c.post("/c/live/submit", files={"file": ("a.cpp", CPP)}, data={"label": "A", "language": "cpp"},
                        headers={"Origin": "http://testserver"})
        self.assertEqual(r.status_code, 429)                                          # rate limit shown on the page
        self.assertIn("wait", r.text)

    def test_security_headers_and_escaping(self):
        r = self.c.get("/c/live/scoreboard")
        self.assertIn("default-src 'self'", r.headers["content-security-policy"])
        self.assertEqual(r.headers["x-content-type-options"], "nosniff")
        self.assertNotIn("<script>alert(1)</script>", r.text)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", r.text)

    def test_large_request_refused(self):
        r = self.c.post("/api/login", content=b"x" * (600 * 1024), headers={"Content-Type": "application/json"})
        self.assertEqual(r.status_code, 413)

    def test_pages_render(self):
        self.c.post("/login", data={"username": "admin", "password": "adminpass"})
        for url in ("/", "/c/live", "/c/live/p/A", "/c/live/scoreboard", "/c/live/scoreboard?full=true",
                    "/c/live/scoreboard/table", "/c/live/admin", "/docs"):
            self.assertEqual(self.c.get(url).status_code, 200, url)
        self.assertEqual(self.c.get("/c/nope").status_code, 404)
        self.assertEqual(self.c.get("/api/queue").json()["queued"], 0)


if __name__ == "__main__":
    unittest.main()
