#!/usr/bin/env python3
"""gate.py - the fast local gate: seconds, not a CI queue.

Usage:
    gate.py REPO [--base REF]      check commits in BASE..HEAD (default: merge-base
                                   with origin/main or main, else the root commit)
    gate.py REPO --install-hook    run the gate on every `git push`
    gate.py REPO --text FILE       check the text of a pull request or issue (- for stdin)

Checks:
    K-1  unit commands from .ship-proof/staging.toml (`unit`) pass
    K-2  no comments added (tool directives such as noqa or eslint-disable excepted);
         with [gate].comments = "why", only noise comments (restating, narrating,
         step-numbering) fail
    K-3  no commit changes more than [gate].max_commit_lines lines
    K-4  no secrets or conflict markers added
    K-5  no AI credit lines, chat session links, home folder paths or personal mail
         addresses in commit messages, added lines or --text
Appends the result to .ship-proof/gates.jsonl. Exit 0 pass, 1 fail.

Settings, all optional, in .ship-proof/staging.toml:
    [gate]
    max_commit_lines = 400
    comments = "none"                    # or "why": allow comments that are not noise
    allow_comments = ["regex", ...]      # never flag lines matching these
    allow_private = ["regex", ...]       # never flag lines matching these in K-5
    skip = ["docs/**", "*.lock"]         # paths the diff checks ignore
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys
import time
import tokenize
import tomllib
from pathlib import Path

_HASH = r"#(?![!\[])"
_SLASH = r"//|/\*+|\*(?!/)"
COMMENT_BY_EXT = {
    **dict.fromkeys((".py", ".sh", ".bash", ".rb", ".pl", ".r", ".yaml", ".yml", ".toml"), _HASH),
    **dict.fromkeys((".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".kt", ".c", ".h",
                     ".cc", ".cpp", ".cs", ".swift", ".scala", ".php", ".dart"), _SLASH),
    **dict.fromkeys((".css", ".scss"), r"/\*+|\*(?!/)"),
    **dict.fromkeys((".html", ".vue", ".svelte", ".xml"), r"<!--|\{#|" + _SLASH),
    **dict.fromkeys((".sql", ".lua"), r"--"),
}
COMMENT = {ext: re.compile(r"^\s*(?:" + pat + r")\s*(?P<text>.*?)\s*(?:\*/|-->|#\})?\s*$")
           for ext, pat in COMMENT_BY_EXT.items()}

DIRECTIVE = re.compile(
    r"(noqa|type:\s*ignore|pragma|pylint:|mypy:|fmt:\s*(off|on|skip)|-\*-\s*coding|"
    r"eslint-|@ts-|prettier-ignore|istanbul ignore|c8 ignore|biome-ignore|stylelint-|"
    r"SPDX-License-Identifier|go:build|go:generate|nolint|shellcheck|NOLINT)")


def python_comments(repo: Path, commit: str, path: str) -> dict[int, str] | None:
    """Line number -> comment text for a Python file at a commit, from the tokenizer,
    so a '#' inside a string or docstring is not a comment. None if it does not parse."""
    try:
        src = git(repo, "show", f"{commit}:{path}")
        out = {}
        for tok in tokenize.generate_tokens(iter(src.splitlines(keepends=True)).__next__):
            if tok.type == tokenize.COMMENT and not (tok.start[0] == 1 and tok.string.startswith("#!")):
                out[tok.start[0]] = tok.string.lstrip("#").strip()
        return out
    except (subprocess.CalledProcessError, tokenize.TokenError, IndentationError, SyntaxError):
        return None


STRING = r'"(?:\\.|[^"\\])*"'
QUOTED = r"'(?:\\.|[^'\\\n])*'"
RUST_CHAR = r"'(?:\\.[^'\n]*|[^'\\\n])'"
BLOCK = r"(?P<block>/\*.*?(?:\*/|\Z))"


def block_comment_lines(src: str, ext: str) -> set[int]:
    """Lines of a file that lie in a /* */ comment, strings and // lines left out."""
    skip = [STRING, RUST_CHAR if ext == ".rs" else QUOTED]
    if ext not in (".css", ".scss"):
        skip.append(r"//[^\n]*")
    lines: set[int] = set()
    for m in re.finditer("|".join([BLOCK, *skip]), src, re.S):
        if m["block"]:
            first = src.count("\n", 0, m.start()) + 1
            lines.update(range(first, first + m["block"].count("\n") + 1))
    return lines


