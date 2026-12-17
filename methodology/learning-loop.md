# Learning loop

Agentic Job Search learns from corrections. This document describes how a mistake becomes a durable correction in your local installation, what local learning may and may not change, how contradictions between local rules are found and resolved, and how a rule that turns out to be universal can be proposed upstream.

## Why a loop is needed

In the job search this project comes from, more than 120 corrections were recorded. How long a correction lasted depended almost entirely on where it was stored:

| Where the correction lived | What happened |
|---|---|
| Only in the conversation | Lost at the next session. A promise made in one session was broken in the next. |
| In free-form notes | Worked, but went stale. A "waiting for approval" note outlived the approval and misled later sessions. An append-only notes store never deleted anything and kept contradicting itself. |
| In code with a test | Never came back: focus stealing, Escape closing modals, clicking social-login buttons, submitting to the wrong role's form. |

The loop below gives every correction a home, an owner and a lifecycle.

## The loop

```
incident (agent mistake, user correction, or a failed quality gate)
  1. fix now          repair the current item; tell the user what was wrong
  2. root cause       why did it happen? missing data, wrong assumption, missing check?
  3. classify         one-off | user preference | local policy | lesson | universal rule
  4. propose          a durable correction, with a recommendation, as a closed question
  5. store            ajs profile set | ajs rules add/supersede/retire | (universal) contribution
  6. re-check         look for the same error in earlier outputs and fix them
```

### 1. Fix now

Repair the item at hand, and say plainly what was wrong and what was changed. Correct numbers explicitly ("I said 7 rejections; the database shows 6"). Do not hide the mistake inside a new answer.

### 2. Root cause

Ask what made the mistake possible:

- **Missing data:** the profile does not say it (for example, no exclusion for a duty the user does not accept).
- **Wrong assumption:** the agent guessed a default, a time zone or a salary unit.
- **Missing check:** nothing stopped the error (for example, no title match before submit).
- **Stale state:** an old note or summary was trusted over the database or mail.

### 3. Classify

| Class | Test | Example | Where it goes |
|---|---|---|---|
| One-off | Will not recur, or the context is unique | A pasted table broke on one website | Nowhere durable; mention it in the session note if useful |
| User preference | Another user could reasonably choose differently | "We skip roles that require frequent travel"; preferred form of address in e-mails | `ajs profile set …` (validated keys) or `ajs rules add --kind preference` |
| Local policy | A limit or procedure this user wants enforced | "At most N open applications per company"; "no more applications to company X" | `ajs profile set policies.…`, a decision record, or `ajs rules add --kind policy` |
| Lesson | A local insight about how to work with this user or market | "In this market most offers come from one board; check its liveness API" | `ajs rules add --kind lesson` |
| Universal rule | Would prevent the same mistake for any user | "Dry runs must never click Apply on account-based boards" | Contribution to the repository (see "Proposing a universal rule upstream") |

If you are unsure, store it locally as a lesson. Universal rules need evidence beyond one user.

### 4. Propose

Present the correction as a closed question with a recommendation (pattern P4):

```
I treated two spellings of the same company as different companies, so the
per-company limit did not count them together. Proposed durable fix:
  a) Treat these two spellings as one company (Recommended): limits will count them together.
  b) Keep them separate.
```

The user decides. Do not store a preference the user did not confirm.

### 5. Store

| What | Command | Notes |
|---|---|---|
| Preference or policy with a schema key | `ajs profile set <key> <value>` then `ajs profile validate` | Validated: enums, types, unknown keys rejected |
| Free-text preference, policy or lesson | `ajs rules add --kind preference\|policy\|lesson --text "…" --reason "…"` | `origin` records where it came from (user correction, onboarding, review). Add `--review-at` for a rule that is valid only until a date |
| Replace an existing rule | `ajs rules supersede <id> --text "…" --reason "…"` | The old rule becomes `superseded`, with a link to the new one |
| Drop a rule | `ajs rules retire <id> --reason "…"` | Status `retired`; kept for history |
| Exception for one offer | `ajs offers update <id> --set user_exception='<the user's reason>'` | The planner includes the offer regardless of grade and blockers |
| Stop or exception for one company | `ajs decisions add` linked to the company | The planner does not read company decisions yet (R20); check the plan against them |

Local rules live in the `local_rules` table (`id, kind, text, reason, status, supersedes_id, origin, review_at, created_at, updated_at`), with status `active`, `superseded` or `retired`. The SessionStart brief lists active rules (id and the first 80 characters, up to 10) and rules due for review, so every new session starts with them. To see them all, run `ajs rules list`; `ajs rules list --due` shows the rules whose review date has passed.

### 6. Re-check earlier outputs

A correction is not finished until earlier work has been checked for the same error:

| New rule | Retroactive check |
|---|---|
| A new exclusion | Grade the affected offers again: `ajs eval export --status new,shortlisted --include-evaluated`, evaluate, `ajs eval import`, then `ajs plan build`. The planner works from the latest grades and does not match exclusions as text, so offers graded before the exclusion must be graded again. Review keyword hits for false positives (a "no X" phrase is not X). |
| A truthfulness rule (for example, about years of experience) | `ajs cv audit --sent` re-checks sent CVs and letters by text extraction. Rebuild drafts, keep sent files unchanged, and list per employer the points to clarify at interview. Check drafted form answers and standard answers by hand. |
| A company is stopped | `ajs companies stop ID --reason "<the user's words>"`: the plan skips it, new applications and packages are refused, unused approvals of its drafts are withdrawn and their package decisions cancelled. Tell the user which drafts remain. |
| A salary unit was misread for one source | Correct the unit on the affected offers, then rebuild the plans built from them. |

