---
name: slice
description: Break a large task into small tasks that each carry a command proving they are done, then work them in order with red/green evidence. Use whenever work needs more than one commit, when resuming work, or when asked about progress ("còn bao nhiêu việc?", "what's left?").
---

# slice

Turn a goal into `.ship-proof/tasks.toml`. Completion is computed by running
each task's `done_when`; nobody marks a task done.

## Write the plan
```toml
goal = "Admins get unlimited tokens; users keep per-user quotas"

[[task]]
id = "T1"
title = "Gateway skips token quotas for admins"
done_when = "python3 gateway/tests/test_keys.py KeyTest.test_admin_unlimited"

[[task]]
id = "T2"
title = "Admin can set a user's quota from the user page"
done_when = "python3 console/tests/test_console.py AdminTest.test_set_quota"
depends = ["T1"]
```
Good tasks:
- one commit each, ≤ ~400 changed lines;
- vertical: a user-visible or caller-visible behaviour, not "write the model layer";
- `done_when` names a specific test or command that **fails today** and is fast
  (seconds). Write the test as part of the task.

## Work it
```bash
S="${CLAUDE_PLUGIN_ROOT}/skills/slice/scripts/tasks.py"
python3 $S check  REPO        # plan is valid (ids, deps, every task has a check)
python3 $S next   REPO        # what to do now
python3 $S red    REPO T1     # prove the check fails before you start
python3 $S status REPO        # computed progress; "unproven" = no red recorded
```
Every `red` and `status` appends to `.ship-proof/tasks-log.jsonl`; `scorecard`
reads it. Commit the plan and the log with the work.

## Changing the plan
Plans change; edit the TOML and say why in a commit or a decision-log row.
Never weaken a `done_when` to make a task pass; split the task instead.
