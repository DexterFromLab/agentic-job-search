---
name: strategy-review
description: Reviews how the job search is going using numbers from the database (mature cohorts, counts next to every percentage, segments as hints), checks the pipeline, retires stale or contradictory local rules, and proposes a few concrete changes for the user to decide, without claiming causes the data cannot show. Use weekly, when the user asks whether the search is working, after a run of rejections or silence, or before changing targets, sources or volume.
when_to_use: >-
  "Is this working?", "why is nobody answering?", "weekly review", "should we change something?", "how many did we send?". Not for a quick status line (use `uv run ajs status`).
argument-hint: "[period, e.g. 'last 4 weeks']"
allowed-tools: Bash(uv run ajs *), Read, Write, Grep, Glob
---

# Strategy review

Give the user an honest, modest picture of what the data shows, and a short list of decisions worth making. Small numbers swing widely; say so.

## Use / do not use

- Use: a weekly or periodic review; the user asks whether the approach works; before changing targets, sources, grades or volume.
- Do not use: for a quick count (`uv run ajs status`), or to analyze one rejection.

## Preconditions

- Applications exist. With fewer than about 10 applications older than 7 days, do a pipeline-only review and say why the response numbers are not meaningful yet.
- Read [references/metrics-and-pitfalls.md](references/metrics-and-pitfalls.md) before interpreting any number.

## Procedure

1. **Numbers.** `uv run ajs report metrics --json` (mature cohorts only: `--min-age-days`, default 14) and `uv run ajs report segments --json`, plus `uv run ajs status --json`. Use these numbers only; never recount from memory.
2. **Outcomes.** For the mature cohort: applications, any response, positive responses (invitations, questions, offers), rejections, no reply; each as a count and, when the count allows, a percentage. Median days to first response if available.
3. **Segments.** Look at the segments the report gives (source, role family, grade, country, seniority in title, CV track). A segment with at least 15 applications and no response after 14 days is a candidate for lower priority. Present it as a hint, not proof.
4. **Pipeline.** Open offers by grade (`uv run ajs eval list --json`), shortlisted but not prepared, packages waiting for approval, overdue reviews, holds (`uv run ajs decisions list`). If there are far more good offers than the user can handle, recommend improving selection and documents rather than adding sources.
5. **Rules and decisions hygiene.** `uv run ajs rules list`: retire rules whose "until" date passed or that a profile key now covers (`uv run ajs rules retire ID --reason "…"`); find contradictions and ask one closed question per conflict; close pending decisions that were answered elsewhere (`uv run ajs decisions resolve ID --answer "…"`). Do retirements only with the user's yes.
6. **Recommendations.** Two to four, each with the evidence (counts), the trade-off, and options with one marked "(Recommended)". Typical ones: lower the priority of a silent segment; spend effort on referrals; strengthen a CV track; adjust `policies.min_grade_to_apply`; add or drop a source; change the weekly volume.
7. **Write the review** from `templates/review/weekly-review.md` into `<data home>/drafts/reviews/<YYYY-MM-DD>.md` and give the full path.
8. **Decide and record.** Ask the user to decide; record each decision (`uv run ajs decisions add` / `resolve`), and apply agreed changes (`uv run ajs profile set …`, `uv run ajs rules add|supersede|retire …`). Then a session note.

## Delegation

`fact-checker` in mode "claim" to verify a market benchmark before citing it. Brief: the claim as worded, where you found it, a budget of a few searches and fetches, "return the verdict JSON". Never cite a benchmark that was not checked at its primary source, and quote its caveats.

## Quality criteria

`methodology/quality-gates.md` G9: mature cohorts only, counts shown with every percentage, segments as hints, benchmarks verified with caveats, no causal claims.

## Constraints

- No causal claims ("the new CV caused more replies"). Say what changed and what was observed, and that the sample cannot separate causes.
- Do not attribute outcomes to this tool, the agent, or any single change.
- The user decides every change; the review proposes.

## If something is missing

- Report commands unavailable or failing: use `uv run ajs status --json` and read-only queries (`uv run ajs db query "SELECT status, COUNT(*) FROM applications GROUP BY status"`); say the review is limited.
- Too little data: a pipeline review plus the date when a first real review makes sense.

## Record in state

Decisions, profile changes, rule changes (with `--reason` naming the review), the review file in drafts, and a session note.

## Report to the user

Five to ten lines in their language: what happened (counts), what it may suggest (hedged), the decisions you recommend, and the path to the full review.
