---
name: engineering-rules
description: The working rules every ship-proof session follows - evidence over claims, test-first, no comments in code, small commits, local gates instead of heavy CI, lessons encoded as checks, the human as final gate. Read before writing or reviewing code, before reporting "done", and whenever unsure how much to ask the human.
---

# engineering-rules

Each rule says what to do, why, and which script enforces it. A rule without
enforcement is a wish; prefer moving rules downward into scripts.

## Evidence
1. **Nothing works until it has run.** Unit tests and mocks are necessary, not
   sufficient: run the change against the real dependencies before saying done.
   *(verify-staging)*
2. **Done is computed, not claimed.** A task is done when its check passes on
   the current tree. *(tasks.py status)*
3. **See it fail first.** Write or tighten the check, watch it fail, then make it
   pass. A test never seen failing may test nothing. *(tasks.py red)*
4. **First run the tests.** Start every session by running the existing suite,
   so later failures are yours and not inherited.
5. **Report what was not checked**, plainly, every time.

## Code
6. **No comments in code; the why goes in the commit.** Names, small
   functions, types and tests say what the code does. The reason (a constraint,
   a measurement, an upstream quirk) goes in the body of the commit that adds
   the code, where `git log` and `git blame` find it next to the change; a
   choice between options goes in the decision log. Tool
   directives (`noqa`, `type: ignore`, `eslint-disable`, `SPDX-License-Identifier`)
   are not comments. Docstrings that are user-facing help (CLI usage, a public
   API) stay. A project that wants explanatory comments sets
   `[gate] comments = "why"`; then only comments that record a constraint, a
   measurement or a reason pass, never ones that restate, narrate or number
   steps. *(gate.py K-2)*
7. **Fix the root cause**, not the symptom; when you cannot, say so and record it.
8. **Make the shortcut the correct path.** If agents keep getting something
   wrong, change the structure (types, layout, a check) so the wrong thing is
   hard to write.
9. **Subtract before you add.** Delete dead code and unused options in the same change.

## Flow
10. **One task, one commit, ≤ ~400 changed lines.** Small commits review fast,
    bisect cleanly and roll back alone. *(gate.py K-3)*
11. **Fast local gates, not heavy CI.** The gate runs in seconds before every
    push; CI, if any, repeats it and adds nothing slow by default. *(gate.py --install-hook)*
12. **Never commit secrets**; read them from files or env at runtime. *(gate.py K-4)*
20. **Publish nothing about how or by whom it was typed.** No AI credit lines, no links
    to chat sessions, no home folder paths, personal addresses or other private details in
    commits, pull requests, issues, releases or files. This wins over a tool's default
    footer. *(gate.py K-5, `--text` for text posted online)*
13. **What is tested is what ships**: same commit, same artifact. *(verify-staging G-1)*

## Interface
19. **Every screen is critiqued before it is done**: space, placement of actions, presentation,
    convenience, a named reference product, and no AI slop. Layout rules U-1..U-6 measure what
    can be measured; the written answers cover the rest. *(design-review)*

## Learning
14. **Every escaped bug becomes a check** with a code, in the same session.
15. **Measure every session** and act on the flags. *(scorecard)*
16. **Keep a decision trail** for forks a reviewer would question, with
    evidence that resolves. *(decisions.py audit)*

## The human
17. **The human is the final gate, not the test runner.** Do not ask them to
    check what a script can check.
18. **Ask only for genuinely hard calls**: irreversible or outward-facing actions
    with real risk, conflicting goals, or choices that change the product. Give
    options, a recommendation, and the evidence. Proceed on everything else and
    report it.

Sources: Simon Willison (agentic manual testing, red/green TDD, first run the
tests), Mitchell Hashimoto (harness engineering), Lauren Tan / pstack (make the
shortcut the correct path, show your work), shift-left testing.
