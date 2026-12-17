# Architecture

This page describes the parts of Agentic Job Search, how data flows between them, and why it is built this way. For the database tables see [data-model.md](data-model.md); for settings see [configuration.md](configuration.md); for commands see [cli.md](cli.md); for the approval gate see [approval-gate.md](approval-gate.md).

## Overview

Claude Code is the agent. The repository gives it instructions, procedures and one tool. The user's data lives outside the repository.

```mermaid
flowchart TB
    subgraph repo["Repository (product, read-only for the agent in normal use)"]
        CLAUDE["CLAUDE.md<br/>operating contract"]
        SKILLS[".claude/skills/<br/>10 skills"]
        AGENTS[".claude/agents/<br/>4 subagents"]
        HOOKS[".claude/hooks/<br/>session_start.py, guard.py"]
        SETTINGS[".claude/settings.json<br/>permissions + hooks"]
        METH["methodology/"]
        PKG["ajs/ Python package"]
    end
    subgraph home["Data home (private, outside any git repository)"]
        PROFILE["profile/profile.yaml"]
        MASTER["profile/master-cv.yaml"]
        DB[("state/ajs.db")]
        ART["artifacts/"]
        DRAFTS["drafts/"]
    end
    USER(["User"]) <--> CC["Claude Code<br/>lead agent"]
    CC --- CLAUDE & SKILLS & METH
    CC -->|"delegates"| AGENTS
    AGENTS -->|"write result files"| DRAFTS
    HOOKS -.->|"brief at start,<br/>guard before tool calls"| CC
    CC -->|"uv run ajs ..."| CLI["ajs CLI"]
    CLI --> SVC["ajs.services<br/>single write path"]
    WEB["Dashboard + REST API<br/>127.0.0.1"] --> SVC
    USER -->|"browser: view, decide, approve"| WEB
    SVC --> DB & ART & PROFILE
    CC -->|"edit + validate"| PROFILE & MASTER
```

## Components

### Agent layer (in `.claude/` and `CLAUDE.md`)

| Component | Role |
|---|---|
| `CLAUDE.md` | Operating contract: Claude's role, session start, how state works, truthfulness, how to ask and decide, verification, delegation, corrections, what needs the user's yes every time, untrusted content and privacy. |
| Skills (`.claude/skills/<name>/SKILL.md` + `references/`) | Step-by-step procedures: `onboarding`, `daily-round`, `job-search`, `job-evaluation`, `cv-tailoring`, `job-application`, `recruitment-inbox`, `interview-preparation`, `strategy-review`, `session-management`. Each lists when to use it, preconditions, steps, quality criteria, constraints, fallbacks and what to record. |
| Subagents (`.claude/agents/*.md`) | `job-evaluator` (grades one exported batch), `company-researcher` (public facts about one employer), `fact-checker` (read-only audit of a document or claim), `source-scout` (finds offers in one slice of the market). They write files or return JSON; they never write to the database and never contact anyone. |
| Hooks (`.claude/hooks/`) | `session_start.py` prints the session brief; `guard.py` checks tool calls against the rules in `ajs/privacy/guardrules.py`. Both are standard-library only. |
| Settings (`.claude/settings.json`) | Permission rules (allow, ask, deny) and hook registration. |
| Methodology (`methodology/`) | Principles, lessons learned, rule catalog, quality gates, learning loop and prompting patterns: the reasons behind the instructions. |

### The `ajs` package

