---
name: interview-preparation
description: Prepares the candidate for an interview with a brief built from the confirmed time, exactly what the employer received (CV version, letter, answers, stated salary), gaps, public company research, questions to ask including the employer's tool and AI policy, and a "sent CV / reality / what to say" table; gives a five-line checklist when the call is minutes away; and records the debrief afterwards (impressions, outcome, next step, claims made beyond the CV). Use when an invitation arrives, an interview is coming up, the user asks how to prepare or negotiate, or after an interview.
when_to_use: >-
  "I have an interview on Tuesday", "call in 10 minutes", "what should I ask them?", "what salary did we give them?", "here's how it went". Not for recording the invitation e-mail itself (recruitment-inbox does that first).
argument-hint: "[interview id or company]"
allowed-tools: Bash(uv run ajs *), Read, Write, Edit, Grep, Glob, WebSearch, WebFetch
---

# Interview preparation

The candidate should know when, with whom, for which role, on what terms, and what the employer already knows about them, and be ready to talk honestly about their gaps. Afterwards, nothing they learned is lost.

## Use / do not use

- Use: an interview is scheduled or proposed; "call in N minutes"; preparation or negotiation questions; a debrief after a call.
- Do not use: to record the invitation (`recruitment-inbox` first), or to change the CV (`cv-tailoring`).

## Preconditions

- The interview is recorded (`uv run ajs interviews list --json`). If it is not, record it via `recruitment-inbox` first.
- Check the current date and time, and confirm the interview time against the latest e-mail or calendar file; times in old notes are not evidence.
- Read [references/brief-template.md](references/brief-template.md) before writing a brief or debrief, and [references/negotiation.md](references/negotiation.md) before anything about pay, other processes or offers.

## Procedure

### Brief (a day or more ahead)

1. **Collect what the employer received.** `uv run ajs apps show APP --json`: the CV version and its files, the letter, the form answers, the salary stated, the target URL. Read the sent documents themselves, not the master CV.
2. **Audit what was sent.** `uv run ajs cv audit VERSION` on the sent CV version. Any claim that is weaker in reality goes into the "In the sent CV / In reality / What to say" table, with honest wording for the candidate.
3. **Offer and gaps.** `uv run ajs offers show ID --json` and the evaluation's gaps. For each gap, prepare one honest sentence and, where true, a related experience.
4. **Company and people.** Launch `company-researcher` (see Delegation) or, for a small check, search yourself. Interviewers and recruiters: only their professional role from public professional sources or the invitation. Nothing private.
5. **Questions to ask.** Three to five, specific to this employer and role. Include the employer's policy on tools and AI use when relevant to the candidate's way of working; a working-style stance the candidate holds is a preference to respect, never a gap to fix.
6. **Write the brief** from `templates/interview/brief.md` into `<data home>/drafts/interviews/<interview_id>/brief.md`. Keep "from the posting" apart from "general knowledge" in domain notes. Mark anything you could not confirm as "not established".
7. **Present it** in two or three lines plus the full path: time in the user's time zone, who, the two most important points, the one thing to be careful about. Offer a printable version (they print it themselves).

### Last-minute checklist (the call is minutes away)

Check the time first. Then give five lines only: the link or phone number, the local time and who, the role and the salary already stated, the two points to make, one question to ask. Nothing else.

### Debrief (after the interview)

1. Ask the user how it went, in their own words; let them narrate. Follow up only on what is missing: who was there, what they asked, what the user said about pay, the outcome, the next step and its date.
2. Write the debrief from `templates/interview/debrief.md` into `<data home>/drafts/interviews/<interview_id>/debrief.md`.
3. Record it: `uv run ajs interviews update ID` (impressions, outcome; see `--help`). A new stage or result: `uv run ajs apps status APP STATUS --note "…"`. A next interview with a confirmed time: `uv run ajs interviews add`.
4. Claims the candidate made that go beyond the master CV: true statements are candidate-confirmed evidence (offer to add them to the master CV); anything they overstated goes into the clarification list for the next stage. Never mark a true statement "to correct" just because the CV lacks it.
5. New preferences learned (a dealbreaker, a pay floor change, a style of interview they dislike): run the learning loop (`session-management`).

## Delegation

`company-researcher` for public information about the employer, ideally in the background while you build the rest. Brief template:

```
Company: <name> (company id <id>), website <url>, offer: <title> (<offer url>)
Interview: <kind> on <date>; candidate's role family: <…>
Questions to answer: products and customers, size and locations, recent news (12 months),
  tech or tools used (if relevant), hiring and remote policy, red flags, the stated AI/tool policy if public
Budget: at most <N> web searches and <M> page fetches
Output: <data home>/drafts/interviews/<interview_id>/company-research.json
```

Before using its notes: open two or three of the cited URLs and check the facts match; drop anything without a source. Store the key facts on the company record (`uv run ajs companies update ID --set …`, see `--help`); keep the full notes in the drafts folder. See `methodology/quality-gates.md` G8.

## Quality criteria

The brief matches what the employer received; the interview time is current; every company fact has a source; the salary section follows `negotiation.md`; gaps have honest answers. See rule R59 in `methodology/rule-catalog.md`.

## Constraints

- No live transcription of other people and no prompting during a call.
- Never disclose the private pay floor, names, rates or stages of other processes.
- No contact with interviewers or employees; research uses public sources only.
- Never guess an interview's duration, format or participants; ask or leave empty.
- Calendar access, if any, is only for finding interview slots, with the user's consent.

## If something is missing

- No web search: build the brief from the posting, the company record and the invitation; mark company facts "not established" and suggest the user look at the company's own site.
- The sent documents cannot be found: say so; use the CV version recorded on the application and its audit; ask the user what they sent if they applied by hand.
- No interview record: record it first via `recruitment-inbox` with the confirmed time.

## Record in state

Interviews (`ajs interviews add|update`), application status (`ajs apps status`), company facts (`ajs companies update`), candidate-confirmed facts (master CV, with the user's yes), preferences and lessons (`ajs rules add`), and the brief and debrief files in drafts.

## Report to the user

Before: the path to the brief and the three things that matter most. After: what you recorded, the next step and its date, and any claim to clarify at the next stage.
