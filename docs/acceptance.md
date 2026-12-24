# Acceptance criteria

Written before the code. Every guarantee has a code; the tests and the report
rows carry the same code, so each claim can be traced to its evidence.

## verify-staging runner

| Code | Guarantee | Evidence |
|---|---|---|
| G-1 | Tests the committed `HEAD` (via `git archive`), never the working tree. Refuses a dirty tree unless `--allow-dirty`, and the report records it. | `test_refuses_dirty_tree`, `test_tests_head_not_working_tree` |
| G-2 | Never touches production: databases are private backup-API copies, services run on loopback staging ports, a busy port or a dead service stops the run. | `test_refuses_busy_port`, `test_service_that_dies_is_reported`, `test_cleanup_leaves_nothing_and_live_db_untouched` |
| G-3 | The project's unit suites pass on the exported tree. | report rows |
| G-4 | No tracebacks in any service log. | report rows |
| G-5 | (`--browser`) Every page renders on desktop and mobile with no console errors and no horizontal overflow. | report rows + screenshots |
| G-6 | Always cleans up: stops services, deletes database copies and scratch, also on crash or Ctrl-C. | `test_crash_still_reports_and_cleans` |
| G-7 | Writes `runs/<time>-staging-<name>-<sha>.{json,md}`; secrets handed out by `setup` never appear in output or reports; exit code reflects the result. | `test_secret_from_setup_is_redacted`, `test_failing_check_fails_run` |
| G-8 | A malformed profile (unknown key, missing field, bad port) is refused before anything runs. | `test_unknown_keys_are_rejected`, `test_profile_validation` |

## design-review (layout rules, `--browser`)

| Code | Rule | Evidence |
|---|---|---|
| U-1 | No page is wider than the window, desktop or phone. | report row |
| U-2 | On desktop no scroll container clips its content. | report row |
| U-3 | On a phone the page title starts in the top third of the screen. | report row |
| U-4 | At most `max_primary` primary buttons in the first screen. | report row |
| U-5 | On a phone every control is at least `min_tap` px tall. | report row |
| U-6 | Every overlay matching `overlays` opens, closes on Escape (focus back on its trigger) and closes on an outside click. | report row |

## deploy-service (planned)

| Code | Guarantee |
|---|---|
| D-1 | Dry run by default; acts only with `--yes`, after the agent has asked the user. |
| D-2 | Refuses unless a PASS staging report exists for the exact `HEAD` SHA within 24 h. Skipping needs a written reason, recorded in the report. |
| D-3 | Refuses a dirty tree. |
| D-4 | Backs up every database with the backup API and checks `integrity_check` before any change; keeps the last N. |
| D-5 | Installs, reloads and restarts in the profile's order, at a moment with no open connections if possible. |
| D-6 | Smoke checks: local health, public URLs return the expected codes, installed version equals the SHA, and every static asset the public page links to is byte-identical to the installed file (a CDN can keep serving the old stylesheet for hours). |
| D-7 | A failed smoke check rolls back code (and data, if the schema moved past what the old code reads), restarts, re-checks, exits non-zero. |
| D-8 | Writes a deploy record: old and new SHA, backup path, smoke results, rollback or not. No secrets. |

## slice (task plan with computed completion)

| Code | Guarantee | Evidence |
|---|---|---|
| T-1 | A plan is refused unless every task has an id, a title and a `done_when` command; ids are unique; dependencies exist and have no cycle. | `test_plan_validation` |
| T-2 | "Done" is computed: a task is done only if its `done_when` command passes on the current tree. There is no field to set by hand. | `test_status_is_computed` |
| T-3 | `red ID` records that the check failed before the work started; `status` flags tasks that went green without a recorded red as `unproven`. | `test_red_then_green`, `test_green_without_red_is_unproven` |
| T-4 | `next` returns the first task that is not done and whose dependencies are done. | `test_next_respects_dependencies` |
| T-5 | Every `red`/`status` appends to `.ship-proof/tasks-log.jsonl` (time, sha, task, state). | `test_log_is_appended` |

