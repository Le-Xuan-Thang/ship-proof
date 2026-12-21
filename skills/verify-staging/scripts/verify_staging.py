#!/usr/bin/env python3
"""verify_staging.py - prove the committed HEAD works before anyone deploys it.

Usage:
    verify_staging.py REPO [--profile PATH] [--tag TAG ...] [--browser]
                      [--allow-dirty] [--keep] [--runs-dir DIR]

Reads REPO/.ship-proof/staging.toml (see docs/profile.md), then:

  1. refuses a dirty working tree: what is tested is exactly what ships  (G-1)
  2. exports HEAD with `git archive` into a private scratch dir
  3. runs the unit suites on that export                                 (G-3)
  4. copies each live SQLite database with the backup API                (G-2)
  5. runs the project's setup hook (migrations, test users, keys)
  6. starts the services on loopback staging ports, waits for health     (G-2)
  7. runs the project's checks against real dependencies
  8. optionally drives real Chrome on desktop + mobile                   (G-5)
  9. scans service logs for tracebacks                                   (G-4)
 10. always tears down, deletes the database copies, and writes a report (G-6, G-7)

Hooks talk back with JSON lines on stdout:
    {"check": {"code": "API-1", "name": "...", "ok": true, "detail": "..."}}
    {"env": {"STAGING_KEY": "..."}}    # secrets for later steps; redacted from reports
A check command that prints no check lines becomes one check from its exit code.

Exit code: 0 all checks passed, 1 a check failed, 2 refused to start.
Standard library only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shlex
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve()
PROFILE = ".ship-proof/staging.toml"


# ------------------------------------------------------------------ profile

KEYS = {
    "": {"name", "python", "unit", "setup", "runs_dir", "database", "service", "check", "browser",
         "gate"},
    "database": {"name", "live"},
    "service": {"name", "cmd", "cwd", "port", "health", "env", "start_timeout"},
    "check": {"name", "code", "cmd", "tag", "timeout"},
    "browser": {"base", "pages", "cookie", "layout"},
    "browser.layout": {"primary", "max_primary", "title_max", "min_tap", "controls", "overlays"},
}


def load_profile(path: Path) -> dict:
    with open(path, "rb") as f:
        prof = tomllib.load(f)
    # Unknown keys are errors, not ignored: in TOML a top-level key written after
    # a [[table]] header silently joins that table.
    sections = {"": [prof], "browser": [prof.get("browser", {})],
                "browser.layout": [prof.get("browser", {}).get("layout", {})],
                **{k: prof.get(k, []) for k in ("database", "service", "check")}}
    for section, items in sections.items():
        for item in items:
            extra = set(item) - KEYS[section]
            if extra:
                where = f"[[{section}]] " if section else ""
                raise ValueError(f"{path}: unknown key(s) {where}{sorted(extra)}; allowed: "
                                 f"{sorted(KEYS[section])}")
    for key in ("name",):
        if key not in prof:
            raise ValueError(f"{path}: missing '{key}'")
    for i, chk in enumerate(prof.get("check", [])):
        if "cmd" not in chk:
            raise ValueError(f"{path}: check #{i + 1} missing 'cmd'")
    for i, svc in enumerate(prof.get("service", [])):
        for key in ("name", "cmd", "port", "health"):
            if key not in svc:
                raise ValueError(f"{path}: service #{i + 1} missing '{key}'")
        if not 1024 < int(svc["port"]) < 65536:
            raise ValueError(f"{path}: service {svc['name']} port out of range")
    return prof


def expand(value: str, ctx: dict) -> str:
    """{src} {scratch} {python} {db.NAME} {port.NAME} and ~ / $VARS."""
    return os.path.expanduser(os.path.expandvars(value.format_map(ctx)))


def argv(value: str | list[str], ctx: dict) -> list[str]:
    parts = value if isinstance(value, list) else shlex.split(value)
    return [expand(p, ctx) for p in parts]


# ------------------------------------------------------------------ report

class Report:
    def __init__(self) -> None:
        self.checks: list[dict] = []
        self.secrets: list[str] = []

    def redact(self, text: str) -> str:
        for s in self.secrets:
            if s and len(s) >= 6:
                text = text.replace(s, "[redacted]")
        return text

    def add(self, code: str, name: str, ok: bool, detail: str = "") -> bool:
        detail = self.redact(str(detail))[:400]
        self.checks.append({"code": code, "name": name, "ok": bool(ok), "detail": detail})
        print(f"  [{'PASS' if ok else 'FAIL'}] {code} {name}" + (f": {detail}" if detail else ""),
              flush=True)
        return bool(ok)

    @property
    def ok(self) -> bool:
        return bool(self.checks) and all(c["ok"] for c in self.checks)


def parse_hook_output(stdout: str) -> tuple[list[dict], dict[str, str]]:
    """Check and env lines from a hook's stdout; anything else is ignored."""
    checks, env = [], {}
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj.get("check"), dict):
            checks.append(obj["check"])
        if isinstance(obj.get("env"), dict):
            env.update({str(k): str(v) for k, v in obj["env"].items()})
    return checks, env


