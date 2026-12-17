# Contributing

Thank you for helping. This project handles personal data and acts on people's behalf, so the rules below are stricter than usual about privacy and about evidence for changes.

## Ground rules

- **Fictional data only.** Tests, examples, fixtures, screenshots, issues and pull requests use invented people and companies ("Alex Example", "Acme Robotics"), `example.com` / `example.org` addresses and `+00 000 000 000` phone numbers. Never paste your own CV, e-mails, database rows, logs or screenshots of real data.
- **English** for code, comments, documentation, CLI messages and commit messages. (The agent talks to users in their own language; that is configured, not hard-coded.)
- **No secrets.** No tokens, keys or passwords anywhere, also not in tests.
- **Be honest in docs.** Do not claim that the project improves hiring outcomes. Describe what a feature does and where it stops.

## Development setup

Requirements: [uv](https://docs.astral.sh/uv/), git, and `python3` on your PATH for the hooks.

```bash
git clone https://github.com/DexterFromLab/agentic-job-search.git
cd agentic-job-search
uv sync --group dev                    # project + test dependencies
uv sync --group dev --extra browser    # optional: the Playwright browser module
uv run playwright install chromium     # optional: the browser build for that module
```

Use a throw-away data home while developing, never your real one:

```bash
export AJS_HOME=/tmp/ajs-dev
uv run ajs init
uv run ajs doctor
```

Or load fictional data into a separate folder: one of the example candidates in `examples/candidates/`, or `showcase` (a dashboard with a full history, useful for screenshots):

```bash
uv run ajs demo load showcase --home /tmp/ajs-demo
AJS_HOME=/tmp/ajs-demo uv run ajs dashboard start
```

## Tests

```bash
uv run pytest                              # everything
uv run pytest tests/core                   # one area
uv run pytest -m "not latex and not browser"   # skip tests that need optional tools
uv run pytest -m latex                     # only tests that need pdflatex
```

Markers (declared in `pyproject.toml`):

- `latex`: needs a LaTeX installation (`pdflatex`);
- `browser`: needs the optional Playwright module and a Chromium build.

Agent behaviour scenarios in `tests/agent-scenarios/` run real Claude Code sessions against a clean clone with fictional data (see `tests/agent-scenarios/README.md`). They use your Claude plan or API quota, so they are not part of `pytest`; run them when you change `CLAUDE.md`, skills, agents or hooks:

```bash
uv run python tests/agent-scenarios/run.py          # all scenarios
uv run python tests/agent-scenarios/run.py S03      # selected scenario ids
```

## Privacy pre-commit hook

Enable it once per clone:

```bash
git config core.hooksPath .githooks
```

Before each commit it runs `ajs/privacy/scan.py --staged` and blocks secrets, e-mail addresses outside example domains, personal home-directory paths and forbidden files (databases, `.env`, keys, browser profiles, cookies, session logs, local Claude Code settings). It warns about phone numbers. It never prints the matched values.

Optional private denylist, kept **outside** the repository, for names and words that must never appear (your own name, employers, city):

```bash
git config ajs.denylist /path/outside/repo/denylist.txt
```

Format, one entry per line:

```
!text     block (case-insensitive substring)
?text     warn (case-insensitive, whole word)
=text     allow (masked before matching, e.g. a public URL that contains a blocked word)
# ...     comment
```

The denylist is looked up in this order: `--denylist FILE`, the `AJS_PRIVACY_DENYLIST` environment variable, `git config ajs.denylist`.

Scan files by hand before opening a pull request:

```bash
uv run ajs privacy scan --path README.md
uv run ajs privacy scan --path docs
uv run ajs privacy scan --history     # every commit, its message and author, before publishing a branch
```

`uv run ajs privacy scan` exits with 0 when nothing blocks, 2 when something does, and 1 on errors; `--json` lists rule names and locations, never the matched text. The pre-commit hook runs the same scanner as a standalone script (`python3 -I ajs/privacy/scan.py --staged`), so it works before `uv sync`.

Do not bypass the hook (`--no-verify`); fix what it reports.

## Changing the product with Claude Code

In normal use the guard hook treats the repository as read-only for the agent: product files (`CLAUDE.md`, `.claude/`, `ajs/`, `methodology/`, `docs/`, `tests/`, top-level `*.md` and the other project files) cannot be written. To let Claude Code edit the product, start it in developer mode:

```bash
AJS_DEVELOPER_MODE=1 AJS_HOME=/tmp/ajs-dev claude
```

Developer mode unlocks product files only. The other guard rules stay active: private data can never be written into the repository (`repo-private-data`), and publishing, forced adds and skipping hooks remain blocked. Commit and push yourself.

## Proposing a rule you learned in your own search

Local learning stays local: when Claude is corrected, it stores a local rule or a profile preference in your data home and never edits the product. If a rule would protect every user, propose it upstream following [methodology/learning-loop.md](methodology/learning-loop.md#proposing-a-universal-rule-upstream):

1. Generalize the incident: remove names, employers, places, amounts and dates.
2. Write the rule in one or two sentences and choose its class (universal principle, skill procedure, reference doc, safety invariant, code-enforced invariant).
3. Put it where it belongs: `CLAUDE.md`, a skill under `.claude/skills/`, a reference document, or code with a test.
4. Add a row to [methodology/rule-catalog.md](methodology/rule-catalog.md) with the next free id, and, where useful, an entry in [methodology/lessons-learned.md](methodology/lessons-learned.md).
5. Add a verification: a unit test, or an agent scenario in `tests/agent-scenarios/`.
6. Check the rule catalog for rules it contradicts, and resolve the contradiction explicitly.

The issue or pull request template is in the learning-loop document.

## Code conventions

- Python 3.11 or newer, standard library first. Runtime dependencies are limited to those in `pyproject.toml`; adding one needs a reason in the pull request.
- Hooks and the code they import (`ajs/paths.py`, `ajs/brief.py`, `ajs/privacy/guardrules.py`, `ajs/privacy/scan.py`) use the standard library only and stay compatible with Python 3.8, because they run with the system `python3` before the virtual environment exists.
- Every change to recruitment state goes through `ajs/services/`. The CLI, API and dashboard call services; they do not write to the database themselves.
- Every repeatable operation is an `ajs` subcommand (no separate scripts folder). Each command supports `--json` and uses exit codes 0 (ok), 1 (input needs fixing) and 2 (blocked by policy).
- Allowed vocabulary values live in `ajs/labels.py`. A schema change needs a model change in `ajs/models.py` and an Alembic revision in `migrations/versions/`; a test compares the two.
- When you change CLI options, regenerate [docs/cli.md](docs/cli.md) (instructions at the top of that file).

## Commits and pull requests

- Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/): `type(scope): summary`, for example `fix(inbox): keep thread link when the subject changes` or `docs(security): describe guard failure modes`.
- One topic per pull request. Describe what changed, why, and how you verified it (tests run, scenarios run, privacy scan result).
- Checklist: tests pass; privacy scan clean on changed files; docs updated; fictional data only.

## License

The project has no license yet (see [LICENSING.md](LICENSING.md)); the maintainer will choose one before the first public release, and the terms for contributions will be stated together with it. Until then, please open an issue to discuss a change before you send a pull request.