RESTATE = re.compile(
    r"^(import|imports|define|defines|create|creates|initiali[sz]e|init|set|sets|get|gets|"
    r"return|returns|call|calls|loop|iterate|increment|decrement|add|adds|update|updates|"
    r"print|prints|open|close|check if|instantiate|declare|assign)\b[\w\s,.'()-]{0,40}$", re.I)
NARRATE = re.compile(
    r"^(now,? (we|let's|i)|here,? (we|i)|this (function|method|class|code|line|block|helper) "
    r"(is used to|will|does|handles|is responsible)|we (now|then|first|need to) |"
    r"let's |as (requested|you asked|mentioned)|added (this|a|the) |changed (this|to) |"
    r"(the )?following (code|function|block)|end of (function|class|loop|file)|"
    r"(updated|fixed|modified) (by|per|as per|according to))", re.I)
STEP = re.compile(r"^(step\s*\d+|\d+[.)])\s*[:.)-]?\s*\w", re.I)

DEFAULT_SKIP = [".ship-proof/runs/**", ".ship-proof/*.jsonl", ".ship-proof/*.tsv",
                ".ship-proof/scorecards/**", "*.lock", "package-lock.json", "*.min.js", "*.svg"]

SECRET = re.compile(
    r"(-----BEGIN [A-Z ]*PRIVATE KEY-----|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{36}|"
    r"github_pat_[A-Za-z0-9_]{40,}|xox[abpr]-[A-Za-z0-9-]{10,}|sk-[A-Za-z0-9]{32,}|"
    r"sk-ant-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{35})")
AI = (r"(?:claude|anthropic|chatgpt|openai|codex|copilot|cursor(?:agent)?|gemini|devin|aider|"
      r"windsurf|cody|jules|amazon q)")
PRIVATE = {
    "AI credit line": re.compile(
        rf"co-authored-by:.*\b{AI}\b|\b(?:generated|written|created|made|authored) (?:with|by|using) "
        rf"\[?{AI}\b|^\s*{AI}-session:|\U0001F916 ?generated", re.I),
    "chat session link": re.compile(
        r"claude\.ai/(?:code/session|chat|share)[/_]|(?:chatgpt\.com|chat\.openai\.com)/(?:c|share|codex)/|"
        r"(?:gemini\.google\.com|g\.co/gemini)/(?:app|share)/", re.I),
    "home folder path": re.compile(
        r"(?:(?<![\w.])/(?:home|Users)/|\b[A-Z]:\\{1,2}Users\\{1,2})"
        r"(?!(?:runner|user|username|you|me|app|node|ubuntu|vscode|Shared|Public)\b)[A-Za-z0-9]"),
    "personal mail address": re.compile(
        r"[\w.+-]+@(?:gmail|googlemail|outlook|hotmail|live|yahoo|icloud|proton|protonmail|qq|163)\.\w+", re.I),
}
MARKER = re.compile(r"^(<<<<<<<|>>>>>>>)( |$)|^=======$")


def private_kind(line: str, allow: list[re.Pattern]) -> str | None:
    if any(p.search(line) for p in allow):
        return None
    return next((kind for kind, p in PRIVATE.items() if p.search(line)), None)


def private_text(text: str, where: str, allow: list[re.Pattern]) -> list[str]:
    return [f"K-5 {kind} in {where}, line {n}" for n, line in enumerate(text.splitlines(), 1)
            if (kind := private_kind(line, allow))]


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], text=True, capture_output=True,
                          check=True).stdout