Tell the user what the re-check found, with counts from the database.

## What local learning may not change

Local learning adapts the system to one user. It never edits the shared methodology or the safety layer:

| Never changed by local learning | Why | How it changes instead |
|---|---|---|
| `.claude/skills/**`, `.claude/agents/**`, `CLAUDE.md`, `methodology/**` | Shared by all users; reviewed as a whole | Contribution (pull request) |
| Safety invariants: approval gate, no account creation, no password handling, no circumvention of blocks, evidence before "applied", no e-mail without yes | They protect the user and third parties from agent mistakes and prompt injection | Contribution, with a security review |
| Source code under `ajs/`, hooks, `.claude/settings.json` | The code is where invariants are enforced | Contribution with tests |
| `policies.autonomy` | Only the user raises it, in the dashboard | The user, in the dashboard settings |

A local rule may **tighten** a safety invariant (for example, "I submit every application myself"), never loosen it. If a user asks the agent to loosen one ("just click submit, skip the approval"), the agent explains the invariant and offers the configurable alternative: approving packages in the dashboard, or a different `policies.autonomy` level set by the user in the dashboard.

Policy limits such as the per-company cap are the user's settings too. The agent proposes a change and the user confirms it; the agent never raises a limit on its own to get past a refusal.

## Detecting contradictions

Contradictions were the main failure of free-form memory: an old line and its correction lived side by side. The loop prevents this at write time and finds leftovers at review time.

**At write time** (before `ajs rules add` or `ajs profile set`):

1. List what already exists on the same topic: `ajs rules list --json` and `ajs profile show`.
2. Compare the new rule with each active rule and profile value. Look for the same subject (company, channel, limit, claim, time window) with a different value, or an exception that silently undoes a rule.
3. If there is a conflict, do not add the rule silently. Ask the user one closed question: "keep new (supersede #12)", "keep old", or "both, with a stated scope". Include a recommendation.
4. Store the answer with `supersede`, `retire`, or two rules with explicit scope ("for referrals only", "for this batch only").

**At review time** (in `strategy-review` or at session end):

- Rules that are due for review (`ajs rules list --due`) are retired or given a new date.
- Pending decisions that are already answered elsewhere are closed.
- Rules that the profile now covers are retired in favor of the profile key.

## Resolving contradictions

Apply these in order:

1. **Safety first.** A safety invariant cannot be loosened by a local rule, whatever its date.
2. **The user's latest explicit decision wins** over older notes and over the agent's own plans. An agent that keeps spreading work over several days after the user asked for everything at once is following a stale plan.
3. **Specific beats general**, within its stated scope: a decision for one batch or one company does not rewrite the general policy.
4. **One-off overrides stay one-off.** Record them as decisions, then ask whether to make them permanent.
5. **Authoritative sources beat notes.** Facts belong in `master-cv.yaml`, preferences in `profile.yaml`, state in the database. A local rule that restates a fact differently is a bug: fix the source and retire the rule.

The [rule catalog](rule-catalog.md#contradictions-and-resolutions) lists 13 contradictions found when the rules were compared, and how each was resolved.

## Escalating repeated corrections

If the same kind of correction happens twice, the current home is too weak:

| Repeated in | Move it to |
|---|---|
| Conversation | A local rule or profile key |
| A local rule that is still broken | A skill step or quality gate (contribution) |
| A skill step that is still broken | Code with a test (contribution) |

Example: a written rule against unearned seniority titles in CV headlines was broken anyway. The check now lives in `ajs cv variant`, which rejects new titles.

## Proposing a universal rule upstream

When a local rule would protect every user, propose it through a contribution (see `CONTRIBUTING.md`).

**What qualifies:**

- It prevents a mistake that does not depend on one person's preferences.
- It has happened (ideally to more than one user) or is a clear safety issue.
- It can be stated without personal data.

**What to include** (issue or pull request):

```
Title: <short rule>
Failure mode: <what goes wrong, without names, employers, places, amounts or dates>
Rule: <one or two sentences>
Class: universal principle | skill procedure | reference doc | safety invariant | code-enforced invariant
Proposed location: <exact path, e.g. .claude/skills/job-application/references/ats-forms.md>
Verification: <unit test, or an agent scenario in tests/agent-scenarios/scenarios/>
Conflicts checked: <rule ids in methodology/rule-catalog.md this touches>
```

**Before submitting:**

- Remove personal data. Never paste logs, e-mails, CV text, database rows or screenshots.
- Run `uv run ajs privacy scan --path <changed files>`.
- Add a row to `methodology/rule-catalog.md` (next free id, with status) and, where useful, an entry in `methodology/lessons-learned.md`.

**Review:** maintainers check that the rule is general, does not contradict existing rules (or that it resolves the contradiction explicitly), and comes with a test or scenario. Once it is merged, users can retire their local copy with `ajs rules retire <id> --reason "now upstream: R<n>"`.

## Signs the loop is working

- The same correction does not come back in later sessions.
- The SessionStart brief shows few, current, non-contradictory local rules.
- The number of open pending decisions stays small, and each has an owner.
- Retroactive checks report what they found, with numbers from the database.

None of this measures job search success. It measures whether the system stops repeating mistakes.
