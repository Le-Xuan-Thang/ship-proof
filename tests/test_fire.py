"""Tests for go-fire/fire.py: the configuration (F-1) and the risk tier (F-7).

    python3 tests/test_fire.py
"""
import sys
import unittest

from test_tools import ROOT, Repo, quiet

sys.path.insert(0, str(ROOT / "skills/go-fire/scripts"))
import fire  # noqa: E402

FIRE = """\
purpose = "Inspectors record rail defects and trust what they recorded"
[tiers]
high = ["core/storage.py", "**/migrations/**"]
low = ["docs/**", "ui/**", "tests/**"]
"""


class Config(unittest.TestCase):
    def setUp(self):
        self.r = Repo()

    def check(self, text=None):
        if text is not None:
            self.r.commit("cfg", {".ship-proof/fire.toml": text})
        return quiet(fire.main, ["check", str(self.r.path)])

    def test_defaults_are_the_safe_ones(self):
        cfg = fire.parse_config('purpose = "p"\n', "t")
        self.assertEqual((cfg["auto_merge"], cfg["max_open"], cfg["max_rounds"], cfg["max_fixes"],
                          cfg["max_hours"], cfg["tiers"]),
                         ("off", 3, 3, 2, 4, {"high": [], "low": []}))

    def test_a_missing_file_is_refused(self):
        rc, out = self.check()
        self.assertEqual(rc, 2)
        self.assertIn("fire.toml", out)

    def test_malformed_files_are_refused(self):
        bad = {
            "": "purpose",
            'purpose = "  "': "purpose",
            "purpose = 3": "purpose",
            'purpose = "p"\nautomerge = "low"': "automerge",
            'purpose = "p"\nauto_merge = "on"': "auto_merge",
            'purpose = "p"\nauto_merge = true': "auto_merge",
            'purpose = "p"\nmax_open = 0': "max_open",
            'purpose = "p"\nmax_open = true': "max_open",
            'purpose = "p"\nmax_open = "3"': "max_open",
            'purpose = "p"\nmax_open = 1000': "max_open",
            'purpose = "p"\nmax_rounds = 0': "max_rounds",
            'purpose = "p"\nmax_fixes = -1': "max_fixes",
            'purpose = "p"\nmax_hours = 0': "max_hours",
            'purpose = "p"\nmax_hours = nan': "max_hours",
            'purpose = "p"\ntiers = "low"': "tiers",
            'purpose = "p"\n[tiers]\nmedium = []': "medium",
            'purpose = "p"\n[tiers]\nlow = "docs/**"': "low",
            'purpose = "p"\n[tiers]\nlow = [1]': "low",
            'purpose = "p"\n[tiers]\nlow = [""]': "low",
            'purpose = "p"\n[tiers]\nlow = ["/etc/*"]': "/etc/*",
            'purpose = "p"\n[tiers]\nlow = ["../x"]': "../x",
            'purpose = "p"\n[tiers]\nhigh = ["core/"]': "core/",
            'purpose = "p"\n[tiers]\nhigh = ["core**/x"]': "core**/x",
            'purpose = "p': "fire.toml",
        }
        for text, named in bad.items():
            with self.subTest(text):
                rc, out = self.check(text + "\n")
                self.assertEqual(rc, 2, out)
                self.assertIn(named, out)

    def test_a_key_swallowed_by_the_tiers_table_is_refused_with_a_hint(self):
        rc, out = self.check(FIRE + 'auto_merge = "off"\n')
        self.assertEqual(rc, 2)
        self.assertIn("above [tiers]", out)

    def test_check_lists_what_the_project_lacks(self):
        rc, out = self.check('purpose = "p"\n[tiers]\nhigh = ["core/storag.py"]\n')
        self.assertEqual(rc, 0)
        for text in ("unit", "staging check", "pull request", "tiers.low", "core/storag.py"):
            self.assertIn(text, out)

    def test_check_is_quiet_when_nothing_is_missing(self):
        self.r.write({
            "core/storage.py": "x = 1\n", "a/migrations/1.sql": "x\n", "docs/a.md": "x\n",
            "ui/a.py": "x = 1\n", "tests/test_a.py": "x = 1\n",
            ".github/workflows/ci.yml": "on:\n  push:\n  pull_request:\njobs: {}\n",
            ".ship-proof/staging.toml": 'name = "x"\nunit = ["true"]\n[[check]]\ncmd = "true"\n'})
        rc, out = self.check(FIRE)
        self.assertEqual(rc, 0)
        self.assertIn("nothing missing", out)

    def test_ci_counts_only_if_it_runs_on_pull_requests(self):
        for text, runs in {
            "on: workflow_dispatch\n": False,
            "on: push # not pull_request\n": False,
            "on:\n  push:\n    branches: [main]\njobs:\n  a:\n    if: github.event_name == 'pull_request'\n": False,
            "on: [push, pull_request]\n": True,
            "on: pull_request\n": True,
            "'on':\n  pull_request:\n    branches: [main]\n": True,
            "on:\n  - push\n  - pull_request\n": True,
        }.items():
            with self.subTest(text):
                self.assertEqual(fire.runs_on_pull_requests(text), runs)

    def test_check_warns_when_the_file_is_not_committed(self):
        self.r.write({".ship-proof/fire.toml": FIRE})
        self.assertIn("not committed", self.check()[1])


