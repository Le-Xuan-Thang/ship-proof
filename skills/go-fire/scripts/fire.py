#!/usr/bin/env python3
"""fire.py - the rules of go-fire, the loop that chooses work and judges pull requests.

Usage:
    fire.py check REPO        validate .ship-proof/fire.toml, list what the project lacks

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

CONFIG = ".ship-proof/fire.toml"
LIMITS = {"max_open": (3, 1, 10), "max_rounds": (3, 1, 10), "max_fixes": (2, 0, 5), "max_hours": (4, 0.1, 24)}
KEYS = {"purpose", "auto_merge", "tiers", *LIMITS}

TEST_PATH = re.compile(
    r"(^|/)(tests?|__tests__|specs?|e2e)/|(^|/)(test_[^/]*|conftest)\.py$|[._-](test|spec)s?\.[a-z0-9]+$")


class FireError(ValueError):
    pass


def git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    if r.returncode != 0:
        raise FireError(f"git {args[0]}: {r.stderr.decode(errors='replace').strip()}")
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").add_argument("repo")
    a = ap.parse_args(argv)
    try:
        return cmd_check(Path(a.repo).resolve())
    except FireError as e:
        print(f"refused: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
