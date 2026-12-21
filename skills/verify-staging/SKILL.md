---
name: verify-staging
description: Prove that the committed change works against a copy of live data and the real dependencies (model servers, upstream APIs, browsers) before anyone talks about deploying. Use before offering or doing any deploy, after changing service code, or when asked "did you test this properly?". Requires a .ship-proof/staging.toml in the target repo. Never touches production.
---

# verify-staging

Run the **exact commit that would ship** on loopback staging ports, with private
copies of the live databases and the real upstreams, and check it end to end.
Unit tests and mocks are necessary; they are not evidence that the change works.

## Rules

1. **No green report for this SHA, no deploy talk.** Do not offer, suggest or
   ask about deploying until a PASS report exists for the current `HEAD`.
2. **Commit first.** The runner tests `git archive HEAD`, never the working
   tree, and refuses a dirty tree. What is tested is exactly what ships.
3. **Never edit a check to make a FAIL go away.** If the check is wrong, fix it
   in its own commit, with a test that shows why.
4. **Every bug that got past staging becomes a check.** Add it to the project's
   checks with a code, so the next run catches it.

## Run

```bash
SHIP_PROOF_SCRATCH="<your scratch dir>" python3 \
  "${CLAUDE_PLUGIN_ROOT}/skills/verify-staging/scripts/verify_staging.py" <repo> [--browser] [--tag full]
```

- `--browser`: open the profile's pages in real Chrome, desktop and mobile
  (use whenever UI changed). Screenshots land in `.ship-proof/runs/shots/<sha>/`.
  **Look at them**; a PASS line is not a screenshot review.
- `--tag full`: also run checks tagged `full` (slow suites).
- Exit codes: `0` all passed, `1` something failed, `2` refused to start
  (dirty tree, busy port, bad profile).

No profile yet? Write `.ship-proof/staging.toml` from
`${CLAUDE_PLUGIN_ROOT}/examples/staging.toml` and `${CLAUDE_PLUGIN_ROOT}/docs/profile.md`.
Start with the checks that would have caught the project's last real bugs.

## When something fails

1. Reproduce it with a failing test in the target repo (see it fail).
2. Fix, commit, and rerun the **whole** staging run, not just the failed check.
3. If you suspect the failure predates your change, run the same check on the
   previous commit and state the comparison in your report.

## Report to the user

State plainly:
- the SHA and `passed/total`;
- the numbers that matter (latency, time to first token, page times);
- the report path in `.ship-proof/runs/`;
- **what was not checked** (no `--browser`, no `--tag full`, no authenticated
  request against production, …).

Only then, if the user wants it, discuss deploying.
