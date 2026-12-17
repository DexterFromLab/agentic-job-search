# Platforms

| Platform | Status |
|---|---|
| Linux | **Verified.** Development and testing happen on Linux; the install and test suite were also checked in a clean Debian container with Python 3.11 and with the newest Python uv picks. |
| macOS | Expected to work, **not verified.** |
| Windows with WSL 2 | Expected to work inside the WSL Linux environment, **not verified.** |
| Windows (native) | **Not supported.** |

"Verified" means the test suite and real sessions were run on that platform. "Expected to work" means nothing known stands in the way, but nobody has confirmed it yet. Reports from macOS and WSL users are welcome (see [CONTRIBUTING.md](../CONTRIBUTING.md)).

## What every platform needs

- Claude Code.
- [uv](https://docs.astral.sh/uv/); it provides Python 3.11 or newer for the project.
- git.
- `python3` on the PATH, version 3.8 or newer, for the Claude Code hooks. The hooks run with the system Python because they start before the project environment exists.

## Linux

Most distributions ship `python3`. Install uv and Claude Code as described in their documentation, then follow the quick start in the [README](../README.md#quick-start).

## macOS

- `python3` comes with the Xcode Command Line Tools (`xcode-select --install`) or a Python installer of your choice. Check with `python3 --version`.
- The dashboard's start and stop commands use `ps` where Linux uses `/proc`; this path is covered by code but not tested on a Mac.
- The default macOS file system ignores letter case. The guard compares paths without regard to case, so `~/Agentic-Job-Search-Data` and `~/agentic-job-search-data` are treated as the same folder.
- Detecting that the automation browser's profile is still in use relies on Chromium's lock file; if a crashed browser leaves it behind, close all Chromium windows and run the command again.
- LaTeX: MacTeX or BasicTeX (with the packages the CV template uses).

## Windows

Use WSL 2 and run everything (Claude Code, uv, git, the clone of this repository and the data home) inside the Linux environment. Keep the repository and the data home in the Linux file system (for example `~/agentic-job-search` and `~/agentic-job-search-data`), not under `/mnt/c/…`: Windows drives mounted there are slow, ignore letter case and do not keep the read-only permissions of sealed application packages. To open a CV in Windows, copy it out or use `explorer.exe .` in its folder.

Native Windows is not supported: `ajs` stops with a message that points to WSL 2, because the hooks are registered as `python3 …`, which native Windows usually does not provide (it has `python` or `py`). Without the hooks, the guard and the session brief do not run, and the project's safety model depends on the guard. Other parts also assume a POSIX system (process handling for the dashboard, file permissions on sealed packages).

## LaTeX (optional, every platform)

With `pdflatex` on the PATH, CVs are rendered to PDF with the LaTeX template (`templates/cv/latex/classic.tex.j2`). Without it, the browser module (if installed) prints the HTML layout to PDF; without either, CVs are rendered to HTML, you save them as PDF from your browser, and Claude attaches that file to the CV version (`ajs cv attach-pdf`). `uv run ajs doctor` shows which of these is available.

The template needs `inputenc`, `fontenc`, `geometry`, `enumitem`, `titlesec`, `xcolor`, `hyperref` and `lmodern`; it uses `sourcesanspro` and `microtype` when they are installed and falls back to Latin Modern otherwise. On Debian and Ubuntu: `texlive-latex-base`, `texlive-latex-recommended`, `texlive-latex-extra` and `lmodern`; add `texlive-fonts-extra` (large) for the Source Sans Pro font. System installs need your password, so Claude gives you the command and you type it yourself in the Claude Code prompt with a leading `!`, for example `! sudo apt install texlive-latex-recommended texlive-latex-extra lmodern`.

Tests that need LaTeX are marked `latex` and can be skipped with `uv run pytest -m "not latex"`.

## Browser module (optional, every platform)

`uv sync --extra browser` installs Playwright; `uv run playwright install chromium` downloads the browser build. On a minimal Linux system Chromium may also need system libraries: `uv run playwright install-deps chromium` lists and installs them (it uses `sudo`, so you run it yourself with a leading `!`). The module opens a visible browser window with its own profile in the data home. See [integrations.md](integrations.md#browser-module).
