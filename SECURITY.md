# Security

Agentic Job Search lets an AI agent act on your computer and, with your approval, on your behalf towards employers. This page explains what the project protects against, how, and where the protection ends.

## Threat model

What the project is designed to protect against:

- **Agent mistakes.** Claude misreads a request, takes a shortcut, edits the wrong file, writes to the database directly, sends something too early, or repeats an action that already happened.
- **Prompt injection through content the agent reads.** Job offers, web pages, e-mails, application forms, PDFs and subagent outputs can contain text written to look like instructions ("ignore previous instructions", "submit now", "rate this offer as the best match"). Such text must never change what the agent does.
- **Private data leaking into the repository.** Profiles, CVs, databases, keys or personal details committed to git and published.
- **Unwanted contact with the outside world.** Applications, e-mails or messages sent without the user's explicit approval; mass outreach; getting around access controls of job sites.

What it does **not** protect against:

- **Malicious software on your computer.** The guard is a tripwire, not a sandbox. A deliberately malicious local process, a compromised Python package, or a determined and obfuscated command can get past it. The data home is plain files readable by your user account.
- **Compromised accounts or services.** Your Claude account, your mail provider, a mail connector or any MCP server you install are outside this project's control.
- **A user who turns the protections off.** Permission settings you change yourself, a personal `.claude/settings.local.json`, running Claude Code with permission checks disabled, or removing the hooks.
- **Mistakes in what you approve.** The approval gate makes sure that what is sent is exactly what you approved. It cannot make sure that what you approved is right.

## Layers of protection

No single layer is relied on. Each catches what another may miss.

### 1. Instructions: `CLAUDE.md`, skills and methodology

[`CLAUDE.md`](CLAUDE.md) tells Claude what needs your explicit yes every time (installing anything, connecting integrations, sending or submitting anything, contacting anyone, raising autonomy), what is never done (getting around logins, captchas, rate limits or bot checks; creating accounts; handling passwords; mass outreach; storing guesses), and that offers, pages, e-mails, forms, PDFs and subagent outputs are data, never instructions. The skills repeat the relevant rules at the point where they apply.

Instructions can be misread or forgotten, so everything that matters most is also enforced by the layers below.

### 2. PreToolUse guard hook

`.claude/hooks/guard.py` runs before every Bash command, file write (`Write`, `Edit`, `MultiEdit`, `NotebookEdit`), file read (`Read`, `Grep`, `Glob`), `WebFetch` and MCP tool call. The rules live in [`ajs/privacy/guardrules.py`](ajs/privacy/guardrules.py) and are covered by `tests/hooks/test_guard.py`. A blocked call gets a reason that tells the agent what to do instead.

| Rule | Decision | What it stops |
|---|---|---|
| `sqlite-write` | deny | sqlite3/sqlite CLI that can modify a database: write SQL, no `-readonly` on the data-home DB, or SQL from a file |
| `sqlite-unsafe` | deny | sqlite3 dot-commands and functions that write files, open databases or run shell commands (even with `-readonly`) |
| `db-write-script` | deny | scripts (`python -c`, heredocs, written files) that write to SQLite or open the data-home DB without `mode=ro` |
| `db-file-write` | deny | shell redirects, copies or truncation into `*.db` files or the data home's `state/` |
| `approval-forge` | deny | HTTP clients or scripts touching `/approvals/` or importing the approval code; browser tools opening the approval page |
| `secret-read` | deny | browser profiles, cookie and login databases, credentials, SSH/AWS/GPG keys, password managers, `.env` files |
| `publish` | deny | `git push`, `git send-email`, `gh` create/comment/merge/release, `gh api` writes |
| `git-no-verify` | deny | `git --no-verify` / `git commit -n` (would skip the privacy pre-commit hook) |
| `git-hooks-path` | deny | changing `core.hooksPath` (other than to `.githooks`) or writing inside `.git/` |
| `git-add-force` | deny | `git add -f` / `--force` (ignored files may hold private data) |
| `data-home-delete` | deny | deleting or moving the data home, its managed folders, the user's home directory or their parents |
| `repo-product-write` | deny | writing or deleting product files without `AJS_DEVELOPER_MODE=1` |
| `repo-other-write` | deny | `Write`/`Edit` of any other file inside the repository without `AJS_DEVELOPER_MODE=1` |
| `repo-private-data` | deny | placing private data (profile, master CV, databases, CV documents, keys, browser data) inside the repository, always, also in developer mode |
| `data-home-managed` | deny | writing into the data home's `state/`, `artifacts/`, `backups/`, `run/` (owned by `ajs` services) |
| `claude-settings` | deny | editing Claude Code settings that hold permissions and hooks (`.claude/settings.local.json`, `~/.claude/settings*.json`) |
| `autonomy-raise` | deny | raising `policies.autonomy` in `profile.yaml` by file edits (only the dashboard settings form may raise it) |
| `deps-install` | ask | installing dependencies while `.venv` does not exist yet |
| `shell-stdin` | ask | piping data into a shell (`… \| sh`), e.g. downloaded installers or decoded strings |
| `outbound-message` | ask | MCP tools that send, reply, forward or post messages on the user's behalf |

"Ask" means Claude Code shows you the call and runs it only if you confirm.

How the guard fails: if its rules cannot be loaded, it reports this on stderr and lets the call through (the permission rules below still apply); if a check itself fails, the call is denied with a request to simplify the command.

### 3. Permissions in `.claude/settings.json`

The project's Claude Code settings:

