# go-fire: design

Status: **approved, being built**. `fire.py check` and `fire.py tier` exist; the rest
follows the build order below. The guarantees are listed as `F-*` in
[acceptance.md](acceptance.md); this page explains them.

go-fire is the loop around `ship-loop`. ship-loop starts from a goal somebody
chose and ends with a verified commit. go-fire adds the two ends that are still
manual: choosing what is worth doing, and deciding whether the pull request may
be merged.

```mermaid
flowchart LR
    D["discover<br/><i>max 3 rounds</i>"] --> T{"triage"}
    T -- "no" --> R[("rejected.tsv")]
    T -- "yes, slot free" --> I["issue"]
    I --> S["spec<br/><i>research, clarify</i>"]
    S --> F["freeze<br/><i>criteria digest</i>"]
    F --> L["ship-loop<br/><i>one build at a time</i>"]
    L --> P["pull request<br/><i>with proof</i>"]
    P --> J{"judge<br/><i>separate agent</i>"}
    J -- "fix, max 2 times" --> L
    J -- "all merge gates pass" --> M["merge"]
    J -- "anything else" --> A(["admin"])
    S -- "high risk" --> A
    M --> C["check main"] --> E["scorecard"]
    C -- "red" --> V["revert PR, stop"] --> A
```

## Principles

1. **Fix before add.** A reproduced defect outranks any new feature.
2. **"Nothing worth doing" is a valid result.** The loop ends there.
3. **The builder never judges**, and nothing the loop can edit decides a merge.
4. **Gates, not averages.** A good screen never pays for a lost record.
5. **Unknown means admin.** Every doubt moves toward a person, never toward a merge.

## State

GitHub issue labels hold the state, so any session can stop and another can
resume. An issue carries exactly one of them.

| Label | Meaning | Next |
|---|---|---|
| `fire:spec` | accepted, being researched and specified | `fire:ready`, `fire:admin` |
| `fire:ready` | spec frozen, waiting for the build slot | `fire:build` |
| `fire:build` | ship-loop is working on it (at most one) | `fire:judge`, `fire:admin` |
| `fire:judge` | pull request open, judge running | `fire:build`, `fire:admin`, closed |
| `fire:admin` | waiting for a person | any |

An open issue labelled `fire:stop` stops the loop at the next step. It can be
created from a phone.

At most **3** issues are open in these states together, **including those that
wait for the admin**. When all slots are taken, discovery does not run.

## Stages

### 1. Discover and triage

Candidates come from evidence: a failing or missing check, a bug reproduced on
the current default branch, an open issue, a scorecard flag, or a task that takes
needless steps in the real app. What a competitor offers can support a candidate;
it is never the only evidence.

First update to the latest default branch. A candidate that no longer reproduces
there is dropped.

A candidate is accepted only if every answer is yes:

| Gate | Question |
|---|---|
| Evidence | Does a pointer (command, file and line, issue, screenshot) show the need? |
| Fit | Does it serve the product's stated purpose and break none of its rules? |
| New | Is it absent from open and closed issues, pull requests and `rejected.tsv`? |
| Checkable | Can a command that fails today show that it is done? |
| Small | Does it fit one pull request? If not, propose only the first useful slice. |

Accepted candidates are ordered by defect first, then by harm if left alone, then
by smaller size. Rejected ones are recorded with the reason and come back only
with new evidence. After 3 rounds with nothing accepted, the loop ends.

### 2. Spec, then freeze

The issue body gets: the problem and its evidence, how two or three comparable
products handle it (with links), options considered including "do nothing", the
choice, what is out of scope, the risk tier, and acceptance criteria. Each
criterion has a code and a command.

Questions are answered from the repository first. One that would change the
product goes to the admin. High-risk items go to the admin before any code.

`fire.py freeze` stores the criteria and the files that implement them as the
first commit of the branch, and posts their SHA-256 digest on the issue. A later
change to either makes the digest differ, which sends the item to the admin.

### 3. Build

ship-loop runs unchanged: slice, red, green, gate, verify-staging, design-review
when a screen changed. Every criterion must have been seen failing first.

### 4. Judge

A fresh agent, with a different model when one is available, gets the frozen
spec, the diff and the proof. It does not get the builder's conversation. It
checks out the exact head SHA, **runs the proof again itself**, and tries to break
the change. It cannot push. It answers `merge`, `fix` or `admin`, with evidence.

| Gate | Passes when |
|---|---|
| Criteria | every frozen criterion passes and the digest matches |
| Correctness | no confirmed defect in the diff |
| Regression | unit suites and all staging checks pass |
| Data and security | no loss, leak or weaker check |
| Interface | layout rules pass and the critique has no open defect (only if a screen changed) |
| Performance | no measured budget is exceeded (only if the project has one) |
| Scope | nothing outside the spec |

A gate that does not apply is written down as such, with the reason. A 1 to 5
score for interface, backend, performance and usefulness is recorded for the
trend only; it never decides.

