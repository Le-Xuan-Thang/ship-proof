---
name: decision-log
description: Keep an append-only TSV trail of decisions (what, why, evidence, result) for long or unattended work, and audit it - edited history and evidence that does not resolve both fail. Use for multi-step autonomous runs, risky choices, pivots and reverts, and before handing work back to a human who was away.
---

# decision-log

```bash
D="${CLAUDE_PLUGIN_ROOT}/skills/decision-log/scripts/decisions.py"
python3 $D add   REPO PHASE "DECISION" "WHY" "EVIDENCE" "RESULT"
python3 $D audit REPO
python3 $D show  REPO
```

- One row per decision point: a fork chosen, a task finished with its check
  result, a pivot or revert with its trigger, a blocker. Not every action.
- **Evidence is a pointer**: commit SHA, `path` or `path:line`, report file,
  URL. Never a paragraph.
- **Append-only.** A wrong row gets a new row that supersedes it. `audit` fails
  if a committed row changed.
- Plain words, the way you would tell a teammate.

## Before handing back
1. `decisions.py audit REPO` must pass (every SHA and path resolves).
2. Re-read the session: every fork or abandoned approach that shaped the work
   has a row. Add the missing ones.
3. Have a different model read the log and the diff and list what the human
   should look at: weak evidence, skipped verification, risky choices. Put its
   findings in an "Attention" section of the report, naming the model.

Adapted from the show-me-your-work skill in pstack (MIT).
