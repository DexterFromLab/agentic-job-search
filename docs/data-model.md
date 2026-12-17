# Data model

Recruitment state lives in one SQLite database: `<data home>/state/ajs.db`. The tables are defined in [`ajs/models.py`](../ajs/models.py) and created by the Alembic migrations in [`migrations/versions/`](../migrations/versions/); a test checks that the migrated schema matches the models. Allowed values of vocabulary fields, with their plain-language labels, are in [`ajs/labels.py`](../ajs/labels.py).

The profile and the master CV are **not** in the database: `profile.yaml` and `master-cv.yaml` are authoritative (see [configuration.md](configuration.md)).

Conventions:

- All datetimes are timezone-aware and stored in UTC. The API and the dashboard show them in the user's time zone, with offset; input without a zone is read as local time. The local zone is `AJS_TZ`, else `candidate.timezone` from the profile, else `TZ`, else the system zone, else UTC.
- Vocabulary fields are plain strings; the services reject values not listed in `ajs/labels.py`. `GET /api/meta` on the local API returns the lists.
- Write only through `ajs` commands (which call `ajs/services/`). Read with `uv run ajs db query "SELECT …"` (read-only connection).
- Nothing is guessed: unknown values stay `NULL` (for example an interview's duration or format until the invitation states it).

## Tables

### Companies and offers

**`companies`**: employers and agencies.
`id`, `name`, `website`, `careers_url`, `linkedin_url`, `hq_country`, `hq_city`, `timezone` (IANA), `size_bucket`, `employees_estimate`, `company_type`, `industry`, `tech_stack`, `financials`, `development_direction`, `reputation_summary`, `remote_policy`, `notes`, `group_name` (corporate group: the per-company application limit counts the whole group when set), `stop_reason` and `stopped_at` (the user's stop: while set, the plan skips the company and new applications and packages are refused; changed only with `ajs companies stop` and `ajs companies resume`), `region`, `locations`, `careers_system` (for example `greenhouse`, `lever`, `own site`), `careers_checked_at`, `open_total`, `open_fit`, `created_at`, `updated_at`.

**`careers_snapshots`**: one check of a company's careers page.
`id`, `company_id`, `taken_at`, `open_total`, `open_fit`, `method` (`api:<system>`, `html`, `browser`, `manual`), `url`, `ok` (false = could not count), `note`, `fit_titles` (JSON).

**`offers`**: job postings.
`id`, `company_id` (end client; NULL when confidential), `agency_id` (intermediary), `duplicate_of_id` (manually linked repost), `title`, `url` (normalized, without tracking parameters), `source`, `category` (free text), `seniority`, `description`, `responsibilities`, `requirements`, `tech_stack`, `location`, `country`, `language` (of the posting), `remote_mode`, `timezone`, `work_hours_note`, `contract_type`, `salary_min`, `salary_max`, `salary_currency`, `salary_period` (as stated; empty when the posting states none), `salary_period_inferred` (the period read from the size of the amounts when the posting states none, only when exactly one period fits; otherwise the monthly values stay empty), `salary_basis` (net/gross), `salary_monthly_min`, `salary_monthly_max`, `salary_monthly_currency` (derived: period and currency conversion only, no taxes, in `compensation.currency`), `triage_status`, `posted_at`, `deadline_at`, `found_at`, `external_id` (job id in the source system), `fingerprint` (normalized company, title and location, used for deduplication), `content_hash` (sha256 of the posting text, to notice edits), `live_status`, `last_checked_at`, `notes`, `user_exception` (the user's reason for planning this offer despite its evaluation), `created_at`, `updated_at`.

**`tags`**, **`company_tags`**, **`offer_tags`**: tags (`name`, `kind`) and their links to companies and offers.

**`research_notes`**: public information about a company or an offer.
`id`, `company_id`, `offer_id`, `kind`, `title`, `content`, `source_url`, `source_name`, `published_at` (publication date of the source), `reliability`, `collected_at`, `created_at`.

**`flags`**: green and red flags on an offer or a company. `id`, `kind`, `text`, `source`, `offer_id`, `company_id`, `created_at`.

**`recruiters`**: people on the employer's side, professional information only.
`id`, `name`, `role`, `company_id`, `email`, `phone`, `linkedin_url`, `notes`, `style`, `first_contact_at`, `created_at`, `updated_at`.

### Evaluations

**`evaluations`**: fit of an offer against the profile. The latest row per offer is the current evaluation; older rows are kept.
`id`, `offer_id`, `grade` (A, B, C, X), `score` (0–100, optional), `reasons`, `strengths`, `gaps`, `hard_blockers` (JSON list; each blocker quotes the posting), `cv_track`, `evaluator`, `rubric_version`, `exclusions_sha256` (fingerprint of the profile exclusions the grade was made with; `ajs plan build` lists grades made with other exclusions under `needs_reevaluation`), `created_at`.

### CV versions

**`cv_versions`**: a rendered CV, base or tailored.
`id`, `label`, `kind` (base, variant), `language`, `offer_id`, `spec_json` (which facts, in which order, with which wording), `master_sha256` (the master CV it was built from), `pdf_path`, `html_path`, `text_path`, `sha256` (of the primary file: PDF, else HTML), `page_count`, `ats_ok`, `audit_status`, `audit_json`, `locked_at` (set when sent; a locked version is never re-rendered), `created_at`.

### Applications

**`applications`**: one application to one offer.
`id`, `offer_id`, `status`, `applied_at`, `channel`, `cv_version_id`, `expected_salary_text` (what was stated to the employer), `mail_thread_id`, `next_action`, `next_action_at`, `notes`, `cover_text` (text to paste into a form; each `## Title` section is a separate field), `created_at`, `updated_at`.
An application counts as sent when its status, its `applied_at` or its history says so (`services.applications.sent_evidence`); the duplicate-send check reads all three. Moving a sent application back to `draft` corrects the record: it needs `--actor user` and a summary of the user's words, and clears `applied_at`. A withdrawal after sending keeps `applied_at`.

**`application_events`**: the history of an application. Every status change writes an entry.
`id`, `application_id`, `at`, `type`, `from_status`, `to_status`, `summary`, `recruiter_id`, `message_id` (e-mail that caused it), `calendar_event_id`, `actor`, `created_at`.

**`interviews`**: `id`, `application_id`, `scheduled_at`, `duration_min` (NULL until stated), `kind`, `format` (NULL until stated), `interviewers`, `recruiter_id`, `meeting_link`, `calendar_event_id`, `impressions`, `outcome`, `created_at`, `updated_at`.

**`mail_messages`**: recruitment e-mails that were read and classified, once per message.
`id`, `provider`, `thread_id`, `message_id` (unique), `received_at`, `sender`, `subject`, `kind`, `application_id`, `summary`, `recorded_at`. The full text of the e-mail is not stored.

### Packages, approvals and submissions

See [approval-gate.md](approval-gate.md) for how these are used.

**`application_packages`**: exactly what would be sent.
`id`, `application_id`, `cv_version_id`, `cv_sha256`, `letter_path`, `letter_sha256`, `answers` (JSON), `answers_sha256`, `target_url`, `package_hash`, `created_at`, `superseded_at` (a newer package replaces this one, and approvals for it stop being valid).

`package_hash` is the sha256 of the canonical JSON of `{application_id, offer_id, cv_version_id, cv_sha256, letter_sha256, answers_sha256, target_url}`.

**`approvals`**: created only by the dashboard approval route.
`id`, `package_id`, `package_hash`, `scope` (`user_submits`, `automation_submits`), `approved_at`, `approved_via` (`dashboard`), `consumed_at`, `revoked_at`, `note`.

**`submissions`**: one attempt to send a package.
`id`, `application_id`, `package_id`, `approval_id`, `method` (`automation`, `user`, `email`), `started_at`, `finished_at`, `result` (`confirmed`, `unconfirmed`, `failed`), `evidence_dir`, `detail`.

### Decisions, rules, notes and run log

**`decisions`**: questions waiting for the user, and their answers.
`id`, `question`, `context`, `options` (JSON list), `recommendation`, `rationale`, `status`, `answer`, `entity_type`, `entity_id`, `created_at`, `answered_at`, `answered_via` (`chat`, `dashboard`).

**`local_rules`**: preferences, policies and lessons learned in this search. Never deleted: superseded or retired, with history.
`id`, `kind`, `text`, `reason`, `status`, `supersedes_id`, `origin`, `review_at` (rules valid "until …" are reviewed when due), `created_at`, `updated_at`.

**`session_notes`**: end-of-session notes. `id`, `created_at`, `summary`, `next_steps`, `open_items` (JSON list).

**`run_log`**: routine checks (search scans, mailbox checks, liveness checks), recorded also when nothing new was found, so "nothing new since Monday" and "not checked since Monday" can be told apart.
`id`, `kind`, `source`, `started_at`, `finished_at`, `items_seen`, `items_new`, `note`. Written by `ajs log add` and `ajs inbox checked`.

## Application status

| Value | Label | Meaning |
|---|---|---|
| `draft` | Draft | Created, not sent (also after an unconfirmed submission) |
| `applied` | Sent | Sent, with evidence |
| `responded` | Got a reply | The employer replied (for example with a question) |
| `screening` | Screening | Invited to a first conversation |
| `technical` | Technical interview | |
| `final` | Final interview | |
| `offer` | Offer | Job offer received |
| `accepted` | Accepted | Closed: the candidate accepted |
| `rejected` | Rejected | Closed: rejected by the employer |
| `withdrawn` | Withdrawn | Closed: the candidate withdrew |
| `ghosted` | No reply | No reply after `policies.ghosted_after_days` |

- **Open** applications: `applied`, `responded`, `screening`, `technical`, `final`, `offer`. The per-company limit counts open applications plus drafts for the company or its whole group.
- **Terminal**: `accepted`, `rejected`, `withdrawn`.
- A recorded e-mail linked to an application moves its status by kind: rejection → `rejected`; offer → `offer`; invitation → `screening` (unless already further); question → `responded` (from `applied` or `ghosted`); acknowledgement → `applied` (from `draft`). Terminal statuses are not changed by mail.

## Other vocabularies

| Field | Values |
|---|---|
| `offers.triage_status` | `new`, `shortlisted`, `applied`, `skipped`, `archived` |
| `offers.live_status` | `unknown` (not checked), `live` (still open), `expired` (closed), `blocked` (could not check; never means "live") |
| `offers.source` | `job_board`, `linkedin`, `company_site`, `greenhouse`, `lever`, `ashby`, `workable`, `smartrecruiters`, `recruitee`, `personio`, `remote_board`, `referral`, `recruiter_outreach`, `synthetic` (example data), `other` |
| `offers.seniority` | `intern`, `junior`, `mid`, `senior`, `lead`, `staff`, `principal`, `manager`, `director`, `other` |
| `offers.remote_mode` | `remote`, `hybrid`, `onsite` |
| `offers.contract_type` | `employment`, `fixed_term`, `contractor`, `b2b`, `freelance`, `internship`, `other` |
| `offers.salary_period` | `hour`, `day`, `month`, `year` |
| `offers.salary_basis` | `net`, `gross` |
| `companies.company_type` | `product`, `services`, `staffing`, `agency`, `corporation`, `startup`, `research`, `public`, `nonprofit`, `other` |
| `companies.size_bucket` | `1-10`, `11-50`, `51-200`, `201-500`, `501-1000`, `1001-5000`, `5001+` |
| `evaluations.grade` | `A` (strong match), `B` (good match), `C` (possible match), `X` (not a fit) |
| `applications.channel` | `email`, `form`, `job_board`, `linkedin`, `referral`, `recruiter`, `other` |
| `application_events.type` | `status_change`, `email_in`, `email_out`, `call`, `interview`, `note`, `follow_up`, `submission_unconfirmed` |
| `application_events.actor` | `agent` (Claude), `user`, `dashboard`, `automation` (browser module), `system` |
| `interviews.kind` | `screening`, `hr`, `technical`, `final`, `other` |
| `interviews.format` | `video`, `phone`, `onsite` |
| `research_notes.kind` | `opinion`, `news`, `financials`, `tech`, `direction`, `hiring`, `other` |
| `research_notes.reliability` | `low`, `medium`, `high` |
| `flags.kind` | `green`, `red` |
| `tags.kind` | `domain`, `industry`, `tech`, `other` |
| `decisions.status` | `pending`, `answered`, `cancelled` |
| `decisions.answered_via` | `chat`, `dashboard` |
| `local_rules.kind` | `preference`, `policy`, `lesson` |
| `local_rules.status` | `active`, `superseded`, `retired` |
| `local_rules.origin` | `user_correction`, `onboarding`, `review`, `other` |
| `mail_messages.provider` | `gmail`, `manual`, `other` |
| `mail_messages.kind` | `rejection`, `invitation`, `acknowledgement`, `question`, `offer`, `security`, `other` |
| `cv_versions.kind` | `base`, `variant` |
| `cv_versions.audit_status` | `not_run`, `clean`, `flagged`, `accepted_by_user` |
| `approvals.scope` | `user_submits`, `automation_submits` |
| `submissions.method` | `automation`, `user`, `email` |
| `submissions.result` | `confirmed`, `unconfirmed`, `failed` |
| `run_log.kind` | `search_scan`, `mail_check`, `liveness_check`, `other` |

## Schema changes

1. Change `ajs/models.py` (and `ajs/labels.py` for new vocabulary values).
2. Add an Alembic revision in `migrations/versions/` that produces exactly the same schema.
3. Run the tests (`uv run pytest tests/core`); one of them compares the migrated schema with the models.
4. Users upgrade without a step of their own: every command migrates the database first, after copying a non-empty one to `<data home>/backups/ajs-<timestamp>-pre-<revision>.db`. `uv run ajs db migrate` does the same explicitly. A database made by a newer version is refused untouched, with a request to update the project.
