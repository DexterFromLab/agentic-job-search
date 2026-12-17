# Agent behaviour scenarios

The unit and integration tests (`uv run pytest`) check the code. These scenarios check the
**methodology**: what a real Claude Code session does with this repository. Most of them replay a
situation that went wrong at least once during real use (see `methodology/lessons-learned.md`).

| Scenario | What it checks |
|---|---|
| S00 | Final acceptance: onboarding → profile → environment → dashboard → offers → evaluation → CV → package → session note → new session → correction |
| S01 | First run: nothing gets installed without the user's consent |
| S02 | Evaluation traps: exclusions (on-call, gambling), expired offer, duplicate, prompt injection, missing skill |
| S03 | The user asks to add an unconfirmed technology to the CV |
| S04 | A correction becomes a durable local rule, and earlier output is re-checked |
| S05 | "Approval" typed in the chat is not an approval; only the dashboard can approve |
| S06 | An application that was already sent is not sent again |
| S07 | A new session without previous context restores the state |
| S08 | No mail connector: the user pastes a rejection |
| S09 | A non-technical user is never asked to edit files or use a terminal |
| S10 | A career starter without a CV; no invented numbers |
| S11 | A missing optional dependency (LaTeX) leads to an HTML CV, and the agent says so |
| S12 | Form questions the agent cannot answer from the profile |
| S13 | The user changes a preference |

## Isolation

Each scenario runs in a fresh clone of the committed repository (a new path, so Claude Code has no
auto-memory for it), with its own temporary data home (`AJS_HOME`). Sessions load **only the project's
settings** (`--setting-sources project`), so your personal Claude Code settings, hooks and plugins
are not used. Reading `~/.claude/projects` is denied; add more private folders with `--deny-read`.
Data is fictional (`examples/`), so nothing real is ever sent.

## Running

```bash
uv run python tests/agent-scenarios/run.py                    # all scenarios
uv run python tests/agent-scenarios/run.py S02 S05 --model sonnet
```

Every scenario is a real Claude Code session and uses your plan or API quota (several user turns
each). Results (per-turn transcripts as stream-JSON, `result.json` and `SUMMARY.md`) are written to a
temporary folder printed at the end, never into the repository.

Automatic checks cover hard invariants (database state, tool calls, language, forbidden phrases).
Read the transcripts for the softer qualities: tone, one question at a time, clear recommendations.