def last_line(text: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return lines[-1] if lines else ""


# ------------------------------------------------------------------ helpers

def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], text=True, capture_output=True,
                          check=True).stdout.strip()


def port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def http_status(url: str, timeout: float = 3) -> int | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except (urllib.error.URLError, OSError):
        return None


def wait_healthy(url: str, seconds: float, proc: subprocess.Popen) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if proc.poll() is not None:
            return False
        status = http_status(url, 2)
        if status is not None and status < 500:
            return True
        time.sleep(0.3)
    return False


def table_counts(db_path: Path) -> dict[str, int]:
    db = sqlite3.connect(db_path)
    try:
        names = [r[0] for r in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        return {n: db.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in names}
    finally:
        db.close()


def copy_db(src: Path, dst: Path) -> None:
    """Consistent, private copy of a live (possibly WAL) SQLite database."""
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    d = sqlite3.connect(dst)
    try:
        s.backup(d)
    finally:
        s.close()
        d.close()
    os.chmod(dst, 0o600)


def stop(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        if p.poll() is None:
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
    for p in procs:
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)


# ------------------------------------------------------------------ main

def main(args: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("repo")
    ap.add_argument("--profile", help=f"default: REPO/{PROFILE}")
    ap.add_argument("--tag", action="append", default=[], help="also run checks with this tag")
    ap.add_argument("--browser", action="store_true", help="desktop + mobile check in Chrome")
    ap.add_argument("--allow-dirty", action="store_true")
    ap.add_argument("--keep", action="store_true", help="keep scratch dir (databases still deleted)")
    ap.add_argument("--runs-dir")
    a = ap.parse_args(args)

    repo = Path(a.repo).resolve()
    try:
        prof = load_profile(Path(a.profile) if a.profile else repo / PROFILE)
    except (OSError, ValueError, tomllib.TOMLDecodeError) as e:
        print(f"refusing: bad profile: {e}")
        return 2
    sha = git(repo, "rev-parse", "--short", "HEAD")
    dirty = git(repo, "status", "--porcelain", "--untracked-files=no")
    if dirty and not a.allow_dirty:  # G-1
        print(f"refusing: {repo} has uncommitted changes; commit them or pass --allow-dirty\n{dirty}")
        return 2
    busy = [s["port"] for s in prof.get("service", []) if not port_free(int(s["port"]))]
    if busy:  # G-2
        print(f"refusing: staging ports already in use: {busy}")
        return 2

    print(f"=== verify-staging {prof['name']} @ {sha}"
          + (" (dirty tree: HEAD is what gets tested)" if dirty else ""))
    started = dt.datetime.now(dt.timezone.utc)
    base = os.environ.get("SHIP_PROOF_SCRATCH") or None
    if base:
        Path(base).mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix=f"staging-{prof['name']}-", dir=base))
    os.chmod(scratch, 0o700)
    rep = Report()
    procs: list[subprocess.Popen] = []

    def cleanup() -> None:  # G-6
        stop(procs)
        for f in scratch.rglob("*.db*"):
            f.unlink(missing_ok=True)
        if not a.keep:
            shutil.rmtree(scratch, ignore_errors=True)

    def on_signal(signum, _frame):
        cleanup()
        sys.exit(128 + signum)

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)
    try:
        run(a, prof, repo, sha, scratch, procs, rep)
    except Exception as e:  # a crash is a failed run that still reports
        rep.add("G-0", "run finished", False, f"{type(e).__name__}: {e}")
    finally:
        cleanup()

    runs = Path(a.runs_dir or prof.get("runs_dir") and expand(prof["runs_dir"], {})
                or repo / ".ship-proof/runs")
    write_report(runs, prof["name"], sha, bool(dirty), started, a, rep)
    return 0 if rep.ok else 1


