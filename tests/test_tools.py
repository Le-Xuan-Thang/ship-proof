"""Tests for slice/tasks.py, gate/gate.py, scorecard/scorecard.py, decision-log/decisions.py.

    python3 tests/test_tools.py
"""
import atexit
import contextlib
import csv
import io
import json
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for d in ("slice", "gate", "scorecard", "decision-log"):
    sys.path.insert(0, str(ROOT / "skills" / d / "scripts"))
import decisions  # noqa: E402
import gate  # noqa: E402
import scorecard  # noqa: E402
import tasks  # noqa: E402


class Repo:
    def __init__(self) -> None:
        self.path = Path(tempfile.mkdtemp())
        atexit.register(shutil.rmtree, self.path, True)
        self.git("init", "-q", "-b", "main")
        self.commit("init", {"README": "x\n"})

    def git(self, *a) -> str:
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a],
                              cwd=self.path, check=True, capture_output=True, text=True).stdout

    def write(self, files: dict) -> None:
        for name, body in files.items():
            p = self.path / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(textwrap.dedent(body))

    def commit(self, msg: str, files: dict) -> str:
        self.write(files)
        self.git("add", "-A")
        self.git("commit", "-qm", msg)
        return self.git("rev-parse", "--short", "HEAD").strip()


def quiet(fn, *a):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        rc = fn(*a)
    return rc, out.getvalue()


PLAN = """
goal = "g"
[[task]]
id = "T1"
title = "flag file exists"
done_when = "test -f flag1"
[[task]]
id = "T2"
title = "second"
done_when = "test -f flag2"
depends = ["T1"]
"""


class Slice(unittest.TestCase):
    def setUp(self):
        self.r = Repo()
        self.r.commit("plan", {".ship-proof/tasks.toml": PLAN})
        self.p = str(self.r.path)

    def test_plan_validation(self):
        bad = {
            "no check": '[[task]]\nid = "A"\ntitle = "t"\n',
            "dup": '[[task]]\nid="A"\ntitle="t"\ndone_when="true"\n[[task]]\nid="A"\ntitle="t"\ndone_when="true"\n',
            "unknown dep": '[[task]]\nid="A"\ntitle="t"\ndone_when="true"\ndepends=["Z"]\n',
            "cycle": '[[task]]\nid="A"\ntitle="t"\ndone_when="true"\ndepends=["B"]\n'
                     '[[task]]\nid="B"\ntitle="t"\ndone_when="true"\ndepends=["A"]\n',
            "claimed done": '[[task]]\nid="A"\ntitle="t"\ndone_when="true"\ndone=true\n',
        }
        for name, text in bad.items():
            self.r.write({".ship-proof/tasks.toml": text})
            self.assertEqual(quiet(tasks.main, ["check", self.p])[0], 2, name)

    def test_status_is_computed(self):
        self.assertEqual(quiet(tasks.main, ["status", self.p])[0], 1)
        (self.r.path / "flag1").write_text("")
        (self.r.path / "flag2").write_text("")
        self.assertEqual(quiet(tasks.main, ["status", self.p])[0], 0)

    def test_red_then_green(self):
        self.assertEqual(quiet(tasks.main, ["red", self.p, "T1"])[0], 0)
        (self.r.path / "flag1").write_text("")
        _, out = quiet(tasks.main, ["status", self.p])
        self.assertIn("[x] T1", out)
        self.assertNotIn("T1 flag file exists  (unproven", out)
        self.assertEqual(quiet(tasks.main, ["red", self.p, "T1"])[0], 1)

    def test_red_must_fail_for_the_right_reason(self):
        """A check that cannot find its test is broken, not red."""
        fakes = ["echo \"AttributeError: type object 'X' has no attribute 'test_y'\"; exit 1",
                 "echo 'Ran 0 tests in 0.000s'; exit 1",
                 "echo 'no tests ran in 0.01s'; exit 5",
                 "echo \"ModuleNotFoundError: No module named 'app'\"; exit 1",
                 "echo \"python3: can't open file x.py: [Errno 2] No such file\"; exit 2",
                 "echo 'unterminated; exit 1",
                 "nosuchcommand-xyz",
                 "echo 'sh: 1: nosuchcommand-xyz: not found'; exit 127"]
        for cmd in fakes:
            plan = PLAN.replace('done_when = "test -f flag1"', f"done_when = {json.dumps(cmd)}")
            self.assertNotEqual(plan, PLAN)
            self.r.write({".ship-proof/tasks.toml": plan})
            self.assertEqual(quiet(tasks.main, ["red", self.p, "T1"])[0], 1, cmd)
        self.assertFalse((self.r.path / ".ship-proof/tasks-log.jsonl").exists())

    def test_green_without_red_is_unproven(self):
        (self.r.path / "flag1").write_text("")
        _, out = quiet(tasks.main, ["status", self.p])
        self.assertIn("unproven", out)

    def test_next_respects_dependencies(self):
        _, out = quiet(tasks.main, ["next", self.p])
        self.assertIn("T1", out)
        (self.r.path / "flag1").write_text("")
        _, out = quiet(tasks.main, ["next", self.p])
        self.assertIn("T2", out)

    def test_log_is_appended(self):
        quiet(tasks.main, ["red", self.p, "T1"])
        quiet(tasks.main, ["status", self.p])
        log = [json.loads(x) for x in (self.r.path / tasks.LOG).read_text().splitlines()]
        self.assertEqual([e["state"] for e in log], ["red", "open", "open"])
        self.assertTrue(all({"ts", "sha", "task"} <= set(e) for e in log))