def default_base(repo: Path) -> str:
    for ref in ("origin/main", "origin/master", "main", "master"):
        r = subprocess.run(["git", "-C", str(repo), "merge-base", "HEAD", ref],
                           text=True, capture_output=True)
        base = r.stdout.strip()
        if r.returncode == 0 and base and base != git(repo, "rev-parse", "HEAD").strip():
            return base
    return git(repo, "rev-list", "--max-parents=0", "HEAD").split()[-1]


def is_noise(text: str) -> str | None:
    t = text.strip().rstrip(".:")
    if not t or t.lower().startswith(("noqa", "type:", "pragma", "eslint", "prettier",
                                      "fmt:", "pylint", "nolint", "ts-", "@ts-", "istanbul",
                                      "todo(", "fixme(", "shellcheck")):
        return None
    if NARRATE.match(t):
        return "narrates"
    if STEP.match(t):
        return "step-numbers"
    if RESTATE.match(t) and len(t.split()) <= 6:
        return "restates the code"
    return None


def added_lines(repo: Path, base: str, skip: list[str]):
    """(commit, path, line, line number in the new file) for every added line in base..HEAD."""
    commits = git(repo, "rev-list", "--reverse", f"{base}..HEAD").split()
    for c in commits:
        diff = git(repo, "show", "--format=", "--unified=0", "--no-color", c)
        path, n = None, 0
        for ln in diff.splitlines():
            if ln.startswith("+++ "):
                p = ln[4:]
                path = None if p == "/dev/null" else p[2:] if p.startswith("b/") else p
                if path and any(fnmatch.fnmatch(path, pat) for pat in skip):
                    path = None
            elif ln.startswith("@@"):
                n = int(re.search(r"\+(\d+)", ln)[1])
            elif path and ln.startswith("+") and not ln.startswith("+++"):
                yield c, path, ln[1:], n
                n += 1


def commit_sizes(repo: Path, base: str, skip: list[str]) -> list[tuple[str, int, str]]:
    out = []
    for c in git(repo, "rev-list", "--reverse", "--no-merges", f"{base}..HEAD").split():
        stat = git(repo, "show", "--format=%s", "--numstat", c).splitlines()
        subject, n = stat[0] if stat else "", 0
        for ln in stat[1:]:
            parts = ln.split("\t")
            if len(parts) == 3 and parts[0].isdigit() and not any(
                    fnmatch.fnmatch(parts[2], pat) for pat in skip):
                n += int(parts[0]) + int(parts[1])
        out.append((c[:7], n, subject))
    return out


