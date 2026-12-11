"""Integration tests against the real isolate (skipped where it is not installed or usable).
Boxes 150/151 (run) and 250/251 (compile) are used so a running worker on box 1 is not disturbed."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from dataclasses import replace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from oj.core.models import Limits, RunSpec  # noqa: E402
from oj.lang.registry import compile_source, fill_run_cmd, load_languages  # noqa: E402
from oj.verdict.base import hard_outcome  # noqa: E402
from test_core import ctx, run  # noqa: E402

RUN_BOX, COMPILE_BOX = 150, 250


def isolate_ok() -> bool:
    if not shutil.which("isolate"):
        return False
    r = subprocess.run(["isolate", "--cg", "-b", str(RUN_BOX), "--init"], capture_output=True)
    subprocess.run(["isolate", "--cg", "-b", str(RUN_BOX), "--cleanup"], capture_output=True)
    return r.returncode == 0


@unittest.skipUnless(isolate_ok(), "isolate not usable here")
class Sandbox(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from oj.sandbox.isolate import IsolateBackend
        cls.langs = load_languages()
        cls.be = IsolateBackend(RUN_BOX)
        cls.tmp = tempfile.mkdtemp(prefix="oj-it-")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def build(self, lang, code, **lang_over):
        src = os.path.join(self.tmp, f"{uuid.uuid4().hex}.{lang}")
        with open(src, "w") as f:
            f.write(code)
        L = replace(self.langs[lang], **lang_over)
        return compile_source(L, src, os.path.join(self.tmp, uuid.uuid4().hex), COMPILE_BOX)

    def exec(self, b, stdin=None, fsize_kb=65536, time_s=5.0, perf=False, heap_mb=768):
        sp = None
        if stdin is not None:
            sp = os.path.join(self.tmp, uuid.uuid4().hex)
            with open(sp, "w") as f:
                f.write(stdin)
        spec = RunSpec("s", "t", 0, fill_run_cmd(b.cmd, heap_mb), b.files, sp,
                       Limits(time_s, 2 * time_s + 2, 1048576 * 2, 64, fsize_kb),
                       "test", "isolate")
        return self.be.run(spec, perf)

    # --- compile in the box ------------------------------------------------------------------
    def test_cpp_java_py_compile_and_run(self):
        progs = {"cpp": "#include <bits/stdc++.h>\nint main(){long a,b;std::cin>>a>>b;std::cout<<a+b<<'\\n';}\n",
                 "java": "import java.util.*;public class Sol{public static void main(String[] x){Scanner s=new Scanner(System.in);"
                         "System.out.println(s.nextLong()+s.nextLong());}}\n",
                 "py": "a,b=map(int,input().split());print(a+b)\n"}
        for lang, code in progs.items():
            with self.subTest(lang=lang):
                b = self.build(lang, code)
                self.assertTrue(b.ok, b.log)
                r = self.exec(b, "2 40\n")
                self.assertEqual((r.sandbox_status, r.stdout.strip()), (None, b"42"), r.stderr_head)

    def test_jvm_peak_follows_heap_and_out_of_heap_is_mle(self):
        """languages.yaml: a JVM's cgroup peak follows the heap it is given, not the program's live data; a program
        that runs out of its heap is MLE, not RE (the contest profile sizes the heap from the memory limit)."""
        garbage = ("public class Main{public static void main(String[] a){Object[] ring=new Object[1000];"
                   "for(int i=0;i<1000;i++)ring[i]=new int[64];long s=0;"
                   "for(int i=0;i<20_000_000;i++){int[] x=new int[64];x[i&63]=i;ring[i%1000]=x;"
                   "s+=((int[])ring[(i*7)%1000])[i&63];}System.out.println(s);}}\n")     # ~0.3 MB live
        b = self.build("java", garbage)
        big, small = (self.exec(b, heap_mb=h) for h in (768, 192))
        self.assertEqual((big.exit_code, small.exit_code), (0, 0), (big.stderr_head, small.stderr_head))
        self.assertLess(small.mem_peak_kb, 0.6 * big.mem_peak_kb, (small.mem_peak_kb, big.mem_peak_kb))
        hog = ("public class Main{public static void main(String[] a){java.util.List<int[]> l=new java.util.ArrayList<>();"
               "for(int i=0;i<200;i++)l.add(new int[1<<18]);System.out.println(l.size());}}\n")   # 200 MB live
        r = self.exec(self.build("java", hog), heap_mb=64)
        self.assertIn("java.lang.OutOfMemoryError", r.stderr_head)
        self.assertEqual(hard_outcome(run(signal=r.signal, sandbox_status=r.sandbox_status, exit_code=r.exit_code,
                                          mem_peak_kb=r.mem_peak_kb, extra={"stderr_head": r.stderr_head}), ctx()), "MLE")

    def test_include_of_host_file_fails(self):
        b = self.build("cpp", '#include "/etc/passwd"\nint main(){}\n')
        self.assertFalse(b.ok)
        self.assertIn("No such file", b.log)

    def test_compile_bomb_is_killed(self):
        t0 = time.time()
        b = self.build("cpp", '#include "/dev/zero"\nint main(){}\n', compile_mem_kb=262144)
        self.assertFalse(b.ok)
        self.assertIn("memory limit", b.log)
        self.assertLess(time.time() - t0, 20)

    def test_compile_error_log_is_returned(self):
        b = self.build("cpp", "int main(){ return x; }\n")
        self.assertFalse(b.ok)
        self.assertFalse(b.timed_out)
        self.assertIn("was not declared", b.log)

    def test_compile_timeout_is_flagged(self):
        src = os.path.join(self.tmp, f"{uuid.uuid4().hex}.cpp")
        with open(src, "w") as f:
            f.write("#include <bits/stdc++.h>\nint main(){}\n")       # ~0.6 s of CPU to compile
        b = compile_source(self.langs["cpp"], src, os.path.join(self.tmp, uuid.uuid4().hex), COMPILE_BOX, timeout=0.1)
        self.assertEqual((b.ok, b.timed_out), (False, True))
        self.assertIn("timed out", b.log)

    # --- run ---------------------------------------------------------------------------------
    def test_worker_environment_does_not_leak(self):
        os.environ["OJ_TEST_SECRET"] = "hunter2"
        try:
            b = self.build("py", "import os\nprint(sorted(os.environ))\nprint(os.environ.get('OJ_TEST_SECRET'))\n")
            r = self.exec(b)
            self.assertNotIn(b"hunter2", r.stdout)
            self.assertIn(b"PATH", r.stdout)
        finally:
            del os.environ["OJ_TEST_SECRET"]

    def test_output_limit_cpp_signal(self):
        b = self.build("cpp", "#include <cstdio>\nint main(){static char s[4096];for(;;)fwrite(s,1,4096,stdout);}\n")
        r = self.exec(b, fsize_kb=1024)
        self.assertEqual(hard_outcome(run(signal=r.signal, sandbox_status=r.sandbox_status, exit_code=r.exit_code,
                                          extra=r.extra), ctx()), "OLE")
        self.assertLessEqual(len(r.stdout), 1024 * 1024)

    def test_output_limit_python_efbig(self):
        b = self.build("py", "while True: print('x' * 1000)\n")
        r = self.exec(b, fsize_kb=1024)
        self.assertTrue(r.extra.get("output_limit"))
        self.assertEqual(hard_outcome(run(signal=r.signal, sandbox_status=r.sandbox_status, exit_code=r.exit_code,
                                          extra=r.extra), ctx()), "OLE")

    def test_no_network(self):
        b = self.build("py", "import socket\ntry:\n socket.create_connection(('1.1.1.1',53),timeout=2);print('NET')\n"
                             "except OSError as e:\n print('nonet')\n")
        self.assertEqual(self.exec(b).stdout.strip(), b"nonet")

    def test_perf_counters_without_full_env(self):
        if not shutil.which("perf"):
            self.skipTest("perf not installed")
        b = self.build("cpp", "int main(){volatile long s=0;for(long i=0;i<100000000;i++)s+=i;}\n")
        r = self.exec(b, perf=True)
        self.assertIsNone(r.sandbox_status, r.stderr_head)
        self.assertGreater(r.extra.get("cycles") or 0, 1e7)

    def test_box_lock_refuses_second_worker(self):
        from oj.sandbox.isolate import BoxLock
        with self.assertRaises(RuntimeError):
            BoxLock(RUN_BOX)            # held by this process's backend; a second holder must be refused


@unittest.skipUnless(isolate_ok(), "isolate not usable here")
class ContestJudge(unittest.TestCase):
    """End to end through the worker with the contest profile on problem p1 (sieve; t1 then t2)."""

    def setUp(self):
        from oj.store.db import Store
        self.dir = tempfile.mkdtemp(prefix="oj-it-db-")
        self.store = Store(os.path.join(self.dir, "t.sqlite"))
        self.ov = {"box": RUN_BOX + 1, "cpu": None, "compile_box": COMPILE_BOX + 1}
        self.created = []

    def tearDown(self):
        from oj.config import DATA
        self.store.db.close()
        shutil.rmtree(self.dir, ignore_errors=True)
        for sid in self.created:
            shutil.rmtree(DATA / "builds" / sid, ignore_errors=True)

    def judge(self, code, lang="cpp"):
        from oj.worker.worker import judge_submission, new_submission
        src = os.path.join(self.dir, f"s.{lang}")
        with open(src, "w") as f:
            f.write(code)
        sub = new_submission(self.store, "p1", lang, src, sid=f"it-{uuid.uuid4().hex[:8]}")
        self.created.append(sub.id)
        return judge_submission(self.store, sub.id, "contest", "cpu_fixed", {}, log=lambda *a: None, overrides=self.ov)

    def test_wrong_answer_stops_at_first_test(self):
        r = self.judge("#include <cstdio>\nint main(){puts(\"0 0\");}\n")
        self.assertEqual(r["verdict"], "WA")
        self.assertEqual([t["verdict"] for t in r["tests"]], ["WA", "SKIPPED"])

    def test_tle_costs_about_tl(self):
        t0 = time.time()
        r = self.judge("int main(){volatile long s=0;for(;;)s++;}\n")
        self.assertEqual([t["verdict"] for t in r["tests"]], ["TLE", "SKIPPED"])
        self.assertLess(time.time() - t0, 8)        # TL 1 s: killed at ~1.3 s, plus compile

    def test_compile_error(self):
        r = self.judge("int main(){ syntax error }\n")
        self.assertEqual(r["verdict"], "CE")
        self.assertFalse(r["compile_timeout"])
        self.assertIn("error", r["compile_log"])

    def test_compile_timeout_is_compiled_again(self):
        from functools import partial
        from oj.worker import worker as W
        real = W.compile_source
        W.compile_source = partial(real, timeout=0.1)       # a node too slow for this compile
        try:
            r = self.judge("#include <bits/stdc++.h>\nint main(){}\n")
        finally:
            W.compile_source = real
        self.assertEqual((r["verdict"], r["compile_timeout"]), ("CE", True))
        self.assertEqual(W.borderline_tests(r, None, "screen"), ["compile timeout"])
        # the reference compiles again instead of reusing the failed build: the program compiles, prints nothing
        r = W.judge_submission(self.store, self.created[-1], "contest", "cpu_fixed", {}, log=lambda *a: None,
                               overrides=self.ov)
        self.assertEqual(r["verdict"], "WA")


if __name__ == "__main__":
    unittest.main()
