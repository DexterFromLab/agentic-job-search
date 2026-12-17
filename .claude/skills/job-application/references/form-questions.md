# Form questions: how to answer

Read this before writing the answers file for a package. Every answer is a claim made in the candidate's name: it follows `../../cv-tailoring/references/truthfulness.md`, and `uv run ajs apply prepare` audits it against the master CV.

## Sources of answers, in order

1. Confirmed master CV facts, for anything about experience: years per domain, skills with their levels, languages, certificates.
2. `standard_answers` in the profile, for logistics the user confirmed: notice period, earliest start, work authorization, salary expectation wording, relocation. They never state experience or skills.
3. The user, for anything else. Never fill a gap with a guess.

## Question types

| Type | Rule |
|---|---|
| Knock-out ("Do you have 5+ years of Go?", "Do you hold a current licence X?") | Answer truthfully. If the true answer is far below the requirement, the application is pointless: skip the offer with the reason and tell the user. A small gap gets a truthful answer, shown to the user before sending. |
| Years with a tool or domain | Count from the master CV dates for that skill or domain, never the career total. No basis in the CV: ask the user. |
| Self-ratings (1–5, "beginner/expert") | From the skill level in the master CV. No basis: ask the user. Never pick a higher rating. |
| Language level | The recorded level. If the wording implies more ("excellent", "native-like"), ask the user. A yes/no "fluent?" follows the user's own recorded self-assessment. |
| Salary expectation | A range whose lower bound the candidate truly accepts, never below an amount already submitted to this employer. Never state the private floor as such. State gross/net and the period explicitly. Unknown: ask the user; never invent an amount. |
| Notice period, start date, work authorization, relocation, travel | From `standard_answers`; ask if missing and offer to save the answer. |
| Conflict of interest, previous employment at this company, relatives working there | Ask the user unless a standard answer exists. |
| Open questions ("Why do you want to join us?") | Two or three plain sentences from confirmed facts, in the form's language, within its limit. The user approves the text. |
| Optional demographic questions | "Prefer not to say", unless the user chose otherwise. |
| "How did you hear about us?" | The true source of the offer. |
| Referrer / "who referred you?" | The referrer's name only if the user says there is one; otherwise empty. Never the candidate's own name. |
| Consents | Required ones are shown to the user and ticked. Optional ones (future recruitment, marketing, talent pool) follow `policies.optional_consents`: `ask` (ask the user), `accept`, `decline`. Prefer manual review over automated AI screening when the form offers the choice. |
| Files | The CV only in the CV upload field; the letter only where a letter is asked for; never a CV in a photo field. |
| A dropdown with no true option | The nearest true option; report which and why. |

## Unknown questions become decisions

When several forms ask something the profile does not answer, do not ask case by case. Ask one principle-level question with a recommendation, then record it:

```
Some forms ask whether you accept occasional weekend work.
  a) Answer "yes, occasionally" when the form allows it (Recommended): matches what you told me about shutdown work.
  b) Always answer "no".
  c) Ask me each time.
```

Record the answer as a standard answer (`uv run ajs profile set standard_answers.weekend_work "…"`) or a local rule (`uv run ajs rules add --kind policy …`), so the question does not come back.

## Answers file

Write it to `<data home>/drafts/answers/<application_id>.json`. The format `ajs apply prepare --answers` accepts is shown by `uv run ajs apply prepare --help`. Keep, for each answer: the question as shown on the form, the answer, and its source (`standard_answer`, `master_cv` with fact ids, `user` with date, or `policy`). Answers the user approved are marked so.

## Before the package is prepared

- Re-read every value once more as the recruiter will see it: digits in amounts, gross vs net, units, dates, phone format, the meaning of each field from its surrounding labels ("Privacy notice" is not "notice period"; "Language / level" is a language, not seniority).
- Field limits respected; text meant for pasting is plain (no tables or aligned columns).