class Gate(unittest.TestCase):
    def setUp(self):
        self.r = Repo()
        self.p = str(self.r.path)

    def run_gate(self, *extra):
        return quiet(gate.main, [self.p, "--base", self.base, *extra])

    def branch(self):
        self.r.git("checkout", "-q", "-b", "work")
        self.base = self.r.git("rev-parse", "HEAD").strip()

    def test_a_merge_does_not_count_the_lines_of_its_commits_again(self):
        self.r.git("switch", "-qc", "work")
        for n in range(3):
            self.r.commit(f"part {n}", {f"part{n}.txt": "line\n" * 200})
        self.r.git("switch", "-q", "main")
        base = self.r.commit("main moved", {"other": "x\n"})
        self.r.git("merge", "-q", "--no-ff", "-m", "Merge work", "work")
        rc, out = quiet(gate.main, [str(self.r.path), "--base", base, "--no-unit"])
        self.assertEqual(rc, 0, out)
        self.r.commit("large", {"large.txt": "line\n" * 500})
        rc, out = quiet(gate.main, [str(self.r.path), "--base", base, "--no-unit"])
        self.assertEqual(rc, 1)
        self.assertEqual(out.count("K-3"), 1, out)

    def test_clean_change_passes(self):
        self.branch()
        self.r.commit("feat: add", {"app.py": "#!/usr/bin/env python3\nx = 1\n"
                                              "import os  # noqa: F401\n"})
        rc, out = self.run_gate("--no-unit")
        self.assertEqual(rc, 0, out)

    def test_no_comments_by_default(self):
        self.branch()
        self.r.commit("feat: add", {
            "app.py": "#!/usr/bin/env python3\n# the upstream needs this\nx = 1\n"
                      "y = 2  # trailing note\n"
                      "s = '# not a comment'\n"
                      "u = \"\"\"Usage:\n    run  # help text in a docstring\n\"\"\"\n"
                      "import os  # noqa: F401\n",
            "site.css": "/* header */\na { color: red; }\n",
            "app.js": "// eslint-disable-next-line no-console\nconsole.log(1);\n"})
        rc, out = self.run_gate("--no-unit")
        self.assertEqual(rc, 1)
        flagged = [x for x in out.splitlines() if x.startswith("K-2")]
        self.assertEqual(len(flagged), 3, out)
        for text in ("the upstream needs this", "trailing note", "header"):
            self.assertIn(text, out)

    def test_a_leading_star_is_a_comment_only_inside_a_block(self):
        self.branch()
        self.r.commit("feat: stars", {
            "a.rs": ("impl<'a> Deck<'a> {\n    fn clear(&mut self) {\n        *self = Self::default();\n"
                     "        let glob = \"src/*\";\n        *self.count += 1;\n    }\n}\n"),
            "a.c": "void f(int *p) {\n    *p = 1;\n}\n",
            "a.css": "* { box-sizing: border-box; }\n*::before { margin: 0; }\n",
            "b.js": "/**\n * A block that must be flagged.\n */\nconst pattern = 'src/*';\n",
        })
        code, out = self.run_gate()
        flagged = [x for x in out.splitlines() if x.startswith("K-2")]
        self.assertEqual(code, 1, out)
        self.assertTrue(flagged and all("b.js" in x for x in flagged), out)
        self.assertTrue(any("A block that must be flagged" in x for x in flagged), out)

    def test_noise_comments(self):
        self.r.commit("profile", {".ship-proof/staging.toml": 'name = "x"\n[gate]\ncomments = "why"\n'})
        self.branch()
        self.r.commit("feat: add", {"app.py": "# Retry once: the upstream drops the first\n"
                                              "# connection after an idle period.\n"
                                              "# Import os\nimport os\n"
                                              "# Now we loop over the items\nfor i in []: pass\n"
                                              "// Step 1: build the list\n"
                                              "# This function is used to add numbers\n"
                                              "# Set x\nx = 1\n"})
        rc, out = self.run_gate("--no-unit")
        self.assertEqual(rc, 1)
        self.assertEqual(out.count("K-2"), 4, out)

    ATTRIBUTION = ("Co-Authored-" + "By: Claude Model <noreply@" + "anthropic.com>",
                   "co-authored-" + "by: Copilot <1+Copilot@" + "users.noreply.github.com>",
                   "\U0001F916 Generated " + "with [Claude Code](https://example.org)",
                   "Generated " + "by ChatGPT",
                   "Claude-" + "Session: abc",
                   "see https://claude.ai/" + "code/session_01abc",
                   "see https://chatgpt.com/" + "share/abc")
    PERSONAL = ("log in /home/" + "marie/work", "/Users/" + "marie/Desktop/a.png",
                "C:\\Users\\" + "marie\\a.txt", "mail marie.example@" + "gmail.com")
    HARMLESS = ("feat: connect Claude and ChatGPT over MCP", "the table is generated by a script",
                "Co-authored-" + "by: Marie <marie@example.org>", "docs: https://claude.ai/ has a connector page",
                "cache in /home/runner/work and /home/user/app", "contact team@example.org", "see /home/ and ~/work")

    def test_private_text_in_commit_messages(self):
        for line in self.ATTRIBUTION + self.PERSONAL:
            self.setUp()
            self.branch()
            self.r.commit(f"feat: x\n\nWhy it changed.\n\n{line}", {"a.py": "x = 1\n"})
            rc, out = self.run_gate("--no-unit")
            self.assertEqual((rc, out.count("K-5")), (1, 1), f"{line}\n{out}")
            self.assertNotIn(line, out)

    def test_private_text_in_files(self):
        self.branch()
        self.r.commit("feat: x", {"notes.md": "\n".join(self.ATTRIBUTION + self.PERSONAL) + "\n"})
        rc, out = self.run_gate("--no-unit")
        self.assertEqual((rc, out.count("K-5")), (1, len(self.ATTRIBUTION + self.PERSONAL)), out)

    def test_harmless_text_passes(self):
        self.branch()
        self.r.commit("feat: x\n\n" + "\n".join(self.HARMLESS), {"notes.md": "\n".join(self.HARMLESS) + "\n"})
        rc, out = self.run_gate("--no-unit")
        self.assertEqual(rc, 0, out)

    def test_private_text_can_be_allowed(self):
        self.r.commit("profile", {".ship-proof/staging.toml": 'name = "x"\n[gate]\nallow_private = ["marie/public"]\n'})
        self.branch()
        self.r.commit("feat: x", {"notes.md": "/home/" + "marie/public\n"})
        self.assertEqual(self.run_gate("--no-unit")[0], 0)

    def test_text_of_a_pull_request(self):
        body = self.r.path / "body.md"
        for text, want in [("Closes #1\n\n" + self.ATTRIBUTION[2], 1), ("Closes #1\n", 0)]:
            body.write_text(text)
            rc, out = quiet(gate.main, [self.p, "--text", str(body)])
            self.assertEqual((rc, out.count("K-5")), (want, want), out)

    def test_unit_failure_fails_gate(self):
        self.r.commit("profile", {".ship-proof/staging.toml": 'name = "x"\nunit = ["false"]\n'})
        self.branch()
        self.r.commit("feat: x", {"a.py": "x = 1\n"})
        rc, out = self.run_gate()
        self.assertEqual(rc, 1)
        self.assertIn("K-1", out)

    def test_commit_size(self):
        self.r.commit("profile", {".ship-proof/staging.toml":
                                  'name = "x"\n[gate]\nmax_commit_lines = 10\n'})
        self.branch()
        self.r.commit("feat: big", {"a.py": "".join(f"x{i} = {i}\n" for i in range(20))})
        rc, out = self.run_gate("--no-unit")
        self.assertEqual(rc, 1)
        self.assertIn("K-3", out)

    def test_generated_reports_do_not_count(self):
        self.r.commit("profile", {".ship-proof/staging.toml":
                                  'name = "x"\n[gate]\nmax_commit_lines = 10\n'})
        self.branch()
        self.r.commit("runs", {".ship-proof/runs/r.md": "row\n" * 50, "a.py": "x = 1\n"})
        self.assertEqual(self.run_gate("--no-unit")[0], 0)

    def test_secrets_and_markers(self):
        self.branch()
        self.r.commit("feat: oops", {"cfg.txt": "token = ghp_" + "a" * 36 + "\n<<<<<<< HEAD\n"})
        rc, out = self.run_gate("--no-unit")
        self.assertEqual(rc, 1)
        self.assertIn("secret-like", out)
        self.assertIn("conflict marker", out)

    def test_gate_log_and_hook(self):
        self.branch()
        self.r.commit("feat: a", {"a.py": "x = 1\n"})
        self.run_gate("--no-unit")
        entry = json.loads((self.r.path / ".ship-proof/gates.jsonl").read_text().splitlines()[-1])
        self.assertTrue(entry["ok"])
        quiet(gate.main, [self.p, "--install-hook"])
        hook = self.r.path / ".git/hooks/pre-push"
        self.assertTrue(hook.exists() and hook.stat().st_mode & 0o100)

    def test_is_noise_keeps_real_comments(self):
        for text in ("Cloudflare drops idle bodies after ~120 s; 15 s keeps us far below.",
                     "noqa: E402", "TODO(#12): remove after the migration",
                     "Input counts only tokens the GPU processed"):
            self.assertIsNone(gate.is_noise(text), text)


