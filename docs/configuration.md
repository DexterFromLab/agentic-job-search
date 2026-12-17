# Configuration

Normal users never edit these files: Claude writes them during onboarding and when you ask for a change, then validates them. This page is the reference for what exists.

There are three places where configuration lives:

1. **Environment variables** and the `.ajs-home` pointer file: where the data home is and how the tools behave.
2. **`profile.yaml`** in the data home: your preferences and policies.
3. **`master-cv.yaml`** in the data home: your confirmed professional facts.

Claude Code's own settings for this project are in `.claude/settings.json` (see [SECURITY.md](../SECURITY.md#3-permissions-in-claudesettingsjson)).

## Data home location

Resolved in this order (`ajs/paths.py`):

1. `AJS_HOME` environment variable;
2. the pointer file `.ajs-home` in the repository folder, written by `uv run ajs init --home PATH` (git-ignored; one line with the path);
3. the default `~/agentic-job-search-data`.

`uv run ajs doctor` prints the location and where it came from (`env`, `pointer` or `default`). A location inside any git working tree is refused.

The project's permission rules in `.claude/settings.json` pre-allow reading and drafting in the default location only. With another location Claude Code asks for permission more often; the guard works with any location.

## Environment variables

| Variable | Used by | Meaning |
|---|---|---|
| `AJS_HOME` | all `ajs` commands, hooks | Path of the data home. Overrides the pointer file and the default. |
| `AJS_DEVELOPER_MODE` | guard hook | `1` (or `true`, `yes`) lets the agent edit product files in the repository. For contributors; see [CONTRIBUTING.md](../CONTRIBUTING.md). Private data stays blocked from the repository either way. |
| `AJS_TZ` | `ajs`, session brief | IANA time zone used to show and read local times. Overrides `candidate.timezone`. |
| `AJS_PRIVACY_DENYLIST` | privacy scanner | Path of a private denylist file (used when `--denylist` is not given; `git config ajs.denylist` is the fallback). |
| `AJS_SUBMIT_WAIT_SECONDS` | browser module | Seconds to wait for a confirmation after the final click (default 25, minimum 1). For tests. |
| `AJS_BROWSER_HEADLESS` | browser module | `1` runs the automation browser without a window. For tests and CI; in normal use the window stays visible so you see what happens. |
| `AJS_DEBUG` | `ajs` | `1` prints the full traceback of an unexpected error. Without it, such an error exits with code 1 and a short message. |
| `AJS_ALLOW_HOME_INSIDE_REPO` | `ajs` | `1` disables the "data home inside a git repository" check. For the test suite only; unsupported for real data. |

The dashboard port is not an environment variable: use `uv run ajs dashboard start --port N` (default 8765). The dashboard always binds to `127.0.0.1`.

## `profile.yaml`

Location: `<data home>/profile/profile.yaml`. Created by `ajs init` from [`templates/profile/profile.skeleton.yaml`](../templates/profile/profile.skeleton.yaml). Validated by `ajs/services/profile.py`.

Ways to change it:

- `uv run ajs profile set KEY VALUE` with a dotted key. The value is parsed as YAML: `3`, `true`, `"[remote, hybrid]"`, `"{EUR: 1.0}"`. The whole file is validated before it is written.
- `uv run ajs profile unset KEY` removes a value so the default applies again.
- An edit of the file, followed by `uv run ajs profile validate`.

Validation: unknown top-level keys are errors; unknown nested keys are warnings; types and allowed values are checked; `schema_version` must be `1`.

### Keys

