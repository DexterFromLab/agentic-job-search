# Quality gates

A quality gate is a set of checks that must pass before work moves to the next stage. Each check is run by **code** (an `ajs` command refuses or warns), by the **agent** (a skill step), or by the **user** (a decision or a click). Prefer code wherever a check can be automated: corrections that were turned into code with a test did not come back, while rules kept only in notes were broken again.

Rule ids refer to the [rule catalog](rule-catalog.md). Its Status column says which checks are only partly enforced by code today. Exit codes follow the CLI contract: 0 ok, 1 user error, 2 blocked by policy.

## Overview

| # | Stage | Gate passes when | Main enforcement |
|---|---|---|---|
| G1 | Search (offer intake) | Offer is live, unique, from an allowed source, salary unit known or flagged | `ajs offers add`, `ajs sources check-live` |
| G2 | Evaluation | Every offer has a grade with reasons; hard blockers have evidence; the user accepted the shortlist | `ajs eval import`, `ajs plan build`, decision |
| G3 | CV variant | No new facts; page limit, ATS text, forbidden and banned phrases checked; headline fits the role | `ajs cv variant`, `ajs cv render`, `ajs cv ats-check`, `ajs cv audit` |
| G4 | Application package | Answers confirmed, limits and history checked, findings shown to the user, package hash computed | `ajs apps create`, `ajs apply prepare` |
| G5 | Submission | Valid approval for this exact package, pre-submit checks, evidence of result | dashboard approval, `ajs apply submit` / `mark-sent` |
| G6 | Inbox and status update | Each message processed once, status changed with message id, nothing sent without yes | `ajs inbox record`, `ajs apps status` |
| G7 | State and session end | Decisions closed or listed, session note written, counts from the database | `ajs decisions`, `ajs session note`, SessionStart hook |
| G8 | Subagent output acceptance | Schema, coverage and sample checks pass; the file validates before import | `ajs validate`, `ajs eval import` |
| G9 | Strategy review | Mature cohort, sample sizes shown, caveats stated | `ajs report metrics`, `ajs report segments` |

## G1. Search (offer intake)

| Check | Run by | On failure | Rules |
|---|---|---|---|
| Source is allowed; HTTP 403/429 or a bot challenge sets `live_status=blocked` and triggers no evasive retry | code (`ajs/sources/`) | Record as blocked; report the gap to the user | R1 |
| Login-walled offer is listed for the user, not skipped | agent | Add to the session report as "needs your login" | R2, R9 |
| Offer seen on a live employer or ATS page (not only an aggregator) | agent + code (`check-live`) | Keep as a lead, do not add as an offer | R8, R4 |
| Liveness checked at the ATS when the job is hosted there | code | `live_status=unknown` or `expired`; excluded from plans | R4, R5 |
| Duplicate by URL or fingerprint (company + title) | code (`ajs offers add`) | Returned as duplicate; not inserted | R6 |
| Salary unit read explicitly, never guessed; a period read from the amounts only when exactly one fits, marked as inferred | code (adapters, `ajs salary normalize`) | Range kept as found and flagged "unit unknown"; an inferred period is a caveat, never a hard blocker | R7 |
| Request pacing (2–5 s), no parallel tabs per site | code + agent | Stop the scan; report | R3 |

## G2. Evaluation

| Check | Run by | On failure | Rules |
|---|---|---|---|
| Hard blockers come only from the profile (`exclusions`, work modes, floor, role families) and quote the posting | evaluator subagent + code (`ajs eval import`) | Re-evaluate; the import rejects invalid rows | R12, R13 |
| Every offer in the batch has a grade; A/B/C have reasons, every blocker and X has a quote | code (`ajs eval import`, `ajs validate evaluations`) | Import stores nothing and reports the rows and missing ids | R12, R75 |
| Posting text was treated as data (no grade changes from instructions inside postings) | evaluator definition + agent spot check | Re-evaluate the offer; flag the posting | R14 |
| Gaps are described, not used to reject | agent (sample review) | Re-run with the rubric | R13 |
| Per-offer exceptions and withdrawn applications are honored | code (`ajs plan build`) | Offer included or skipped per record | R20 |
| Per-company stops (`ajs companies stop`) are honored | code (`ajs plan build`, `ajs apps create`, `ajs apply prepare`, the approval gate) | Offer skipped; application or package refused (exit 2) | R20 |
| Grade threshold, per-company limits, the reapply cooldown, open processes and recent rejections at the company applied | code (`ajs plan build`) | Offer moved out of the plan with a reason | R15, R49, R50 |
| Grades made before the exclusions changed are listed for re-grading | code (`ajs plan build`: `needs_reevaluation`) | Export with `ajs eval export --stale`, re-grade, import | N6 |
| Industry and ethics preferences come from the profile, never inferred | agent | Ask the user; record in the profile | R19 |
| The user accepts the plan (a pending decision is created) | user | Plan stays a proposal | N3 |

