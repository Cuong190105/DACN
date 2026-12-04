"""Database for a test: a SQLite file, or with OJ_TEST_PG=postgresql://user:pw@host:port/db a fresh PostgreSQL
database per test (created from that admin URL, dropped at cleanup). Runs the same tests on both backends:
   OJ_TEST_PG=postgresql://oj:ojtest@127.0.0.1:55432/oj .venv/bin/python -m unittest discover -s tests"""
import os
import uuid

PG = os.environ.get("OJ_TEST_PG")


def db_for(test, dirname: str, name: str = "t.sqlite") -> str:
    if not PG:
        return os.path.join(dirname, name)
    import psycopg
    from oj.store import pg
    db = f"ojt_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(PG, autocommit=True) as c:
        c.execute(f"CREATE DATABASE {db}")
    url = PG.rsplit("/", 1)[0] + "/" + db

    def drop():
        pg.close_pool(url)
        with psycopg.connect(PG, autocommit=True) as c:
            c.execute(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
    test.addCleanup(drop)
    return url
