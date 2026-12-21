---
name: ship-loop
description: The end-to-end loop for building, changing or maintaining a product with ship-proof - frame, slice into checkable tasks, red/green each task through the local gate, verify on staging, deploy, score the session, evolve the rules. Use at the start of any feature, fix or maintenance task larger than a one-line change, and when the user asks to "work autonomously", "finish this", or "ship it".
---

# ship-loop

Maximum automation, small verified steps, numbers at the end. The human is the
final gate and the decider of genuinely hard calls; everything else runs.

```
frame ─▶ slice ─▶ ┌─ red ─▶ build ─▶ green ─▶ gate ─▶ commit ─┐ ─▶ verify-staging ─▶ deploy ─▶ scorecard ─▶ evolve
                  └────────────── next task ◀─────────────────┘
```

## 1. Frame (minutes)
- State the goal in one sentence and what "done" means in observable terms.
- Read the project's rules (`engineering-rules`, the repo's CLAUDE.md/AGENTS.md) and
  **run the existing tests first** to know the starting state.
- Ask the human only if the goal itself is ambiguous or two reasonable readings
  lead to different products. Otherwise pick the conventional reading and say so.

## 2. Slice → `slice` skill
- Write `.ship-proof/tasks.toml`: tasks small enough for one commit
  (≤ ~400 changed lines), each with a `done_when` command that fails today.
- `tasks.py check` must pass before any code is written.

## 3. Per task: red → green → gate → commit
1. `tasks.py next` names the task.
2. `tasks.py red REPO ID`: prove the check fails now. A check that already
   passes proves nothing; tighten it.
3. Build the smallest change that makes it pass. Fix root causes.
4. `tasks.py status`: the task turns done by computation, not by claim.
5. `gate.py REPO`: unit suites, no noise comments, commit size, no secrets.
6. Commit (one task, one commit, message says why).
7. Log forks and pivots with `decision-log` when a reviewer would ask "why?".

## 4. Verify → `verify-staging`
The exact HEAD, live-data copies, real upstreams, real browser. A FAIL sends
you back to step 3 with a new failing test that reproduces it.

## 5. Deploy
Only a SHA with a PASS staging report. Back up data, deploy, smoke-test what the
public actually receives (including CDN-cached assets), keep the rollback ready.
Routine, reversible, verified deploys proceed without asking; irreversible or
high-blast-radius ones (data migrations that drop data, external announcements,
money, access changes for other people) go to the human with the evidence.

## 6. Score → `scorecard`
`scorecard.py REPO --session NAME --asks N` at the end of every session.

## 7. Evolve
Every flag in the scorecard and every bug that escaped a stage becomes one of:
a test, a staging check, a gate rule, or a line in `engineering-rules`, committed
in the same session. Rules that were never violated for many sessions can be
removed; rules that keep being violated become scripts.

## Report to the human
Lead with outcome and numbers (tasks done/total, staging passed/total, deploys,
flags). Then what was not verified, then decisions that need them (if any),
each as a short question with the options and your recommendation.