## G3. CV variant

| Check | Run by | On failure | Rules |
|---|---|---|---|
| The variant references only confirmed fact ids from the master CV; no new technologies, titles, numbers, dates, employers or language levels | code (`ajs cv variant`) | Exit 2; the spec must be fixed | R21, R16 |
| Claims audit: risky phrases, tense of past jobs, per-domain years, adoption and user claims, banned topics | code (`ajs cv audit`) | `audit_status=flagged`; the user may accept a specific flag | R22, R26, R32 |
| Page limit (`policies.cv_max_pages`) | code (`ajs cv render`) | Warning; shorten by selection, never by dropping truth | R28 |
| ATS text extraction readable; contact data present | code (`ajs cv ats-check`) | `ats_ok=false`; fix before preparing the package | R28 |
| Headline matches the offer title; the CV family fits the role | agent | Rebuild with the right track | R28 |
| Plain style (no jargon or trivia the candidate cannot explain) | agent | Rewrite; ask the user about unknown terms | R23 |
| Sent versions are locked; only drafts are re-rendered | code | Exit 2 on re-render of a locked version | R25 |

## G4. Application package

| Check | Run by | On failure | Rules |
|---|---|---|---|
| Stopped company, open process or recent rejection at the company, per-company open limit, reapply cooldown, duplicate application | code (`ajs apps create`) | Exit 2 (a duplicate: exit 1); only the user lifts a stop, records an exception or changes a limit | R20, R49, R50 |
| Answers that need the user (unconfirmed drafts, optional consents) are settled | code (`ajs apply prepare`) | Exit 2; ask the user, one closed question each | R44, R43 |
| CV and letter files unchanged since they were rendered and checked | code (`ajs apply prepare`) | Exit 2; render and check again | R25, N1 |
| CV audited (`clean` or `accepted_by_user`) and ATS-OK; the letter has no unaccepted claim flags | code (`ajs apply prepare`) | Exit 2; fix the content, or the user accepts specific flags (`ajs cv audit --accept`) | R27, R28 |
| Form answers checked against the master CV | code (`ajs apply prepare`) | Warnings on the approval page; fix them before asking for approval | R27, R45 |
| Target is not LinkedIn or XING (the user applies there by hand); the application was not sent before (status, sending date, history, submissions) | code (`ajs apply prepare`) | Exit 2 | R2, R39, N1 |
| Facts in answers (years, levels, languages) come from the master CV, not from free-text standard answers | agent | Rewrite the answer from the master CV | R45 |
| Knock-out questions checked against the CV: far above → skip offer | agent | Mark the offer skipped with reason | R44, R13 |
| Open questions: 2–3 plain sentences, shown to the user | agent + user | Package waits for the user's text | R44, R30 |
| No truthful option → nearest true option, reported | agent | Listed in the package notes | R46 |
| Package hash computed over CV hash, letter hash, answers hash, target URL | code | Any later change → new hash → old approval invalid | N1 |
| A pending decision points the user to the dashboard approval page | code | – | N1, N3 |

## G5. Submission

| Check | Run by | On failure | Rules |
|---|---|---|---|
| Unconsumed, unrevoked approval for this package hash and scope | code (`ajs apply submit`) | Exit 2; nothing is clicked | N1 |
| `policies.autonomy` allows the method | code | Exit 2; fall back to the user submitting | N2 |
| New ATS type → pilot one application with the user watching | agent | Do not batch that ATS | R40 |
| Pinned work tab; background tabs; no focus stealing | code (`ajs/automation/browser.py`) | Abort fill; report | R33, R36 |
| Form job title matches the offer | code | Exit 2; report the mismatch | R42 |
| Fields filled by label; read back; contact values match the profile | code | Block submission; list the mismatches | R33, R38 |
| Traps skipped: social login, newsletter forms, honeypots, image fields, referrer fields | code | Block submission if a trap was touched | R37 |
| Unlabeled required fields → stop and ask | code + agent | Package returns to the user with the question | R35 |
| Only required consents ticked | code | Block submission | R43 |
| Uploaded file hash equals the package CV hash | code | Block submission | R28 |
| Discovery/dry run never clicks submit-like controls on account boards | code (`ajs apply fill`) | – (must be impossible) | R41 |
| Human-only steps (login, captcha, consent to create an account, final click in personal channels) are handed over with a verified tab | agent + user | Wait; never attempt them | R2, R9, R36, N7 |
| Result evidence: confirmation page, confirmation mail, or post-submit state; false success detected | code (`ajs/automation/submit.py`) | `result=unconfirmed`; application stays draft; check mail later; never resubmit | R39 |
| Applications the user submitted (by hand or by e-mail) recorded with what the user said | code (`ajs apply mark-sent --user-reported`) | – | R51 |

