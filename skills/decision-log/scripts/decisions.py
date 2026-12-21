#!/usr/bin/env python3
"""decisions.py - an append-only decision trail whose evidence is checked.

Usage:
    decisions.py add   REPO PHASE DECISION WHY EVIDENCE RESULT
    decisions.py audit REPO
    decisions.py show  REPO

Log: .ship-proof/decisions.tsv, one row per decision:
    ts  phase  decision  why  evidence  result
Evidence is a pointer, not prose: commit SHAs, repo paths (file or file:line),
URLs, separated by commas or spaces.

audit fails when
  - a row that is committed in git was edited or removed (append-only), or
  - a commit SHA or a path in evidence does not resolve.
Adapted from the show-me-your-work idea in pstack (MIT).
"""
from __future__ import annotations

import datetime as dt
import re
import subprocess
import sys
from pathlib import Path

LOG = ".ship-proof/decisions.tsv"
HEADER = ["ts", "phase", "decision", "why", "evidence", "result"]
SHA = re.compile(r"^[0-9a-f]{7,40}$")
URL = re.compile(r"^https?://")


def clean(cell: str) -> str:
    cell = " ".join(str(cell).replace("\t", " ").split())
    return "'" + cell if cell[:1] in ("=", "+", "-", "@") else cell


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], text=True, capture_output=True)


def add(repo: Path, cells: list[str]) -> int:
    if len(cells) != 5 or not all(c.strip() for c in cells):
        print("add needs: PHASE DECISION WHY EVIDENCE RESULT (all non-empty)")
        return 2
    path = repo / LOG
    path.parent.mkdir(exist_ok=True)
    new = not path.exists()
    with open(path, "a") as f:
        if new:
            f.write("\t".join(HEADER) + "\n")
        ts = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        f.write("\t".join([ts, *map(clean, cells)]) + "\n")
    return 0


def pointers(evidence: str) -> list[str]:
    return [p.strip(".;()") for p in re.split(r"[,\s]+", evidence) if p.strip(".;()")]


def audit(repo: Path) -> int:
    path = repo / LOG
    if not path.exists():
        print("no decision log")
        return 0
    lines = path.read_text().splitlines()
    problems = []
    committed = git(repo, "show", f"HEAD:{LOG}")
    if committed.returncode == 0:
        old = committed.stdout.splitlines()
        if lines[:len(old)] != old:
            first = next((i for i, (a, b) in enumerate(zip(old, lines)) if a != b),
                         min(len(old), len(lines)))
            problems.append(f"row {first} was edited or removed after it was committed; "
                            "append a superseding row instead")
    for n, line in enumerate(lines[1:], 2):
        cells = line.split("\t")
        if len(cells) != len(HEADER):
            problems.append(f"line {n}: {len(cells)} cells, want {len(HEADER)}")
            continue
        for p in pointers(cells[4]):
            if URL.match(p):
                continue
            if SHA.match(p):
                if git(repo, "cat-file", "-e", f"{p}^{{commit}}").returncode != 0:
                    problems.append(f"line {n}: commit {p} not found")
                continue
            file = p.split(":")[0]
            if "/" in file or "." in file:
                if not (repo / file).exists():
                    problems.append(f"line {n}: path {file} not found")
    for p in problems:
        print(p)
    print(f"audit {'PASS' if not problems else 'FAIL'}: {len(lines) - 1} rows, "
          f"{len(problems)} problem(s)")
    return 0 if not problems else 1


def show(repo: Path) -> int:
    path = repo / LOG
    if not path.exists():
        print("no decision log")
        return 0
    rows = [ln.split("\t") for ln in path.read_text().splitlines()]
    widths = [min(40, max(len(r[i]) for r in rows if len(r) > i)) for i in range(len(HEADER))]
    for r in rows:
        print("  ".join(c[:w].ljust(w) for c, w in zip(r, widths)))
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) < 2 or argv[0] not in ("add", "audit", "show"):
        print(__doc__)
        return 2
    repo = Path(argv[1]).resolve()
    return {"add": lambda: add(repo, argv[2:]), "audit": lambda: audit(repo),
            "show": lambda: show(repo)}[argv[0]]()


if __name__ == "__main__":
    sys.exit(main())
