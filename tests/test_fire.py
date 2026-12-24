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


if __name__ == "__main__":
    unittest.main()
