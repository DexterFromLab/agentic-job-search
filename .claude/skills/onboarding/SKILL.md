---
name: onboarding
description: First-run setup and profile building for a job seeker. Checks the environment, installs dependencies only after consent, creates the private data home, turns an existing CV (or a conversation, for people without one) into confirmed facts, records target roles, preferences, exclusions, pay and policies, starts the dashboard and the first search. Use when the session brief says there is no data home, the profile is not initialized or onboarding is not completed; when the user says they want to find a job and nothing is set up; or when they bring a new CV or want to redo their profile.
when_to_use: >-
  First message like "I want to find a job", "help me look for work", "here is my CV", "let's start over". For one small preference change, use `uv run ajs profile set` directly instead of the whole skill.
argument-hint: "[path to an existing CV file]"
allowed-tools: Bash(uv run ajs *), Bash(uv --version), Bash(command -v *), Read, Write, Edit, Grep, Glob
---

# Onboarding

Build everything the job search needs from the user's own words: a validated `profile.yaml` (preferences and policies) and a `master-cv.yaml` where every fact is confirmed by the user. The user never edits files; you write them and summarize in plain words.

## Use / do not use

- Use: first run; the brief says `no_data_home` or `not_initialized`; `onboarding.completed` is false; a new CV; "start over".
- Do not use: a single preference change (`uv run ajs profile set KEY VALUE`), a single fact correction (edit `master-cv.yaml`, then `uv run ajs cv validate`), or when onboarding is completed and the user asks for something else.
- Resuming: if `onboarding.steps_done` already lists steps (`uv run ajs profile get onboarding.steps_done`), continue with the first missing one and say so.

## Preconditions

- Nothing is required. The SessionStart brief tells you the state; if it is unavailable, run `uv run ajs status` (it works when nothing is initialized).

## Procedure

At the start, say how it will go: about 30–45 minutes, one question at a time, and they can stop whenever they like; you will continue where you left off. Go stage by stage. Ask one question, or a small group of related ones, at a time. After each stage, write what you learned (profile or master CV), validate, add the stage name to `onboarding.steps_done`, and tell the user in one or two sentences what you recorded. Read [references/interview-guide.md](references/interview-guide.md) before stage 3: it has the question plan, how to confirm facts, and the path for people without a CV.

