# Staging profile reference

A project opts in with `.ship-proof/staging.toml` at its repository root. The
profile is part of the project: commit it, review it, and grow it.

Unknown keys are an error. In TOML, a top-level key written *after* a
`[[table]]` header silently becomes part of that table; the runner refuses such
a profile instead of quietly skipping a step.

## Top level

| Key | Required | Meaning |
|---|---|---|
| `name` | yes | Short name, used in report file names. |
| `python` | no | Interpreter for `{python}`. Default: the runner's own. Point it at the project's virtualenv. |
| `unit` | no | Commands run in the exported tree before anything starts. |
| `setup` | no | Hook run after databases are copied and before services start. |
| `runs_dir` | no | Where reports go. Default: `.ship-proof/runs` in the repo. |

## `[[database]]`

SQLite databases to copy with the online backup API (consistent even while the
live service writes in WAL mode). Copies are mode `0600` and deleted at the end,
even on failure or Ctrl-C.

| Key | Meaning |
|---|---|
| `name` | Referenced as `{db.NAME}` and `$STAGING_DB_NAME`. |
| `live` | Path of the live database. Read only. |

## `[[service]]`

Started in order, each in its own process group, stopped at the end.

| Key | Meaning |
|---|---|
| `name` | Referenced as `{port.NAME}` and `$STAGING_PORT_NAME`. |
| `cmd` | Command, string or list. |
| `cwd` | Directory inside the exported tree. Default: its root. |
| `port` | Staging port. The run refuses to start if it is busy. Bind it to `127.0.0.1`. |
| `health` | URL polled until it answers below 500. |
| `env` | Extra environment, placeholders allowed. |
| `start_timeout` | Seconds to wait for health. Default 30. |

## `[[check]]`

| Key | Meaning |
|---|---|
| `cmd` | Command run in the exported tree. |
| `name`, `code` | Label used when the command does not emit its own check lines. |
| `tag` | Only run with `--tag TAG` (for slow suites). |
| `timeout` | Seconds. Default 900. |

## `[browser]`

| Key | Meaning |
|---|---|
| `base` | Base URL, usually `http://127.0.0.1:{port.web}`. |
| `pages` | Paths to open on desktop (1280×800) and mobile (390×844). |
| `cookie` | Optional `{ name = "...", env = "VAR" }`: a session cookie whose value comes from an env var set by `setup`. |

Fails on a non-200 status, a console error, an uncaught exception, or horizontal
overflow on mobile. Needs `uv` and Google Chrome.

## Placeholders

`{src}` exported tree, `{scratch}` private scratch dir, `{python}`,
`{db.NAME}`, `{port.NAME}`. `~` and `$VARS` are expanded too.

## Talking back: JSON lines

Hooks and checks print JSON lines on stdout; anything else is ignored.

```json
{"check": {"code": "LOG-3", "name": "TTFT on a long prompt", "ok": true, "detail": "827 ms of 987 ms"}}
{"env": {"STAGING_KEY": "sk-..."}}
```

- `check` lines become report rows. Use stable codes so a row can be traced to
  the bug or requirement it guards.
- `env` lines (from `setup`) are exported to every later step, and **their values
  are redacted** from all output and reports. Use them for test keys and sessions.
- A check that prints no check lines becomes one row from its exit code, with
  its last output line as the detail. Any existing test script works as is.
