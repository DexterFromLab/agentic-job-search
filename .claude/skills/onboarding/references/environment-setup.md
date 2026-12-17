# Environment setup

Read this at onboarding stage 2, or whenever `uv run ajs …` fails because the environment is missing. Every install needs the user's yes; explain each one in a sentence first.

## 1. Check what is there

| Check | How | If missing |
|---|---|---|
| `uv` (Python project tool) | `uv --version`, `command -v uv`, or `~/.local/bin/uv --version` | Explain: "uv is a small tool that installs this project's Python parts." Offer to install it with its official installer (about 30 seconds): `curl -LsSf https://astral.sh/uv/install.sh \| sh`. Run it only after the user's yes; tell them a confirmation box will appear and that they should choose Yes. Then check `~/.local/bin/uv --version`; if `uv` is still not found by name, ask the user to restart Claude Code (type `/exit`, then `claude` in the same folder) and continue there. |
| Project environment (`.venv/`) | Does `.venv` exist in the repository folder? | Ask before step 2. |
| Python 3.11+ | `uv run ajs doctor` reports it (uv can provide Python itself) | Follow the doctor's message. |

Verified: Linux. Expected to work but not verified yet: macOS and Windows via WSL2. Native Windows is not supported (the safety hooks need `python3`): say so plainly and suggest WSL2.

## 2. Install the project's dependencies (only after a yes)

Ask: "To run the job-search tools I need to install their Python packages into this folder (about a minute, needs internet). OK?"

- On a yes: `uv sync`. The permission prompt and the guard may ask the user to confirm; that is expected.
- On a no: stop and explain that nothing else works until then. Offer to continue later.
- On a network error: report it in plain words and retry only when the user says so.

## 3. Check the result

Run `uv run ajs doctor` (use `--json` to read it). It reports Python, required and optional dependencies, the system `python3` the safety hooks need, LaTeX, the optional browser module and its browser download, and the data home (location, whether it is safe, whether it is initialized). Read it to the user in one or two sentences; mention only what affects them.

Optional parts, offered only when relevant:

| Part | Needed for | How (after a yes) | Without it |
|---|---|---|---|
| Browser module | `policies.autonomy` of `fill_forms` or `submit_with_approval` | `uv sync --extra browser`, then the browser download the doctor names (for example `uv run playwright install chromium`) | You prepare the package and give the user the link; they fill and send the form themselves. |
| LaTeX (`pdflatex`) | The LaTeX CV look | A system package that needs the user's password. Give the exact command for their system and ask them to type it in the Claude Code prompt with a leading `!` (for example `! sudo apt install texlive-latex-recommended texlive-latex-extra lmodern`), so they enter the password themselves. | CVs become PDFs through the browser module if it is installed, otherwise as HTML that the user saves as PDF (see `cv-tailoring`, "PDF without LaTeX"). |
| Mail connector | Reading recruitment mail automatically | The user connects it in Claude Code and signs in themselves | The user pastes e-mails; you record them with `--provider manual`. |

## 4. The data home

The data home is a private folder outside the repository with the profile, the master CV, the database, documents and drafts.

- Recommend the default (`~/agentic-job-search-data`). Offer another location only if the user wants one (an encrypted folder, a different disk).
- It must not be inside any git repository: `ajs init` refuses such a location (exit code 1); explain and suggest another folder.
- Create it: `uv run ajs init` or `uv run ajs init --home PATH`. The command is safe to repeat.
- Afterwards `uv run ajs status` should show the initialized state, and new sessions will show the brief.

Tell the user: "Your data stays on this computer in <full path>. Nothing in it is uploaded or committed. Back it up like any other personal folder."

## 5. Dashboard

- Offer it right after the data home is created, so the user can watch their profile fill up: `uv run ajs dashboard start` (add `--port N` if the default port is busy). It listens only on this computer. Mention that its pages are in English, while the conversation stays in their language.
- Give the user the exact address from the output. `uv run ajs dashboard status` shows it later; `uv run ajs dashboard stop` stops it.
- Do not start it again unasked in later sessions if the user said they do not want it running.

## Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| `uv: command not found` | uv not installed | Step 1 |
| `ModuleNotFoundError` on `uv run ajs` | `uv sync` not run, or failed | Step 2 (ask again) |
| `ajs init` refuses the folder | Folder is inside a git repository | Choose a folder outside any repository |
| Dashboard port busy | Another program uses it | `uv run ajs dashboard start --port 8766` |
| Session brief says "unavailable" | Hook could not read the data home | `uv run ajs status`; if that works, continue |
