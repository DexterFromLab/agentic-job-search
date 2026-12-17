# Platforms

| Platform | Status |
|---|---|
| Linux | **Verified.** Development and testing happen on Linux. |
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
- LaTeX: MacTeX or BasicTeX (with the packages the CV template uses).

## Windows

Use WSL 2 and run everything (Claude Code, uv, git, the clone of this repository and the data home) inside the Linux environment.

Native Windows is not supported because the hooks are registered as `python3 …`, which native Windows usually does not provide (it has `python` or `py`). Without the hooks, the guard and the session brief do not run, and the project's safety model depends on the guard. Other parts also assume a POSIX system (process handling for the dashboard, file permissions on sealed packages).

## LaTeX (optional, every platform)

With `pdflatex` on the PATH, CVs are rendered to PDF with the LaTeX template (`templates/cv/latex/classic.tex.j2`). Without it, CVs are rendered to HTML, and you print them to PDF from your browser. `uv run ajs doctor` shows whether `pdflatex` was found.

The template uses these LaTeX packages: `inputenc`, `fontenc`, `lmodern`, `sourcesanspro`, `microtype`, `geometry`, `enumitem`, `titlesec`, `xcolor`, `hyperref`. On Debian and Ubuntu they come with `texlive-latex-recommended`, `texlive-latex-extra` and `texlive-fonts-extra`. Claude asks before suggesting an install, and you run system package installs yourself.

<!-- verify: Debian/Ubuntu package names for the LaTeX template on a clean system -->

Tests that need LaTeX are marked `latex` and can be skipped with `uv run pytest -m "not latex"`.

## Browser module (optional, every platform)

`uv sync --extra browser` installs Playwright; `uv run playwright install chromium` downloads the browser build. The module opens a visible browser window with its own profile in the data home. See [integrations.md](integrations.md#browser-module).