| Module | Role |
|---|---|
| `ajs/paths.py`, `ajs/config.py` | Data home resolution and validation, derived paths, database URL, dashboard address. `paths.py` is standard-library only so the hooks can use it. |
| `ajs/models.py`, `ajs/labels.py`, `migrations/` | SQLModel tables, allowed vocabulary values with plain-language labels, Alembic migrations. |
| `ajs/services/` | The only code that changes recruitment state: offers, companies, research notes, evaluations, plan, applications, documents (CV versions and letters), packages and approvals, inbox, interviews, decisions, local rules, session notes, run log, metrics, maintenance. |
| `ajs/cli/` | The `ajs` command: one module per command group, each calling services. |
| `ajs/api/` | Local REST API (JSON) for reads and non-privileged writes. Packages, approvals and submissions are not exposed. Records with history (offers, applications, companies, interviews, evaluations, decisions, rules, session notes) cannot be deleted; offers are archived (`POST /api/offers/{id}/archive`). |
| `ajs/web/`, `ajs/templates/`, `ajs/static/` | The dashboard: server-rendered Jinja2 pages with htmx, Pico CSS and Chart.js vendored (no build step, works offline). |
| `ajs/cv/` | Master CV schema and validation, CV import, variants, rendering (LaTeX, headless Chromium or HTML), checks of user-printed PDFs, ATS text check, claim audit. |
| `ajs/sources/` | Adapters for public job boards of applicant tracking systems, polite HTTP, liveness checks. |
| `ajs/brief.py` | The session brief (standard-library only). |
| `ajs/privacy/` | Guard rules and the repository privacy scanner (both standard-library only). |
| `ajs/automation/` | Optional browser module (Playwright): fills forms, guarded submit. |
| `ajs/analytics/` | Metrics, cohorts and segments for strategy reviews. |

### Data home

