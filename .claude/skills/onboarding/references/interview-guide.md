# Onboarding interview guide

Read this before stage 4 of onboarding (professional facts). It covers how to ask, the question plan, how to confirm facts, and the path for people without a CV. Examples use fictional people.

## How to ask

- One question, or a small group of closely related ones, per message. A person who is not technical should never see field names, YAML or commands.
- Ask in the user's language. Use their words for roles and skills; offer the market's usual title only as a suggestion they accept or reject.
- Offer choices when the answer space is small ("Remote, hybrid, on-site, or a mix?"), and open questions when it is not ("What did you actually do day to day there?").
- For anything with a decision, give options with one marked "(Recommended)" and a one-line reason.
- Show progress: "Two more topics and we are done with your experience."
- If the user hesitates or does not know, write nothing. Note it as an open question and move on.

## Question plan

| Step | Topic | Ask | Store |
|---|---|---|---|
| 1 | Language | Confirm the language you inferred; ask CV languages | `candidate.conversation_language`, `candidate.document_languages` |
| 2 | Identity basics | Name for documents, city, time zone (infer and confirm) | `candidate.display_name`, `candidate.timezone`, `person` in master CV |
| 3 | Current/last role | Title, employer, dates, what they did, what they are proud of | `experience` |
| 4 | Earlier roles | Same, one role at a time; older roles can be shorter | `experience` |
| 5 | Projects | Side or study projects worth showing; their role; can they demo it? public link? | `projects`, `links` |
| 6 | Education | Degree, institution, years | `education` |
| 7 | Certificates | Exact name, issuer, year, expiry | `certifications` |
| 8 | Skills | Which they could discuss in an interview, and how deeply | `skills` with `level` |
| 9 | Languages | Certified level, or honest self-assessment | `languages` |
| 10 | Gaps | Periods without work and how they want them described (briefly, or not at all) | `experience` note or a local preference rule |
| 11 | Never mention | Topics, projects or numbers that must not appear | `do_not_mention` |
| 12 | Market, target, dealbreakers, pay, policies | See SKILL.md stages 5–10 | `profile.yaml` |

## Confirming facts

A fact extracted from an old CV is a claim, not yet a fact. Confirm it with the user before any document uses it.

1. Show one role or section at a time, in plain language, as you understood it:
   "At Example Logistics (2019–2023) you were a Python developer. You built the order API and kept the test suite running. Is that right, and is there anything you would not want to claim?"
2. Ask specifically about the risky parts: numbers ("Is 40% a measured result, or an estimate?"), technologies ("Did you use Kubernetes yourself, or did another team run it?"), titles ("Was 'lead' your official title?"), dates (month and year).
3. Record the answer exactly: set `confirmed: true` and a short `evidence` note ("confirmed by the candidate during onboarding; used daily 2020–2023"). If the user corrects the wording, change the text first.
4. If the user does not remember or is unsure, keep `confirmed: false` and add it to the open questions. Never fill the gap with a likely value.
5. Re-run `uv run ajs cv validate` after each group and fix what it reports.

Things to ask about rather than assume:

- **Certificates**: the exact name and year, and whether it is still valid. An expired certificate stays in the master CV with its `expires` date and is never presented as current.
- **Course certificates** (an online course, a vendor badge): ask for the exact name and issuer; record it as what it is.
- **Numbers the user cannot back** ("I grew the followers a lot"): describe the work without a number. Never estimate one for them.
- **Skills with light use**: the level is what they can defend in an interview ("simple deployments", `level: basic`), not what sounds good.
- **Language levels**: the certified level, or a self-assessment the user states. Practical fluency beyond a certificate goes into `evidence`, never into a higher `level`.
- **Business status**: never imply a company the user does not have. A personal project is a project.
- **Working style** (for example, building mostly with AI tools): record it as their stance (`uv run ajs rules add --kind preference …`), not as a gap.

## Preferences and ethics

- Ask directly which industries they will not work in and which dealbreakers they have. Do not infer from earlier CVs, employers or hobbies.
- Store only what they confirm, in their words. Explain that only these rules reject offers; everything else becomes a described gap.
- Preferences may differ by place ("in my city on-site is fine, elsewhere only remote"): store cities and work modes, and add a local preference rule for the nuance.

## No CV yet (career starters)

Some users have never written a CV. Build the master CV from conversation:

1. Reassure in one sentence: "We will build it together from what you have done; you do not need a CV to start."
2. Ask about any work, including part-time, seasonal and volunteer roles; study projects; clubs and responsibilities; tools they use.
3. For each item ask what they did, for whom, for how long, and what changed because of it. Record outcomes only as the user states them; if they say "followers grew but I don't know how much", write the work, not a number.
4. Explain terms they may not know, in one sentence each, when they first appear (for example: "An ATS is the system many employers use to receive applications; it reads your CV automatically, so we keep the layout simple.").
5. Suggest a one-page CV (`policies.cv_max_pages: 1`) and confirm.
6. Nervous about interviews? Note it; `interview-preparation` will help later. Do not turn onboarding into coaching.

## Ending onboarding

- Summarize in plain words: who they are as a candidate, target roles, where, dealbreakers, pay floor, how you will work together, open questions.
- Ask "Is anything wrong or missing?" and fix it before marking onboarding completed.
