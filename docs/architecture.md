# Architecture

ship-proof described with the [C4 model](https://c4model.com): context, containers,
components, then the dynamic view of one working session. Diagrams are Mermaid and
render on GitHub.

## Level 1: System context

Who and what ship-proof sits between.

```mermaid
flowchart LR
    human(["👤 Human<br/><i>sets goals, decides hard calls,<br/>final gate</i>"])
    agent(["🤖 Coding agent<br/><i>Claude Code or similar</i>"])
    sp["<b>ship-proof</b><br/>skills + scripts<br/><i>evidence before deploy</i>"]
    repo[("Project repository<br/><i>code, tests,<br/>.ship-proof/</i>")]
    deps["Real dependencies<br/><i>model servers, upstream APIs,<br/>live data (copied), Chrome</i>"]
    prod["Production<br/><i>services, CDN</i>"]
    gh["Git host<br/><i>GitHub, …</i>"]

    human -- "goal, answers to hard calls" --> agent
    agent -- "reads rules, runs scripts" --> sp
    sp -- "plans, gates, reports, metrics" --> repo
    sp -- "staging runs against" --> deps
    sp -- "deploy + smoke checks" --> prod
    agent -- "commits, pushes" --> gh
    sp -- "scorecard, flags, questions with evidence" --> human
```

## Level 2: Containers

Each skill is instructions for the agent (`SKILL.md`) plus a script that enforces
them. Scripts are standard-library Python; state lives in the project's
`.ship-proof/` folder, committed with the work.

```mermaid
flowchart TB
    subgraph plugin["ship-proof plugin"]
        loop["<b>ship-loop</b><br/>orchestrates the session<br/><i>SKILL.md</i>"]
        rules["<b>engineering-rules</b><br/>19 rules, each tied to a check<br/><i>SKILL.md</i>"]
        slice["<b>slice</b><br/>tasks with computed completion<br/><i>tasks.py</i>"]
        gate["<b>gate</b><br/>fast local gate<br/><i>gate.py</i>"]
        vs["<b>verify-staging</b><br/>exact HEAD vs real deps<br/><i>verify_staging.py</i>"]
        design["<b>design-review</b><br/>critique + layout rules U-1..U-5<br/><i>layout_rules.js</i>"]
        deploy["<b>deploy-service</b><br/>backup, deploy, smoke, rollback<br/><i>planned</i>"]
        score["<b>scorecard</b><br/>quantify + flag + evolve<br/><i>scorecard.py</i>"]
        dlog["<b>decision-log</b><br/>append-only trail, audited<br/><i>decisions.py</i>"]
    end

    subgraph state[".ship-proof/ in the project repo"]
        prof[("staging.toml<br/>profile + gate settings")]
        plan[("tasks.toml<br/>tasks-log.jsonl")]
        gates[("gates.jsonl")]
        runs[("runs/<br/>staging + deploy reports,<br/>screenshots")]
        metrics[("metrics.tsv<br/>scorecards/")]
        dec[("decisions.tsv")]
    end

    loop --> slice & gate & vs & design & deploy & score & dlog
    design -. "U-1..U-5 run inside --browser" .-> vs
    loop -. "follows" .-> rules
    slice <--> plan
    gate --> gates
    gate -. "unit, [gate]" .-> prof
    vs -. "reads" .-> prof
    vs --> runs
    deploy -. "requires PASS for HEAD" .-> runs
    deploy --> runs
    score -. "reads" .-> plan & gates & runs
    score --> metrics
    dlog <--> dec
    score -. "flags become rules/checks" .-> rules
```

## Level 3: Components of verify-staging

```mermaid
flowchart LR
    cli["CLI + guards<br/><i>clean tree, free ports,<br/>valid profile</i>"]
    export["git archive HEAD<br/>→ private scratch"]
    unit["unit suites"]
    copy["SQLite backup-API copies<br/><i>0600, always deleted</i>"]
    setup["setup hook<br/><i>migrations, test identities<br/>→ redacted env</i>"]
    svc["services on loopback ports<br/><i>health-polled</i>"]
    checks["project checks<br/><i>JSON lines or exit code</i>"]
    browser["Chrome desktop + mobile<br/><i>console errors, overflow,<br/>screenshots</i>"]
    logs["service log scan"]
    report["report .md + .json<br/><i>secrets redacted</i>"]
    cleanup["teardown<br/><i>also on crash / Ctrl-C</i>"]

    cli --> export --> unit --> copy --> setup --> svc --> checks --> browser --> logs --> report
    svc -.-> cleanup
    report --> cleanup
```

## Dynamic view: one session

```mermaid
sequenceDiagram
    actor H as Human
    participant A as Agent (ship-loop)
    participant T as slice
    participant G as gate
    participant V as verify-staging
    participant D as deploy
    participant S as scorecard

    H->>A: goal
    A->>A: frame: run existing tests, read rules
    opt goal is genuinely ambiguous
        A->>H: one question, options + recommendation
        H-->>A: decision
    end
    A->>T: write tasks.toml, check
    loop each task
        A->>T: next, red (check must fail)
        A->>A: smallest change, root cause
        A->>T: status (computed done)
        A->>G: gate (unit, comments, size, secrets)
        A->>A: commit (one task)
    end
    A->>V: exact HEAD, live-data copy, real deps, browser
    alt FAIL
        V-->>A: failing rows
        A->>T: new task with a check that reproduces it
    else PASS
        V-->>A: report
        A->>D: deploy if routine and reversible
        D-->>A: smoke checks incl. CDN assets, rollback if needed
    end
    A->>S: scorecard --asks N
    S-->>A: metrics + flags
    A->>A: each flag → test / check / gate setting / rule
    A->>H: outcome, numbers, what was not verified, hard calls only
```

## Skill catalogue

| Skill | Use it when | Input | Output | Enforced by |
|---|---|---|---|---|
| ship-loop | any task bigger than a one-liner | a goal | the whole loop | the other skills |
| engineering-rules | writing, reviewing, reporting, deciding whether to ask | - | behaviour | gate, tasks, staging |
| slice | work needs more than one commit; "what's left?" | goal | `tasks.toml`, computed progress | `tasks.py` |
| gate | before commit / push / review | commit range | pass/fail in seconds | `gate.py` |
| verify-staging | before any deploy talk | repo + profile | PASS/FAIL report | `verify_staging.py` |
| design-review | a screen is added or changed; "it looks cluttered" | screenshots | written critique, fixes | `layout_rules.js` (U-1..U-5) |
| deploy-service | a SHA has a staging PASS | SHA | deployed or rolled back | planned |
| scorecard | end of every session | traces | metrics row, flags | `scorecard.py` |
| decision-log | long or unattended runs, pivots | decisions | audited trail | `decisions.py` |
