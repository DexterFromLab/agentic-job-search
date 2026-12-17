# Licensing status

**This repository does not have a license yet.** Until the maintainer adds a `LICENSE` file, the default
copyright rules apply: you may read the code, but you have no permission to copy, modify or
redistribute it. The maintainer will choose the license before the first public release.

This page lists what the repository contains and the options considered. Once the license is chosen, it will be reduced to the license name, the third-party table and the note on AI assistance.

## What the repository contains

| Component | Origin | Redistribution |
|---|---|---|
| Python package `ajs/`, migrations, tests | Written for this project | Maintainer's choice |
| Methodology, skills, agent definitions, docs | Written for this project from the maintainer's own experience | Maintainer's choice |
| `ajs/static/vendor/pico.min.css` | Pico CSS 2.0.6 | MIT — license header kept in the file |
| `ajs/static/vendor/chart.umd.min.js` | Chart.js 4.4.1 | MIT — license header kept in the file |
| `ajs/static/vendor/htmx.min.js` | htmx 2.0.4 | 0BSD (Zero-Clause BSD) — no attribution required |

Details and full license texts: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Runtime dependencies (installed by `uv`, not redistributed here)

All are permissive and compatible with any of the options below:
FastAPI (MIT), Starlette (BSD-3-Clause), Uvicorn (BSD-3-Clause), SQLModel (MIT), SQLAlchemy (MIT),
Pydantic (MIT), Alembic (MIT), Mako (MIT), Jinja2 (BSD-3-Clause), MarkupSafe (BSD-3-Clause),
python-multipart (Apache-2.0), markdown-it-py (MIT), PyYAML (MIT), pypdf (BSD-3-Clause),
tzdata (Apache-2.0), typing-extensions (PSF-2.0), and their permissive transitive dependencies
(anyio, click, h11, idna, mdurl, pydantic-core, annotated-types, annotated-doc, typing-inspection,
greenlet, opentelemetry-api; see `uv.lock`). FastAPI pulls in `opentelemetry-api`, which does nothing
without an OpenTelemetry SDK and exporter; the project configures none.
Optional: Playwright (Apache-2.0). Development: pytest (MIT), httpx (BSD-3-Clause), certifi (MPL-2.0,
unmodified use only).
System tools used when present but never bundled: a LaTeX distribution (`pdflatex`), `git`.

## Options

| License | Good for | Trade-offs |
|---|---|---|
| **MIT** (recommended) | Maximum adoption; matches most dependencies; short and well understood | No explicit patent grant; forks may stay closed |
| Apache-2.0 | Same freedom plus an explicit patent grant and contribution terms | Longer; requires NOTICE handling |
| AGPL-3.0 | Keeps hosted forks open | Discourages reuse; unusual for a local personal tool |
| Code under MIT + docs/methodology under CC BY 4.0 | Attribution for the methodology when reused in other tools | Two licenses to explain |

**Recommendation:** MIT for the whole repository (code, skills and methodology) to keep reuse simple.
Choose Apache-2.0 instead if an explicit patent grant matters to you.

## Other notes

- Large parts of the code and documents were produced with AI assistance under the maintainer's
  direction. Copyright protection for purely AI-generated material differs between jurisdictions. This
  does not block a release under an open license, but it is worth knowing before relying on copyright, e.g. for
  dual licensing.
- "Claude" and "Claude Code" are Anthropic trademarks. The project is independent and must not suggest
  affiliation.
- Job boards and applicant tracking systems have their own terms of use. The project uses only public
  job-board APIs and pages, never bypasses logins, captchas or rate limits, and leaves the final
  submission to the user unless they explicitly approve each package (see `docs/approval-gate.md`).