def load_settings(repo: Path) -> tuple[list, dict]:
    path = repo / ".ship-proof/staging.toml"
    if not path.exists():
        return [], {}
    with open(path, "rb") as f:
        prof = tomllib.load(f)
    unit = [u.replace("{python}", prof.get("python", sys.executable)) for u in prof.get("unit", [])]
    return unit, prof.get("gate", {})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("repo")
    ap.add_argument("--base")
    ap.add_argument("--install-hook", action="store_true")
    ap.add_argument("--no-unit", action="store_true", help="diff checks only")
    ap.add_argument("--text", help="check this file (- for stdin) for private text, nothing else")
    a = ap.parse_args(argv)
    repo = Path(a.repo).resolve()

    if a.install_hook:
        hook = Path(git(repo, "rev-parse", "--git-path", "hooks").strip())
        hook = (repo / hook if not hook.is_absolute() else hook) / "pre-push"
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} "
                        f"{shlex.quote(str(Path(__file__).resolve()))} \"$(git rev-parse --show-toplevel)\"\n")
        hook.chmod(0o755)
        print(f"installed {hook}")
        return 0

    t0 = time.monotonic()
    unit, cfg = load_settings(repo)
    allow_private = [re.compile(p) for p in cfg.get("allow_private", [])]
    if a.text:
        found = private_text(sys.stdin.read() if a.text == "-" else Path(a.text).read_text(),
                             "the text", allow_private)
        print("\n".join([*found, f"text {'FAIL' if found else 'PASS'}: {len(found)} problem(s)"]))
        return 1 if found else 0
    base = a.base or default_base(repo)
    limit = int(cfg.get("max_commit_lines", 400))
    allow = [re.compile(p) for p in cfg.get("allow_comments", [])]
    strict = cfg.get("comments", "none") != "why"
    skip = DEFAULT_SKIP + list(cfg.get("skip", []))
    problems: list[str] = []
    counts = {"unit_failed": 0, "noise": 0, "big_commits": 0, "secrets": 0, "markers": 0, "private": 0,
              "comment_lines": 0, "code_lines": 0}

    if not a.no_unit:
        for cmd in unit:
            args = [os.path.expanduser(x) for x in shlex.split(cmd)]
            r = subprocess.run(args, cwd=repo, text=True, capture_output=True)
            if r.returncode != 0:
                counts["unit_failed"] += 1
                tail = [x for x in (r.stdout + r.stderr).splitlines() if x.strip()][-1:]
                problems.append(f"K-1 unit failed: {cmd} ({tail[0] if tail else ''})")

    py: dict[tuple[str, str], dict[int, str] | None] = {}
    blocks: dict[tuple[str, str], set[int]] = {}
    for commit, path, line, lineno in added_lines(repo, base, skip):
        if SECRET.search(line):
            counts["secrets"] += 1
            problems.append(f"K-4 secret-like value added in {path} ({commit[:7]})")
        if MARKER.match(line):
            counts["markers"] += 1
            problems.append(f"K-4 conflict marker in {path} ({commit[:7]})")
        kind = private_kind(line, allow_private)
        if kind:
            counts["private"] += 1
            problems.append(f"K-5 {kind} in {path}:{lineno} ({commit[:7]})")
        pattern = COMMENT.get(Path(path).suffix.lower())
        if pattern is None or not line.strip():
            continue
        if Path(path).suffix.lower() == ".py":
            if (commit, path) not in py:
                py[commit, path] = python_comments(repo, commit, path)
            found = py[commit, path]
        else:
            found = None
        if found is not None:
            text = found.get(lineno)
        else:
            m = pattern.match(line)
            if m and line.lstrip().startswith("*"):
                if (commit, path) not in blocks:
                    blocks[commit, path] = block_comment_lines(
                        git(repo, "show", f"{commit}:{path}"), Path(path).suffix.lower())
                if lineno not in blocks[commit, path]:
                    m = None
            text = m.group("text") if m else None
        if text is None:
            counts["code_lines"] += 1
            continue
        counts["comment_lines"] += 1
        if DIRECTIVE.search(line):
            continue
        why = ("comment" if text else None) if strict else is_noise(text)
        if why and not any(p.search(line) for p in allow):
            counts["noise"] += 1
            label = "comment (move it to the commit message)" if strict else f"noise comment ({why})"
            problems.append(f"K-2 {label} in {path} ({commit[:7]}): {text[:80]}")

    for commit in git(repo, "rev-list", "--reverse", f"{base}..HEAD").split():
        found = private_text(git(repo, "show", "-s", "--format=%B", commit),
                             f"the message of {commit[:7]}", allow_private)
        counts["private"] += len(found)
        problems += found

    for c, n, subject in commit_sizes(repo, base, skip):
        if n > limit:
            counts["big_commits"] += 1
            problems.append(f"K-3 commit {c} changes {n} lines (> {limit}): {subject[:60]}. Split it.")

    ok = not problems
    head = git(repo, "rev-parse", "--short", "HEAD").strip()
    entry = {"ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "sha": head,
             "base": base[:7], "ok": ok, "seconds": round(time.monotonic() - t0, 1), **counts}
    log = repo / ".ship-proof/gates.jsonl"
    log.parent.mkdir(exist_ok=True)
    with open(log, "a") as f:
        f.write(json.dumps(entry) + "\n")
    for p in problems:
        print(p)
    density = counts["comment_lines"] / max(1, counts["code_lines"] + counts["comment_lines"])
    print(f"gate {'PASS' if ok else 'FAIL'} {base[:7]}..{head} in {entry['seconds']}s: "
          f"{len(problems)} problem(s), comment density {density:.0%}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