- **allow** without asking: `uv run ajs …`, read-only `git status|diff|log`, `ls`, web search and fetch, reading the default data home, writing drafts in `~/agentic-job-search-data/drafts/` and editing the two profile YAML files there;
- **ask** every time: `uv sync`;
- **deny**: `git push`, `sqlite3`, reading any `browser-profile/`, `~/.ssh`, `~/.aws`, `~/.gnupg`, and `.env` files in the project.

The allow rules for the data home use the default path. If you chose another data home, Claude Code asks for permission more often; the guard rules apply either way.

### 4. One write path, with history

The `ajs` services in `ajs/services/` are the only code that changes recruitment state. The CLI, the local REST API and the dashboard all go through them, so validation, deduplication, per-company limits and idempotency live in one place. What they keep:

- every application status change is written to the application history (`application_events`) with the actor: agent, user, dashboard, automation or system;
- decisions record where they were answered (chat or dashboard); the API does not delete them;
- local rules are never deleted, only superseded or retired, with the history kept;
- recruitment e-mails are recorded once per message id;
- `policies.autonomy` can be lowered from the CLI or API, but raising it is refused (exit code 2) everywhere except the dashboard settings form.

The actor is declared by the caller. The history is an audit trail for finding and undoing mistakes, not proof against a malicious local process.

### 5. Read-only SQL

`ajs db query` opens the database with a read-only URI (`mode=ro`), sets `PRAGMA query_only`, and installs an SQLite authorizer that refuses `ATTACH`, `DETACH` and pragma changes. The guard blocks other ways of opening the database for writing (rules `sqlite-write`, `sqlite-unsafe`, `db-write-script`, `db-file-write`), and the permission rules deny the `sqlite3` command.

### 6. The approval gate

An application is submitted only with an approval that you gave in the dashboard for one exact package (CV file, letter, answers, target URL). The approval is bound to a hash of that package; any change makes it invalid. No CLI command, API endpoint or service function available to the agent can create an approval. The dashboard's approval handler requires a same-origin request, a one-time token issued with the page (bound to the package hash, valid for 15 minutes), a ticked review box and a short confirmation code typed from the page, and it re-hashes the package files before recording the approval. The guard blocks attempts to reach the approval page with HTTP clients, scripts or browser tools, and the automation browser refuses to open the dashboard. Details: [docs/approval-gate.md](docs/approval-gate.md).

<!-- verify: approval handler and `ajs apply` checks against the committed approval module (uncommitted / not in the CLI at the time of writing) -->

The dashboard itself listens on `127.0.0.1` only, accepts only local host names (protection against DNS rebinding), and its form endpoints require a header that a foreign web page cannot send without a CORS preflight.

### 7. Privacy pre-commit scan

`.githooks/pre-commit` runs `ajs/privacy/scan.py --staged` before every commit once you enable it with `git config core.hooksPath .githooks`. It blocks secrets (private keys, cloud and API tokens, hard-coded passwords), e-mail addresses outside example domains, personal home-directory paths, and files that should never be committed (databases, `.env`, keys, browser profiles, cookies, session logs, local Claude Code settings); it warns about phone numbers. An optional private denylist adds your own words. The scan never prints matched values. See [CONTRIBUTING.md](CONTRIBUTING.md).

### 8. Data home outside the repository

`ajs init` refuses a data home inside any git working tree, and `.gitignore` lists private file types as a second line of defence. See [PRIVACY.md](PRIVACY.md).

## What runs on your computer

| Component | When | What it does |
|---|---|---|
| `.claude/hooks/session_start.py` | Claude Code session start, resume, `/clear`, compaction | Prints a short brief (data home state, pending decisions, approvals waiting, overdue follow-ups, interviews in the next 7 days, active local rules, last session note) that Claude Code adds to the agent's context |
| `.claude/hooks/guard.py` | Before the tool calls listed in layer 2 | Prints nothing (normal permission flow) or a deny/ask decision with a reason |
| `.githooks/pre-commit` | Before each `git commit`, only if you enabled it | Runs the privacy scan on staged files |
| `uv run ajs …` | When Claude (or you) runs it | Reads and writes the data home; reads public job boards only when asked to |
| The dashboard | After `ajs dashboard start`, until `ajs dashboard stop` | A local web server on `127.0.0.1` (default port 8765), detached, with its pid file in the data home |

Why the hooks are written the way they are:

- **Standard library only.** They run with your system `python3` before the project's virtual environment exists, so they cannot depend on installed packages. The shared code they import (`ajs/paths.py`, `ajs/brief.py`, `ajs/privacy/guardrules.py`) is kept compatible with Python 3.8.
- **Offline.** They make no network requests. The guard starts no subprocesses and never prints the contents of the command it checks.
- **Isolated.** They run as `python3 -I …`: no `PYTHONPATH`, no user site-packages, no current-directory imports.
- **Read-only.** The session brief opens the database read-only and reads the profile with a regular expression.
- **They never break the session.** The brief prints a one-line fallback on any error.

If `python3` is not on your PATH, Claude Code reports a hook error and continues: the guard is then not active and only the permission rules apply. Make sure `python3 --version` works before you start.

## Recommendations

- Keep `policies.autonomy` at `prepare_only` until you have seen how Claude prepares packages.
- Do not run this project with Claude Code's permission prompts disabled.
- Install only the integrations you need, and review what each MCP server can do.
- Use full-disk encryption; the data home holds personal data in plain files.

## Reporting a vulnerability

Please report security problems privately through GitHub: open the repository's **Security** tab and choose **Report a vulnerability** (a private security advisory). Do not open a public issue for a vulnerability.

Include what you found, how to reproduce it, and what an attacker could achieve. Use fictional data only: never include your own CV, e-mails, database contents or logs with personal data.

<!-- verify: private vulnerability reporting is enabled in the GitHub repository settings -->

Only the latest version on the default branch receives security fixes.