Private, outside the repository; layout in [PRIVACY.md](../PRIVACY.md#where-data-is-stored). Three authoritative stores: `profile.yaml`, `master-cv.yaml` and `state/ajs.db`. Documents in `artifacts/` are referenced from the database by sha256.

## Data flow: one cycle

```mermaid
sequenceDiagram
    actor U as User
    participant C as Claude Code
    participant S as Subagents
    participant A as ajs (services)
    participant D as Dashboard
    C->>A: offers add (validated, deduplicated)
    C->>A: eval export (batch files in drafts/)
    C->>S: one job-evaluator per batch
    S-->>C: result files
    C->>A: validate evaluations, then eval import
    C->>A: plan build (pending decision)
    C->>U: shortlist with a recommendation
    U->>C: "yes to these five"
    C->>A: cv variant, render, audit
    C->>A: apps create, apply prepare (sealed package)
    C->>U: "the package is waiting in the dashboard"
    U->>D: approve this exact package
    U->>U: sends it (or the browser module submits it)
    C->>A: apply mark-sent / apply submit (with evidence)
    C->>A: inbox record (each e-mail once, status update)
```

1. **Search.** Offers come from public job-board APIs, career pages, web search or links the user pastes. Claude (or a `source-scout`) writes them to a JSON file in `drafts/`, runs `ajs validate offers`, then `ajs offers add`. Duplicates are matched by normalized URL, job id in the source system, or company + title + location.
2. **Evaluation.** `ajs eval export` writes batch files with the offers and a candidate summary without contact details. `job-evaluator` subagents grade the batches in parallel. Claude validates each result (`ajs validate evaluations`), checks coverage and samples facts, then imports it (`ajs eval import`, all or nothing).
3. **Plan.** `ajs plan build` keeps offers with a grade at or above `policies.min_grade_to_apply`, no hard blockers, still open, not applied to, within the per-company (or corporate group) limit and the reapply cooldown. It creates a pending decision; nothing happens until the user answers.
4. **Documents.** A CV variant is a spec that selects and orders confirmed facts from the master CV. The variant check refuses new technologies, titles, employers, numbers, dates, certificates or higher language levels. Rendering produces a PDF (LaTeX, or the HTML layout printed by the browser module) or HTML for the user to save as PDF, plus plain text; a PDF the user made themselves can be attached to the version (`ajs cv attach-pdf`); the ATS check and claim audit run on the result.
5. **Package and approval.** `ajs apply prepare` copies the CV, letter and answers into a read-only package folder and seals it with a hash. The user approves that package in the dashboard. Any change produces a new package and needs a new approval.
6. **Sending.** The user sends it (default), or the browser module fills the form for the user to send, or, with `submit_with_approval`, submits it after checking the approval against the recomputed hash. "Sent" needs evidence; otherwise the result is "unconfirmed" and the next step is checking mail.
7. **Inbox and interviews.** Each recruitment e-mail is recorded once by message id; recording a linked message moves the application status (rejection, invitation, offer, question, acknowledgement). Interviews are recorded only with confirmed times.
8. **Session end.** Decisions, rules and a session note are written, so the next session's brief starts from the recorded state.

## Design decisions

### Claude Code is the agent; no own LLM client or agent framework

The project does not call a model API and does not ship an agent loop. Claude Code already provides the model, tool use, subagents, skills, hooks, permissions, web search and connectors, and the user already has access to it. Reimplementing these would add API keys to manage, a second permission system to audit, and code to maintain, without making the job search better. What the project adds is what Claude Code does not know: the job-search procedures, the safety rules, and a validated state store.

### One authoritative source per kind of state

| Kind | Source | Written by |
|---|---|---|
| Methodology, procedures, safety rules | `CLAUDE.md`, `.claude/`, `methodology/` | Maintainers (contributions); local learning never edits them |
| Preferences and policies | `profile.yaml` | `ajs profile set/unset` (validated) or agent edit followed by `ajs profile validate` |
| Professional facts | `master-cv.yaml` | Agent edits followed by `ajs cv validate`; every fact carries `confirmed` |
| Recruitment state | `state/ajs.db` | `ajs` services only; read-only SQL through `ajs db query` |
| Documents and evidence | `artifacts/` | `ajs` services only; referenced by sha256, locked once sent |
| Local decisions and corrections | `decisions`, `local_rules` tables | `ajs decisions …`, `ajs rules …` |

When the same fact lives in two places, the copies drift and the agent cannot tell which one is right. The database never stores a copy of the profile, and conversation memory is never the source of a number or a status.

### Data home outside the repository

Private data would otherwise be one `git add .` away from being published. `ajs init` refuses a data home inside any git working tree, the guard refuses to write private data into the repository even in developer mode, and the pre-commit scan is the last check. The default `~/agentic-job-search-data` keeps the data easy to find and back up, separate from the code the user updates with `git pull`.

### Package `ajs` instead of `app`

A top-level package named `app` collides with many other projects once installed. `ajs` is specific and matches the command name.

### A single `ajs` CLI instead of a folder of scripts

Every repeatable operation is an `ajs` subcommand. One entry point means one write path through the services, consistent validation, `--json` output and exit codes everywhere, discoverability through `ajs --help`, and a permission rule as simple as `Bash(uv run ajs *)`. Ad-hoc scripts that each open the database are exactly what the guard is designed to block.

### A new baseline migration

The schema starts from a fresh Alembic baseline (`0001`) with English names, new tables for evaluations, decisions, local rules, session notes, mail, packages, approvals and submissions, and no `profile` table (the YAML file is authoritative). There were no existing installations to migrate, so a clean baseline was simpler and clearer than a chain of renames. Later changes are ordinary revisions.

### Approvals only in the dashboard

The approval is the one action that must come from the human, so it is the one action the agent has no path to. No CLI command, API endpoint or service function available to the agent creates an approval. The dashboard approval handler accepts a request only when it comes from the dashboard's own origin, carries a one-time token issued when the page was rendered (bound to the package hash, valid for 15 minutes), has the review box ticked and the short confirmation code from the page typed in, and the package files still hash to the value shown. The guard blocks HTTP clients, scripts, web tools and browser tools from reaching the dashboard, and the automation browser refuses to open it. This detects and hinders forgery; it does not make forgery impossible, because Claude Code runs as the user and the database is the user's file (see [SECURITY.md](../SECURITY.md#6-the-approval-gate)). See [approval-gate.md](approval-gate.md).

### Standard-library hooks

The hooks run before `uv sync`, with whatever `python3` the system has, on every tool call. They therefore use only the standard library, stay compatible with Python 3.8, run in isolated mode (`python3 -I`), make no network requests, and finish quickly. The guard's rules are plain Python with unit tests, so they can be read and reviewed.

### Local-only dashboard without a build step

The dashboard binds to `127.0.0.1`, accepts only local host names, and serves vendored static files. There is no JavaScript toolchain to install and nothing is loaded from the internet.

## Security boundaries

See [SECURITY.md](../SECURITY.md) for the threat model and the layers (instructions, guard, permissions, single write path, read-only SQL, approval gate, privacy scan).
