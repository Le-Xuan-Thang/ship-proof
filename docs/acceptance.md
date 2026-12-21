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

## deploy-service (planned)

| Code | Guarantee |
|---|---|
| D-1 | Dry run by default; acts only with `--yes`, after the agent has asked the user. |
| D-2 | Refuses unless a PASS staging report exists for the exact `HEAD` SHA within 24 h. Skipping needs a written reason, recorded in the report. |
| D-3 | Refuses a dirty tree. |
| D-4 | Backs up every database with the backup API and checks `integrity_check` before any change; keeps the last N. |
| D-5 | Installs, reloads and restarts in the profile's order, at a moment with no open connections if possible. |
| D-6 | Smoke checks: local health, public URLs return the expected codes, installed version equals the SHA. |
| D-7 | A failed smoke check rolls back code (and data, if the schema moved past what the old code reads), restarts, re-checks, exits non-zero. |
| D-8 | Writes a deploy record: old and new SHA, backup path, smoke results, rollback or not. No secrets. |
