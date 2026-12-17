# `ajs` command reference

`ajs` is the single entry point for every repeatable operation: Claude uses it to read and change the job-search state, and so can you. Run it from the repository folder as `uv run ajs …`.

The reference below is generated from the commands' own `--help` output; see [Regenerating this page](#regenerating-this-page). When in doubt, `uv run ajs <command> --help` is authoritative.

## Conventions

- **Machine output.** Every command accepts `--json` (before or after the command name) and then prints JSON. Claude uses it whenever it parses output.
- **Exit codes.** `0` success; `1` the input needs fixing (the message says what); `2` blocked by a policy (for example the per-company limit, a stopped company, an attempt to raise `policies.autonomy`, or a password, code or key typed into a note, rule or decision; the message names the rule, never the value). A policy block is not worked around: the message explains what the policy protects and what the allowed alternative is.
- **Data home.** Commands use the data home from `AJS_HOME`, the `.ajs-home` pointer file, or `~/agentic-job-search-data` (see [configuration.md](configuration.md)). Most commands need `ajs init` first; `ajs status` and `ajs doctor` also work before that.
- **Input files.** Commands that import data (`offers add`, `eval import`, `research add`, `validate …`) read JSON from a file or from standard input (`-`). Working files belong in `<data home>/drafts/`, never in the repository.
- **Read-only SQL.** `ajs db query "SELECT …"` runs on a read-only connection. There is no command for raw writes.
- **History.** Commands that change an application accept `--actor` (`agent` by default; `user` when you told Claude about something you did) and write an entry to the application's history.

<!-- BEGIN GENERATED -->

## Overview