| Key | Type | Default | Meaning |
|---|---|---|---|
| `schema_version` | integer | `1` | Format version. |
| `candidate.display_name` | text | `""` | How documents name you. |
| `candidate.conversation_language` | text | `""` | Language Claude uses with you, e.g. `en`, `pl`. |
| `candidate.document_languages` | list | `[]` | Languages of CVs and letters. |
| `candidate.timezone` | text | `""` | IANA time zone, e.g. `Europe/Berlin`. Checked. |
| `market.country` | text | `""` | Main job market, e.g. `DE`. |
| `market.cities` | list | `[]` | Cities you can commute to for hybrid or on-site roles. |
| `market.work_modes` | list | `[remote, hybrid, onsite]` | Any of `remote`, `hybrid`, `onsite`. |
| `market.relocation` | true/false | `false` | Open to relocation. |
| `market.sources` | list | `[]` | Job boards or sites you want searched. |
| `target.roles` | list | `[]` | Job titles you are looking for. |
| `target.seniority` | list | `[]` | e.g. `[senior, lead]`. |
| `target.industries` | list | `[]` | Industries you prefer. |
| `target.avoid_industries` | list | `[]` | Industries you will not work in. |
| `compensation.currency` | text | `""` | 3-letter ISO code; salaries are compared in it. |
| `compensation.minimum_monthly` | number or null | `null` | Your monthly floor in that currency. Private; never sent to employers. |
| `compensation.contract_types` | list | `[]` | e.g. `[employment, b2b]`. |
| `compensation.fx_rates` | mapping | `{}` | Your own exchange rates: `{USD: 0.92}` means 1 USD = 0.92 in your currency. Codes are 3 upper-case letters; rates positive. |
| `exclusions` | list of text | `[]` | Hard "no" you confirmed, in your words, e.g. `"on-call duty"`. Only these reject an offer. |
| `policies.autonomy` | `prepare_only` \| `fill_forms` \| `submit_with_approval` | `prepare_only` | How much Claude may do. Can be lowered from the CLI; raising it is possible only in the dashboard settings (the CLI exits with code 2). |
| `policies.max_open_applications_per_company` | integer ≥ 1 or null | `3` | Limit of open applications plus drafts per company (or corporate group). |
| `policies.followup_after_days` | integer ≥ 1 | `10` | Suggest looking at an application after this many quiet days. |
| `policies.ghosted_after_days` | integer ≥ 1 | `30` | Propose "no reply" after this many days. |
| `policies.cv_max_pages` | integer ≥ 1 or null | `null` | CV page limit; null = decide per market and role. |
| `policies.min_grade_to_apply` | `A` \| `B` \| `C` | `B` | Weakest grade the plan includes. |
| `policies.reapply_cooldown_days` | integer ≥ 0 or null | `90` | No new application for the same role at the same company sooner than this. |
| `policies.optional_consents` | `ask` \| `accept` \| `decline` | `ask` | Optional consents in forms. Required consents are always shown to you. |
| `standard_answers` | mapping | `{}` | Answers you confirmed for forms, e.g. `{notice_period: "1 month"}`. Free keys. |
| `integrations.email` | `none` \| `gmail_mcp` \| `manual` | `none` | How recruitment mail is read. |
| `integrations.browser` | `disabled` \| `enabled` | `disabled` | Whether the optional browser module is used. |
| `integrations.web_search` | `enabled` \| `disabled` | `enabled` | Whether Claude may search the web. |
| `onboarding.completed` | true/false | `false` | Set at the end of onboarding. |
| `onboarding.completed_at` | date-time or null | `null` | |
| `onboarding.steps_done` | list | `[]` | Onboarding stages already done, for resuming. |

## `master-cv.yaml`

Location: `<data home>/profile/master-cv.yaml`. Created by `ajs init` from [`templates/profile/master-cv.skeleton.yaml`](../templates/profile/master-cv.skeleton.yaml), which documents every field in comments. Validated by `ajs/cv/schema.py` (`uv run ajs cv validate`; `uv run ajs cv show --unconfirmed` lists facts still to confirm).

Rules that apply to every fact:

- a stable `id` (lowercase letters, digits, `-`, `_`, `.`); never reuse or rename an id once a variant using it was sent;
- `confirmed: true` only when you confirmed it; facts extracted from an old CV start as `false`, and variants cannot use them until you confirm;
- optional `evidence` (where the fact can be checked); never printed on the CV;
- optional `translations`: `{<language>: {<field>: text}}`, used when a variant is rendered in that language;
- dates as `YYYY-MM` (preferred) or `YYYY`; an empty `end` means current.

Top-level sections:

| Section | Contents |
|---|---|
| `schema_version` | `1` |
| `person` | `name`, `headline`, `location`, `contacts` (`email`, `phone`) |
| `summaries` | Ready-made summaries: `id`, `language`, `text`, `confirmed` |
| `experience` | Most recent first: `id`, `title` (exact, no upgrades), `org`, `location`, `start`, `end`, `employment_type`, `skills`, `confirmed`, `evidence`, `bullets` (`id`, `text`, `skills`, `metrics`, `confirmed`) |
| `projects` | `id`, `name`, `note` (e.g. "proof of concept"), `url`, `start`, `end`, `skills`, `confirmed`, `bullets` |
| `education` | `id`, `degree`, `field`, `institution`, `location`, `start`, `end`, `details`, `confirmed` |
| `certifications` | `id`, `name` (exact), `issuer`, `date`, `expires`, `url`, `confirmed` |
| `skills` | `id`, `name`, `category`, `level` (`basic`, `intermediate`, `advanced`, `expert`), `years`, `aliases`, `confirmed` |
| `languages` | `id`, `name`, `level` (`A1`–`C2` or `native`: the level you can prove), `confirmed` |
| `links` | `id`, `label`, `url` |
| `footer_notes` | `id`, `language`, `text` (e.g. a data-processing consent clause) |
| `do_not_mention` | Topics that must not appear in any document: plain text, or `{phrase, reason, aliases}`. Variants and the claim audit report every mention as an error. |

A variant may select, order and rephrase these facts. It may not add technologies, numbers, dates, titles, employers, certificates or a higher language level.

## Claude Code settings

| File | Purpose |
|---|---|
| `.claude/settings.json` | Project settings: permissions and hook registration. Part of the product. |
| `.claude/settings.local.json` | Your personal overrides (git-ignored). Edited by you, not by the agent (guard rule `claude-settings`). |
| `CLAUDE.local.md` | Your personal instructions for Claude in this folder (git-ignored). |

Prefer `profile.yaml` and local rules (`ajs rules`) for job-search preferences: they are validated, shown in the session brief and kept with your data.