class Score(unittest.TestCase):
    def setUp(self):
        self.r = Repo()
        self.p = str(self.r.path)
        self.base = self.r.git("rev-parse", "HEAD").strip()
        self.r.commit("feat: a", {"a.py": "x = 1\n", "tests/test_a.py": "assert 1\nassert 2\n"})
        self.r.commit("fix: a", {"a.py": "x = 2\n"})
        sp = self.r.path / ".ship-proof"
        (sp / "runs").mkdir(parents=True)
        now = "2099-01-01T00:00:00+00:00"
        for i, ok in enumerate([False, True]):
            (sp / "runs" / f"r{i}.json").write_text(json.dumps(
                {"kind": "verify-staging", "sha": "abc", "ok": ok, "started": f"2099-01-01T00:0{i}:00+00:00",
                 "checks": [{"ok": True}] * 3}))
        (sp / "gates.jsonl").write_text(json.dumps({"ts": now, "ok": True, "noise": 0}) + "\n"
                                        + json.dumps({"ts": now, "ok": False, "noise": 2}) + "\n")
        (sp / "tasks-log.jsonl").write_text(
            json.dumps({"ts": now, "task": "T1", "state": "red"}) + "\n"
            + json.dumps({"ts": now, "task": "T1", "state": "done", "proven": True}) + "\n"
            + json.dumps({"ts": now, "task": "T2", "state": "done", "proven": False}) + "\n")

    def test_generated_reports_do_not_count_as_code(self):
        self.r.commit("chore: runs", {".ship-proof/runs/big.json": "{}\n" * 900,
                                      ".ship-proof/gates.jsonl": "{}\n" * 50})
        row = scorecard.measure(self.r.path, scorecard.parse_time("2000-01-01T00:00:00Z"),
                                self.base, asks=0)
        self.assertLess(row["max_commit_lines"], 10)
        self.assertEqual(row["test_share"], 0.5)

    def test_scorecard_numbers(self):
        row = scorecard.measure(self.r.path, scorecard.parse_time("2000-01-01T00:00:00Z"),
                                self.base, asks=1)
        self.assertEqual((row["commits"], row["fix_commits"], row["rework_ratio"]), (2, 1, 0.5))
        self.assertEqual(row["test_lines_added"], 2)
        self.assertEqual((row["staging_runs"], row["staging_first_pass"], row["staging_pass_rate"]),
                         (2, 0.0, 0.5))
        self.assertEqual((row["gate_runs"], row["gate_pass_rate"], row["noise_comments"]), (2, 0.5, 2))
        self.assertEqual((row["tasks_total"], row["tasks_done"], row["tasks_unproven"]), (2, 2, 1))
        self.assertEqual(row["human_asks"], 1)

    def test_scorecard_files_and_trend(self):
        quiet(scorecard.main, [self.p, "--since", self.base])
        self.r.commit("feat: b", {"b.py": "y = 1\n"})
        _, out = quiet(scorecard.main, [self.p, "--since", self.base])
        with open(self.r.path / ".ship-proof/metrics.tsv") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        self.assertEqual(len(rows), 2)
        self.assertEqual(int(rows[1]["commits"]) - int(rows[0]["commits"]), 1)
        self.assertIn("| commits | 3 | +1 |", out)
        self.assertTrue(list((self.r.path / ".ship-proof/scorecards").glob("*.md")))

    def test_flags(self):
        row = scorecard.measure(self.r.path, scorecard.parse_time("2000-01-01T00:00:00Z"),
                                self.base, asks=0)
        found = " ".join(scorecard.flags(row))
        for key in ("staging_first_pass", "rework_ratio", "noise_comments", "tasks_unproven"):
            self.assertIn(key, found)


