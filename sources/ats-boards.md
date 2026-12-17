# Public job boards of applicant tracking systems

Many employers publish their openings through an applicant tracking system (ATS) that offers a documented, public, read-only job-board endpoint. Reading it is the most reliable way to get an employer's current openings: one request, structured fields, a stable job id, and the job's real state.

`uv run ajs sources list` shows the supported systems, their endpoints and where the board token is.

| Kind | Where the board token is |
|---|---|
| `greenhouse` | `job-boards.greenhouse.io/<token>/jobs/<id>` or `boards.greenhouse.io/<token>` |
| `lever` | `jobs.lever.co/<token>/<posting id>`; EU-hosted: `jobs.eu.lever.co/<token>/...` |
| `ashby` | `jobs.ashbyhq.com/<token>/<job id>` |
| `workable` | `apply.workable.com/<token>/j/<shortcode>` |
| `smartrecruiters` | `jobs.smartrecruiters.com/<token>/<posting id>` |
| `recruitee` | `<token>.recruitee.com/o/<offer slug>` |
| `personio` | `<token>.jobs.personio.de/job/<id>` (or `.com`) |

## Finding the board

1. Open the employer's careers page and look at where the "Apply" or job links point.
2. Give one job link to `uv run ajs sources detect URL`: it names the system, the board token and the job id.
3. If the careers page is on the employer's own domain with no such links, the system may be unsupported or embedded; treat the careers page as an ordinary page.

## Fetching

```
uv run ajs sources fetch greenhouse --board <token>                     # print offers as JSON
uv run ajs sources fetch lever --board <token> --match "engineer|analyst" --out <data home>/drafts/acme.json
uv run ajs sources fetch ashby --board <token> --company "Acme Robotics" --add   # add, deduplicated
```

- Output is the exact input format of `uv run ajs offers add`. Each offer carries `live_status: "live"`, `last_checked_at` and a note: being listed on the employer's board during this run is the liveness evidence.
- Some boards do not publish the employer's name (Lever, Ashby). Pass `--company NAME`; `--add` refuses to run without it, so per-company limits keep working.
- Only stated facts are mapped: work mode, contract type and seniority are filled only from explicit, unambiguous values ("Full-time" says nothing about the contract type). Salary is copied only with an explicit currency and period; a weekly or "one-time" amount is left out rather than converted (see [salary-units.md](salary-units.md)).
- Big boards: use `--match REGEX` on titles, then evaluate. Adding hundreds of irrelevant offers costs evaluation time.

## When it fails

| Result | Meaning | What to do |
|---|---|---|
| exit 1, "No ... board was found (HTTP 404)" | Wrong token, or the employer moved to another system | Check the token with `ajs sources detect` on a current job link |
| exit 1, "Could not read ..." | Network error, server error, unexpected response | Try once more later; otherwise read the careers page |
| exit 2, "refused access ... not worked around" | HTTP 401/403, persistent 429 or a bot challenge | Stop for that board in this run. Tell the user; they can open the careers page and paste links |

The tool sends one honest User-Agent naming the project, waits at least 2 seconds between requests to one host, retries only server errors (twice, with backoff) and rate limits that ask for a short wait, and never contacts a refusing host again in the same run.

## Systems that are not supported

Large enterprise systems and many national boards have no documented public job-board endpoint, or forbid automated access. Use the employer's careers page in the normal way (web fetch of a public page, respecting its terms), or ask the user to open it. Adding an adapter for another system requires a documented public endpoint; undocumented internal endpoints are not used.
