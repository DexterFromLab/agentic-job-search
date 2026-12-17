# Is the offer still open?

An offer counts only while a live employer or job-board page shows it. Check before evaluating, before planning applications, and before preparing a package:

```
uv run ajs sources check-live --all-open        # new, shortlisted and applied offers not already expired
uv run ajs sources check-live 12 15 31          # specific offers
uv run ajs sources check-live --all-open --limit 30 --json
```

It records `live_status` and `last_checked_at` on each offer. It never archives or deletes anything: expired offers are listed with their evidence, and you archive them after a look (`uv run ajs offers archive ID --reason "closed: <evidence>"`).

## How it decides

1. **The job's own system first.** If the URL is on a supported job board (`uv run ajs sources list`), the board's API decides: the job is published (live), the job is gone (expired: HTTP 404, or no longer listed on a board that lists other jobs), or access was refused (blocked). An aggregator's "active until" date is not evidence when the job lives in an employer's system (methodology R5).
2. **Otherwise the page.** HTTP 404/410 means expired. HTTP 401/403/429, a bot challenge or a redirect to a login page means blocked. Server errors and network errors mean unknown.
3. **"Closed" notices count only where they matter.** Phrases such as "no longer accepting applications", "Oferta jest już nieaktualna" or "Diese Stelle ist bereits besetzt" mark the offer expired when they appear in the page title, a main heading, an alert or notice box, or the page summary, or when the page clearly does not show the job title. The same words in a footer, navigation, a "similar jobs" box, a hidden template, a conditional sentence ("if the position is no longer available ...") or a sentence about other roles are ignored.
4. **Live needs positive evidence**: the board lists the job, or the page shows the job title and no closed notice. A page that loads but does not show the title, or needs JavaScript to show anything, is unknown.

Unknown is a valid answer. A wrong "expired" would drop a good offer silently; a wrong "live" would waste an application.

## What each status means for you

| Status | Meaning | Next step |
|---|---|---|
| `live` | Seen on the employer's board or page during this check | Continue |
| `expired` | Closed, with evidence | Review the evidence, archive, tell the user if it was shortlisted or applied |
| `blocked` | The site refused automated access | Never treat as live. The user can open the page; do not retry another way |
| `unknown` | Not enough evidence either way | Open the page yourself (respecting its terms) or ask the user; check again later |

Professional-network job pages are never fetched; they come back as unknown, and the user checks them.

## Signals worth reporting even when the status is live

- The posting date is very old: mention it, do not reject on it.
- An application deadline has passed (`deadline_at`): treat as closed unless the employer's page says otherwise.
- The same job appears again with a new URL or id: link it (`duplicate_of_id`) instead of applying twice.
