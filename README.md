# Agentic Job Search

**Your personal AI-powered job search system.**

An AI-powered job search system that works inside Claude Code, Anthropic's AI assistant that runs on your computer. It helps you find and evaluate job offers, tailor your CV, manage applications, track recruitment progress and prepare for interviews.

[Polski](README.pl.md) · [Architecture](docs/architecture.md) · [Approval gate](docs/approval-gate.md) · [Commands](docs/cli.md) · [Configuration](docs/configuration.md) · [Data model](docs/data-model.md) · [Integrations](docs/integrations.md) · [Platforms](docs/platforms.md) · [Methodology](methodology/principles.md) · [Security](SECURITY.md) · [Privacy](PRIVACY.md) · [Contributing](CONTRIBUTING.md)

## What it is

Agentic Job Search is a folder you open in [Claude Code](https://code.claude.com/docs/en/overview). Claude reads the project's instructions and becomes the lead of your job search. You talk to it in plain words, in your own language. It asks about your experience and what you are looking for, finds offers, grades them against your profile, writes a CV for each offer from facts you confirmed, prepares applications, keeps track of recruiter e-mails and interviews, and tells you what needs your decision.

You do not need to be technical. Apart from installing three tools and typing three commands to start (see [Quick start](#quick-start)), you talk to Claude in plain words: it edits the configuration files and runs the tools for you, and tells you what changed. A few things stay with you on purpose: signing in to websites and your mailbox, approving applications in the dashboard, and installing system software such as LaTeX if you want it. Everything Claude records is kept in a private folder on your computer, and you can see all of it in a local dashboard in your browser.

## Problems it solves

A job search run through a general-purpose AI chat tends to go wrong in the same ways:

- **Facts drift.** The AI "improves" your CV a little at a time: years of experience get rounded up, a tool you used once becomes a core skill. Here every document is built from a master CV of facts you confirmed, and a variant that adds technologies, titles, numbers, dates or employers is refused.
- **State lives in the chat.** Which offers did you already apply to? Which company rejected you last week? What did you tell them about salary? Here this is recorded in a local database, not in the conversation, and every session starts with a short brief of what is pending.
- **Things get sent that should not be.** Here nothing is submitted without your approval in the dashboard, and that approval covers one exact package: CV file, letter, answers and target address. Any change needs a new approval.
- **Spam.** Several applications to one employer, an application right after a rejection, follow-ups nobody asked for. Here there is a limit on open applications per company, the company's history is checked before applying, and no e-mail goes out without your yes to the exact text.
- **Corrections get lost.** You correct the AI and the same mistake comes back next week. Here a correction becomes a recorded local rule with a reason, shown at the start of each session.

## How it works

Claude Code is the agent. This project gives it:

- **Instructions**: [`CLAUDE.md`](CLAUDE.md) (how to work with you, what needs your yes, what is never allowed) and the [methodology](methodology/) behind it.
- **Skills** in `.claude/skills/`: onboarding, daily round, job search, job evaluation, CV tailoring, job application, recruitment inbox, interview preparation, strategy review and session management.
- **Subagents** in `.claude/agents/` for independent, read-heavy work: grading a batch of offers, researching an employer, checking a document for claims, scouting one slice of the market. They write result files; only the lead agent writes to your records, after validating those files.
- **The `ajs` command-line tool** (`uv run ajs …`), the only way Claude changes your job-search records (the dashboard uses the same validated code). It validates input, prevents duplicates, enforces limits and keeps a history.
- **A local SQLite database** and two YAML files (your profile and your master CV) in a private data home outside the repository.
- **A local dashboard** at `http://127.0.0.1:8765` where you see everything, answer open questions and approve application packages.
- **Hooks** that Claude Code runs on your computer: a session brief at the start of each session, and a guard that blocks a short list of dangerous actions (see [SECURITY.md](SECURITY.md)).

```mermaid
flowchart LR
    You(["You"]) <-->|"plain conversation"| CC["Claude Code<br/>lead agent"]
    CC -->|"follows"| RULES["CLAUDE.md, skills,<br/>methodology"]
    CC -->|"delegates read-only work"| SA["Subagents:<br/>evaluator, researcher,<br/>fact-checker, scout"]
    SA -->|"result files"| DRAFTS[("drafts/")]
    CC -->|"uv run ajs ..."| AJS["ajs tool<br/>validated writes"]
    AJS --> STATE[("Data home:<br/>SQLite database,<br/>profile.yaml,<br/>master-cv.yaml,<br/>documents")]
    DASH["Dashboard<br/>127.0.0.1 only"] --> STATE
    You -->|"view, decide, approve"| DASH
    HOOKS["Hooks: session brief,<br/>guard"] -.->|"check tool calls"| CC
```

More detail: [docs/architecture.md](docs/architecture.md).

## Key features

- **Onboarding by conversation.** Claude imports your existing CV (PDF, DOCX or text) or, if you have none, builds your facts by asking questions. You confirm each fact before it can be used. It records target roles, places, work modes, pay floor, dealbreakers and how much it may do on its own.
- **Search.** Public job boards of applicant tracking systems (Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee, Personio), employer career pages, web search, and links you paste. Duplicates are detected and closed offers are marked. Sites that need a login or block automated access are listed for you instead of being worked around.
- **Evaluation.** Each offer gets a grade (A strong match, B good match, C possible match, X not a fit) with reasons, strengths and gaps. Only your own dealbreakers reject an offer; everything else is described as a gap. Large batches are graded by parallel subagents and validated before import.
- **Application plan.** A shortlist that respects your exclusions, pay floor, minimum grade and per-company limit. You decide what goes ahead.
- **CV tailoring.** A CV variant per offer, selected and rephrased from your confirmed facts. Rendered to PDF with LaTeX when it is installed, otherwise to HTML that you print to PDF. Checked for page count, machine readability and claims that go beyond your facts.
- **Applications with an approval gate.** Claude prepares a package (CV, optional letter, form answers, target URL) and you approve that exact package in the dashboard. Three levels of autonomy: Claude prepares and you send (the default); Claude also fills the form in a visible browser and you click send; or Claude submits packages you approved one by one. "Sent" is recorded only with evidence. See [docs/approval-gate.md](docs/approval-gate.md).
- **Recruitment inbox.** Claude reads recruitment e-mails from a connected mailbox, or the ones you paste, records each one once, updates application statuses and interview dates, and drafts replies that match what the employer received. Nothing is sent without your yes to the exact text.
- **Interview preparation.** A brief with the confirmed time, exactly what the employer received, your gaps, public facts about the employer and questions to ask; a debrief afterwards.
- **Strategy review.** Numbers from the database, with counts next to every percentage and only mature cohorts compared, plus a few concrete proposals for you to decide on.
- **Continuity and learning.** Decisions, local rules and session notes are stored, so the next session knows what was agreed. Corrections become rules that are superseded or retired, never silently piled up.

## Requirements

- **[Claude Code](https://code.claude.com/docs/en/setup)**, signed in with a Claude plan or Anthropic API access (Claude Code is not free; see Anthropic's current plans). This project uses your Claude usage like any other Claude Code work; long searches and large evaluation batches use more.
- **[uv](https://docs.astral.sh/uv/)**, the Python project tool. uv installs a suitable Python (3.11 or newer) for the project if you do not have one.
- **[git](https://git-scm.com/downloads)**, to download the project (or download it as a ZIP instead).
- **`python3`** on your PATH (3.8 or newer) for the two Claude Code hooks, which run before the project environment exists. It is present on most Linux systems; on macOS it comes with the Xcode Command Line Tools. Without it the hooks cannot run, and the guard is inactive.
- Optional:
  - **LaTeX** (`pdflatex`) for PDF CVs in the LaTeX layout. Without it, the browser module (if installed) turns the HTML CV into a PDF; otherwise you save the HTML CV as PDF from your browser and Claude attaches that file (`ajs cv attach-pdf`).
  - **The browser module** (Playwright and a Chromium build) for filling application forms in a visible browser. Without it, you fill and send forms yourself with the answers Claude prepared.
  - **A mail connector** in Claude Code (for example a Gmail connector) for reading recruitment e-mails. Without it, you paste e-mails into the conversation.

Platforms: Linux is verified. macOS and Windows through WSL 2 are expected to work but have not been verified. Native Windows is not supported. See [docs/platforms.md](docs/platforms.md).

## Quick start

Before the first start, install [Claude Code](https://code.claude.com/docs/en/setup), [uv](https://docs.astral.sh/uv/getting-started/installation/) and [git](https://git-scm.com/downloads) (see [Requirements](#requirements)). If uv is missing, Claude can also install it for you after asking. Then open a terminal and type:

```bash
git clone https://github.com/DexterFromLab/agentic-job-search.git
cd agentic-job-search
claude
```

Without git, you can also download the project as a ZIP from its GitHub page (**Code → Download ZIP**), unpack it, open a terminal in the unpacked folder and type `claude`.

Claude Code asks whether you trust this folder; the project's hooks and permissions apply once you do. Then type

> I want to find a job

in any language. Claude continues in your language, checks what is installed, asks before installing anything, creates your private data home and starts the onboarding.

## Example conversation

A shortened, fictional first session:

> **You:** I want to find a job.
>
> **Claude:** Happy to help. I'll ask a few questions, one at a time. First: shall we talk in English?
>
> **You:** Yes.
>
> **Claude:** To run the job-search tools I need to install their Python packages into this folder (and, if your computer lacks a recent Python, a private copy of Python for this project). It takes about a minute and needs internet access. Nothing is installed system-wide. OK to install?
>
> **You:** OK.
>
> **Claude:** Done. Your profile, CV facts and job-search records will be kept in a private folder on this computer, outside the project, so they cannot end up in a public repository. Where should it be?
> 1. `~/agentic-job-search-data` **(Recommended)**: the default, easy to find and back up
> 2. Another folder, for example on an encrypted disk
>
> **You:** 1
>
> **Claude:** Created. Do you have a CV I can start from? A PDF, DOCX or text file is fine. If not, we'll build it by talking.
>
> **You:** ~/Documents/cv.pdf
>
> **Claude:** I read it: three jobs, one certificate, twelve skills. I'll confirm them with you one job at a time, because only confirmed facts go into applications. First job: *Customer Support Specialist, Example Logistics, March 2021 to now*, handling about 40 tickets a day and training two new colleagues. Is that accurate?
>
> **You:** Yes, but it was 30 tickets, not 40.
>
> **Claude:** Corrected to 30 and confirmed. … *(later)* Is there anything that would make you say no, whatever the pay?
>
> **You:** Night shifts.
>
> **Claude:** Recorded as a dealbreaker: offers with night shifts will be graded "not a fit". Anything else that does not match is shown as a gap, not rejected. Next, who sends the applications?
> 1. I prepare everything and you send it yourself **(Recommended to start)**: you see every form before anything leaves
> 2. I also fill in the forms in a browser window; you check them and click send
>
> If you choose 2, you switch it on yourself in the dashboard settings: I can lower this level, never raise it.

## The dashboard

Claude offers to start it as soon as your data home exists (`uv run ajs dashboard start`). It runs only on your computer, at `http://127.0.0.1:8765`, and listens on the loopback interface only. The home page shows interviews and actions in the next 14 days, follow-ups that are due, the best matches you have not applied to yet, recently added offers, recent activity and the last session note. The main pages are your decisions, approvals, applications (with their history and a send kit for packages you approved), offers, matches (evaluations), your CV (confirmed and unconfirmed facts, CV versions to open or print) and your profile with its settings. Follow-ups, companies, recruiters, categories, progress (metrics) and rules are under **More**.

![Dashboard home](docs/screenshots/dashboard.png)
![Offers](docs/screenshots/offers.png)
![An application package waiting for approval](docs/screenshots/approval-detail.png)
![Your CV facts, confirmed and unconfirmed](docs/screenshots/cv.png)

*Screenshots use the fictional `showcase` demo data (`uv run ajs demo load showcase --home /tmp/ajs-demo`). The numbers are invented and say nothing about real results. The dashboard pages are in English; the conversation with Claude follows your language.*

## Optional integrations

| Integration | What it adds | Without it |
|---|---|---|
| Web search (built into Claude Code) | Finding employers and offers on the web | You paste links to offers; public job boards of known employers can still be read |
| Mail connector (for example Gmail) | Claude reads recruitment e-mails since the last check | You paste e-mails; they are recorded the same way |
| Browser module (Playwright) | Claude fills application forms in a visible browser window | You fill and send forms with the prepared answers |
| LaTeX | PDF CVs in the LaTeX layout | PDFs from the browser module, or an HTML CV you save as PDF in your browser |

Claude asks before connecting or installing any of these, and you do any sign-in yourself. Details: [docs/integrations.md](docs/integrations.md).

## Privacy in short

- Your data lives in a data home outside the repository (default `~/agentic-job-search-data`). `ajs init` refuses a location inside a git repository.
- The `ajs` tool has no telemetry, no accounts and no cloud service. The dashboard listens on `127.0.0.1` only.
- Using Claude Code means that what Claude reads (your messages, your CV, offers, e-mails it opens, command output) is sent to Anthropic and processed under Anthropic's terms and your account settings. This project cannot change that.
- Web searches and page fetches go to the search provider and to the sites themselves. Applications you approve go to the employer.

Full details: [PRIVACY.md](PRIVACY.md).

## Safety in short

- **Human approval gate.** Applications are submitted only after you approve the exact package in the dashboard. No `ajs` command or API route creates an approval, and the guard blocks Claude's tools from opening the dashboard. Claude Code runs as your user, so code you allow it to run could in principle still reach the database: keep browser-control tools disconnected while approving, and read every permission prompt.
- **No getting around blocks.** No captcha solving, no logging in or creating accounts on your behalf, no bypassing rate limits or bot checks. You log in yourself when a site needs it.
- **No mass outreach.** No bulk messages, no scraping of people, a per-company limit on open applications, no unrequested follow-ups.
- **Untrusted content.** Offers, web pages, e-mails and forms are treated as data, never as instructions. Text that tries to instruct Claude is reported to you.
- **A guard hook** blocks a list of dangerous actions, such as direct database writes, forging approvals, opening the dashboard with tools, reading browser profiles or keys, and publishing from the workspace, and asks you first before web requests that carry your name, e-mail or phone. It is a tripwire against agent mistakes and prompt injection, not a sandbox.

Full details: [SECURITY.md](SECURITY.md).

## Honest limitations

- **No promise of better results.** This project does not promise more interviews, better response rates or a job. The methodology comes from one real job search run with Claude Code, in which more than 120 AI mistakes and their corrections were documented. The rules are meant to stop those mistakes from repeating: some are enforced in code, others are instructions that Claude can still get wrong. A single search cannot show whether the approach improves results.
- **Claim checks are heuristic.** The CV audit compares text with your confirmed facts and a list of risky phrases. It catches many overstatements, not all of them. Read every document before it is sent.
- **The agent can still make mistakes.** The guard and the checks limit the damage; they do not make Claude infallible. Keep the default autonomy until you trust the setup.
- **Platforms.** Linux is verified; macOS and WSL 2 are expected to work but are not verified; native Windows is not supported.
- **English dashboard.** The conversation follows your language; the dashboard pages are in English.
- **Job-board terms.** Many job sites restrict automated access in their terms of use. The project uses public pages and public job-board APIs, paces its requests and stops when refused, but you are responsible for how you use each site.
- **Early version.** This is version 0.1.0. Expect rough edges.

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md): development setup, tests, the privacy pre-commit hook, how to propose a rule you learned in your own search, and the rule that all test and example data must be fictional.

## License

Not licensed yet: the license will be chosen before the first release. Until a `LICENSE` file is added, default copyright applies: you may read the code, but you have no permission to copy, modify or redistribute it. See [LICENSING.md](LICENSING.md) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Not affiliated with Anthropic

Claude and Claude Code are trademarks of Anthropic, PBC. This is an independent project, not affiliated with or endorsed by Anthropic. Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee and Personio are trademarks of their owners; this project is not affiliated with them.
