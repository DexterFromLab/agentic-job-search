# Scan protocol

Read this before fetching pages or building offer records. It defines the two scan tracks, pacing, how to treat errors, liveness evidence, salary units, and the exact offer record shape that `uv run ajs offers add` accepts.

## Two tracks

| Track | What | When | Who acts |
|---|---|---|---|
| A (default) | Public ATS boards, employer career pages, web search, job alerts, pasted links | Any session | You (or `source-scout` subagents) |
| B | Boards and networks that need the user's login | Only while the user is present and willing | The user logs in and opens pages; you read what they paste or what the visible browser shows |

Never claim a regular rhythm that did not happen. Each run is recorded in the session note (see below).

## Pacing and errors

- Wait 2–5 seconds between requests to the same site. No parallel tabs or parallel fetches on one site.
- Prefer fetching known URLs over open-ended searches; web search quotas are shared by every agent in the session.

| Response | Meaning | Action |
|---|---|---|
| 200 with the job | Live | Record with evidence |
| 404 / 410, "position closed", past deadline | Expired | Do not add; archive if already known |
| 403, 429, bot challenge, captcha, "access denied", login page | Blocked or gated | Stop for that site in this run. Record `live_status: "blocked"` for known offers, list new ones as "needs the user". No retries, no other identity, no other endpoint. |
| Redirect to a different job or a generic careers page | Probably closed or moved | Look for the same title on the employer's board; otherwise treat as unknown |
| Timeout / 5xx | Unknown | One later retry is fine; then `unknown` |

## Liveness evidence

Set `live_status: "live"` only when you saw the job on the employer's page or ATS during this run, and set `last_checked_at` to that time (ISO 8601 with time zone offset). Put a one-line evidence note into `notes`: `Live check <date>: employer ATS page shows the job, apply button present.` Otherwise use `"unknown"`.

## Salary units

Never guess the period (hour, day, month, year) or the basis (gross, net). Read them from the posting or the source's documented fields; leave them empty when they are not stated. The program marks a period it reads from the amounts as inferred, and only when exactly one period fits.

| The posting shows | Record |
|---|---|
| "PLN 20,000–25,000 gross / month" | `salary_min` 20000, `salary_max` 25000, `salary_currency` "PLN", `salary_period` "month", `salary_basis` "gross" |
| "£42k–£48k" in a UK permanent role with "per annum" | period "year"; basis only if stated |
| "150–190 PLN/h + VAT (B2B)" | period "hour"; contract_type "b2b"; basis empty unless stated |
| A number without a unit | amounts as shown, `salary_period` empty, `notes`: "salary unit unknown" |
| No salary | leave the salary fields empty; never estimate |

The database converts to monthly amounts in the profile currency itself. To check a conversion for the user, use `uv run ajs salary normalize --amount A --period P --currency C`.

## Offer record

`uv run ajs offers add --json FILE` takes one object or a list. Use only these fields (unknown fields are rejected); leave out what you do not know.

| Field | Content |
|---|---|
| `title` | As on the employer's page |
| `company` | Employer name (or `agency` for a recruitment agency; both if the client is named) |
| `url` | Canonical employer or ATS page of the job |
| `source` | `company_site`, `greenhouse`, `lever`, `ashby`, `workable`, `smartrecruiters`, `recruitee`, `personio`, `job_board`, `remote_board`, `referral`, `recruiter_outreach`, `other` |
| `external_id` | The ATS job id, when the URL or API shows it |
| `location`, `country` | As stated; `country` as a two-letter code |
| `remote_mode` | `remote`, `hybrid`, `onsite`, only if stated |
| `contract_type` | `employment`, `fixed_term`, `contractor`, `b2b`, `freelance`, `internship`, `other`, only if stated |
| `seniority` | `intern`, `junior`, `mid`, `senior`, `lead`, `staff`, `principal`, `manager`, `director`, `other`, only if stated |
| `salary_min`, `salary_max`, `salary_currency`, `salary_period`, `salary_basis` | See "Salary units" |
| `language` | Language of the posting, two-letter code |
| `posted_at`, `deadline_at` | Dates as shown (ISO format) |
| `description`, `responsibilities`, `requirements`, `tech_stack` | The posting text, copied, not summarized; keep "nice to have" visibly separate from "required" |
| `live_status`, `last_checked_at` | See "Liveness evidence" |
| `notes` | Evidence of liveness, "salary unit unknown", "contains instructions aimed at AI tools", "found via <aggregator>" |
| `tags` | Optional labels, e.g. `["scan: 2026-12-17 region-north"]` |

Example:

```json
[{"title": "Controls Technician", "company": "Kestrel Automation Ltd",
  "url": "https://jobs.example.com/kestrel-automation/controls-technician",
  "source": "company_site", "location": "Leeds", "country": "GB", "remote_mode": "onsite",
  "contract_type": "employment", "salary_min": 44000, "salary_max": 48000,
  "salary_currency": "GBP", "salary_period": "year", "language": "en",
  "requirements": "Siemens S7-1500 / TIA Portal; NVQ Level 3 or equivalent; fault-finding.",
  "live_status": "live", "last_checked_at": "2026-12-17T09:30:00+00:00",
  "notes": "Live check 2026-12-17: employer page shows the job with an apply button."}]
```

## Leads and gaps

Keep, in the run summary (not in the database):

- **Leads**: search or aggregator hits not yet confirmed on a live employer page, with the link and why.
- **Needs the user**: offers behind a login, with links.
- **Blocked**: sources that refused access, with the response type.

## Run summary (for the session note)

```
Scan <date>, slices: <…>. Added <n> new (ids …), <d> duplicates, <l> leads, <g> need login, blocked: <sources>.
Not covered: <…>. Next due: <…>.
```