class Decisions(unittest.TestCase):
    def setUp(self):
        self.r = Repo()
        self.p = str(self.r.path)
        self.sha = self.r.git("rev-parse", "--short", "HEAD").strip()

    def test_add_sanitizes(self):
        self.assertEqual(decisions.add(self.r.path, ["p", "=SUM(A1)", "why\tnot\nnow", self.sha, "ok"]), 0)
        rows = (self.r.path / decisions.LOG).read_text().splitlines()
        cells = rows[1].split("\t")
        self.assertEqual(len(cells), 6)
        self.assertEqual(cells[2], "'=SUM(A1)")
        self.assertEqual(cells[3], "why not now")
        self.assertEqual(quiet(decisions.add, self.r.path, ["p", "", "w", "e", "r"])[0], 2)

    def test_audit_evidence(self):
        decisions.add(self.r.path, ["p", "d", "w", f"{self.sha}, README", "ok"])
        self.assertEqual(quiet(decisions.audit, self.r.path)[0], 0)
        decisions.add(self.r.path, ["p", "d", "w", "deadbee, missing/file.py:3", "ok"])
        rc, out = quiet(decisions.audit, self.r.path)
        self.assertEqual(rc, 1)
        self.assertIn("commit deadbee not found", out)
        self.assertIn("path missing/file.py not found", out)

    def test_audit_append_only(self):
        decisions.add(self.r.path, ["p", "first", "w", "README", "ok"])
        self.r.commit("log", {})
        log = self.r.path / decisions.LOG
        log.write_text(log.read_text().replace("first", "rewritten"))
        rc, out = quiet(decisions.audit, self.r.path)
        self.assertEqual(rc, 1)
        self.assertIn("edited or removed", out)


if __name__ == "__main__":
    unittest.main()
