# Integrations

Everything here is optional. The core of the system (profile, master CV, offers you paste, evaluation, plan, CV variants in HTML, application packages, the dashboard) works without any of it. Claude asks before connecting or installing anything, and you do every sign-in yourself.

The profile records what is in use:

```yaml
integrations:
  email: none          # none | gmail_mcp | manual
  browser: disabled    # disabled | enabled
  web_search: enabled  # enabled | disabled
```

## Mail

### With a mail connector

Claude Code can use a mail connector (an MCP server), for example a Gmail connector. You add and authorize it yourself; the project does not ship one and never handles your password. Then `integrations.email` is set to `gmail_mcp`.

If you signed in to Claude Code with a claude.ai subscription (not an API key), the steps are ([Claude Code documentation](https://code.claude.com/docs/en/mcp#use-mcp-servers-from-claude-ai)):

1. Open [claude.ai/customize/connectors](https://claude.ai/customize/connectors) in your browser and add the Gmail connector (or your provider's).
2. Sign in to your mailbox there, in claude.ai. Claude never sees your password.
3. Back in Claude Code, type `/mcp`: the connector is listed as coming from claude.ai. If it is not, restart Claude Code.

With an API key, or for another provider, add an MCP server for your mail as described in the same documentation page. On the first use Claude Code asks you to allow the connector's tools; the guard additionally asks before any tool that sends, replies, forwards or posts.

What the `recruitment-inbox` skill does with it:

- searches for recruitment mail from the last recorded check (with one day of overlap), using calendar dates in the query;
- skips messages already recorded (`uv run ajs inbox seen`), and runs one broader check when the result is empty but applications are open;
- records each new message once (`uv run ajs inbox record`) with its id, thread, sender, subject, date, kind and a short summary, linked to an application when the match is certain; the status of the application follows the kind of message;
- records interview invitations with the time from the message or its calendar file, converted to your time zone;
- flags account-security messages (codes, password resets, sign-in alerts) without opening them;
- drafts replies that match what the employer received; nothing is sent without your yes to the exact text. The guard hook also asks you to confirm any MCP tool call that sends, replies, forwards or posts.

The connector's own access rights are decided by your mail provider and the connector. They may cover your whole mailbox; the project's instructions limit what the agent reads, but cannot technically narrow the connector. See [PRIVACY.md](../PRIVACY.md#mail-connector).

### Manual mode

`integrations.email: manual`. When recruitment e-mails arrive, paste them into the conversation with sender, date and subject. Claude records them the same way with `--provider manual`; a message id is optional, and without one `ajs` derives a stable id from the content, so pasting the same e-mail twice is still recognized. Replies are drafted for you to send from your own mailbox.

With `integrations.email: none`, mail is not part of the routine; you can still paste a message at any time.

## Web search

Claude Code's built-in web search and page fetch tools are allowed by the project settings. They are used to find employers and offers, check whether an offer is still open, and research an employer before an interview. Search queries go to the search provider used by Claude Code; pages are fetched from the sites themselves.

Set `integrations.web_search: disabled` to switch this off. You then paste links to offers, and the `job-search` skill works from those and from public job boards of employers you name. That setting is an instruction to Claude; the tools remain technically available. To block them entirely, deny `WebSearch` and `WebFetch` in your own `.claude/settings.local.json`.

The guard asks you before a fetch whose address contains your name, e-mail or phone, or an unusually long query, and it blocks fetches of addresses on this computer (where the dashboard runs).

Blocked pages (HTTP 403 or 429, bot challenges, login walls) are recorded as blocked and listed for you; they are never worked around.

## Public job boards

Many employers publish their openings through applicant tracking systems with public job-board APIs. `ajs` has adapters for Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee and Personio:

```bash
uv run ajs sources list                                   # supported systems and where to find a board token
uv run ajs sources detect https://jobs.example.com/...    # which system and board a job URL belongs to
uv run ajs sources fetch greenhouse --board <board-token> --company "Acme Robotics"          # print offers as JSON
uv run ajs sources fetch greenhouse --board <board-token> --company "Acme Robotics" --add    # add them (deduplicated)
uv run ajs sources check-live --all-open                  # mark offers that closed; never archives anything
```

How the requests behave:

- one honest user agent naming this project; no browser impersonation, no cookies, no login;
- at most one request per host every two seconds;
- a few retries on server errors; on HTTP 429 a retry only when the server asks for a short wait;
- HTTP 401/403, a bot challenge or a persistent 429 mark the host as blocked for the rest of the run;
- only what the board states is copied; a salary is recorded only with an explicit currency and period;
- addresses on this computer or the local network are refused, also after a redirect.

`ajs` does not read `robots.txt`: its requests are single fetches you asked for, not crawling. Notes per system:

- **Recruitee** announced that from 10 February 2027 its careers API needs a token from the employer's account. `ajs` never asks for or stores such tokens; after that date Recruitee boards are reported as refused, and offers there are checked on their pages.
- **SmartRecruiters**: the API host's `robots.txt` disallows generic bots. Fetch a single employer's board when you ask for it; avoid repeated bulk checks of many SmartRecruiters offers.
- **Workable**: the documented public endpoint (`www.workable.com/api/accounts/<account>?details=true`) redirects to the widget API that `ajs` calls directly.

## Browser module

The optional browser module fills application forms in a visible browser window. It is needed only for `policies.autonomy` set to `fill_forms` or `submit_with_approval`; with the default `prepare_only` you fill forms yourself with the answers Claude prepared.

Install (after Claude asks and you agree):

```bash
uv sync --extra browser
uv run playwright install chromium
```

Then `integrations.browser` is set to `enabled`. Raising `policies.autonomy` is done by you in the dashboard settings.

- `uv run ajs apply fill APP` fills the form and never submits. You review every field, handle login, captcha and consents, and click send.
- `uv run ajs apply submit APP` submits only a package you approved for automated sending in the dashboard, after checking the approval against the package as it is on disk, and stores evidence (screenshots, filled fields, result).
- The automated browser uses its own profile in `<data home>/browser-profile/`; if a site needs a login, you log in there yourself. The agent is not allowed to read that folder.
- The window is visible by default and is not brought to the front. It uses one work tab and refuses to open the dashboard, and it refuses professional networks (LinkedIn, XING), whose terms forbid automated use: you apply there yourself.

See [approval-gate.md](approval-gate.md).

## PDF and LaTeX

Application forms need the CV as a PDF. `uv run ajs cv render VERSION --engine auto|latex|browser|html`:

- `auto` (default): PDF via `pdflatex` when it is installed, else via the browser module (headless Chromium) when it is installed, else HTML only;
- `latex`: PDF via the LaTeX template; fails with a clear message without `pdflatex`;
- `browser`: PDF printed from the HTML layout by headless Chromium. JavaScript is off, the browser is offline, and only the local HTML file may load;
- `html`: HTML only. Open `cv.html` in your browser, choose Print → Save as PDF and untick "Headers and footers" (in More settings; in Safari, Show Details). Claude then registers the file with `uv run ajs cv attach-pdf VERSION FILE`, which checks that it is this CV (not another file or a scan, and without a printed header or footer that would show your local file path), then runs the ATS check and the claim audit.

Plain text (`cv.txt`) is always produced as well. The ATS check extracts the text layer of the PDF the way an applicant tracking system would, so it needs a PDF; the claim audit checks the document text against your confirmed facts. LaTeX runs without shell escape, in a temporary folder, with a timeout. See [platforms.md](platforms.md#latex-optional-every-platform) for installation.

## Calendar

There is no calendar integration. Interview times come from the invitation e-mail or its calendar file and are recorded with `ajs interviews add`.