## gate (fast local gate instead of heavy CI)

| Code | Guarantee | Evidence |
|---|---|---|
| K-1 | Runs the profile's unit commands; any failure fails the gate. | `test_unit_failure_fails_gate` |
| K-2 | Fails on any comment added in the range, including a Python comment after code; tool directives (`noqa`, `eslint-disable`, …) and a shebang pass; a `#` inside a string is not a comment. With `comments = "why"`, fails only on comments that restate the next line, narrate ("Now we…", "This function…"), or step-number the code. | `test_no_comments_by_default`, `test_noise_comments` |
| K-3 | Fails when a commit in the range changes more lines than `max_commit_lines`. | `test_commit_size` |
| K-4 | Fails on secrets or conflict markers in added lines. | `test_secrets_and_markers` |
| K-5 | Fails on AI credit lines, chat session links, home folder paths and personal mail addresses in commit messages, added lines and `--text`; plain mentions of a tool pass; the report never repeats the text. | `test_private_text_in_commit_messages`, `test_private_text_in_files`, `test_harmless_text_passes`, `test_private_text_can_be_allowed`, `test_text_of_a_pull_request` |
| K-5 | Appends the result to `.ship-proof/gates.jsonl`; `--install-hook` makes it the pre-push hook. | `test_gate_log_and_hook` |

## scorecard (quantify, keep, evolve)

| Code | Guarantee | Evidence |
|---|---|---|
| S-1 | Computes the session's numbers from git, gate, staging and task logs; nothing is typed in by hand except `--asks` (times the human was asked). | `test_scorecard_numbers` |
| S-2 | Appends one row to `.ship-proof/metrics.tsv` and writes a Markdown scorecard with the change versus the previous row. | `test_scorecard_files_and_trend` |
| S-3 | Flags values past the thresholds (first-pass rate, rework, commit size, K-2 comments, unproven tasks); each flag names the rule or check to add. | `test_flags` |

## decision-log

| Code | Guarantee | Evidence |
|---|---|---|
| L-1 | `add` appends one TSV row (time, phase, decision, why, evidence, result); cells are single-line and spreadsheet-safe. | `test_add_sanitizes` |
| L-2 | `audit` fails if a committed row was edited or removed (append-only), or if evidence does not resolve (unknown commit, missing path). | `test_audit_append_only`, `test_audit_evidence` |

## go-fire (being built)

Design: [go-fire.md](go-fire.md). F-1 and F-7 are proved by `tests/test_fire.py`; the
others are planned.

| Code | Guarantee |
|---|---|
| F-1 | A malformed `fire.toml` (unknown key, missing purpose, bad limit) is refused. `auto_merge` is `"off"` unless the file says otherwise. |
| F-2 | At most `max_open` issues are in a `fire:` state, those waiting for the admin included; at most one is in `fire:build`. |
| F-3 | An open `fire:stop` issue, `max_rounds` empty rounds, `max_fixes` or `max_hours` stops the loop or hands the item to the admin. |
| F-4 | A rejected candidate is recorded with its reason and is refused later unless new evidence is given. |
| F-5 | Criteria are frozen before the first code commit; any later change to them or to the files that implement them is detected. |
| F-6 | A verdict is valid only for the exact head SHA, with a result and evidence for every gate; a new push voids it. |
| F-7 | The tier is computed from the diff. An unmatched path is medium, editing or deleting an existing test is locked, and no label can lower a tier. |
| F-8 | `merge` acts only if every merge gate passes for the judged SHA; no CI, a pending check or an unreadable answer from GitHub counts as a failure. |
| F-9 | After a merge the default branch is checked; if it is red, a revert pull request is opened and the loop stops. |
| F-10 | The judge refuses every pull request in the drill, and `auto_merge` cannot be proposed before the shadow period is complete. |