1. **Language.** Infer the user's language from their first message and confirm it in that language ("Shall we talk in Polish?"). From now on talk only in that language. Ask which languages their CVs should be in (usually the language of the job market; English for international offers). Store after `ajs init` (stage 2): `candidate.conversation_language`, `candidate.document_languages`.
2. **Environment and data home.** Follow [references/environment-setup.md](references/environment-setup.md): check `uv`, ask before `uv sync`, run `uv run ajs doctor`, agree where private data lives (the default `~/agentic-job-search-data` is recommended; never inside this repository), run `uv run ajs init` (or `uv run ajs init --home PATH`). Explain in one sentence what the data home is ("a private folder on your computer with your profile, CV facts and job-search records; nothing in it is uploaded"). Then offer to start the dashboard (`uv run ajs dashboard start`) so they can see their profile fill up; its pages are in English.
3. **Who they are, in brief.** Name as it should appear on documents, location, time zone (IANA name, e.g. `Europe/Warsaw`; infer from the city and confirm). Profile keys: `candidate.display_name`, `candidate.timezone`.
4. **Professional facts.** With a CV: `uv run ajs cv import FILE` copies it into the data home and prints its text. Structure the text into `master-cv.yaml` following [references/master-cv-guide.md](references/master-cv-guide.md), every fact with `confirmed: false`. Run `uv run ajs cv validate`. Then confirm the facts with the user in small groups (one job at a time). Record each yes with `uv run ajs cv confirm ID… [--children] --evidence "confirmed by the user in chat on <date>"`: it changes only the `confirmed` flag and `evidence`, keeps a backup, and validates. When the user says their whole CV is true (also before you showed any group), first apply the exceptions they named (a lower skill level, a summary they do not want used), then confirm the rest in one step: `uv run ajs cv confirm --all --except ID… --evidence "<their words, with the date>"`. Do not ask about those facts again. Never flip flags with sed or scripts. Without a CV: build the facts through conversation (interview guide, "No CV yet"). In both cases ask about: certificates (exact name, issuer, year, expiry; never guess), language levels (certified, or an honest self-assessment), skills they could discuss in an interview, links to public work, gaps in employment and how they want them described, and topics that must never appear (`do_not_mention`). Finish with `uv run ajs cv show --unconfirmed`: it must list nothing the user wants used.
5. **Market.** Country, cities they can commute to, work modes (remote, hybrid, on-site; they may differ by city: ask), relocation. Where they already look for jobs (`market.sources`). Keys: `market.country`, `market.cities`, `market.work_modes`, `market.relocation`, `market.sources`.
6. **Target.** Roles (job titles in the user's words, plus the usual market titles you suggest and they accept), seniority, industries they like, industries they will not work in. Ask about industries and ethics directly; never infer them from an old CV. Keys: `target.roles`, `target.seniority`, `target.industries`, `target.avoid_industries`.
7. **Dealbreakers.** Ask what would make them say no regardless of pay (examples: on-call duty, night shifts, a contract type, travel, a commute). Store only what they confirm, in their words: `exclusions`. Explain that everything else will be shown as a "gap", not used to reject offers.
8. **Pay.** Currency, their minimum, contract types they accept. If they give a yearly, daily or hourly amount, convert it with `uv run ajs salary normalize --amount A --period P --currency C`, show the monthly result, and store the monthly floor after they confirm: `compensation.currency`, `compensation.minimum_monthly`, `compensation.contract_types`. Exchange rates only if they give them (`compensation.fx_rates`). Tell them the minimum is private and never sent to employers.
9. **How you will work together (policies).** Explain the three autonomy levels in plain words: `prepare_only` (default: you prepare everything, they send), `fill_forms` (you also fill forms in a visible browser, they review and click send), `submit_with_approval` (you send only packages they approved one by one in the dashboard). Say that raising the level is done by them in the dashboard settings, never by you; if they want a higher level, give them the dashboard's Settings page address and wait until they have changed it. Then present the other defaults in one short plain paragraph ("at most 3 open applications per company, only good or strong matches, a reminder after 10 days of silence, …") and ask "OK, or change something?" instead of one question per key. The keys: `policies.max_open_applications_per_company` (default 3), `policies.min_grade_to_apply` (default B), `policies.followup_after_days`, `policies.ghosted_after_days`, `policies.reapply_cooldown_days`, `policies.optional_consents` (ask / accept / decline), `policies.cv_max_pages` (suggest the market norm, e.g. 2 for most experienced candidates, 1 for career starters). Standard form answers (notice period, earliest start date, work authorization, salary expectation wording; `standard_answers.<key>`) can wait until the first form asks for them; record each one when the user confirms it.
10. **Integrations (optional).** E-mail: `none`, `manual` (they paste recruiter e-mails), or `gmail_mcp` (only if they want to connect it; they sign in themselves). To connect Gmail with a claude.ai login: they open claude.ai/customize/connectors in their browser, add Gmail and sign in there; then type `/mcp` in Claude Code to check it is listed (restart Claude Code if not). Set `gmail_mcp` only after you can see the connector's tools. If they would rather not, `manual` works the same way with pasted e-mails. Browser module: only if they chose `fill_forms` or higher and agree to install it. Web search: enabled unless they object. Keys: `integrations.email`, `integrations.browser`, `integrations.web_search`.
11. **Confirm the whole picture.** Summarize the profile and the main facts in plain words (no YAML), ask "Is anything wrong or missing?", fix what they say. Run `uv run ajs profile validate` and `uv run ajs cv validate`. Then `uv run ajs profile set onboarding.completed true` and `uv run ajs profile set onboarding.completed_at <ISO date-time with offset>`.
12. **Dashboard.** If it is not running yet, ask whether to start it (it runs only on this computer): `uv run ajs dashboard start`, then give the address from the output and say what they will find there (offers, applications, decisions waiting for them, approvals, settings). Its pages are in English; offer to explain any page in their language.
13. **First search.** Ask about it as a question of its own, after the profile is confirmed and the dashboard question is settled; never bundle it into another yes. Say what it does and roughly how long it takes (several minutes of reading public job pages; it adds offers, sends nothing). Start it only on a yes to that question, by switching to the `job-search` skill. A yes to "save the profile" or "start the dashboard" is not a yes to searching. Before ending, write `uv run ajs session note --summary "Onboarding completed: …" --next "…"`.

## Delegation

None. Onboarding is a conversation with the user and writes the authoritative files; do it yourself. After a large import, re-read the imported text once against `master-cv.yaml` to catch extraction mistakes (wrong dates, merged roles) before confirming facts with the user.

## Quality criteria

- Every fact that will appear in documents has `confirmed: true`; nothing was added that the user did not say or the CV did not contain (see `methodology/principles.md`, principles 1–3 and 10).
- Exclusions, avoided industries and the pay floor are the user's own words, not your inference.
- `uv run ajs profile validate` and `uv run ajs cv validate` pass. The user saw a plain-language summary and said it is right.

## Constraints

- Install nothing without a yes (`uv sync`, the browser extra, LaTeX). Connect no integration without a yes; the user does any sign-in.
- Never ask for passwords. If the user pastes one, do not use or store it; ask them to change it.
- Never raise `policies.autonomy` (the CLI refuses with exit 2). Lowering it on request is fine.
- Never store a guess: unknown certificate years, levels, dates or amounts stay empty and are listed as open questions.
- Keep the user's CV file and all answers in the data home, never in the repository.

## If something is missing

- No `uv`: explain in one sentence what it is and point to its official installation page; wait for the user. Do not install it yourself.
- `uv sync` refused or no network: stop the setup and explain what does not work without it (everything). Resume later.
- CV cannot be read as text (scanned PDF, photo): open it with the Read tool, which shows PDF pages and images to you, transcribe it into the master CV, and confirm every fact as usual (transcription errors are common). An old `.doc` or another format: ask them to save it as DOCX or PDF from their editor, or to paste the text; or build from conversation.
- No LaTeX: fine. The browser module (if installed) turns the HTML CV into a PDF; otherwise the user saves the HTML CV as PDF from their browser and you attach it (`uv run ajs cv attach-pdf`). Mention it once; offer the install only if they want the LaTeX look.
- No mail connector: `integrations.email: manual`; they paste e-mails when they arrive.
- No web search: the user can paste links to offers; `job-search` handles that.

## Record in state

- `profile.yaml` keys listed above, via `uv run ajs profile set KEY VALUE` (values are parsed as YAML: `"[remote, hybrid]"`, `5000`, `true`).
- `master-cv.yaml` facts, edited directly, validated with `uv run ajs cv validate`.
- Preferences that have no profile key (how they want gaps described, a working-style stance): `uv run ajs rules add --kind preference --text "…" --reason "stated during onboarding"`.
- Open questions you could not settle: `uv run ajs decisions add` (see `--help`) with options and a recommendation.
- Progress: `onboarding.steps_done`; at the end a session note.

## Report to the user

At the end: a short plain-language summary (who they are as a candidate, what they are looking for, dealbreakers, pay floor, how you will work together), the dashboard address, any open questions, and the next step (first search). Never show raw YAML unless they ask.