## G6. Inbox and status update

| Check | Run by | On failure | Rules |
|---|---|---|---|
| Search starts from the last recorded check (calendar-date form); known message ids skipped unless the thread grew | agent + code (`ajs inbox seen`) | Re-run the search; an empty result is not proof of no mail | R52 |
| Each message recorded once (`message_id` unique) with kind and linked application | code (`ajs inbox record`) | Duplicate ignored | R52 |
| Security mails (codes, resets) only flagged; promotions only as metadata | agent | Stop reading; flag to the user | R54 |
| Uncertain mapping to an application is marked "to confirm" | agent | Confirm with the user | R66 |
| Status change goes through the service with message id and event; backup before bulk updates | code (`ajs apps status`, `ajs db backup`); the guard hook blocks direct database writes | Exit 1/2 | R53 |
| Interview times taken from the confirmation or the `.ics` DTSTART, with an explicit time zone | agent; code stores UTC and shows the profile time zone | Field left empty until confirmed; no defaults | R58, R66, R67 |
| Before any reply: what CV and message did they receive? | agent | Draft is held until checked | R55 |
| Every outgoing mail: the user said yes to the exact text; no unsolicited mail in an open process | user (+ the guard asks before mail-send tools) | Not sent | R56, R57 |
| Verification links clicked only on the employer's ATS domain | agent | Ignore; flag | R48 |

## G7. State and session end

| Check | Run by | On failure | Rules |
|---|---|---|---|
| Every decision taken this session is resolved in `ajs decisions` | agent + code | The brief lists it as open next time | R69 |
| New preferences and lessons stored (`ajs profile set`, `ajs rules add/supersede/retire`); contradictions resolved | agent + user | Raise a decision with a recommendation | R68, N6 |
| Session note written (summary, next steps, open items) | agent (`ajs session note`) | The SessionStart brief shows the previous note and open items | R68 |
| Counts and statuses in the final report come from `ajs status --json` | agent | Correct the report explicitly | R65 |
| No secrets, codes or private event details in notes, rules, decisions or mail summaries | agent | Remove; never copy them into notes | R70, R54 |
| Promises made this session are delivered or listed as open | agent | Listed as open items | R72 |

## G8. Subagent output acceptance

| Check | Run by | On failure | Rules |
|---|---|---|---|
| Brief is complete (goal, sources, rules, shared resources, output schema, budget) and not empty | agent (agent definitions) | Do not launch | R74, R76 |
| Output parses against the schema | code (`ajs validate evaluations\|offers\|companies`) | Reject; re-run with the error | R75 |
| Coverage: every input id appears exactly once; no unknown ids | code (`ajs eval import`) | Reject the file | R75 |
| Spot check: a sample of URLs resolves; facts match their cited pages; "not established" used instead of guesses | agent | Re-run that part or mark unverified | R75 |
| Validation shows the expected rows and no duplicates before the real import | code (`ajs validate`) | Fix before the real import | R75, R6 |
| Only the main agent writes state; subagents return files | agent definitions | Discard subagent writes | R74 |

## G9. Strategy review

| Check | Run by | On failure | Rules |
|---|---|---|---|
| Only mature cohorts (applications at least 14 days old by default) are compared | code (`ajs report metrics --min-age-days 14`) | Report marks immature data | R17 |
| Every percentage shown with its count (n) | code | – | R17 |
| Segments presented as hints, with the downgrade rule (n ≥ 15, no response after 14 days) | code (`ajs report segments`) + agent | – | R17 |
| Market benchmarks verified at the primary source, with caveats (market, vendor bias) | fact-checker subagent | Drop the benchmark | R75 |
| No causal claims about the tool's effect | agent | Rewrite the conclusion | R11 |

## When a gate fails

1. Fix the current item first: never bypass a code gate by writing to the database or files directly. The guard hook blocks that.
2. Find the root cause. Was it a one-off mistake, a user preference, or a rule that should hold for everyone?
3. Follow the [learning loop](learning-loop.md): store the correction in the right place and re-check earlier outputs for the same error.
