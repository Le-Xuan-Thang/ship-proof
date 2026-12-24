# ship-proof

**Evidence before deploy.** Skills that make a coding agent prove a change works
against real data and real dependencies, before it is allowed to say "done" or
ask to ship.

```
unit tests ✓   mocks ✓   "looks good, shall I deploy?"      ← where agents usually stop
                                   │
                                   ▼
            ship-proof: run the exact commit, on a copy of live data,
            against the real upstreams, in a real browser, and write it down
```

---

## Why

A coding agent finishes a feature. The unit tests pass. The integration tests
against a mock pass. It reports success and offers to deploy.

Then someone runs the change once against the real model server, and the new
"time to first token" metric reads **15 ms** for a prompt that takes **850 ms**
to start. The gateway sends keep-alive comments while the model reads the
prompt, and the mock never did. Every number on the new dashboard would have
been wrong from the first request.

Nothing in that story is unusual. Mocks encode what you already believe about
your dependencies; the bugs live in what you don't. Moving testing earlier
("shift left") only helps if *earlier* includes the real thing.

ship-proof turns "please test against the real thing first" from a request you
have to remember into a step the agent cannot skip.

## The loop

```mermaid
flowchart LR
    F["frame<br/><i>goal, run existing tests</i>"] --> S["slice<br/><i>tasks with checks</i>"]
    S --> R["red<br/><i>check fails</i>"] --> B["build"] --> G["green<br/><i>computed</i>"] --> K["gate<br/><i>seconds</i>"] --> C["commit"]
    C -- next task --> R
    C --> V["verify-staging<br/><i>real deps</i>"] --> D["deploy<br/><i>smoke, rollback</i>"] --> M["scorecard<br/><i>numbers, flags</i>"] --> E["evolve<br/><i>flags → checks</i>"]
    V -- FAIL --> R
    E -. "rules, checks" .-> S
    H(["human"]) -. "goal, hard calls, final gate" .-> F
```

Every arrow is a script with an exit code, so the agent can run the whole loop
by itself and stop only for decisions that are genuinely the human's.
Architecture in C4 (context, containers, components, a session sequence):
[docs/architecture.md](docs/architecture.md).

## Skills

| Skill | What it does | Script |
|---|---|---|
| [`ship-loop`](skills/ship-loop/SKILL.md) | Runs the whole loop above; decides when to ask the human | — |
| [`engineering-rules`](skills/engineering-rules/SKILL.md) | 19 rules (evidence, comments, commits, interface, asking), each tied to a check | — |
| [`slice`](skills/slice/SKILL.md) | Breaks work into tasks whose completion is **computed** from a command, with red-before-green proof | `tasks.py` |
| [`gate`](skills/gate/SKILL.md) | Local gate in seconds: unit suites, no comments in code, commit size, secrets. Replaces slow CI loops | `gate.py` |
| [`verify-staging`](skills/verify-staging/SKILL.md) | Runs the exact commit against live-data copies, real upstreams and real Chrome | `verify_staging.py` |
| [`design-review`](skills/design-review/SKILL.md) | Critiques every changed screen (space, placement, reference, AI slop) and measures layout rules U-1..U-6 in Chrome | `layout_rules.js` |
| [`scorecard`](skills/scorecard/SKILL.md) | Measures each session from its traces, keeps the trend, turns flags into new checks | `scorecard.py` |
| [`decision-log`](skills/decision-log/SKILL.md) | Append-only decision trail; audit fails on edited history or evidence that does not resolve | `decisions.py` |
| deploy-service | Backup, deploy, smoke-test what the CDN serves, roll back by itself | planned |

## What you get

### `verify-staging` in detail

One command runs the commit that would ship, end to end, without touching production:

1. **Exactly what ships.** Exports `HEAD` with `git archive` and refuses a dirty tree.
2. **Real data, safely.** Copies each live SQLite database with the online backup
   API (consistent under WAL), privately (`0600`), and always deletes the copy.
3. **Real dependencies.** Starts your services on loopback staging ports, pointed
   at the real model servers and upstream APIs.
4. **Your checks, your codes.** Runs project checks that report as JSON lines,
   each with a stable code tied to the bug or requirement it guards. Any
   existing test script works as is: no JSON means pass/fail by exit code.
5. **A real browser.** Opens every page in Chrome on desktop and mobile, and fails
   on console errors, uncaught exceptions and horizontal overflow. Screenshots are kept.
6. **A paper trail.** Writes `.ship-proof/runs/<time>-staging-<name>-<sha>.{md,json}`,
   with secrets redacted, and exits non-zero on any failure.

Sample report:

| Code | Check | Result | Detail |
|---|---|---|---|
| MIG-1 | migration keeps every row | PASS | 12 tables, 64 rows |
| API-2 | /v1/messages stream | PASS | status=200 lines=122 |
| LOG-3 | TTFT measures real tokens on a long prompt | PASS | 12048 tokens: ttft=827ms of 987ms |
| USE-1 | usage counts every request | PASS | +7 for 7 |
| G-5 | browser desktop + mobile | PASS | 6 pages × 2 viewports |
| G-4 | no tracebacks in service logs | PASS | |

