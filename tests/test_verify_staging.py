"""Tests for verify_staging.py, run against a throwaway fake project.

    python3 tests/test_verify_staging.py

The fake project has a SQLite database, a setup hook that emits a secret, an
HTTP service, and checks that pass, fail, or leak the secret, so every runner
guarantee (G-1 .. G-7 in docs/acceptance.md) is exercised end to end.
"""
import atexit
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/verify-staging/scripts"))
import verify_staging as vs  # noqa: E402

SECRET = "sk-test-0123456789abcdef"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakeProject:
    def __init__(self, checks: str = "", extra: str = "") -> None:
        self.tmp = Path(tempfile.mkdtemp())
        atexit.register(shutil.rmtree, self.tmp, True)
        self.repo = self.tmp / "repo"
        self.scratch = self.tmp / "scratch"
        self.runs = self.tmp / "runs"
        self.scratch.mkdir()
        self.repo.mkdir()
        live = self.tmp / "live.db"
        db = sqlite3.connect(live)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE t(x)")
        db.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(5)])
        db.commit()
        db.close()
        self.port = free_port()
        files = {
            "unit_ok.py": "print('OK')",
            "setup.py": f"""
                import json, sqlite3, sys
                db = sqlite3.connect(sys.argv[1]); db.execute("INSERT INTO t VALUES (99)"); db.commit()
                print(json.dumps({{"check": {{"code": "S-1", "name": "seeded", "ok": True}}}}))
                print(json.dumps({{"env": {{"STAGING_KEY": "{SECRET}"}}}}))
            """,
            "check_ok.py": """
                import json, os, urllib.request
                port = os.environ["STAGING_PORT_WEB"]
                code = urllib.request.urlopen(f"http://127.0.0.1:{port}/").status
                print(json.dumps({"check": {"code": "C-1", "name": "web answers", "ok": code == 200,
                                             "detail": "key=" + os.environ["STAGING_KEY"]}}))
            """,
            "check_fail.py": "import sys; print('boom'); sys.exit(3)",
            "check_db.py": """
                import json, os, sqlite3
                n = sqlite3.connect(os.environ["STAGING_DB_MAIN"]).execute("select count(*) from t").fetchone()[0]
                print(json.dumps({"check": {"code": "C-2", "name": "copy has live rows + seed", "ok": n == 6, "detail": str(n)}}))
            """,
        }
        for name, body in files.items():
            (self.repo / name).write_text(textwrap.dedent(body).lstrip())
        py = sys.executable
        (self.repo / ".ship-proof").mkdir()
        (self.repo / ".ship-proof/staging.toml").write_text(textwrap.dedent(f"""
            name = "fake"
            python = "{py}"
            unit = ["{{python}} unit_ok.py"]
            setup = "{{python}} setup.py {{db.main}}"
            [[database]]
            name = "main"
            live = "{live}"
            [[service]]
            name = "web"
            cmd = "{{python}} -m http.server {{port.web}} --bind 127.0.0.1"
            port = {self.port}
            health = "http://127.0.0.1:{{port.web}}/"
            [[check]]
            cmd = "{{python}} check_ok.py"
            [[check]]
            cmd = "{{python}} check_db.py"
            {checks}
        """) + extra)
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-qm", "x")

    def git(self, *a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a],
                       cwd=self.repo, check=True, capture_output=True)

    def run(self, *extra) -> int:
        os.environ["SHIP_PROOF_SCRATCH"] = str(self.scratch)
        try:
            return vs.main([str(self.repo), "--runs-dir", str(self.runs), *extra])
        finally:
            del os.environ["SHIP_PROOF_SCRATCH"]

    def report(self) -> dict:
        files = sorted(self.runs.glob("*.json"))
        assert len(files) == 1, files
        return json.loads(files[0].read_text())


class EndToEnd(unittest.TestCase):
    def test_happy_path(self):
        p = FakeProject()
        self.assertEqual(p.run(), 0)
        rep = p.report()
        self.assertTrue(rep["ok"])
        codes = {c["code"] for c in rep["checks"]}
        self.assertTrue({"G-2", "G-3", "G-4", "S-1", "C-1", "C-2"} <= codes, codes)

    def test_missing_scratch_dir_is_created(self):
        p = FakeProject()
        p.scratch = p.scratch / "not" / "yet"
        self.assertEqual(p.run(), 0)
        self.assertTrue(p.scratch.is_dir())

    def test_secret_from_setup_is_redacted(self):  # G-7
        p = FakeProject()
        p.run()
        text = "".join(f.read_text() for f in p.runs.iterdir() if f.is_file())
        self.assertNotIn(SECRET, text)
        self.assertIn("[redacted]", text)

    def test_cleanup_leaves_nothing_and_live_db_untouched(self):  # G-2, G-6
        p = FakeProject()
        p.run()
        self.assertEqual(list(p.scratch.iterdir()), [])
        n = sqlite3.connect(p.tmp / "live.db").execute("select count(*) from t").fetchone()[0]
        self.assertEqual(n, 5)
        with socket.socket() as s:  # service stopped
            self.assertNotEqual(s.connect_ex(("127.0.0.1", p.port)), 0)

    def test_failing_check_fails_run(self):
        p = FakeProject(checks='[[check]]\nname = "bad"\ncmd = "{python} check_fail.py"\n')
        self.assertEqual(p.run(), 1)
        bad = [c for c in p.report()["checks"] if not c["ok"]]
        self.assertEqual([(c["name"], c["detail"]) for c in bad], [("bad", "boom")])

    def test_tagged_check_runs_only_with_tag(self):
        p = FakeProject(checks='[[check]]\nname = "slow"\ntag = "full"\ncmd = "{python} check_fail.py"\n')
        self.assertEqual(p.run(), 0)
        p2 = FakeProject(checks='[[check]]\nname = "slow"\ntag = "full"\ncmd = "{python} check_fail.py"\n')
        self.assertEqual(p2.run("--tag", "full"), 1)

    def test_service_that_dies_is_reported(self):  # G-2
        p = FakeProject()
        toml = p.repo / ".ship-proof/staging.toml"
        toml.write_text(toml.read_text().replace("-m http.server", "-c 'import sys; sys.exit(1)'"))
        p.git("commit", "-qam", "broken")
        self.assertEqual(p.run(), 1)
        self.assertTrue(any(c["name"] == "service web healthy" and not c["ok"]
                            for c in p.report()["checks"]))


