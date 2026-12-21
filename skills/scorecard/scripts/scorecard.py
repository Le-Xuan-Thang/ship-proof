#!/usr/bin/env python3
"""scorecard.py - measure a working session from its traces, keep the numbers, flag drift.

Usage:
    scorecard.py REPO [--since ISO_TIME|REF] [--session NAME] [--asks N] [--dry-run]

Reads only what the session left behind: git history since --since (default:
the last scorecard, else 24 h ago), .ship-proof/gates.jsonl, staging reports in
.ship-proof/runs/, .ship-proof/tasks-log.jsonl, and deploy records. The single
hand-entered number is --asks: how many times the human had to be asked.

Writes one row to .ship-proof/metrics.tsv and .ship-proof/scorecards/<time>.md
(with the change versus the previous row). Flags name the rule or check to add.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import fnmatch
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "gate" / "scripts"))
import gate  # noqa: E402  generated files count as they do in the gate

FIELDS = ["ts", "session", "since", "head", "commits", "lines_changed", "max_commit_lines",
          "fix_commits", "rework_ratio", "test_lines_added", "test_share", "gate_runs",
          "gate_pass_rate", "noise_comments", "staging_runs", "staging_first_pass",
          "staging_pass_rate", "staging_checks", "tasks_total", "tasks_done",
          "tasks_unproven", "deploys", "rollbacks", "human_asks"]

# Threshold, direction, and what to do when crossed.
RULES = {
    "staging_first_pass": (0.8, "min", "Bugs reach staging: add the missing unit or mock-level "
                           "test for each staging failure before fixing it."),
    "rework_ratio": (0.3, "max", "Too many fix commits: write the failing test first and "
                     "slice tasks smaller."),
    "max_commit_lines": (400, "max", "A commit is too big to review: split by task."),
    "noise_comments": (0, "max", "Noise comments were committed: install the gate as pre-push "
                       "hook (gate.py --install-hook)."),
    "tasks_unproven": (0, "max", "Tasks went green without a recorded red: run "
                       "`tasks.py red ID` before starting each task."),
    "gate_pass_rate": (0.7, "min", "The gate fails often: run it before every commit, not "
                       "only before push."),
    "test_share": (0.2, "min", "Little test code for the code added: every task needs a "
                   "check that fails first."),
}

TEST_PATH = re.compile(r"(^|/)(tests?|spec|__tests__)/|(^|/)test_[^/]+$|_test\.\w+$|\.(test|spec)\.\w+$")


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], text=True, capture_output=True,
                          check=True).stdout


def parse_time(s: str) -> dt.datetime:
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def previous_rows(repo: Path) -> list[dict]:
    path = repo / ".ship-proof/metrics.tsv"
    if not path.exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def resolve_since(repo: Path, since: str | None, rows: list[dict]) -> tuple[dt.datetime, str | None]:
    """(time, ref) - ref is set when --since names a commit."""
    if since:
        try:
            return parse_time(since), None
        except ValueError:
            ts = git(repo, "show", "-s", "--format=%cI", since).strip()
            return parse_time(ts), since
    if rows:
        return parse_time(rows[-1]["ts"]), None
    return dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=24), None


def measure(repo: Path, since: dt.datetime, ref: str | None, asks: int) -> dict:
    sp = repo / ".ship-proof"
    rng = [f"{ref}..HEAD"] if ref else ["HEAD", f"--since={since.isoformat()}"]
    commits = git(repo, "log", "--format=%H%x09%s", *rng).splitlines()
    sizes, fixes, test_lines, all_lines = [], 0, 0, 0
    for line in commits:
        sha, _, subject = line.partition("\t")
        if re.match(r"^(fix|revert)\b|^Revert ", subject, re.I):
            fixes += 1
        n = 0
        for st in git(repo, "show", "--format=", "--numstat", sha).splitlines():
            parts = st.split("\t")
            if len(parts) == 3 and parts[0].isdigit() and not any(
                    fnmatch.fnmatch(parts[2], pat) for pat in gate.DEFAULT_SKIP):
                n += int(parts[0]) + int(parts[1])
                all_lines += int(parts[0])
                if TEST_PATH.search(parts[2]):
                    test_lines += int(parts[0])
        sizes.append(n)

    def recent(rows: list[dict], key: str = "ts") -> list[dict]:
        return [r for r in rows if key in r and parse_time(r[key]) >= since]

    gates = recent(jsonl(sp / "gates.jsonl"))
    staging = []
    for f in sorted((sp / "runs").glob("*.json")) if (sp / "runs").exists() else []:
        try:
            d = json.loads(f.read_text())
        except json.JSONDecodeError:
            continue
        if d.get("kind") == "verify-staging" and parse_time(d["started"]) >= since:
            staging.append(d)
    # First pass: the first staging run of each SHA passed.
    first: dict[str, bool] = {}
    for d in sorted(staging, key=lambda d: d["started"]):
        first.setdefault(d["sha"], bool(d["ok"]))
    deploy_files = [f for f in (sp / "runs").glob("*deploy*")] if (sp / "runs").exists() else []
    deploys = rollbacks = 0
    for f in deploy_files:
        m = re.match(r"(\d{8})-(\d{6})", f.name)
        if m and dt.datetime.strptime("".join(m.groups()), "%Y%m%d%H%M%S").replace(
                tzinfo=dt.timezone.utc) >= since:
            deploys += 1
            rollbacks += "rollback: yes" in f.read_text().lower() or "rolled back" in f.read_text().lower()
    tasks = recent(jsonl(sp / "tasks-log.jsonl"))
    latest: dict[str, dict] = {}
    for e in tasks:
        if e.get("state") in ("done", "open"):
            latest[e["task"]] = e
    head = git(repo, "rev-parse", "--short", "HEAD").strip()
    ratio = lambda a, b: round(a / b, 2) if b else ""  # noqa: E731
    return {
        "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "since": since.isoformat(timespec="seconds"), "head": head,
        "commits": len(commits), "lines_changed": sum(sizes),
        "max_commit_lines": max(sizes, default=0), "fix_commits": fixes,
        "rework_ratio": ratio(fixes, len(commits)),
        "test_lines_added": test_lines, "test_share": ratio(test_lines, all_lines),
        "gate_runs": len(gates), "gate_pass_rate": ratio(sum(g["ok"] for g in gates), len(gates)),
        "noise_comments": sum(g.get("noise", 0) for g in gates[-1:]),
        "staging_runs": len(staging),
        "staging_first_pass": ratio(sum(first.values()), len(first)),
        "staging_pass_rate": ratio(sum(d["ok"] for d in staging), len(staging)),
        "staging_checks": sum(len(d.get("checks", [])) for d in staging[-1:]),
        "tasks_total": len(latest),
        "tasks_done": sum(e["state"] == "done" for e in latest.values()),
        "tasks_unproven": sum(e["state"] == "done" and not e.get("proven") for e in latest.values()),
        "deploys": deploys, "rollbacks": rollbacks, "human_asks": asks,
    }


def flags(row: dict) -> list[str]:
    out = []
    for key, (limit, kind, advice) in RULES.items():
        v = row.get(key)
        if v in ("", None):
            continue
        v = float(v)
        if (kind == "min" and v < limit) or (kind == "max" and v > limit):
            out.append(f"**{key} = {row[key]}** (want {'≥' if kind == 'min' else '≤'} {limit}). {advice}")
    return out


def delta(cur, prev) -> str:
    try:
        d = float(cur) - float(prev)
    except (TypeError, ValueError):
        return ""
    return "" if d == 0 else f"{d:+.2f}".rstrip("0").rstrip(".")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("repo")
    ap.add_argument("--since")
    ap.add_argument("--session", default="")
    ap.add_argument("--asks", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    repo = Path(a.repo).resolve()
    rows = previous_rows(repo)
    since, ref = resolve_since(repo, a.since, rows)
    row = {"session": a.session, **measure(repo, since, ref, a.asks)}
    prev = rows[-1] if rows else {}
    found = flags(row)

    md = [f"# Scorecard {row['ts']}" + (f" ({a.session})" if a.session else ""), "",
          f"Range: since {row['since']} → `{row['head']}`", "",
          "| Metric | Value | Δ vs previous |", "|---|---|---|"]
    md += [f"| {k} | {row[k]} | {delta(row[k], prev.get(k))} |" for k in FIELDS[4:]]
    md += ["", "## Flags", ""] + ([f"- {f}" for f in found] or ["- none"])
    md += ["", "Turn each flag into a rule, a check or a gate setting before the next session."]
    text = "\n".join(md) + "\n"
    print(text)
    if a.dry_run:
        return 0
    sp = repo / ".ship-proof"
    (sp / "scorecards").mkdir(parents=True, exist_ok=True)
    stamp = row["ts"][:19].replace(":", "").replace("-", "")
    (sp / "scorecards" / f"{stamp}.md").write_text(text)
    path = sp / "metrics.tsv"
    new = not path.exists()
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, FIELDS, delimiter="\t", extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow(row)
    return 0


if __name__ == "__main__":
    sys.exit(main())