def run(a, prof: dict, repo: Path, sha: str, scratch: Path, procs: list, rep: Report) -> None:
    src = scratch / "src"
    src.mkdir()
    tar = subprocess.run(["git", "-C", str(repo), "archive", "HEAD"], capture_output=True, check=True)
    subprocess.run(["tar", "-x", "-C", str(src)], input=tar.stdout, check=True)

    dbs = {d["name"]: scratch / f"{d['name']}.db" for d in prof.get("database", [])}
    ports = {s["name"]: int(s["port"]) for s in prof.get("service", [])}
    ctx = {"src": str(src), "scratch": str(scratch),
           "python": os.path.expanduser(prof.get("python", sys.executable)),
           "db": SimpleNamespace(**{k: str(v) for k, v in dbs.items()}),
           "port": SimpleNamespace(**{k: str(v) for k, v in ports.items()})}
    env = {**os.environ, "STAGING_SRC": str(src), "STAGING_SCRATCH": str(scratch),
           **{f"STAGING_DB_{k.upper()}": str(v) for k, v in dbs.items()},
           **{f"STAGING_PORT_{k.upper()}": str(v) for k, v in ports.items()}}
    tags = set(a.tag)

    # G-3 unit suites on the exported HEAD.
    for cmd in prof.get("unit", []):
        r = subprocess.run(argv(cmd, ctx), cwd=src, env=env, text=True, capture_output=True,
                           timeout=1800)
        rep.add("G-3", f"unit {cmd if isinstance(cmd, str) else ' '.join(cmd)}",
                r.returncode == 0, last_line(r.stdout + r.stderr))

    # G-2 private copies of live databases.
    for d in prof.get("database", []):
        live = Path(expand(d["live"], ctx))
        copy_db(live, dbs[d["name"]])
        counts = table_counts(dbs[d["name"]])
        rep.add("G-2", f"copied database {d['name']}", True,
                f"{len(counts)} tables, {sum(counts.values())} rows")

    # Setup hook: migrations, test identities. Its env lines feed later steps.
    if prof.get("setup"):
        r = subprocess.run(argv(prof["setup"], ctx), cwd=src, env=env, text=True,
                           capture_output=True, timeout=600)
        checks, extra = parse_hook_output(r.stdout)
        rep.secrets += list(extra.values())
        env.update(extra)
        for c in checks:
            rep.add(c.get("code", "SETUP"), c.get("name", "setup"), c.get("ok"), c.get("detail", ""))
        if not rep.add("G-2", "setup hook", r.returncode == 0,
                       "" if r.returncode == 0 else last_line(r.stderr or r.stdout)):
            return

    # G-2 services on loopback ports.
    for svc in prof.get("service", []):
        senv = {**env, **{k: expand(str(v), ctx) for k, v in svc.get("env", {}).items()}}
        with open(scratch / f"{svc['name']}.log", "w") as log:  # the child keeps its own fd
            p = subprocess.Popen(argv(svc["cmd"], ctx), cwd=src / svc.get("cwd", "."), env=senv,
                                 stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        procs.append(p)
        url = expand(svc["health"], ctx)
        if not rep.add("G-2", f"service {svc['name']} healthy", wait_healthy(
                url, float(svc.get("start_timeout", 30)), p), url):
            tail = (scratch / f"{svc['name']}.log").read_text()[-300:]
            rep.add("G-2", f"service {svc['name']} log tail", False, tail)
            return

    # Project checks against real dependencies.
    for chk in prof.get("check", []):
        if chk.get("tag") and chk["tag"] not in tags:
            continue
        label = chk.get("name", chk["cmd"] if isinstance(chk["cmd"], str) else " ".join(chk["cmd"]))
        try:
            r = subprocess.run(argv(chk["cmd"], ctx), cwd=src, env=env, text=True,
                               capture_output=True, timeout=float(chk.get("timeout", 900)))
        except subprocess.TimeoutExpired:
            rep.add(chk.get("code", "CHK"), label, False, "timed out")
            continue
        checks, _ = parse_hook_output(r.stdout)
        for c in checks:
            rep.add(c.get("code", chk.get("code", "CHK")), c.get("name", label), c.get("ok"),
                    c.get("detail", ""))
        if not checks or r.returncode != 0:
            rep.add(chk.get("code", "CHK"), label, r.returncode == 0,
                    last_line(r.stdout) or last_line(r.stderr))

    # G-5 real browser.
    if a.browser and prof.get("browser"):
        ok, detail, layout = browser(prof["browser"], ctx, env, scratch, a, prof, rep)
        rep.add("G-5", "browser desktop + mobile", ok, detail)
        for u in layout:
            rep.add(u["code"], u["name"], u["ok"], u["detail"])

    # G-4 service logs.
    for svc in prof.get("service", []):
        text = (scratch / f"{svc['name']}.log").read_text(errors="replace")
        bad = [ln for ln in text.splitlines() if "Traceback" in ln]
        rep.add("G-4", f"no tracebacks in {svc['name']} log", not bad, f"{len(bad)} found" if bad else "")


def browser(cfg: dict, ctx: dict, env: dict, scratch: Path, a, prof: dict, rep: Report):
    shots = scratch / "shots"
    shots.mkdir()
    spec = {"base": expand(cfg["base"], ctx), "pages": cfg.get("pages", ["/"]),
            "cookie": cfg.get("cookie"), "layout": cfg.get("layout", {})}
    benv = {**env, "SHIP_PROOF_BROWSER": json.dumps(spec)}
    r = subprocess.run(["uv", "run", "-q", "--with", "playwright", "python", "-I",
                        str(HERE.parent / "browser_check.py"), str(shots)],
                       env=benv, text=True, capture_output=True, timeout=600)
    try:
        res = json.loads(last_line(r.stdout))
    except json.JSONDecodeError:
        res = {"ok": False, "detail": (r.stdout + r.stderr)[-300:]}
    runs = Path(a.runs_dir or prof.get("runs_dir") and expand(prof["runs_dir"], {})
                or Path(a.repo).resolve() / ".ship-proof/runs")
    keep = runs / "shots" / git(Path(a.repo).resolve(), "rev-parse", "--short", "HEAD")
    keep.mkdir(parents=True, exist_ok=True)
    for f in shots.glob("*.png"):
        shutil.copy2(f, keep / f.name)
    return bool(res.get("ok")), f"{res.get('detail', '')} (shots: {keep})", res.get("layout", [])


def write_report(runs: Path, name: str, sha: str, dirty: bool, started, a, rep: Report) -> None:
    runs.mkdir(parents=True, exist_ok=True)
    stem = f"{started:%Y%m%d-%H%M%S}-staging-{name}-{sha}"
    data = {"kind": "verify-staging", "profile": name, "sha": sha, "dirty": dirty, "ok": rep.ok,
            "started": started.isoformat(timespec="seconds"),
            "finished": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "options": {"browser": a.browser, "tags": a.tag}, "checks": rep.checks}
    (runs / f"{stem}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    md = [f"# verify-staging {name} @ {sha}: {'PASS' if rep.ok else 'FAIL'}", "",
          f"- Ran: {data['started']} → {data['finished']}",
          f"- Options: browser={a.browser}, tags={a.tag or '-'}, dirty={dirty}", "",
          "| Code | Check | Result | Detail |", "|---|---|---|---|"]
    md += [f"| {c['code']} | {c['name']} | {'PASS' if c['ok'] else '**FAIL**'} | "
           f"{c['detail'].replace('|', '/')} |" for c in rep.checks]
    (runs / f"{stem}.md").write_text("\n".join(md) + "\n")
    passed = sum(c["ok"] for c in rep.checks)
    print(f"\n{'PASS' if rep.ok else 'FAIL'}: {passed}/{len(rep.checks)}  report: {runs / stem}.md")


if __name__ == "__main__":
    sys.exit(main())