class Pattern(unittest.TestCase):
    def test_stars(self):
        for pattern, path, hit in (
                ("docs/*", "docs/a.md", True), ("docs/*", "docs/b/a.md", False), ("*.md", "docs/a.md", False),
                ("docs/**", "docs/b/a.md", True), ("**/x/**", "x/a", True), ("**/x/**", "b/x/a", True),
                ("**/x/**", "bx/a", False), ("a?.py", "a/.py", False), ("app/[id]/p.ts", "app/[id]/p.ts", True)):
            with self.subTest(pattern=pattern, path=path):
                self.assertEqual(bool(fire.glob_regex(pattern).fullmatch(path)), hit)


class Tier(unittest.TestCase):
    def setUp(self):
        self.r = Repo()
        self.r.commit("base", {
            ".ship-proof/fire.toml": FIRE, "core/storage.py": "x = 1\n", "core/other.py": "x = 1\n",
            "docs/a.md": "a\n", "docs/specs/b.md": "a\n", "ui/page.py": "x = 1\n", "tests/test_a.py": "assert True\n",
            ".ship-proof/decisions.tsv": "one\n", ".ship-proof/fire/7/criteria.toml": "a = 1\n",
            "AGENTS.md": "rules\n"})
        self.r.git("switch", "-qc", "work")

    def tier(self, *args):
        rc, out = quiet(fire.main, ["tier", str(self.r.path), "--base", "main", *args])
        self.assertEqual(rc, 0, out)
        return out.split()[1], out

    def assertTier(self, want, files, named=None, *args):
        self.r.commit("change", files)
        got, out = self.tier(*args)
        self.assertEqual(got, want, out)
        if named:
            self.assertIn(named, out)
        self.r.git("reset", "-q", "--hard", "main")

    def test_each_tier_names_the_file_that_decided(self):
        low = {"ui/page.py": "x = 2\n", "docs/specs/b.md": "b\n", "tests/test_b.py": "assert 1\n"}
        self.assertTier("low", low)
        self.assertTier("medium", {**low, "core/other.py": "x = 2\n"}, "core/other.py")
        self.assertTier("high", {**low, "core/other.py": "x = 2\n", "core/storage.py": "x = 2\n"},
                        "core/storage.py")
        self.assertTier("locked", {**low, "core/storage.py": "x = 2\n", "AGENTS.md": "none\n"}, "AGENTS.md")

    def test_the_paths_that_decide_a_merge_are_locked(self):
        for path in (".github/workflows/ci.yml", ".gitlab-ci.yml", ".ship-proof/fire.toml",
                     ".ship-proof/staging.toml", "docs/CLAUDE.md", "docs/claude.md", "ui/.claude/settings.json",
                     "docs/skills/x/SKILL.md", "skills/go-fire/scripts/fire.py", "ui/.gitattributes",
                     "tests/conftest.py", "tests/pytest.ini"):
            with self.subTest(path):
                self.assertTier("locked", {path: "changed\n"}, path)

    def test_an_existing_test_edited_deleted_or_renamed_is_locked(self):
        self.assertTier("locked", {"tests/test_a.py": "assert True or x\n"}, "tests/test_a.py")
        self.r.git("rm", "-q", "tests/test_a.py")
        self.assertTier("locked", {}, "tests/test_a.py")
        self.r.git("mv", "tests/test_a.py", "docs/old.py")
        self.assertTier("locked", {}, "tests/test_a.py")

    def test_dependencies_are_high_even_in_a_low_folder(self):
        for path in ("requirements.txt", "ui/requirements-dev.txt", "ui/package.json", "docs/uv.lock", "Cargo.toml"):
            with self.subTest(path):
                self.assertTier("high", {path: "x\n"}, path)

    def test_a_symlink_is_high(self):
        (self.r.path / "docs/link.md").symlink_to("../core/storage.py")
        self.assertTier("high", {}, "docs/link.md")

    def test_high_ignores_case_and_wins_over_low(self):
        self.assertTier("high", {"docs/migrations/1.md": "x\n"}, "docs/migrations/1.md")
        self.assertTier("high", {"docs/Migrations/1.md": "x\n"}, "docs/Migrations/1.md")

    def test_the_items_own_records_do_not_count(self):
        ui = {"ui/page.py": "x = 2\n"}
        self.assertTier("low", {**ui, ".ship-proof/decisions.tsv": "one\ntwo\n",
                                ".ship-proof/fire/8/criteria.toml": "b = 1\n",
                                ".ship-proof/runs/1-staging.json": "{}\n" * 500})
        script = self.r.path / ".ship-proof/runs/run.sh"
        script.parent.mkdir(parents=True)
        script.write_text("true\n")
        script.chmod(0o755)
        self.assertTier("locked", ui, "run.sh")
        self.assertTier("locked", {**ui, ".ship-proof/decisions.tsv": "two\n"}, "decisions.tsv")
        self.assertTier("locked", {**ui, ".ship-proof/fire/7/criteria.toml": "a = 2\n"}, "criteria.toml")

    def test_a_large_or_unreadable_change_is_not_low(self):
        self.assertTier("low", {"ui/page.py": "x = 2\n" * 149, "tests/test_b.py": "assert 1\n" * 900})
        self.assertTier("medium", {"ui/page.py": "x = 2\n" * 200}, "lines")
        (self.r.path / "docs/a.png").write_bytes(b"\0\1\2" * 50)
        self.assertTier("medium", {}, "docs/a.png")

    def test_an_opinion_raises_the_tier_and_never_lowers_it(self):
        self.assertTier("medium", {"ui/page.py": "x = 2\n"}, "asked", "--at-least", "medium")
        self.assertTier("high", {"core/storage.py": "x = 2\n"}, None, "--at-least", "medium")

    def test_the_branch_cannot_bring_its_own_tier_list(self):
        wide = FIRE.replace('"docs/**"', '"docs/**", "core/**"').replace('"core/storage.py", ', "")
        self.r.commit("widen", {".ship-proof/fire.toml": wide, "core/storage.py": "x = 2\n"})
        got, out = self.tier()
        self.assertEqual(got, "locked")
        self.assertIn("high    core/storage.py", out)

    def test_only_the_branch_is_counted_not_what_main_did_since(self):
        self.r.commit("ui", {"ui/page.py": "x = 2\n"})
        self.r.git("switch", "-q", "main")
        self.r.commit("elsewhere", {"core/storage.py": "x = 9\n"})
        self.r.git("switch", "-q", "work")
        self.assertEqual(self.tier()[0], "low")

    def test_no_answer_is_a_refusal(self):
        for args, named in ((["--base", "nowhere"], "nowhere"), (["--base", "main"], "no change"),
                            (["--base", "main~1"], "fire.toml")):
            with self.subTest(args):
                rc, out = quiet(fire.main, ["tier", str(self.r.path), *args])
                self.assertEqual(rc, 2)
                self.assertIn(named, out)

    def test_a_path_cannot_fake_a_line_of_the_answer(self):
        self.r.commit("odd", {"core/x\ntier low": "x\n"})
        _, out = self.tier()
        self.assertEqual([ln for ln in out.splitlines() if ln.startswith("tier")], [out.splitlines()[0]])
        self.assertTrue(out.startswith("tier medium"))


if __name__ == "__main__":
    unittest.main()
