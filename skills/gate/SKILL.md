---
name: gate
description: Fast local quality gate run before every commit or push - unit suites, no comments in code, small commits, no secrets or conflict markers, no AI credit lines or personal details. Replaces slow CI loops. Use before committing, before pushing, before asking for review, and to install it as a pre-push hook.
---

# gate

Seconds, local, deterministic. If it fails, fix the cause; do not bypass it.

```bash
G="${CLAUDE_PLUGIN_ROOT}/skills/gate/scripts/gate.py"
python3 $G REPO                 # commits since the merge-base with main
python3 $G REPO --base REF      # an explicit range
python3 $G REPO --install-hook  # run on every git push
python3 $G REPO --text body.md  # the text of a pull request, issue or release (- for stdin)
```

| Code | Fails on |
|---|---|
| K-1 | any `unit` command in `.ship-proof/staging.toml` failing |
| K-2 | any added comment, including a Python comment after code (tool directives excepted); with `comments = "why"`, only comments that restate the next line, narrate the work, or number steps |
| K-3 | a commit over `max_commit_lines` changed lines (generated reports excluded) |
| K-4 | secret-like values or merge conflict markers |
| K-5 | AI credit lines, chat session links, home folder paths that name a person, or addresses at personal mail providers, in a commit message, an added line or `--text` |

Settings (optional) in `.ship-proof/staging.toml`:
```toml
[gate]
max_commit_lines = 400
comments = "none"          # or "why"
allow_comments = ["SPDX-License-Identifier"]
allow_private = ["regex"]  # lines K-5 never flags
skip = ["vendor/**"]
```

## When K-2 fires
Delete the comment and move what it said into the commit: amend the commit
message body with the reason (`git commit --amend`, or `git rebase` for an
older unpushed commit). A better name or a smaller function replaces a comment
that said what; a test replaces one that described behaviour. To remove old
comments in bulk, quote each removed comment in the body of the commit that
removes it, so `git log -S` still finds it. Do not add the line to
`allow_comments` to get past the gate.

## When K-5 fires
Remove the line; do not reword it to get past the pattern. For an unpushed
commit, amend or rebase the message. For a pushed branch, ask the human before
a force push. Write pull request, issue and release text to a file, run
`--text` on it, and post that same file. Before a merge, check what is online:

```bash
gh pr view N --json title,body -q '.title, .body' | python3 $G REPO --text -
```

The report names the kind and the line, never the text itself.

## When K-3 fires on unpushed work
Split the commit by task (`git reset --soft`, then commit in parts). Pushed
history is left alone; the scorecard records it.
