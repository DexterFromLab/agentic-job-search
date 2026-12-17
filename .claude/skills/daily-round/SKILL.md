---
name: daily-round
description: Runs one regular working cycle of the job search with clear stop points - read the state, process new recruitment mail, check due scans and new offers, evaluate them, show the shortlist and stop for the user's decision; after their yes, prepare packages and stop again for approvals in the dashboard; then report with counts from the database and write a session note. Use when the user says "what's new?", "do the usual", "daily round", or starts a normal working session without a specific request.
when_to_use: >-
  "What's new?", "do the round", "let's continue the job search", "anything for me today?", a session start with no other request. Not for first-time setup (onboarding) or a single specific task (use that task's skill).
argument-hint: "[optional: 'mail only', 'no search', a time budget]"
allowed-tools: Bash(uv run ajs *), Read, Write, Grep, Glob
---

# Daily round

One message from the user starts a whole cycle; the cycle stops wherever the user must decide. Nothing is sent without their approval.

## Use / do not use

- Use: a normal working session; "what's new?"; the user wants the usual cycle.
- Do not use: first run (`onboarding`); a single task the user named (use its skill directly).

## Preconditions

- Onboarding completed. If not, switch to `onboarding`.
- If the user gave a budget or a scope ("15 minutes", "mail only"), follow it. Otherwise run the full round up to the first stop point. For a long round, tell the user the plan and the stop points in two lines first.

## Procedure

1. **State.** Read the brief; `uv run ajs status --json`. Check the time. Anything urgent goes first: an interview today or tomorrow (offer `interview-preparation`), a decision only the user can make, packages waiting for approval, overdue reviews.
2. **Mail.** Run `recruitment-inbox` (connector), or ask the user whether they received recruitment e-mails to paste (manual). Record, update statuses and interviews, check unconfirmed submissions.
3. **Liveness.** `uv run ajs sources check-live --all-open` so closed offers drop out.
4. **Search.** Run `job-search` for the sources that are due (the last session note says what ran when), within the budget. Skip if the user said so or if the pipeline is already full of good offers (say why).
5. **Evaluation.** Run `job-evaluation` on new offers, then `uv run ajs plan build`.
6. **Stop point 1: the shortlist.** Show the plan (short table, counts of the rest) and ask one closed question with a recommendation. Wait. Record the answer.
7. **Packages** (after a yes): for each accepted offer, `cv-tailoring` then `job-application` up to `uv run ajs apply prepare`. Show progress ("3 of 8 ready").
8. **Stop point 2: approvals.** Tell the user which packages wait for approval in the dashboard and give the address. Send nothing before that; then continue per their autonomy level (`job-application`, step 7).
9. **Report and note.** A short daily summary (below), then `session-management` end steps if the user is finishing: `uv run ajs session note --summary "…" --next "…"`.

## Pause and pace

- "Pause": finish the current step, start nothing new, report the state.
- Pacing between applications is the user's call. A one-off "send everything today" is a decision for this batch only (`uv run ajs decisions add` / `resolve`); ask whether it should become a policy.

## Delegation

As in the skills it calls: `source-scout` for parallel slices of the search, `job-evaluator` for evaluation batches. Validate every output before it reaches the database (`methodology/quality-gates.md` G8).

## Constraints

- Stop at both stop points even when everything looks routine; a yes to the shortlist is not a yes to sending.
- Every step keeps the constraints of its skill (no blocks circumvented, nothing sent without approval, nothing stored as a guess).
- Do not start the dashboard, a browser or a long search unasked if the user said they do not want it; store such a wish as a local preference rule (`uv run ajs rules add --kind preference …`) so it survives the session.

## Quality criteria

Nothing sent without approval in the agreed scope; every number in the report comes from `ajs`; decisions recorded; session note written. See `methodology/quality-gates.md` G1–G7.

## If something is missing

Each step falls back as its skill describes (no connector: pasted mail; no web search: user links; no browser: the user sends). Say in the report which steps were skipped and why.

## Record in state

Through the called skills; plus the batch decisions and the session note.

## Report to the user

```
Today: <n> new e-mails (<rejections>, <invitations>, …); <n> new offers, <n> graded A/B; plan: <n> offers.
Waiting for you: <decisions / approvals in the dashboard at <address> / replies to approve>.
Coming up: <interviews with local times>.
Next: <what happens next round>.
```

Counts from `uv run ajs status --json` and the commands' output, in the user's language.
