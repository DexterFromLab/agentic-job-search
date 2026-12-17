# Privacy

A job search involves personal data: your CV, your salary expectations, your reasons for leaving, e-mails from recruiters. This page explains where that data is kept, what stops it from ending up in the repository, and what leaves your computer.

## Summary

- Your data is stored in a **data home** on your computer, outside the repository.
- The `ajs` tool has **no telemetry**, no user accounts, no cloud service and no update checks. The dashboard listens on `127.0.0.1` only.
- Data leaves your computer through **Claude Code** (to Anthropic), through **web searches and page fetches** the agent performs, through **public job boards** the tool reads when asked, through a **mail connector** if you set one up, and through **applications you approve**.
- You delete your data by deleting the data home folder yourself.

## Where data is stored

The data home is resolved in this order:

1. the `AJS_HOME` environment variable;
2. the pointer file `.ajs-home` in the repository folder (git-ignored; written by `ajs init --home PATH`);
3. the default `~/agentic-job-search-data`.

`uv run ajs doctor` shows which one is in use.

```
<data home>/
├── profile/
│   ├── profile.yaml          preferences and policies (target roles, places, pay floor, exclusions, autonomy)
│   ├── master-cv.yaml        your confirmed professional facts and contact details
│   └── sources/              copies of CV files you imported
├── state/ajs.db              SQLite database: offers, companies, evaluations, applications and their history,
│                             recruiters, recorded e-mails, interviews, decisions, local rules, session notes
├── artifacts/                documents produced by `ajs`: rendered CVs (cv/<version>/), cover letters
│                             (letters/<application>/), sealed application packages and submission evidence
│                             such as screenshots and filled fields (applications/<application>/)
├── drafts/                   the agent's working files: offer batches, evaluation results, CV variant specs,
│                             letter drafts, form answers, research notes
├── backups/                  database copies made by `ajs db backup`
├── logs/                     the dashboard log
├── run/                      pid files of the dashboard and the automation browser
└── browser-profile/          only with the optional browser module: the automated browser's own profile
```

Everything is plain files readable by your user account. Use full-disk encryption, or choose a data home on an encrypted volume (`ajs init --home PATH`).

## What never goes into the repository, and how

Private data (your profile, master CV, CV documents, the database, drafts, evidence, keys, browser data) belongs in the data home only. Several independent mechanisms keep it out of the repository:

| Mechanism | What it does |
|---|---|
| Path validation | `ajs init` and the other commands that use the data home refuse a location inside any git working tree (exit code 1). |
| `.gitignore` | Ignores private file types and folders (`*.db`, `*.sqlite*`, `data/`, `artifacts/`, `backups/`, `browser-profile/`, `.env*`, keys, `*.jsonl`, `*.log`, `*.pdf`, `.ajs-home`, local Claude Code settings) as a second line of defence. |
| Guard hook | Blocks the agent from writing private data into the repository (rule `repo-private-data`, always, also in developer mode), from writing any non-product file there (`repo-other-write`), from force-adding ignored files (`git-add-force`), from skipping or redirecting git hooks (`git-no-verify`, `git-hooks-path`) and from publishing (`publish`). See [SECURITY.md](SECURITY.md). |
| Pre-commit privacy scan | Once enabled (`git config core.hooksPath .githooks`), blocks commits containing secrets, e-mail addresses outside example domains, personal home-directory paths or forbidden file types, and words from your optional private denylist. See [CONTRIBUTING.md](CONTRIBUTING.md). |

The examples and tests in the repository use fictional people and companies only.

## What leaves your computer

### Claude Code and Anthropic

Claude Code sends to Anthropic what the model needs to work: your messages, the project instructions, and everything Claude reads during the session, such as your profile, CV facts, command output, job offers, web pages and the e-mails it opens. Anthropic processes this under its own terms, privacy policy and your account or organization settings (for example, whether data may be used for model training). This project cannot change or restrict that.

Claude Code also keeps its own conversation history on your computer, in its configuration folder (`~/.claude/`). That history is managed by Claude Code, not by this project, and deleting the data home does not delete it.

### Web searches and page fetches

When web search is enabled (`integrations.web_search`), the agent's search queries go to the search provider used by Claude Code, and pages it opens are fetched from the sites themselves. Queries contain what is being searched for: job titles, places, employer names. The CLAUDE.md rules keep private data out of anything public, and the guard asks you before a web request whose address contains your name, e-mail or phone, but search queries are generated by the agent; disable web search in the profile if you prefer to paste links yourself. That setting is an instruction to Claude; Claude Code's web tools remain technically available. To block them entirely, deny `WebSearch` and `WebFetch` in your own `.claude/settings.local.json`.

### Public job boards

`ajs sources fetch` reads public job-board APIs of applicant tracking systems, and `ajs sources check-live` asks the job board or opens the offer page to see whether an offer is still open. These requests go only to the job sites, send an honest user agent that names this project, use no cookies and no login, and contain no personal data. They are paced, stop when a site refuses, and never go to addresses on this computer or the local network.


### Applications and messages

An application package is sent to the employer's site or application system only after your approval, by you or, if you allowed it, by the browser module. An e-mail is sent only after your yes to the exact text. Whatever you send to an employer is then governed by that employer's privacy policy.

### Package downloads

`uv sync` downloads Python packages (from the Python Package Index by default). The optional browser module downloads a browser build. Claude asks before each install.

### No telemetry

The `ajs` tool and the dashboard do not collect usage data, do not phone home, and do not check for updates.

## Mail connector

Reading mail is optional (`integrations.email`: `none`, `manual` or `gmail_mcp`).

- **Manual mode**: you paste recruitment e-mails into the conversation. Nothing else is read.
- **Connector mode**: you connect a mail connector in Claude Code (for example a Gmail connector) and sign in yourself. The connector's access is set by your mail provider and the connector, not by this project; it may technically reach your whole mailbox.

What the agent is instructed to do with a connector:

- search only for recruitment mail, starting from the last recorded check, and skip messages already recorded;
- record per message only its id, thread id, sender, subject, date, kind (rejection, invitation, acknowledgement, question, offer, security, other), the linked application and a short summary; the full text is not stored in the database;
- never open the body of account-security messages (codes, password resets, sign-in alerts), only flag them to you;
- never send a reply without your yes to the exact text. The guard additionally asks you to confirm any MCP tool call that sends, replies, forwards or posts.

## People in your records

Recruiters and interviewers are people too. The database keeps professional information only: name, role, employer, work contact details they gave you, a profile link, and notes about the recruitment. The project does not scrape or collect data about people, and it does not contact anyone without you. Keep only what you need for your applications, and delete it when you no longer need it.

## Interviews

Interview recording and transcription are **not** part of this project. The interview-preparation skill builds a brief before the call and records your own debrief afterwards; it does not listen to, record or transcribe calls, and it does not prompt you during a call.

## Backups and deletion

- `uv run ajs db backup --label <why>` copies the database into `<data home>/backups/`. It does not copy the profile, master CV or documents.
- To back up everything, copy the whole data home folder with your usual backup tool.
- To delete your data, delete the data home folder yourself, for example `rm -rf ~/agentic-job-search-data` (or the path `ajs doctor` shows), and the `.ajs-home` pointer file if you created one. The agent is not allowed to do this for you (guard rule `data-home-delete`).
- Deleting the data home does not delete Claude Code's own conversation history, data held by Anthropic under its terms, e-mails in your mailbox, or anything already sent to employers.