class Guards(unittest.TestCase):
    def test_refuses_dirty_tree(self):  # G-1
        p = FakeProject()
        (p.repo / "unit_ok.py").write_text("print('changed')")
        self.assertEqual(p.run(), 2)
        self.assertFalse(p.runs.exists())

    def test_tests_head_not_working_tree(self):  # G-1
        p = FakeProject()
        (p.repo / "unit_ok.py").write_text("import sys; sys.exit(1)")
        self.assertEqual(p.run("--allow-dirty"), 0)  # HEAD's unit_ok.py still passes
        self.assertTrue(p.report()["dirty"])

    def test_refuses_busy_port(self):  # G-2
        p = FakeProject()
        s = socket.socket()
        s.bind(("127.0.0.1", p.port))
        s.listen()
        try:
            self.assertEqual(p.run(), 2)
        finally:
            s.close()

    def test_crash_still_reports_and_cleans(self):  # G-6
        p = FakeProject()
        toml = p.repo / ".ship-proof/staging.toml"
        toml.write_text(toml.read_text().replace(str(p.tmp / "live.db"), "/nonexistent/x.db"))
        p.git("commit", "-qam", "missing db")
        self.assertEqual(p.run(), 1)
        self.assertFalse(p.report()["ok"])
        self.assertEqual(list(p.scratch.iterdir()), [])


class Units(unittest.TestCase):
    def test_parse_hook_output(self):
        checks, env = vs.parse_hook_output(
            'noise\n{"check": {"code": "A", "ok": true}}\n{bad json\n{"env": {"K": 1}}\n')
        self.assertEqual(checks, [{"code": "A", "ok": True}])
        self.assertEqual(env, {"K": "1"})

    def test_profile_validation(self):
        with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False) as f:
            f.write('name = "x"\n[[service]]\nname = "a"\ncmd = "c"\nport = 80\nhealth = "h"\n')
        with self.assertRaises(ValueError):
            vs.load_profile(Path(f.name))

    def test_unknown_keys_are_rejected(self):
        # A top-level key written after a [[table]] header silently becomes part
        # of that table in TOML: `setup` under [[database]] skipped the setup hook.
        for text in ('name = "x"\n[[database]]\nname = "m"\nlive = "a"\nsetup = "s"\n',
                     'name = "x"\nsetpu = "s"\n',
                     'name = "x"\n[[check]]\ncmd = "c"\ntimout = 5\n',
                     'name = "x"\n[browser]\nbase = "b"\n[browser.layout]\nmax_primay = 1\n'):
            with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False) as f:
                f.write(text)
            with self.assertRaises(ValueError, msg=text):
                vs.load_profile(Path(f.name))

    def test_gate_section_is_allowed(self):
        with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False) as f:
            f.write('name = "x"\n[gate]\nmax_commit_lines = 300\n')
        self.assertEqual(vs.load_profile(Path(f.name))["gate"]["max_commit_lines"], 300)

    def test_layout_settings_are_allowed(self):
        with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False) as f:
            f.write('name = "x"\n[browser]\nbase = "b"\n[browser.layout]\nprimary = ".btn"\n')
        self.assertEqual(vs.load_profile(Path(f.name))["browser"]["layout"]["primary"], ".btn")

    def test_copy_db_includes_wal_and_is_private(self):
        tmp = Path(tempfile.mkdtemp())
        src = sqlite3.connect(tmp / "a.db")
        src.execute("PRAGMA journal_mode=WAL")
        src.execute("CREATE TABLE t(x)")
        src.execute("INSERT INTO t VALUES (1)")
        src.commit()
        vs.copy_db(tmp / "a.db", tmp / "b.db")
        self.assertEqual(vs.table_counts(tmp / "b.db"), {"t": 1})
        self.assertEqual(os.stat(tmp / "b.db").st_mode & 0o777, 0o600)
        src.close()


if __name__ == "__main__":
    unittest.main()
