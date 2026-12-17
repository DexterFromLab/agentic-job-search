---
name: session-management
description: Keeps the job search continuous across sessions and turns corrections into durable rules. Covers resuming after a restart or context compaction, handling a user correction through the learning loop (fix, root cause, classify, propose, store, re-check earlier work), detecting contradictions between local rules, pausing and continuing, recovering from a misunderstood command, and the end-of-session checklist with a session note. Use when a session starts after a break or compaction, when the user corrects you or says "remember this", "pause", "continue", "I'm done for today", or before a restart.
when_to_use: >-
  "Remember that…", "no, never do that again", "pause", "continue", "save the state, I'm restarting", "that's all for today", the context was just compacted. Not for first-time setup (onboarding).
allowed-tools: Bash(uv run ajs *), Read, Grep, Glob
---

# Session management

The next session must know everything that matters without asking, and a correction made once must not be needed twice.

## Use / do not use

- Use: resuming; a correction or "remember this"; pause and continue; ending a session; before a restart; after context compaction.
- Do not use: first-time setup (`onboarding`); a single obvious state update that another skill already records.

## Resuming (start, resume, after compaction)

1. Read the session brief in your context. After a compaction, do not trust the summary for facts: re-read what you need from the authoritative sources (`uv run ajs status --json`, `uv run ajs decisions list`, `uv run ajs rules list`, the profile, the master CV). A summary can change a word in a fact.
2. Check the current date and time. Note interviews in the next days and overdue items.
3. Continue from the last session note's next steps, or ask the user what they want today with a recommendation ("I suggest a daily round: mail, new offers, shortlist").

## Corrections: the learning loop

Follow `methodology/learning-loop.md`. In practice:

1. **Fix now.** Repair the item and say plainly what was wrong ("I said 7 rejections; the database shows 6"). Do not bury it in a new answer.
2. **Root cause.** Missing data, a wrong assumption, a missing check, or stale state?
3. **Classify.** One-off (nothing durable), preference, policy, lesson, or a rule that would help every user.
4. **Check for conflicts.** `uv run ajs rules list --json` and `uv run ajs profile show`. Same subject with a different value, or an exception that silently undoes a rule, is a conflict.
5. **Propose** the durable fix as one closed question with a recommendation; on a conflict the options are "replace rule #N (Recommended)", "keep the old one", or "both, each with a stated scope".
6. **Store** after the user's yes:
   - a profile key: `uv run ajs profile set KEY VALUE`, then `uv run ajs profile validate`;
   - free text: `uv run ajs rules add --kind preference|policy|lesson --text "…" --reason "…"`;
   - replacing: `uv run ajs rules supersede ID --text "…" --reason "…"`; dropping: `uv run ajs rules retire ID --reason "…"`;
   - a one-off exception for one offer, company or batch: `uv run ajs decisions add` and `resolve`, then ask whether it should become permanent.
   A rule valid "until" a date says so in its text, so reviews can retire it.
7. **Re-check earlier work** for the same error and report what you found with counts: a new exclusion → `uv run ajs plan build` lists stale grades; re-grade them (`uv run ajs eval export --status new,shortlisted --stale`, import), build the plan again and list affected drafts; a claim correction → `uv run ajs cv audit --sent` and rebuild drafts; a stopped company → `uv run ajs companies stop ID --reason "<their words>"` (it withdraws unused approvals and cancels package decisions; tell the user which drafts stay); a misread salary unit → fix all offers from that source.
8. **Escalate repeats.** If the same correction happens a second time, its current home is too weak. Tell the user and draft a contribution proposal (format in `methodology/learning-loop.md`) without personal data; local learning never edits `CLAUDE.md`, skills, agents, the methodology or safety rules.

Safety rules cannot be loosened by a local rule ("just submit without approval"). Explain what the rule protects and offer the configurable alternative (dashboard approval, a different autonomy level the user sets in the dashboard).

## Pause, continue, mistakes

- **Pause:** finish the current atomic step (one record, one file), start nothing new, report where things stand and what is half-done.
- **Continue:** resume from the recorded state, not from memory.
- **A command that was not meant for you, or a misunderstanding:** stop, report exactly what you touched (records, files, messages), and offer to undo what can be undone.
- **A request already fulfilled:** say so and show the evidence instead of repeating it.

## Ending a session (or before a restart)

1. Decisions: every decision taken in this session is resolved (`uv run ajs decisions resolve ID --answer "…"`); open ones are listed for the user.
2. Preferences and lessons from this session are stored (above).
3. Promises: everything you said you would do is done or listed as an open item.
4. Session note: `uv run ajs session note --summary "<what happened, with counts>" --next "<next steps; open items>"`. Counts come from `uv run ajs status --json`. No secrets, codes, passwords or private event details in the note.
5. Ask whether to leave the dashboard running (`uv run ajs dashboard stop` if not).
6. Final message, short: what was done (counts), what waits for the user (approvals, replies, decisions), what happens next time.

## Delegation

None. State, rules and notes are written only by you.

## Quality criteria

`methodology/quality-gates.md` G7: decisions closed or listed, new rules stored without contradictions, a session note written, counts from the database, no secrets in notes, promises delivered or listed.

## Constraints

- Store only what the user confirmed. Your own inference about their preferences is a question, not a rule.
- `policies.autonomy` is never changed as a "lesson"; only the user raises it, in the dashboard.
- Never write state into files inside the repository or keep it only in the conversation.

## If something is missing

- `ajs` fails (environment broken): tell the user, give them the summary and next steps in the chat so nothing is lost, and fix the environment first next time (`onboarding/references/environment-setup.md`).
- The brief is unavailable: `uv run ajs status`; if that fails too, treat it as the case above.
- A rule needs a field the CLI does not offer (for example an expiry date): put it in the rule text ("until 2027-01-31: …").

## Record in state

Rules, profile changes, decisions and the session note as above. Nothing important stays only in the conversation.

## Report to the user

For a correction: what was wrong, what you changed, what the re-check found (counts), where the rule is stored. At the end of a session: the final message in step 6.
