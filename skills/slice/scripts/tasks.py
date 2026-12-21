#!/usr/bin/env python3
"""tasks.py - a task plan whose completion is computed, never claimed.

Usage:
    tasks.py check  REPO            validate .ship-proof/tasks.toml
    tasks.py status REPO [--json]   run every done_when, print the table
    tasks.py next   REPO            the task to work on now
    tasks.py red    REPO ID         prove ID's check fails before starting

Plan format (.ship-proof/tasks.toml):

    goal = "One sentence the human agreed to"

    [[task]]
    id = "T1"
    title = "Log TTFT at the first generated token"
    done_when = "python3 -m pytest -q tests/test_meter.py -k first_token"
    depends = []                         # optional
    timeout = 300                        # optional, seconds

A task is done when its done_when command exits 0 on the current tree.
There is no "done = true" to set by hand.
Exit codes: status 0 = all done, 1 = work left, 2 = invalid plan.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

PLAN = ".ship-proof/tasks.toml"
LOG = ".ship-proof/tasks-log.jsonl"
TASK_KEYS = {"id", "title", "done_when", "depends", "timeout", "notes"}


class PlanError(ValueError):
    pass


def load_plan(repo: Path) -> dict:
    path = repo / PLAN
    try:
        with open(path, "rb") as f:
            plan = tomllib.load(f)
    except FileNotFoundError:
        raise PlanError(f"no plan at {path}") from None
    except tomllib.TOMLDecodeError as e:
        raise PlanError(f"{path}: {e}") from None
    extra = set(plan) - {"goal", "task"}
    if extra:
        raise PlanError(f"unknown top-level key(s) {sorted(extra)}")
    tasks = plan.get("task", [])
    if not tasks:
        raise PlanError("plan has no [[task]]")
    seen: dict[str, dict] = {}
    for i, t in enumerate(tasks, 1):
        extra = set(t) - TASK_KEYS
        if extra:
            raise PlanError(f"task #{i}: unknown key(s) {sorted(extra)}")
        for key in ("id", "title", "done_when"):
            if not str(t.get(key, "")).strip():
                raise PlanError(f"task #{i}: missing '{key}' (every task needs a check)")
        if t["id"] in seen:
            raise PlanError(f"duplicate task id {t['id']}")
        seen[t["id"]] = t
    for t in tasks:
        for d in t.get("depends", []):
            if d not in seen:
                raise PlanError(f"{t['id']} depends on unknown task {d}")
    state: dict[str, int] = {}

    def visit(tid: str, path: list[str]) -> None:
        if state.get(tid) == 1:
            raise PlanError("dependency cycle: " + " -> ".join(path + [tid]))
        if state.get(tid) == 2:
            return
        state[tid] = 1
        for d in seen[tid].get("depends", []):
            visit(d, path + [tid])
        state[tid] = 2

    for tid in seen:
        visit(tid, [])
    return plan


def sha(repo: Path) -> str:
    r = subprocess.run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
                       text=True, capture_output=True)
    return r.stdout.strip() or "-"


# Output that means the check never reached the behaviour it is meant to test.
BROKEN = re.compile(r"has no attribute '?test|Ran 0 tests|no tests ran|collected 0 items|"
                    r"ModuleNotFoundError|ImportError|SyntaxError|can't open file|"
                    r"No such file or directory|command not found|not found: |syntax error|"
                    r"unexpected EOF|unterminated|: not found$", re.I | re.M)


def run_check(repo: Path, task: dict, full: bool = False) -> tuple[bool, str]:
    try:
        r = subprocess.run(task["done_when"], shell=True, cwd=repo, text=True,
                           capture_output=True, timeout=float(task.get("timeout", 300)))
    except subprocess.TimeoutExpired:
        return False, "timed out"
    out = r.stdout + r.stderr
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    return r.returncode == 0, out if full else (lines[-1] if lines else "")[:200]


def log(repo: Path, entries: list[dict]) -> None:
    path = repo / LOG
    path.parent.mkdir(exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    commit = sha(repo)
    with open(path, "a") as f:
        for e in entries:
            f.write(json.dumps({"ts": now, "sha": commit, **e}) + "\n")


def history(repo: Path) -> list[dict]:
    path = repo / LOG
    if not path.exists():
        return []
    return [json.loads(ln) for ln in path.read_text().splitlines() if ln.strip()]


def status(repo: Path, plan: dict) -> list[dict]:
    reds = {e["task"] for e in history(repo) if e.get("state") == "red"}
    rows = []
    for t in plan["task"]:
        ok, detail = run_check(repo, t)
        rows.append({"task": t["id"], "title": t["title"], "state": "done" if ok else "open",
                     "proven": t["id"] in reds, "detail": detail,
                     "depends": t.get("depends", [])})
    log(repo, [{"task": r["task"], "state": r["state"], "proven": r["proven"]} for r in rows])
    return rows


def next_task(rows: list[dict]) -> dict | None:
    done = {r["task"] for r in rows if r["state"] == "done"}
    for r in rows:
        if r["state"] != "done" and all(d in done for d in r["depends"]):
            return r
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=["check", "status", "next", "red"])
    ap.add_argument("repo")
    ap.add_argument("id", nargs="?")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    repo = Path(a.repo).resolve()
    try:
        plan = load_plan(repo)
    except PlanError as e:
        print(f"invalid plan: {e}")
        return 2

    if a.cmd == "check":
        print(f"plan ok: {len(plan['task'])} tasks")
        return 0

    if a.cmd == "red":
        task = next((t for t in plan["task"] if t["id"] == a.id), None)
        if not task:
            print(f"no task {a.id}")
            return 2
        ok, out = run_check(repo, task, full=True)
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        detail = (lines[-1] if lines else "")[:200]
        if ok:
            print(f"{a.id}: check already passes, so it proves nothing yet. "
                  f"Make done_when fail until the work is done. ({detail})")
            return 1
        if bad := BROKEN.search(out):
            line = next((ln for ln in lines if bad.group(0) in ln), detail)[:200]
            print(f"{a.id}: the check is broken, not red: {line}\n"
                  "Fix done_when so it runs the test and fails on the missing behaviour.")
            return 1
        log(repo, [{"task": a.id, "state": "red", "detail": detail}])
        print(f"{a.id}: red recorded ({detail})")
        return 0

    rows = status(repo, plan)
    if a.cmd == "next":
        nxt = next_task(rows)
        print(json.dumps(nxt) if a.json else
              (f"{nxt['task']}: {nxt['title']}" if nxt else "all tasks done"))
        return 0 if nxt is None else 1

    done = sum(r["state"] == "done" for r in rows)
    if a.json:
        print(json.dumps({"goal": plan.get("goal", ""), "done": done, "total": len(rows),
                          "tasks": rows}, ensure_ascii=False))
    else:
        print(f"goal: {plan.get('goal', '-')}\n{done}/{len(rows)} done")
        for r in rows:
            flag = "" if r["proven"] or r["state"] != "done" else "  (unproven: no red recorded)"
            print(f"  [{'x' if r['state'] == 'done' else ' '}] {r['task']} {r['title']}{flag}"
                  + (f"  -- {r['detail']}" if r["state"] != "done" and r["detail"] else ""))
    return 0 if done == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