### `deploy-service`, planned

Deploys only a SHA that has a PASS staging report from the last 24 h. It backs up
the databases (with an integrity check), installs, restarts in order, runs smoke
checks against the public endpoints (including byte-comparing CDN-served assets with
the installed files: a CDN can serve last release's stylesheet for hours), and
**rolls back by itself** (code, and data if the schema moved) when a smoke check fails. See [docs/acceptance.md](docs/acceptance.md).

## Quick start

**1. Install the plugin** (Claude Code):

```
/plugin marketplace add OWNER/ship-proof        # this repository
/plugin install ship-proof@ship-proof
```

Or point the marketplace at a local clone: `/plugin marketplace add /path/to/ship-proof`.

**2. Describe your staging setup** in `<your repo>/.ship-proof/staging.toml`:

```toml
name = "dashboard"
python = "~/.venvs/dashboard/bin/python"
unit = ["{python} -m pytest -q tests/unit"]
setup = "{python} scripts/staging/setup.py {db.main}"   # emits test keys as redacted env

[[database]]
name = "main"
live = "/srv/dashboard/data/app.db"

[[service]]
name = "api"
cmd = "{python} -m uvicorn app:app --host 127.0.0.1 --port {port.api}"
port = 8392
health = "http://127.0.0.1:{port.api}/healthz"
env = { DATABASE = "{db.main}", MODEL_URL = "http://127.0.0.1:8081" }

[[check]]
name = "real requests, logs, usage"
cmd = "{python} scripts/staging/checks.py"

[browser]
base = "http://127.0.0.1:{port.api}"
pages = ["/", "/usage", "/logs"]
cookie = { name = "session", env = "STAGING_SESSION" }
```

Full reference: [docs/profile.md](docs/profile.md). Annotated example:
[examples/staging.toml](examples/staging.toml).

**3. Ask your agent to verify**, or run it yourself:

```bash
python3 skills/verify-staging/scripts/verify_staging.py /path/to/repo --browser
```

## How checks talk back

Checks are plain programs. Print JSON lines and they become report rows:

```python
print(json.dumps({"check": {"code": "LOG-3", "name": "TTFT on a long prompt",
                            "ok": ttft_ms >= 100, "detail": f"{ttft_ms} ms"}}))
```

The `setup` hook can hand secrets to later steps; they are exported as env and
redacted from every log line and report:

```python
print(json.dumps({"env": {"STAGING_KEY": key, "STAGING_SESSION": session}}))
```

## Guarantees

The runner's own promises are tested end to end against a throwaway fake
project (a SQLite database, an HTTP service, hooks and checks that pass, fail
and leak a secret on purpose):

| | Guarantee |
|---|---|
| G-1 | Tests the committed `HEAD`, never the working tree; refuses a dirty tree |
| G-2 | Never touches production: private DB copies, loopback ports, busy port = refuse |
| G-3 | Unit suites pass on the exported tree |
| G-4 | No tracebacks in service logs |
| G-5 | Real browser, desktop and mobile |
| G-6 | Always cleans up, also on crash or Ctrl-C |
| G-7 | Report written, secrets redacted, exit code reflects the result |
| G-8 | Malformed profiles are refused, including keys TOML silently moved into a table |

```bash
python3 tests/test_verify_staging.py && python3 tests/test_tools.py && python3 tests/test_fire.py   # standard library only
```

## Principles

- **Prove it in the running system.** "Never assume that code generated by an
  LLM works until that code has been executed."
  ([Simon Willison](https://simonwillison.net/guides/agentic-engineering-patterns/agentic-manual-testing/))
- **Give the agent a way to verify its own work**, and turn each mistake into
  something that stops it recurring.
  ([Mitchell Hashimoto](https://mitchellh.com/writing/my-ai-adoption-journey))
- **Make the shortcut the correct path.** Agents take shortcuts; put the rule in
  a script with an exit code, not in a paragraph of advice.
  ([Lauren Tan](https://redreamality.com/blog/lauren-tan-poteto-trust-before-parallel/))
- **What is tested is what ships.** Same commit, same artifact, no "it works on
  my working tree".
- **Every escaped bug becomes a check** with a code, so the report says which
  past failure each row protects against.

## Requirements

- Python 3.11+ (standard library only for the runner)
- `git`
- For `--browser`: [`uv`](https://docs.astral.sh/uv/) and Google Chrome
- Linux or macOS

## Layout

```
.claude-plugin/          plugin + marketplace manifests
skills/<name>/           SKILL.md (agent instructions) + scripts/
docs/                    architecture (C4), acceptance criteria, profile reference
examples/                annotated staging.toml
tests/                   end-to-end tests of every script against throwaway repos
```

## License

MIT
