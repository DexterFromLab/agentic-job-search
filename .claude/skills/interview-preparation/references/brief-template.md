# Filling the interview brief and debrief

The templates are `templates/interview/brief.md` and `templates/interview/debrief.md`. This file says where each section's content comes from and what to watch for. Write the filled files to `<data home>/drafts/interviews/<interview_id>/`.

## Brief: section by section

| Section | Source | Watch for |
|---|---|---|
| When and how | `uv run ajs interviews list --json`, the latest invitation e-mail or calendar file | Time in the user's time zone with the zone named; duration, format and link only if stated; check the current time |
| Who | The invitation; public professional profiles only | Role titles, not private details. Unknown is "not established" |
| The role and terms | The offer (`ajs offers show`), the evaluation | Work mode, contract type and range as the posting states them |
| What they received | `ajs apps show APP --json`: CV version, letter, answers, stated salary, date sent | Quote the sent documents, not the master CV |
| Sent CV vs reality | `uv run ajs cv audit VERSION` on the sent version, plus your reading | One row per weaker claim: what they read, what is true, a calm sentence to say if asked |
| Gaps and honest answers | The evaluation's gaps | One honest sentence per gap, plus related experience where true |
| Your strongest points | Evaluation strengths mapped to master CV facts | Two or three, each with a short example from the master CV |
| Company | `company-researcher` notes or your research, with sources | Every fact with a source and date; "not established" instead of a guess |
| Domain notes | The posting, then general knowledge | Label each note "from the posting" or "general knowledge" |
| Pay | `negotiation.md`, the salary stated in the application | The stated range is the anchor; never below what was submitted; the floor stays private |
| Questions to ask | Posting, research, the candidate's priorities | Include the employer's tool and AI policy when it matters to the candidate |
| Logistics | Invitation | Documents to bring, test tasks, deadlines |

## Last-minute checklist

Five lines, nothing more: link or phone and local time; who and their role; the role and the salary already stated; two points to make; one question to ask.

## Debrief: what to capture

| Field | Notes |
|---|---|
| Date, kind, participants | As it happened, not as planned |
| What they asked | The questions the user remembers, especially unexpected ones |
| What the user said about pay, availability, other processes | Exact figures and words; these bind later stages |
| Claims beyond the master CV | True ones: candidate-confirmed evidence (offer to add to the master CV). Overstated ones: to clarify next time |
| Impressions | The user's, in their words; yours only if asked |
| Outcome and next step | With a date if one was given; "not established" otherwise |
| Learnings | Preferences or dealbreakers that surfaced; route them through the learning loop |

Record the essentials with `uv run ajs interviews update ID` and the status with `uv run ajs apps status`. The debrief file keeps the detail.