| Command | What it does |
|---|---|
| [`ajs doctor`](#ajs-doctor) | check Python, dependencies and the data home |
| [`ajs init`](#ajs-init) | create the private data home (outside the repository) |
| [`ajs status`](#ajs-status) | compact state of the job search |
| [`ajs dashboard`](#ajs-dashboard) | start, stop or check the local dashboard (http://127.0.0.1) |
| [`ajs profile`](#ajs-profile) | show or change preferences and policies (profile.yaml) |
| [`ajs offers`](#ajs-offers) | job offers: add (deduplicated), list, show, update, archive |
| [`ajs companies`](#ajs-companies) | companies: add (deduplicated by name), list, show, update, stop, resume |
| [`ajs research`](#ajs-research) | research notes about employers: store the researcher's file, list |
| [`ajs eval`](#ajs-eval) | offer evaluations: export batches, import results, add, list |
| [`ajs plan`](#ajs-plan) | application plan built from evaluations and policies |
| [`ajs apps`](#ajs-apps) | applications: create, list, show, change status, add history entries |
| [`ajs inbox`](#ajs-inbox) | recruitment e-mails: record (once per message id), checked, list, seen ids |
| [`ajs log`](#ajs-log) | run log: record and list routine checks (search scans, mail checks) |
| [`ajs interviews`](#ajs-interviews) | interviews: add, list, update (no guessed defaults) |
| [`ajs decisions`](#ajs-decisions) | questions waiting for the user, and their answers |
| [`ajs rules`](#ajs-rules) | local rules learned in this search (never deleted) |
| [`ajs session`](#ajs-session) | session brief and end-of-session notes |
| [`ajs db`](#ajs-db) | database: read-only SQL, backups, schema migration |
| [`ajs validate`](#ajs-validate) | check JSON files before importing them (nothing is stored) |
| [`ajs salary`](#ajs-salary) | salary helpers (no taxes, no network) |
| [`ajs demo`](#ajs-demo) | load fictional example data into a separate data home |
| [`ajs cv`](#ajs-cv) | master CV, CV versions per offer, rendering, ATS check, claim audit, cover letters |
| [`ajs apply`](#ajs-apply) | application packages, the dashboard approval, filling and sending forms |
| [`ajs report`](#ajs-report) | search analytics: funnel, cohorts, segments (read-only) |
| [`ajs sources`](#ajs-sources) | public job boards (applicant tracking systems): list, detect, fetch offers, check liveness |
| [`ajs privacy`](#ajs-privacy) | check files for secrets and private data |

## Reference

### `ajs doctor`

```text
usage: ajs doctor [-h] [--json]

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

### `ajs init`

```text
usage: ajs init [-h] [--json] [--home HOME]

options:
  -h, --help   show this help message and exit
  --json       machine-readable JSON output
  --home HOME  data home folder (remembered in the git-ignored .ajs-home pointer file)
```

### `ajs status`

```text
usage: ajs status [-h] [--json] [--brief]

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
  --brief     short session brief (what the session hook prints)
```

### `ajs dashboard`

```text
usage: ajs dashboard [-h] [--json] ACTION ...

start, stop or check the local dashboard (http://127.0.0.1)

positional arguments:
  ACTION
    start     start in the background and print the address
    stop      stop the dashboard started by `ajs dashboard start`
    status    is the dashboard running?

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs dashboard start`

```text
usage: ajs dashboard start [-h] [--json] [--port PORT]

options:
  -h, --help   show this help message and exit
  --json       machine-readable JSON output
  --port PORT  port (default 8765)
```

#### `ajs dashboard stop`

```text
usage: ajs dashboard stop [-h] [--json]

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs dashboard status`

```text
usage: ajs dashboard status [-h] [--json]

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

### `ajs profile`

```text
usage: ajs profile [-h] [--json] ACTION ...

show or change preferences and policies (profile.yaml)

positional arguments:
  ACTION
    show      the whole profile (with defaults filled in)
    get       one value, e.g. policies.followup_after_days
    set       set a value (parsed as YAML: 3, true, [a, b], {EUR: 1.0})
    unset     remove a value (the default applies again)
    validate  check profile.yaml

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs profile show`

```text
usage: ajs profile show [-h] [--json]

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs profile get`

```text
usage: ajs profile get [-h] [--json] key

positional arguments:
  key

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs profile set`

```text
usage: ajs profile set [-h] [--json] key value

positional arguments:
  key
  value

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs profile unset`

```text
usage: ajs profile unset [-h] [--json] key

positional arguments:
  key

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs profile validate`

```text
usage: ajs profile validate [-h] [--json]

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

### `ajs offers`

```text
usage: ajs offers [-h] [--json] ACTION ...

job offers: add (deduplicated), list, show, update, archive

positional arguments:
  ACTION
    add       add offers from JSON (one object or a list); duplicates are reported, not inserted
    list      list offers
    show      one offer with everything related
    update    change fields: --set key=value ... or --data FILE|-
    archive   archive offers (e.g. closed or not interesting)

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs offers add`

```text
usage: ajs offers add [-h] [--json [FILE|-]] [--file FILE|-] [FILE]

Add offers: `ajs offers add --json offers.json` or `... --json -` (stdin). With a file argument
the output is JSON too.

positional arguments:
  FILE             JSON input file (same as --file)

options:
  -h, --help       show this help message and exit
  --json [FILE|-]  JSON input file (- = standard input); also switches the output to JSON
  --file FILE|-    JSON input file with human-readable output
```

#### `ajs offers list`

```text
usage: ajs offers list [-h] [--json] [--status STATUS] [--company COMPANY] [--q Q] [--live LIVE]
                       [--limit LIMIT]

options:
  -h, --help         show this help message and exit
  --json             machine-readable JSON output
  --status STATUS    triage status(es), comma-separated: new,shortlisted,applied,skipped,archived
  --company COMPANY  company id
  --q Q              text search
  --live LIVE        live status: unknown|live|expired|blocked
  --limit LIMIT
```

#### `ajs offers show`

```text
usage: ajs offers show [-h] [--json] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs offers update`

```text
usage: ajs offers update [-h] [--json] [--set KEY=VALUE] [--data FILE|-] id

Change offer fields. Exception the user asked for: --set user_exception='REASON' puts the offer in
`ajs plan build` even below policies.min_grade_to_apply, with grade X or with hard blockers
(limits, cooldown and closed postings still apply); record the user's own reason. --set
user_exception= removes the exception.

positional arguments:
  id

options:
  -h, --help       show this help message and exit
  --json           machine-readable JSON output
  --set KEY=VALUE  field to change (repeatable)
  --data FILE|-    JSON object with fields to change
```

#### `ajs offers archive`

```text
usage: ajs offers archive [-h] [--json] [--reason REASON] ids [ids ...]

positional arguments:
  ids

options:
  -h, --help       show this help message and exit
  --json           machine-readable JSON output
  --reason REASON
```

### `ajs companies`

```text
usage: ajs companies [-h] [--json] ACTION ...

companies: add (deduplicated by name), list, show, update, stop, resume

positional arguments:
  ACTION
    add       add a company (an existing one with the same name is returned)
    list      list companies
    show      a company with its offers, notes and applications
    update    change fields
    stop      the user does not want to apply to this company any more: the plan skips it, new
              applications and packages are refused, unused approvals of its drafts are withdrawn
    resume    lift a stop; only on the user's explicit word (--actor user)

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs companies add`

```text
usage: ajs companies add [-h] [--json] [--name NAME] [--set KEY=VALUE] [--data FILE|-]

options:
  -h, --help       show this help message and exit
  --json           machine-readable JSON output
  --name NAME      company name
  --set KEY=VALUE  other fields (repeatable)
  --data FILE|-    JSON object or list of objects
```

#### `ajs companies list`

```text
usage: ajs companies list [-h] [--json] [--q Q] [--limit LIMIT]

options:
  -h, --help     show this help message and exit
  --json         machine-readable JSON output
  --q Q          text search
  --limit LIMIT
```

#### `ajs companies show`

```text
usage: ajs companies show [-h] [--json] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs companies update`

```text
usage: ajs companies update [-h] [--json] [--set KEY=VALUE] [--data FILE|-] id

positional arguments:
  id

options:
  -h, --help       show this help message and exit
  --json           machine-readable JSON output
  --set KEY=VALUE
  --data FILE|-    JSON object with fields
```

#### `ajs companies stop`

```text
usage: ajs companies stop [-h] [--json] --reason REASON [--actor ACTOR] id

positional arguments:
  id

options:
  -h, --help       show this help message and exit
  --json           machine-readable JSON output
  --reason REASON  the user's reason, in their words
  --actor ACTOR    who decided: user (default; the user told you) or agent
```

#### `ajs companies resume`

```text
usage: ajs companies resume [-h] [--json] --reason REASON [--actor ACTOR] id

positional arguments:
  id

options:
  -h, --help       show this help message and exit
  --json           machine-readable JSON output
  --reason REASON  what the user said
  --actor ACTOR    must be 'user': lifting a stop is the user's decision
```

### `ajs research`

```text
usage: ajs research [-h] [--json] ACTION ...

research notes about employers: store the researcher's file, list

positional arguments:
  ACTION
    add       store research notes (all or nothing; repeated notes are skipped)
    list      research notes, newest first

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs research add`

```text
usage: ajs research add [-h] [--json [FILE|-]] [--file FILE|-] [FILE]

Store research notes: `ajs research add --json FILE` or `--json -` (stdin). Accepts a list of
notes {company | company_id, offer_id?, kind, title, content, source_url, source_name,
published_at?, reliability} or the company-researcher document {company_name, company_id?,
company_fields?, notes, flags}. company_fields only fill empty fields. With a file argument the
output is JSON too.

positional arguments:
  FILE             JSON input file (same as --file)

options:
  -h, --help       show this help message and exit
  --json [FILE|-]  JSON input file (- = standard input); also switches the output to JSON
  --file FILE|-    JSON input file with human-readable output
```

#### `ajs research list`

```text
usage: ajs research list [-h] [--json] [--company COMPANY_ID] [--offer OFFER_ID] [--limit LIMIT]

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --company COMPANY_ID  company id
  --offer OFFER_ID      offer id
  --limit LIMIT
```

### `ajs eval`

```text
usage: ajs eval [-h] [--json] ACTION ...

offer evaluations: export batches, import results, add, list

positional arguments:
  ACTION
    export    write batch files for evaluator subagents
    import    validate and store an evaluator result file (all or nothing)
    add       add one evaluation
    list      current evaluation of each offer

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs eval export`

```text
usage: ajs eval export [-h] [--json] [--status STATUS] [--batch-size BATCH_SIZE] [--out OUT]
                       [--limit LIMIT] [--include-evaluated] [--stale]

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --status STATUS       offer triage status(es), comma-separated (default: new)
  --batch-size BATCH_SIZE
  --out OUT             output folder (default: <data home>/drafts/evaluations/<YYYY-MM-DD>)
  --limit LIMIT         at most this many offers
  --include-evaluated   also offers that already have an evaluation
  --stale               only offers whose current evaluation was made with other profile
                        exclusions than now (the ones `ajs plan build` lists as needing re-
                        evaluation)
```

#### `ajs eval import`

```text
usage: ajs eval import [-h] [--json] [--batch BATCH] [--allow-partial] [--evaluator EVALUATOR]
                       file

positional arguments:
  file                  result JSON (list, or {batch_id, evaluations}); - = standard input

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --batch BATCH         the exported batch file (found automatically next to the result by
                        batch_id)
  --allow-partial       store the rows even when some requested offers of the batch have no
                        evaluation (default: refuse)
  --evaluator EVALUATOR
                        who evaluated (e.g. job-evaluator)
```

#### `ajs eval add`

```text
usage: ajs eval add [-h] [--json] --offer OFFER --grade GRADE [--score SCORE] --reasons REASONS
                    [--strengths STRENGTHS] [--gaps GAPS] [--blocker BLOCKER]
                    [--cv-track CV_TRACK] [--evaluator EVALUATOR]

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --offer OFFER
  --grade GRADE         A, B, C or X
  --score SCORE
  --reasons REASONS
  --strengths STRENGTHS
  --gaps GAPS
  --blocker BLOCKER     hard blocker (repeatable)
  --cv-track CV_TRACK
  --evaluator EVALUATOR
```

#### `ajs eval list`

```text
usage: ajs eval list [-h] [--json] [--grade GRADE]

options:
  -h, --help     show this help message and exit
  --json         machine-readable JSON output
  --grade GRADE  grades, comma-separated (e.g. A,B)
```

### `ajs plan`

```text
usage: ajs plan [-h] [--json] ACTION ...

application plan built from evaluations and policies

positional arguments:
  ACTION
    build     build a shortlist and ask the user (pending decision)

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs plan build`

```text
usage: ajs plan build [-h] [--json] [--grades GRADES] [--max MAX_ITEMS] [--no-decision]

Shortlist from the latest evaluations: grade at least policies.min_grade_to_apply (never X), no
hard blockers, offer still open, no application yet, within the per-company (or group) limit and
the reapply cooldown. Offers the user marked as an exception (`ajs offers update ID --set
user_exception='REASON'`) are included regardless of grade and blockers. Profile exclusions are
judged by the evaluator, not by text matching here: offers graded X because of an exclusion are
listed as skipped, and offers graded with other exclusions than the profile has now are listed as
needing re-evaluation (`ajs eval export --stale`). Pay is compared with
compensation.minimum_monthly only in the profile currency and when the salary period is known.

options:
  -h, --help       show this help message and exit
  --json           machine-readable JSON output
  --grades GRADES  grades to include, e.g. A,B (default: up to policies.min_grade_to_apply)
  --max MAX_ITEMS  at most this many offers
  --no-decision    only show the plan, do not ask the user
```

### `ajs apps`

```text
usage: ajs apps [-h] [--json] ACTION ...

applications: create, list, show, change status, add history entries

positional arguments:
  ACTION
    create    create an application (draft by default); checks the company limit
    list      list applications
    show      an application with history, interviews and e-mails
    status    change the status (recorded in the history)
    update    change fields (next action, notes, channel...)
    event     add a history entry (note, call, e-mail, follow-up)

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs apps create`

```text
usage: ajs apps create [-h] [--json] --offer OFFER [--status STATUS] [--channel CHANNEL]
                       [--cv-version CV_VERSION] [--note NOTE] [--actor ACTOR]

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --offer OFFER
  --status STATUS
  --channel CHANNEL
  --cv-version CV_VERSION
  --note NOTE
  --actor ACTOR         who caused the change: agent (default), user (the user told you),
                        automation, system
```

#### `ajs apps list`

```text
usage: ajs apps list [-h] [--json] [--status STATUS]

options:
  -h, --help       show this help message and exit
  --json           machine-readable JSON output
  --status STATUS  statuses, comma-separated (or 'open')
```

#### `ajs apps show`

```text
usage: ajs apps show [-h] [--json] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs apps status`

```text
usage: ajs apps status [-h] [--json] [--note NOTE] [--message-id MESSAGE_ID] [--at AT]
                       [--actor ACTOR]
                       id status

positional arguments:
  id
  status

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --note NOTE           what happened
  --message-id MESSAGE_ID
                        e-mail message id that caused the change
  --at AT               when it happened (ISO date/time, default now)
  --actor ACTOR         who caused the change: agent (default), user (the user told you),
                        automation, system
```

#### `ajs apps update`

```text
usage: ajs apps update [-h] [--json] [--next-action NEXT_ACTION] [--next-action-at NEXT_ACTION_AT]
                       [--notes NOTES] [--channel CHANNEL] [--cv-version CV_VERSION]
                       [--expected-salary EXPECTED_SALARY] [--actor ACTOR]
                       id

positional arguments:
  id

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --next-action NEXT_ACTION
                        what happens next, e.g. 'Follow up with the recruiter'
  --next-action-at NEXT_ACTION_AT
                        when (ISO date/time; local time when no zone is given)
  --notes NOTES         free notes (replaces the current notes)
  --channel CHANNEL     form, email, recruiter, referral, other
  --cv-version CV_VERSION
                        id of the CV version sent
  --expected-salary EXPECTED_SALARY
                        salary expectation as stated to the employer
  --actor ACTOR         who caused the change: agent (default), user (the user told you),
                        automation, system
```

#### `ajs apps event`

```text
usage: ajs apps event [-h] [--json] [--type TYPE] --summary SUMMARY [--message-id MESSAGE_ID]
                      [--actor ACTOR]
                      id

positional arguments:
  id

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --type TYPE           note, call, email_in, email_out, follow_up, interview
  --summary SUMMARY
  --message-id MESSAGE_ID
  --actor ACTOR         who caused the change: agent (default), user (the user told you),
                        automation, system
```

### `ajs inbox`

```text
usage: ajs inbox [-h] [--json] ACTION ...

recruitment e-mails: record (once per message id), checked, list, seen ids

positional arguments:
  ACTION
    record    record a classified e-mail; updates the linked application
    list      recorded e-mails
    checked   record that the mailbox was checked (also when nothing new arrived)
    seen      message and thread ids already recorded (skip them when reading mail)

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs inbox record`

```text
usage: ajs inbox record [-h] [--json] [--message-id MESSAGE_ID] --kind KIND
                        [--thread-id THREAD_ID] [--provider PROVIDER] [--app APPLICATION_ID]
                        [--from SENDER] [--subject SUBJECT] [--summary SUMMARY]
                        [--received-at RECEIVED_AT] [--actor ACTOR]

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --message-id MESSAGE_ID
                        provider message id; optional with --provider manual (pasted e-mails get a
                        stable id from their content)
  --kind KIND           rejection, invitation, acknowledgement, question, offer, security, other
  --thread-id THREAD_ID
  --provider PROVIDER   gmail, manual, other
  --app APPLICATION_ID  application id (found by thread id when omitted)
  --from SENDER         sender
  --subject SUBJECT
  --summary SUMMARY
  --received-at RECEIVED_AT
                        ISO date/time
  --actor ACTOR
```

#### `ajs inbox list`

```text
usage: ajs inbox list [-h] [--json] [--since SINCE] [--kind KIND] [--app APPLICATION_ID]

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --since SINCE         recorded since (ISO date)
  --kind KIND
  --app APPLICATION_ID
```

#### `ajs inbox checked`

```text
usage: ajs inbox checked [-h] [--json] --provider PROVIDER [--seen ITEMS_SEEN] [--new ITEMS_NEW]
                         [--note NOTE]

options:
  -h, --help           show this help message and exit
  --json               machine-readable JSON output
  --provider PROVIDER  gmail, manual, other
  --seen ITEMS_SEEN    messages looked at
  --new ITEMS_NEW      recruitment messages recorded
  --note NOTE
```

#### `ajs inbox seen`

```text
usage: ajs inbox seen [-h] [--json] [--since SINCE]

options:
  -h, --help     show this help message and exit
  --json         machine-readable JSON output
  --since SINCE  recorded since (ISO date)
```

### `ajs log`

```text
usage: ajs log [-h] [--json] ACTION ...

run log: record and list routine checks (search scans, mail checks)

positional arguments:
  ACTION
    add       record a finished check, also when nothing new was found
    list      recent checks, newest first

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs log add`

```text
usage: ajs log add [-h] [--json] --kind KIND --source SOURCE [--seen ITEMS_SEEN] [--new ITEMS_NEW]
                   [--note NOTE] [--started-at STARTED_AT] [--finished-at FINISHED_AT]

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --kind KIND           search_scan, mail_check, liveness_check or other
  --source SOURCE       what was checked, e.g. a job board, 'gmail', 'careers pages'
  --seen ITEMS_SEEN     items looked at
  --new ITEMS_NEW       items that were new
  --note NOTE           anything worth knowing next time (blocked source, errors)
  --started-at STARTED_AT
                        ISO date/time (default: same as finished)
  --finished-at FINISHED_AT
                        ISO date/time (default: now)
```

#### `ajs log list`

```text
usage: ajs log list [-h] [--json] [--kind KIND] [--source SOURCE] [--limit LIMIT]

options:
  -h, --help       show this help message and exit
  --json           machine-readable JSON output
  --kind KIND      search_scan, mail_check, liveness_check or other
  --source SOURCE
  --limit LIMIT
```

### `ajs interviews`

```text
usage: ajs interviews [-h] [--json] ACTION ...

interviews: add, list, update (no guessed defaults)

positional arguments:
  ACTION
    add       schedule an interview
    list      interviews (upcoming by default)
    update    change an interview (time, outcome, impressions...)

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs interviews add`

```text
usage: ajs interviews add [-h] [--json] --app APPLICATION_ID --at SCHEDULED_AT [--kind KIND]
                          [--format FORMAT] [--duration DURATION_MIN]
                          [--interviewers INTERVIEWERS] [--link MEETING_LINK]
                          [--calendar-event-id CALENDAR_EVENT_ID] [--recruiter RECRUITER_ID]
                          [--actor ACTOR]

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --app APPLICATION_ID
  --at SCHEDULED_AT     ISO date/time (local time if no zone)
  --kind KIND           screening, hr, technical, final, other
  --format FORMAT       video, phone, onsite (only if stated in the invitation)
  --duration DURATION_MIN
                        minutes (only if stated)
  --interviewers INTERVIEWERS
  --link MEETING_LINK
  --calendar-event-id CALENDAR_EVENT_ID
  --recruiter RECRUITER_ID
  --actor ACTOR
```

#### `ajs interviews list`

```text
usage: ajs interviews list [-h] [--json] [--all] [--days DAYS] [--app APPLICATION_ID]

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --all                 all interviews, also past ones
  --days DAYS           upcoming window in days (default 30)
  --app APPLICATION_ID
```

#### `ajs interviews update`

```text
usage: ajs interviews update [-h] [--json] [--at SCHEDULED_AT] [--kind KIND] [--format FORMAT]
                             [--duration DURATION_MIN] [--interviewers INTERVIEWERS]
                             [--link MEETING_LINK] [--impressions IMPRESSIONS] [--outcome OUTCOME]
                             id

positional arguments:
  id

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --at SCHEDULED_AT
  --kind KIND
  --format FORMAT
  --duration DURATION_MIN
  --interviewers INTERVIEWERS
  --link MEETING_LINK
  --impressions IMPRESSIONS
  --outcome OUTCOME
```

### `ajs decisions`

```text
usage: ajs decisions [-h] [--json] ACTION ...

questions waiting for the user, and their answers

positional arguments:
  ACTION
    add       ask the user something (shows up in the dashboard and the session brief)
    list      pending decisions (or --status answered|cancelled|all)
    resolve   record the user's answer given in the chat
    cancel    the question is no longer relevant

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs decisions add`

```text
usage: ajs decisions add [-h] [--json] --question QUESTION [--context CONTEXT] [--option OPTIONS]
                         [--recommendation RECOMMENDATION] [--rationale RATIONALE]
                         [--entity-type ENTITY_TYPE] [--entity-id ENTITY_ID]

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --question QUESTION
  --context CONTEXT
  --option OPTIONS, --options OPTIONS
                        possible answer (repeatable), or a JSON list: --options '["Yes", "No"]'
  --recommendation RECOMMENDATION
                        the option you recommend
  --rationale RATIONALE
                        why you recommend it
  --entity-type ENTITY_TYPE
                        what it is about: offer, application, company, plan, package ...
  --entity-id ENTITY_ID
                        id of that record
```

#### `ajs decisions list`

```text
usage: ajs decisions list [-h] [--json] [--status STATUS]

options:
  -h, --help       show this help message and exit
  --json           machine-readable JSON output
  --status STATUS
```

#### `ajs decisions resolve`

```text
usage: ajs decisions resolve [-h] [--json] --answer ANSWER id

positional arguments:
  id

options:
  -h, --help       show this help message and exit
  --json           machine-readable JSON output
  --answer ANSWER  the user's answer, in their words
```

#### `ajs decisions cancel`

```text
usage: ajs decisions cancel [-h] [--json] [--reason REASON] id

positional arguments:
  id

options:
  -h, --help       show this help message and exit
  --json           machine-readable JSON output
  --reason REASON
```

### `ajs rules`

```text
usage: ajs rules [-h] [--json] ACTION ...

local rules learned in this search (never deleted)

positional arguments:
  ACTION
    add       add a rule
    supersede
              replace a rule with a corrected one (old one kept)
    retire    a rule no longer applies (kept in the history)
    list      active rules (or --status superseded|retired|all)
    history   a rule and the rules it replaced

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs rules add`

```text
usage: ajs rules add [-h] [--json] --kind KIND --text TEXT --reason REASON [--origin ORIGIN]
                     [--review-at REVIEW_AT]

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --kind KIND           preference, policy or lesson
  --text TEXT           the rule, in plain words
  --reason REASON       why (usually the user's words)
  --origin ORIGIN       user_correction, onboarding, review, other
  --review-at REVIEW_AT
                        review the rule on this date (ISO), e.g. for rules valid until a date
```

#### `ajs rules supersede`

```text
usage: ajs rules supersede [-h] [--json] --text TEXT --reason REASON [--origin ORIGIN]
                           [--review-at REVIEW_AT]
                           id

positional arguments:
  id

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --text TEXT           the corrected rule
  --reason REASON       why it changed
  --origin ORIGIN       user_correction, onboarding, review, other
  --review-at REVIEW_AT
                        review the new rule on this date (ISO)
```

#### `ajs rules retire`

```text
usage: ajs rules retire [-h] [--json] --reason REASON id

positional arguments:
  id

options:
  -h, --help       show this help message and exit
  --json           machine-readable JSON output
  --reason REASON
```

#### `ajs rules list`

```text
usage: ajs rules list [-h] [--json] [--status STATUS] [--kind KIND] [--due]

options:
  -h, --help       show this help message and exit
  --json           machine-readable JSON output
  --status STATUS
  --kind KIND
  --due            only active rules whose review date has passed
```

#### `ajs rules history`

```text
usage: ajs rules history [-h] [--json] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

### `ajs session`

```text
usage: ajs session [-h] [--json] ACTION ...

session brief and end-of-session notes

positional arguments:
  ACTION
    brief     what matters at the start of a session
    note      record what was done and what comes next
    notes     recent session notes

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs session brief`

```text
usage: ajs session brief [-h] [--json]

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs session note`

```text
usage: ajs session note [-h] [--json] --summary SUMMARY [--next NEXT_STEPS] [--open ITEM]

options:
  -h, --help         show this help message and exit
  --json             machine-readable JSON output
  --summary SUMMARY  what was done in this session
  --next NEXT_STEPS  what the next session should start with
  --open ITEM        open item, e.g. a question for the user (repeatable)
```

#### `ajs session notes`

```text
usage: ajs session notes [-h] [--json] [--limit LIMIT]

options:
  -h, --help     show this help message and exit
  --json         machine-readable JSON output
  --limit LIMIT
```

### `ajs db`

```text
usage: ajs db [-h] [--json] ACTION ...

database: read-only SQL, backups, schema migration

positional arguments:
  ACTION
    query     run read-only SQL (writes are refused by SQLite)
    backup    copy the database into <data home>/backups
    migrate   upgrade the database schema (backup first when needed)

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs db query`

```text
usage: ajs db query [-h] [--json] [--param PARAM] [--limit LIMIT] sql

positional arguments:
  sql

options:
  -h, --help     show this help message and exit
  --json         machine-readable JSON output
  --param PARAM  value for a ? placeholder (repeatable)
  --limit LIMIT  at most this many rows (default 1000)
```

#### `ajs db backup`

```text
usage: ajs db backup [-h] [--json] [--label LABEL]

options:
  -h, --help     show this help message and exit
  --json         machine-readable JSON output
  --label LABEL  short label added to the file name
```

#### `ajs db migrate`

```text
usage: ajs db migrate [-h] [--json]

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

### `ajs validate`

```text
usage: ajs validate [-h] [--json] ACTION ...

check JSON files before importing them (nothing is stored)

positional arguments:
  ACTION
    evaluations
               evaluator output (list, or {batch_id, evaluations})
    offers     offers for `ajs offers add` (object or list); also reports known duplicates
    companies  companies (object or list)

options:
  -h, --help   show this help message and exit
  --json       machine-readable JSON output
```

#### `ajs validate evaluations`

```text
usage: ajs validate evaluations [-h] [--json] [--batch BATCH] [--allow-partial] file

positional arguments:
  file             JSON file, - = standard input

options:
  -h, --help       show this help message and exit
  --json           machine-readable JSON output
  --batch BATCH    exported batch file, to check coverage
  --allow-partial  report requested offers without an evaluation as a warning instead of an error
```

#### `ajs validate offers`

```text
usage: ajs validate offers [-h] [--json] file

positional arguments:
  file        JSON file, - = standard input

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs validate companies`

```text
usage: ajs validate companies [-h] [--json] file

positional arguments:
  file        JSON file, - = standard input

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

### `ajs salary`

```text
usage: ajs salary [-h] [--json] ACTION ...

salary helpers (no taxes, no network)

positional arguments:
  ACTION
    normalize
              convert an amount to a monthly amount in your currency

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs salary normalize`

```text
usage: ajs salary normalize [-h] [--json] --amount AMOUNT [--period PERIOD] [--currency CURRENCY]
                            [--to TO]

options:
  -h, --help           show this help message and exit
  --json               machine-readable JSON output
  --amount AMOUNT
  --period PERIOD      hour, day, month or year
  --currency CURRENCY  currency of the amount (default: your profile currency)
  --to TO              target currency (default: profile.compensation.currency)
```

### `ajs demo`

```text
usage: ajs demo [-h] [--json] ACTION ...

load fictional example data into a separate data home

positional arguments:
  ACTION
    load      create a data home with a fictional candidate (never your own data home)

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs demo load`

```text
usage: ajs demo load [-h] [--json] [--home HOME] [--force] [--engine {auto,latex,browser,html}]
                     {developer,accountant,automation-technician,career-starter,showcase}

positional arguments:
  {developer,accountant,automation-technician,career-starter,showcase}
                        example candidate, or showcase (dashboard with a full history)

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --home HOME           new empty folder outside any git repository, e.g. /tmp/ajs-demo
  --force               replace a demo home created earlier by `ajs demo load`
  --engine {auto,latex,browser,html}
                        CV rendering for showcase (auto: LaTeX, else the browser module, else HTML
                        only)
```

### `ajs cv`

```text
usage: ajs cv [-h] [--json] ACTION ...

master CV, CV versions per offer, rendering, ATS check, claim audit, cover letters

positional arguments:
  ACTION
    import    copy an old CV (pdf, docx, odt, txt, md, html) into profile/sources and print its
              text
    validate  check profile/master-cv.yaml
    show      list the facts of the master CV
    confirm   mark master CV facts as confirmed by the user (only the confirmed flag and evidence
              change)
    variant   validate a variant spec against the master CV and store it as a CV version
    list      CV versions
    render    render a CV version into artifacts/cv/<id>/ (ATS check and audit included)
    attach-pdf
              register a PDF the user saved from the HTML CV (browser: Print → Save as PDF); ATS
              check and audit included
    ats-check
              check that the PDF reads well in applicant tracking systems
    audit     claim audit against the master CV
    letter    render a cover letter for an application from a Markdown body, then audit it

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs cv import`

```text
usage: ajs cv import [-h] [--json] file

positional arguments:
  file

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs cv validate`

```text
usage: ajs cv validate [-h] [--json]

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs cv show`

```text
usage: ajs cv show [-h] [--json] [--unconfirmed]

options:
  -h, --help     show this help message and exit
  --json         machine-readable JSON output
  --unconfirmed  only facts the user has not confirmed yet
```

#### `ajs cv confirm`

```text
usage: ajs cv confirm [-h] [--json] [--all] [--except ID [ID ...]] [--children]
                      [--evidence EVIDENCE]
                      [ID ...]

Run only after the user said these facts are true and they can talk about them in an interview.

positional arguments:
  ID                    fact ids from `ajs cv show --unconfirmed`

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --all                 every unconfirmed fact: only when the user said their whole CV is true
                        (needs --evidence)
  --except ID [ID ...]  with --all: facts the user excluded (a role or project excludes its
                        bullets too)
  --children            also confirm the bullets of the given roles and projects
  --evidence EVIDENCE   how it was confirmed, e.g. "confirmed by the user in chat on 2026-01-15"
```

#### `ajs cv variant`

```text
usage: ajs cv variant [-h] [--json] [--offer OFFER] --spec SPEC [--label LABEL]

options:
  -h, --help     show this help message and exit
  --json         machine-readable JSON output
  --offer OFFER  offer the CV is for (without it: a base version)
  --spec SPEC    variant spec, YAML or JSON (- = standard input)
  --label LABEL  short name, e.g. acme-backend-en
```

#### `ajs cv list`

```text
usage: ajs cv list [-h] [--json] [--offer OFFER]

options:
  -h, --help     show this help message and exit
  --json         machine-readable JSON output
  --offer OFFER
```

#### `ajs cv render`

```text
usage: ajs cv render [-h] [--json] [--engine {auto,latex,browser,html}] version

positional arguments:
  version

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --engine {auto,latex,browser,html}
                        auto: PDF with LaTeX when pdflatex is installed, else with the browser
                        module (headless Chromium) when installed, else HTML only; latex, browser:
                        PDF with that engine, required; html: HTML only
```

#### `ajs cv attach-pdf`

```text
usage: ajs cv attach-pdf [-h] [--json] version file

For users without LaTeX or the browser module: the user opens artifacts/cv/<id>/cv.html in their
browser, prints it with 'Save as PDF' and gives the file. It is copied to artifacts/cv/<id>/cv.pdf
when it is a PDF whose text matches the CV (page headers and footers are tolerated). Exit 1: not a
PDF or the wrong file; exit 2: the version was sent, is locked or is in a sealed package (create a
new version).

positional arguments:
  version
  file        the PDF file the user saved

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs cv ats-check`

```text
usage: ajs cv ats-check [-h] [--json] version

positional arguments:
  version

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs cv audit`

```text
usage: ajs cv audit [-h] [--json] [--file FILE] [--letter APP] [--number NUMBER] [--sent]
                    [--accept] [--reason REASON]
                    [version]

positional arguments:
  version          CV version to audit

options:
  -h, --help       show this help message and exit
  --json           machine-readable JSON output
  --file FILE      any document: pdf, docx, odt, txt, md, html (nothing is stored)
  --letter APP     the newest cover letter of an application
  --number NUMBER  with --letter: letter number (default: newest)
  --sent           re-check every sent CV version and letter against the current master CV
                   (nothing is stored)
  --accept         with VERSION or --letter: record that the user read the claim errors and
                   accepts them (only after the user's yes; unconfirmed facts cannot be accepted,
                   confirm them instead)
  --reason REASON  with --accept: why the user accepts the flags, in their words
```

#### `ajs cv letter`

```text
usage: ajs cv letter [-h] [--json] --app APP --text TEXT [--language LANGUAGE] [--subject SUBJECT]
                     [--footer-note FOOTER_NOTE]

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --app APP
  --text TEXT           Markdown body: paragraphs separated by blank lines (- = standard input)
  --language LANGUAGE   en, pl or de (default: the offer's language)
  --subject SUBJECT     subject line (default: 'Application: <offer title>' in the letter's
                        language)
  --footer-note FOOTER_NOTE
                        id of a footer note from the master CV, e.g. a consent clause
```

### `ajs apply`

```text
usage: ajs apply [-h] [--json] ACTION ...

application packages, the dashboard approval, filling and sending forms

positional arguments:
  ACTION
    prepare         seal the package (CV, letter, answers, form link) and ask the user to approve
                    it
    status          package, seal, approval and what has to happen next
    inspect         (browser) list the form's fields, captcha, login wall; never clicks or submits
    answers-template
                    draft an answers file from the last `inspect --app` result
    fill            (browser) fill the approved package's form for the user to check and send;
                    never sends
    submit          (browser) send an approved package once (needs submit_with_approval and an
                    approval for the assistant)
    mark-sent       record that the user sent it (their approval or their own words); never clicks

options:
  -h, --help        show this help message and exit
  --json            machine-readable JSON output
```

#### `ajs apply prepare`

```text
usage: ajs apply prepare [-h] [--json] --cv-version CV_VERSION [--letter LETTER]
                         [--answers ANSWERS] [--target-url TARGET_URL]
                         app

Copy and seal what would be sent; the user approves it in the dashboard.

Answers file (JSON list, one item per form question):
  {"question": "Notice period", "answer": "1 month", "source": "standard_answers", "required": true}
  {"question": "Why this role?", "answer": "…", "source": "agent_draft", "confirmed": true, "required": false}
  {"question": "I agree to the processing of my data for this recruitment", "kind": "consent",
   "consent": "required", "answer": true, "source": "policy", "required": true}
source: standard_answers | master_cv | user | policy | agent_draft (confirmed=true once the user agreed).
kind: text (default) | choice | checkbox | consent | file. Optional: field (exact label), options, max_length, note.
Refused with exit code 2: a required question drafted by the assistant and not confirmed, a required
question without an answer, an optional consent ticked against policies.optional_consents.

positional arguments:
  app                   application id

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --cv-version CV_VERSION
                        CV version id (its PDF is copied into the package)
  --letter LETTER       cover letter file (.pdf, .txt or .md)
  --answers ANSWERS     answers file (JSON, see above)
  --target-url TARGET_URL
                        address of the employer's application form (default: the offer link)
```

#### `ajs apply status`

```text
usage: ajs apply status [-h] [--json] app

positional arguments:
  app

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs apply inspect`

```text
usage: ajs apply inspect [-h] [--json] [--app APP] [url]

positional arguments:
  url         form address (or use --app)

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
  --app APP   application id: uses the package's form link and saves the result in drafts/forms/
```

#### `ajs apply answers-template`

```text
usage: ajs apply answers-template [-h] [--json] --app APP [--from SOURCE] [--out OUT] [--force]

options:
  -h, --help     show this help message and exit
  --json         machine-readable JSON output
  --app APP
  --from SOURCE  inspect output file (default: drafts/forms/<app>.json)
  --out OUT      where to write (default: drafts/answers/<app>.json)
  --force        overwrite an existing answers file
```

#### `ajs apply fill`

```text
usage: ajs apply fill [-h] [--json] [--close] app

positional arguments:
  app

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
  --close     close the window after filling (default: leave it open for the user)
```

#### `ajs apply submit`

```text
usage: ajs apply submit [-h] [--json] app

positional arguments:
  app

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs apply mark-sent`

```text
usage: ajs apply mark-sent [-h] [--json] [--user-reported USER_REPORTED] [--message-id MESSAGE_ID]
                           app

positional arguments:
  app

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --user-reported USER_REPORTED
                        what the user said, e.g. "sent it on the employer's site on 2027-01-12"
  --message-id MESSAGE_ID
                        confirmation e-mail for an automated sending that was not confirmed
```

### `ajs report`

```text
usage: ajs report [-h] [--json] ACTION ...

search analytics: funnel, cohorts, segments (read-only)

positional arguments:
  ACTION
    metrics   funnel: replies, positive outcomes, rejections, silence, time to reply, cohorts
    segments  reply rates by segment with 95% ranges (mature cohorts only)
    export    write the full report as Markdown (or JSON for a .json file)

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs report metrics`

```text
usage: ajs report metrics [-h] [--json] [--cohort-days COHORT_DAYS] [--min-age-days MIN_AGE_DAYS]
                          [--within-days WITHIN_DAYS]

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --cohort-days COHORT_DAYS
                        cohort width in days (default 7 = calendar weeks)
  --min-age-days MIN_AGE_DAYS
                        only cohorts sent at least this many days ago count toward rates (default
                        14)
  --within-days WITHIN_DAYS
                        window for 'answered within N days' (default 7)
```

#### `ajs report segments`

```text
usage: ajs report segments [-h] [--json] [--cohort-days COHORT_DAYS] [--min-age-days MIN_AGE_DAYS]
                           [--within-days WITHIN_DAYS] [--by LIST]

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --cohort-days COHORT_DAYS
                        cohort width in days (default 7 = calendar weeks)
  --min-age-days MIN_AGE_DAYS
                        only cohorts sent at least this many days ago count toward rates (default
                        14)
  --within-days WITHIN_DAYS
                        window for 'answered within N days' (default 7)
  --by LIST             comma-separated segments (default: country,remote_mode,seniority,title_lev
                        el,source,company_size,company_type,grade,cv_variant,language; also
                        cv_track, channel)
```

#### `ajs report export`

```text
usage: ajs report export [-h] [--json] [--cohort-days COHORT_DAYS] [--min-age-days MIN_AGE_DAYS]
                         [--within-days WITHIN_DAYS] [--by LIST] [--out FILE]

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --cohort-days COHORT_DAYS
                        cohort width in days (default 7 = calendar weeks)
  --min-age-days MIN_AGE_DAYS
                        only cohorts sent at least this many days ago count toward rates (default
                        14)
  --within-days WITHIN_DAYS
                        window for 'answered within N days' (default 7)
  --by LIST             segments to include (see `ajs report segments --help`)
  --out FILE            output file (default: <data home>/drafts/report-<date>.md)
```

### `ajs sources`

```text
usage: ajs sources [-h] [--json] ACTION ...

public job boards (applicant tracking systems): list, detect, fetch offers, check liveness

positional arguments:
  ACTION
    list      supported job-board systems, their public endpoints and where to find the board
              token
    detect    which supported job board a job URL belongs to (system, board token, job id)
    fetch     fetch the open jobs of one employer's public board
    check-live
              check whether offers are still open and record live_status (never archives)

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs sources list`

```text
usage: ajs sources list [-h] [--json]

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs sources detect`

```text
usage: ajs sources detect [-h] [--json] url

positional arguments:
  url

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs sources fetch`

```text
usage: ajs sources fetch [-h] [--json] --board TOKEN [--company NAME] [--region {us,eu,de,com}]
                         [--match REGEX] [--add] [--out FILE] [--timeout TIMEOUT]
                         KIND

Fetch one employer's public job board. Without --add the offers are printed as JSON (the input
format of `ajs offers add`) or written to --out; with --add they are added (deduplicated) and the
new and already known ones are reported.

positional arguments:
  KIND                  greenhouse | lever | ashby | workable | smartrecruiters | recruitee |
                        personio

options:
  -h, --help            show this help message and exit
  --json                machine-readable JSON output
  --board TOKEN         board token (see `ajs sources list`)
  --company NAME        employer name (needed when the board does not publish it)
  --region {us,eu,de,com}
                        lever: us|eu; personio: de|com (default: try both)
  --match REGEX         keep only offers whose title matches (case-insensitive)
  --add                 add the offers to the database (duplicates are reported, not inserted)
  --out FILE            also write the offers JSON to FILE (outside this repository)
  --timeout TIMEOUT     seconds per request (default 20)
```

#### `ajs sources check-live`

```text
usage: ajs sources check-live [-h] [--json] [--all-open] [--limit LIMIT] [--timeout TIMEOUT]
                              [OFFER_ID ...]

Check offers: the job's own board API when the URL is on a supported system, otherwise the page
(404/410 = expired; 403/429/bot challenge/login = blocked; closed notices only when prominent).
Updates live_status and last_checked_at. Expired offers are listed for archiving; nothing is
archived or deleted automatically.

positional arguments:
  OFFER_ID           offer ids (space- or comma-separated)

options:
  -h, --help         show this help message and exit
  --json             machine-readable JSON output
  --all-open         every offer that is new, shortlisted or applied and not already expired
  --limit LIMIT      check at most N offers, least recently checked first (default 100)
  --timeout TIMEOUT  seconds per request (default 20)
```

### `ajs privacy`

```text
usage: ajs privacy [-h] [--json] ACTION ...

check files for secrets and private data

positional arguments:
  ACTION
    scan      scan the repository, a path, the staged changes or the whole git history

options:
  -h, --help  show this help message and exit
  --json      machine-readable JSON output
```

#### `ajs privacy scan`

```text
usage: ajs privacy scan [-h] [--json] [--staged | --history | --path PATH] [--denylist DENYLIST]
                        [--quiet]

Scan for secrets, personal data, private paths and denylisted strings. Exit 0: nothing blocking;
2: blocking findings.

options:
  -h, --help           show this help message and exit
  --json               machine-readable JSON output
  --staged             scan the git index (pre-commit)
  --history            scan all blobs and commit metadata in git history
  --path PATH          scan a file or directory (default: tracked + untracked-not-ignored files)
  --denylist DENYLIST  private denylist file (kept outside the repository)
  --quiet              print only the summary line
```

<!-- END GENERATED -->

## Regenerating this page

The part between the `BEGIN GENERATED` and `END GENERATED` markers is produced by the script below, which walks the `ajs` argument parser. Run it from the repository root after changing any command or option:

```bash
awk '/^```python$/{f=1;next} /^```$/{if(f)exit} f' docs/cli.md | uv run python -
```

```python
# Regenerates the reference part of docs/cli.md from the `ajs` argument parser.
import argparse
import os
import re
from pathlib import Path

os.environ["COLUMNS"] = "100"  # stable line wrapping in the help text
from ajs.cli import build_parser

DOC = Path("docs/cli.md")
BEGIN = "<!-- BEGIN " + "GENERATED -->"  # split so this script does not match itself
END = "<!-- END " + "GENERATED -->"


def subcommands(parser):
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            helps = {a.dest: a.help or "" for a in action._choices_actions}
            return [(name, sub, helps.get(name, "")) for name, sub in action.choices.items()]
    return []


def sections(parser, path, level, out):
    out.append(f"{'#' * level} `{' '.join(path)}`\n\n```text\n{parser.format_help().rstrip()}\n```\n")
    for name, sub, _ in subcommands(parser):
        sections(sub, path + [name], min(level + 1, 4), out)


root = build_parser()
lines = ["| Command | What it does |", "|---|---|"]
lines += [f"| [`ajs {n}`](#ajs-{n}) | {h} |" for n, _, h in subcommands(root)]
body = ["## Overview\n", "\n".join(lines) + "\n", "## Reference\n"]
for name, sub, _ in subcommands(root):
    sections(sub, ["ajs", name], 3, body)
generated = "\n".join([BEGIN, "", *body, END])
text = DOC.read_text(encoding="utf-8")
pattern = re.escape(BEGIN) + r".*?" + re.escape(END)
text = re.sub(pattern, lambda _: generated, text, count=1, flags=re.S)
DOC.write_text(text, encoding="utf-8")
print(f"updated {DOC}")
```
