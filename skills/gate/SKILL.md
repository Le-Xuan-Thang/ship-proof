---
name: gate
description: Fast local quality gate run before every commit or push - unit suites, no noise comments, small commits, no secrets or conflict markers. Replaces slow CI loops. Use before committing, before pushing, before asking for review, and to install it as a pre-push hook.
---

# gate

Seconds, local, deterministic. If it fails, fix the cause; do not bypass it.

```bash
G="${CLAUDE_PLUGIN_ROOT}/skills/gate/scripts/gate.py"
python3 $G REPO                 # commits since the merge-base with main
python3 $G REPO --base REF      # an explicit range
python3 $G REPO --install-hook  # run on every git push
```

| Code | Fails on |
|---|---|
| K-1 | any `unit` command in `.ship-proof/staging.toml` failing |
| K-2 | added comments that restate the next line, narrate the work, or number steps |
| K-3 | a commit over `max_commit_lines` changed lines (generated reports excluded) |
| K-4 | secret-like values or merge conflict markers |

Settings (optional) in `.ship-proof/staging.toml`:
```toml
[gate]
max_commit_lines = 400
allow_comments = ["SPDX-License-Identifier"]
skip = ["vendor/**"]
```

## When K-2 fires
Delete the comment. If it held information the code cannot show (a constraint,
a measurement, a reason), rewrite it to say exactly that. Do not add the line to
`allow_comments` to get past the gate.

## When K-3 fires on unpushed work
Split the commit by task (`git reset --soft`, then commit in parts). Pushed
history is left alone; the scorecard records it.
