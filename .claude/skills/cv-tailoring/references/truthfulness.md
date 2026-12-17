# Truthfulness rules for documents

Read this before writing a CV spec, a letter, a form answer or a reply. It applies to everything sent in the candidate's name. Background: `methodology/principles.md` (principles 1–3), `methodology/lessons-learned.md` (section "CV and claims").

## The test

Could the candidate explain and defend this sentence in a technical interview, today, without notice? If not, it does not go in.

## Allowed and forbidden rephrasing

A variant may select, order, shorten and reword confirmed facts. It may not change what is claimed.

| Master fact | Allowed | Forbidden | Why |
|---|---|---|---|
| "Built the order API in Python (FastAPI) used by the warehouse team" | "Built a FastAPI order service for the warehouse team" | "Led the design of the company's microservice platform" | New scope and a leadership claim |
| Skill: Kubernetes, `level: basic`, evidence "simple deployments" | "Kubernetes: simple deployments" | "Kubernetes expert", Kubernetes in the headline | Higher level; a lightly used tool in the headline |
| 6 years as a developer, 2 of them with Airflow | "6 years of software development"; "2 years with Airflow" | "6 years of data engineering"; "6 years of Airflow" | Years count per domain, never the career total |
| Project marked as a proof of concept | "Proof of concept of a route optimizer" | "Route optimizer used in production" | A PoC is a PoC |
| "Volunteer social-media manager for a sports club (1 year)" | "Ran the club's social media for a year: posts, events, a monthly newsletter" | "Grew followers by 300%" | A number the candidate cannot back |
| Language: English `B2` (evidence: "uses it daily at work") | "English: B2 (daily working language)" | "English: C1", "fluent (C1)" | Never a higher level than certified |
| Certificate with `expires: 2022` | "18th Edition (expired 2022)" or leave it out | "18th Edition certified" | Expired is not current |
| No Go in the master CV; the offer requires Go | Leave Go out; in the letter: "I have not used Go professionally; my backend work is in Python" | Go in skills, "familiar with Go", Go in the headline | A technology the candidate did not use is never added to fit an offer |
| Former employer (end date in the past) | Past tense | Present tense | Tense is a claim too |
| Personal project, no company registered | "Own project" | "Founder of X Ltd", "CEO" | Never imply an entity that does not exist |
| A feature that never worked | Leave it out | Listing it as delivered | Only what worked |

## Facts the candidate states outside the CV

The master CV is not everything the candidate knows. When they tell you something true that is not in it:

- Use it in conversation and interview preparation, marked as candidate-confirmed.
- Offer to add it to the master CV; add it only with their yes (Edit the YAML for the new fact, then `uv run ajs cv confirm ID --evidence "stated by the candidate on <date>"`).
- Never mark it "to correct" just because the CV does not contain it.

The rule against inflation restrains you, not the candidate's own knowledge.

## Claim audit (before anything is sent)

1. Code checks: `uv run ajs cv variant` rejects new facts; `uv run ajs cv audit VERSION` flags risky phrases, tense, per-domain years, adoption or user claims, language levels and `do_not_mention` topics; `uv run ajs apply prepare` audits the letter and the answers too.
2. Your check, sentence by sentence: map each claim to a master fact id. A sentence with no matching fact is removed or rewritten.
3. Numbers: each must exist in the master CV, unchanged.
4. Words that inflate without a fact behind them: "expert", "led", "architected", "owned", "spearheaded", "senior" (unless the title was held), "in production", "used daily by", "for thousands of users".
5. Language levels in forms: answer with the recorded level. If the wording of a question implies a higher level ("excellent English?"), ask the user.
6. Shared text blocks (a paragraph reused across letters): check them once against the master CV before reuse. One wrong shared sentence multiplies across every application.

## Self-assessment and form questions

- A self-rating or "years with X" question with no basis in the master CV goes to the user; never guess it.
- A dropdown with no true option: pick the nearest true one and report which and why.
- Facts the user confirms for forms (notice period, start date, work authorization) live in `standard_answers` in the profile; reuse them, and check them against the master CV when they state facts.

## `do_not_mention`

Topics, projects or figures in `do_not_mention` never appear in any document, letter, answer or reply, even when they would fit the offer. If an offer seems to need one, ask the user instead.

## When a claim turns out wrong

Follow the retroactive audit in `SKILL.md`: fix the master CV with the user's wording, audit sent and draft documents (`uv run ajs cv audit --sent`), rebuild drafts, keep sent files as sent, and prepare a per-company "what they received / what is true / what to say" list for interviews.