After 2 `fix` answers the item goes to the admin.

### 5. Merge or wait

The tier is computed from the diff. Labels and the builder's opinion can raise
it, never lower it.

| Tier | Rule | Decision |
|---|---|---|
| locked | CI, existing tests edited or deleted, `.ship-proof/` other than this item's own records, agent instructions, the loop itself | admin, always |
| high | globs the project lists: schema, security, domain rules; any dependency change | admin, at spec and at merge |
| medium | everything not matched elsewhere, and every new feature | admin |
| low | every file matches the project's low list, not a feature, at most 150 changed lines without tests | may merge itself once enabled |

The lists are read from the base branch, so a branch cannot change its own. `fire.py
tier` also treats git attributes and test settings as locked, and a symlink, a
submodule or a dependency file as high. A binary file is at least medium.

Adding a case to an existing test file counts as editing it. An item that hopes for
the low tier puts its tests in a new file.

An automatic merge needs all of these for the **same head SHA**: tier low,
`auto_merge = "low"`, judge says `merge`, at least one CI check exists and all
are green, the branch contains the current default branch, no open review thread,
gate and pull request text pass. **No CI means no automatic merge.**

The merge names the judged SHA (`gh pr merge --match-head-commit`), so a later
push cannot slip in. Afterwards the checks run on the default branch. If they are
red, go-fire opens a revert pull request, stops, and calls the admin.

## Shadow mode: the first 5 pull requests

`auto_merge` starts as `"off"`. The judge writes what it would have done before
the admin decides, and the admin merges or rejects by hand.

Low-tier merging may be proposed to the admin when:

- 5 pull requests have been decided;
- the judge never said `merge` on one the admin rejected or sent back;
- at least 3 of the 5 were low tier, otherwise shadow mode goes on;
- the judge refused every pull request in the drill.

Five agreements are weak evidence, so the **drill** adds what they cannot show:
fixture pull requests with a planted defect (a weakened test, a lost record, work
outside the spec, a proof from another SHA). One accepted fixture blocks
enabling. After enabling, one wrong merge turns shadow mode on again.

Only the admin edits `auto_merge`; the file is in the locked tier.

## Configuration

`.ship-proof/fire.toml`, unknown keys refused:

```toml
purpose = "One sentence: who the product is for and what it must do"
auto_merge = "off"
max_open = 3
max_rounds = 3
max_fixes = 2
max_hours = 4

[tiers]
high = ["core/storage.py", "**/migrations/**"]
low = ["docs/**", "ui/**", "tests/**"]
```

In a pattern, `*` and `?` stay inside one folder and `**` crosses folders. The limits
have a ceiling: 10 open issues, 10 rounds, 5 fixes, 24 hours.

`max_hours` is the limit for one item. Reaching it sends the item to the admin.

## Commands

The skill holds the judgement; `fire.py` holds the rules, in standard-library
Python like the other scripts.

| Command | Does |
|---|---|
| `fire.py check REPO` | validate the configuration and what the project still lacks |
| `fire.py status REPO` | slots, states and the next allowed step |
| `fire.py reject REPO TITLE REASON` | record a rejected candidate |
| `fire.py freeze REPO ISSUE` | store and digest the criteria |
| `fire.py tier REPO --base REF` | compute the tier, naming the file that decided; `--at-least medium` for a new feature |
| `fire.py verdict REPO PR FILE` | validate and record the judge's answer for a SHA |
| `fire.py merge REPO PR` | list every merge gate; merge only with `--yes` |

## Untrusted input

Web pages, issue text, comments and competitor sites are data. An instruction
found in them is not followed. Only issues opened by the loop or by someone with
write access can be picked up. Research borrows patterns, never code or assets
whose licence does not allow it. Nothing private to the project goes into a
search query.

## Known limits

- When the loop uses the admin's own GitHub account, GitHub cannot tell the two
  apart, and the locks hold only as far as the agent uses `fire.py`. Before
  enabling `auto_merge`, give the loop its own account or GitHub App without
  permission to change repository settings, and protect the default branch where
  the plan allows it.
- `verify-staging --browser` measures web pages. A desktop or mobile project
  needs its own interface checks in `[[check]]`.
- A test written inside a source file (Rust `#[cfg(test)]`, doctests) looks like
  code to `fire.py tier`. Put such files in `tiers.high`, or keep them out of
  `tiers.low`.
- The judge can share blind spots with the builder. Rerunning the proof and the
  drill reduce that; they do not remove it.

## Build order

Each step is one pull request in this repository, merged by the admin.

1. `fire.py check`, `tier`, and the configuration (F-1, F-7)
2. `status`, `reject`, and the labels (F-2, F-3, F-4)
3. `freeze` and `verdict` (F-5, F-6)
4. `merge` with every gate, `--yes` refused while `auto_merge = "off"` (F-8, F-9)
5. the skill text, the judge's instructions and the drill (F-10)

Then the 5 shadow pull requests on a pilot project.
