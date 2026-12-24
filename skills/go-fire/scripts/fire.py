#!/usr/bin/env python3
"""fire.py - the rules of go-fire, the loop that chooses work and judges pull requests.

Usage:
    fire.py check REPO        validate .ship-proof/fire.toml, list what the project lacks
    fire.py tier REPO --base REF [--head REF] [--at-least TIER]
                              the risk tier of the commits in BASE..HEAD, from their diff

Tiers, highest first; the highest one found in any file decides:

    locked   CI, git attributes, .ship-proof/ other than new records, agent instructions,
             go-fire itself, test settings, an existing test edited or deleted
    high     tiers.high, dependencies, symlinks and submodules
    medium   everything not matched elsewhere, more than 150 changed lines, binary files
    low      every file matches tiers.low

The tier lists are read from BASE, so a branch cannot change its own. --at-least raises
the answer (medium for a new feature) and never lowers it.

Configuration (.ship-proof/fire.toml), everything but purpose optional:

    purpose = "One sentence: who the product is for and what it must do"
    auto_merge = "off"                   # or "low"; only the admin changes it
    max_open = 3                         # issues in a fire: state, 1 to 10
    max_rounds = 3                       # discovery rounds with nothing accepted, 1 to 10
    max_fixes = 2                        # times the judge may send work back, 0 to 5
    max_hours = 4                        # for one item, up to 24

    [tiers]
    high = ["core/storage.py", "**/migrations/**"]
    low = ["docs/**", "ui/**"]

In a pattern, * and ? stay inside one folder and ** crosses folders.
Exit codes: 0 = answered, 2 = refused (invalid configuration or unreadable repository).
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import NamedTuple

CONFIG = ".ship-proof/fire.toml"
LIMITS = {"max_open": (3, 1, 10), "max_rounds": (3, 1, 10), "max_fixes": (2, 0, 5), "max_hours": (4, 0.1, 24)}
KEYS = {"purpose", "auto_merge", "tiers", *LIMITS}

TEST_PATH = re.compile(
    r"(^|/)(tests?|__tests__|e2e)/|^spec/|(^|/)(test_[^/]*|conftest)\.py$|[._-](test|spec)s?\.[a-z0-9]+$")
TIERS = ("low", "medium", "high", "locked")
MAX_LOW_LINES = 150
SP = ".ship-proof/"
LOCKED = {
    "CI": re.compile(r"\.github/.*|(.*/)?(\.gitlab-ci\.ya?ml|\.circleci/.*|\.travis\.yml|jenkinsfile|"
                     r"azure-pipelines\.ya?ml|\.pre-commit-config\.yaml|\.husky/.*)"),
    "git settings": re.compile(r"(.*/)?\.git(attributes|modules)"),
    "agent instructions": re.compile(
        r"(.*/)?((agents|claude|gemini)(\.[^/]*)?\.md|skill\.md|\.cursorrules|\.windsurfrules|\.mcp\.json|"
        r"\.(claude|claude-plugin|agents|codex|cursor|gemini)/.*)"),
    "go-fire itself": re.compile(r"(.*/)?go-fire/.*"),
    "test settings": re.compile(r"(.*/)?(conftest\.py|pytest\.ini|tox\.ini|(jest|vitest|playwright)\.config\.[^/]*)"),
}
DEPENDENCY = re.compile(
    r"(.*/)?((requirements|constraints)[^/]*\.(txt|in)|pyproject\.toml|setup\.(py|cfg)|pipfile|[^/]*\.lock|"
    r"environment\.ya?ml|package(-lock)?\.json|npm-shrinkwrap\.json|pnpm-[^/]*\.yaml|\.npmrc|\.yarnrc[^/]*|bun\.lockb|"
    r"cargo\.toml|go\.(mod|sum|work)|gemfile|[^/]*\.gemspec|composer\.json|pom\.xml|[^/]*\.gradle(\.kts)?|"
    r"[^/]*\.(cs|fs|vb)proj|packages\.config|dockerfile[^/]*)")
NEW_RECORD = re.compile(r"(runs|scorecards|fire)/.+")
GROWING_RECORD = re.compile(r"(gates|tasks-log)\.jsonl|(metrics|decisions|rejected)\.tsv")
REWRITTEN_RECORD = re.compile(r"tasks\.toml|design/.+\.md")


class FireError(ValueError):
    pass


class Change(NamedTuple):
    path: str
    status: str
    mode: str
    added: int | None
    deleted: int | None


def git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    if r.returncode != 0:
        raise FireError(f"git {args[0]} {args[-1]}: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout.decode(errors="surrogateescape")


def glob_regex(pattern: str, ignore_case: bool = False) -> re.Pattern:
    parts = re.split(r"(\*\*/|\*\*|\*|\?)", pattern)
    wild = {"**/": r"(?:.*/)?", "**": r".*", "*": r"[^/]*", "?": r"[^/]"}
    return re.compile("".join(wild.get(p, re.escape(p)) for p in parts),
                      re.S | (re.I if ignore_case else 0))


def check_pattern(where: str, key: str, pattern) -> None:
    if not isinstance(pattern, str) or not pattern.strip():
        raise FireError(f"{where}: tiers.{key} must hold non-empty strings, not {pattern!r}")
    parts = pattern.split("/")
    if "" in parts or ".." in parts or "." in parts or "\\" in pattern:
        raise FireError(f"{where}: tiers.{key}: {pattern!r} is not a path pattern from the "
                        f"repository root (write folder/** for a whole folder)")
    if any("**" in p and p != "**" for p in parts):
        raise FireError(f"{where}: tiers.{key}: {pattern!r}: ** must be a whole folder name")


def parse_config(text: str, where: str) -> dict:
    try:
        cfg = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise FireError(f"{where}: {e}") from None
    extra = set(cfg) - KEYS
    if extra:
        raise FireError(f"{where}: unknown key(s) {sorted(extra)}")
    purpose = cfg.get("purpose")
    if not isinstance(purpose, str) or not purpose.strip():
        raise FireError(f"{where}: purpose must be a sentence")
    cfg.setdefault("auto_merge", "off")
    if cfg["auto_merge"] not in ("off", "low"):
        raise FireError(f'{where}: auto_merge must be "off" or "low", not {cfg["auto_merge"]!r}')
    for key, (default, least, most) in LIMITS.items():
        value = cfg.setdefault(key, default)
        kinds = (int, float) if key == "max_hours" else (int,)
        if isinstance(value, bool) or not isinstance(value, kinds) or not least <= value <= most:
            raise FireError(f"{where}: {key} must be a number from {least} to {most}, not {value!r}")
    tiers = cfg.setdefault("tiers", {})
    if not isinstance(tiers, dict):
        raise FireError(f"{where}: tiers must be a table")
    extra = set(tiers) - {"high", "low"}
    if extra & KEYS:
        raise FireError(f"{where}: put {sorted(extra & KEYS)} above [tiers]; below it, TOML makes it part of the table")
    if extra:
        raise FireError(f"{where}: unknown key(s) in [tiers]: {sorted(extra)}")
    for key in ("high", "low"):
        patterns = tiers.setdefault(key, [])
        if not isinstance(patterns, list):
            raise FireError(f"{where}: tiers.{key} must be a list")
        for pattern in patterns:
            check_pattern(where, key, pattern)
    return cfg


def runs_on_pull_requests(workflow: str) -> bool:
    """Whether the `on:` part of a GitHub workflow names pull_request."""
    lines = [re.sub(r"(^|\s)#.*", "", ln) for ln in workflow.splitlines()]
    for i, line in enumerate(lines):
        m = re.match(r"""(?:on|'on'|"on")\s*:(.*)""", line)
        if not m:
            continue
        block = []
        for ln in lines[i + 1:]:
            if ln.strip() and not re.match(r"[\s-]", ln):
                break
            block.append(ln)
        return bool(re.search(r"\bpull_request\b", m[1])
                    or any(re.match(r"\s*(-\s*)?pull_request\s*(:|$)", ln) for ln in block))
    return False


def lacks(repo: Path, cfg: dict) -> list[str]:
    out = []
    files = git(repo, "ls-files", "-z").split("\0")[:-1]
    if CONFIG not in files:
        out.append(f"{CONFIG} is not committed: the tier is read from the base branch")
    try:
        profile = tomllib.loads((repo / ".ship-proof/staging.toml").read_text())
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        profile = {}
    if not profile.get("unit"):
        out.append("no unit commands in .ship-proof/staging.toml: the regression gate has nothing to run")
    if not profile.get("check") and not profile.get("browser"):
        out.append("no staging check in .ship-proof/staging.toml: the proof would rest on unit tests alone")
    workflows = [repo / f for f in files if re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", f)]
    if not any(p.is_file() and runs_on_pull_requests(p.read_text(errors="replace")) for p in workflows):
        out.append("no CI workflow runs on a pull request: nothing can merge automatically")
    for key, why in (("high", "no path needs the admin before the code"),
                     ("low", "every change waits for the admin")):
        if not cfg["tiers"][key]:
            out.append(f"tiers.{key} is empty: {why}")
        out += [f"tiers.{key}: {p!r} matches no file" for p in cfg["tiers"][key]
                if not any(glob_regex(p, key == "high").fullmatch(f) for f in files)]
    low = [glob_regex(p) for p in cfg["tiers"]["low"]]
    tests = [f for f in files if TEST_PATH.search(f.casefold())]
    if low and tests and not any(p.fullmatch(f) for p in low for f in tests):
        out.append("tiers.low covers no test folder: a fix that adds a test is medium")
    return out


def cmd_check(repo: Path) -> int:
    try:
        text = (repo / CONFIG).read_text()
    except (OSError, UnicodeDecodeError) as e:
        raise FireError(f"cannot read {CONFIG}: {e}") from None
    cfg = parse_config(text, CONFIG)
    missing = lacks(repo, cfg)
    print(f"purpose: {cfg['purpose']}")
    print(f"auto_merge {cfg['auto_merge']}, " + ", ".join(f"{k} {cfg[k]}" for k in LIMITS))
    for m in missing:
        print(f"lacks: {m}")
    print(f"config OK: {f'{len(missing)} thing(s) missing' if missing else 'nothing missing'}")
    return 0


def changes(repo: Path, base: str, head: str) -> list[Change]:
    diff = ["diff", "-z", "--no-renames", "--no-ext-diff", "--no-textconv", "--ignore-submodules=none"]
    raw = git(repo, *diff, "--raw", base, head, "--").split("\0")[:-1]
    counts = {}
    for row in git(repo, *diff, "--numstat", base, head, "--").split("\0")[:-1]:
        added, deleted, path = row.split("\t", 2)
        counts[path] = (None, None) if added == "-" else (int(added), int(deleted))
    out = []
    for meta, path in zip(raw[::2], raw[1::2], strict=True):
        _, mode, _, _, status = meta.split()
        out.append(Change(path, status[0], mode, *counts.get(path, (None, None))))
    return out


def is_record(c: Change) -> bool:
    if not c.path.startswith(SP) or c.status not in "AM" or c.mode != "100644":
        return False
    name = c.path[len(SP):]
    return bool((c.status == "A" and NEW_RECORD.fullmatch(name))
                or (c.deleted == 0 and GROWING_RECORD.fullmatch(name))
                or REWRITTEN_RECORD.fullmatch(name))


def file_tier(c: Change, tiers: dict) -> tuple[str, str]:
    path = c.path.casefold()
    if path.startswith(SP):
        return "locked", "ship-proof settings or an existing record"
    for what, pattern in LOCKED.items():
        if pattern.fullmatch(path):
            return "locked", what
    if TEST_PATH.search(path) and c.status != "A":
        return "locked", f"existing test {'deleted' if c.status == 'D' else 'edited'}"
    if c.mode in ("120000", "160000"):
        return "high", "symlink or submodule"
    if DEPENDENCY.fullmatch(path):
        return "high", "dependency"
    for p in tiers["high"]:
        if glob_regex(p, ignore_case=True).fullmatch(c.path):
            return "high", f"tiers.high {p}"
    if c.added is None:
        return "medium", "binary, cannot be read as lines"
    for p in tiers["low"]:
        if glob_regex(p).fullmatch(c.path):
            return "low", f"tiers.low {p}"
    return "medium", "not in tiers.high or tiers.low"


def shown(path: str) -> str:
    return path if path.isprintable() else ascii(path)


def tier(repo: Path, base: str, head: str = "HEAD", at_least: str = "low") -> tuple[str, list[tuple[str, str, str]]]:
    """The tier of BASE..HEAD and every (tier, subject, reason) behind it, highest first."""
    base, head = (git(repo, "rev-parse", "--verify", "--end-of-options", f"{r}^{{commit}}").strip()
                  for r in (base, head))
    cfg = parse_config(git(repo, "show", f"{base}:{CONFIG}"), f"{CONFIG} at {base[:7]}")
    found = changes(repo, git(repo, "merge-base", base, head).strip(), head)
    if not found:
        raise FireError(f"no change between {base[:7]} and {head[:7]}")
    counted = [c for c in found if not is_record(c)]
    reasons = [(t, shown(c.path), why) for c in counted for t, why in [file_tier(c, cfg["tiers"])]]
    lines = sum((c.added or 0) + (c.deleted or 0) for c in counted if not TEST_PATH.search(c.path.casefold()))
    if lines > MAX_LOW_LINES:
        reasons.append(("medium", f"{lines} changed lines", f"more than {MAX_LOW_LINES} without tests"))
    if at_least != "low":
        reasons.append((at_least, "--at-least", "asked by the caller"))
    if not reasons:
        reasons.append(("low", "records only", "nothing else changed"))
    reasons.sort(key=lambda r: -TIERS.index(r[0]))
    return reasons[0][0], reasons


def cmd_tier(repo: Path, base: str, head: str, at_least: str) -> int:
    answer, reasons = tier(repo, base, head, at_least)
    print(f"tier {answer} for {git(repo, 'rev-parse', '--short', head).strip()}: {reasons[0][1]} ({reasons[0][2]})")
    for t, subject, why in reasons:
        print(f"  {t:<7} {subject}  ({why})")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").add_argument("repo")
    p = sub.add_parser("tier")
    p.add_argument("repo")
    p.add_argument("--base", required=True)
    p.add_argument("--head", default="HEAD")
    p.add_argument("--at-least", choices=TIERS, default="low")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "tier":
            return cmd_tier(Path(a.repo).resolve(), a.base, a.head, a.at_least)
        return cmd_check(Path(a.repo).resolve())
    except FireError as e:
        print(f"refused: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
