---
name: scorecard
description: Quantify a working session from its traces (commits, gate runs, staging reports, task log, deploys), append it to the project's metrics, compare with the previous session, and turn every flag into a rule or check. Use at the end of every session, before handing back, and when asked how well work is going or how quality changed over time.
---

# scorecard

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/scorecard/scripts/scorecard.py" REPO \
  --session "short-name" --asks N [--since ISO_TIME|COMMIT]
```
- Default range: since the previous scorecard (else the last 24 h).
- `--asks`: how many times the human had to be asked during the session. It is
  the only number typed in; everything else is computed.
- Writes `.ship-proof/metrics.tsv` (one row per session) and
  `.ship-proof/scorecards/<time>.md`. Commit both.

## Metrics

| Metric | Meaning | Want |
|---|---|---|
| staging_first_pass | share of commits that passed staging on their first run | ≥ 0.8 |
| staging_pass_rate | passing staging runs / all runs | trend up |
| rework_ratio | `fix:`/revert commits / all commits | ≤ 0.3 |
| max_commit_lines | biggest commit | ≤ 400 |
| test_share | test lines added / all lines added | ≥ 0.2 |
| gate_pass_rate | passing gate runs / all runs | ≥ 0.7 |
| noise_comments | comments flagged by K-2 in the last gate run | 0 |
| tasks_done / tasks_total, tasks_unproven | computed completion; green without red | unproven = 0 |
| deploys, rollbacks | deploy records in the range | rollbacks rare |
| human_asks | interruptions of the human | trend down, never at the cost of a hard call |

## Evolve
For each flag, in the same session:
1. Decide the cheapest enforcement that would have prevented it: a test, a
   staging check, a gate setting, or a rule in `engineering-rules`.
2. Add it and commit it, citing the scorecard.
3. Mention it in the report to the human.

A metric that never moves is not measuring anything; replace it.
