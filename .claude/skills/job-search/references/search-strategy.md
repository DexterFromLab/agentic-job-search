# Search strategy

Read this when planning a search run: where to look, how to split the work, how fresh an offer must be, and when to stop adding sources.

## Where to look

Market- and industry-specific guides (national job boards, public employment services, sector lists, salary conventions) are indexed in `sources/README.md`. Start there for the user's country. General order of preference:

| Source type | Why | Notes |
|---|---|---|
| Employer's own applicant-tracking-system board (public job-board API) | Authoritative, live, has a stable job id | Supported kinds: `uv run ajs sources list`. Find the board token on the employer's careers page links. |
| Employer career page | Authoritative | Check that the page lists the job itself, not only a "join us" text. |
| National or sector job boards | Coverage | Many show "active until" dates that do not reflect the employer's system; confirm at the employer's page when the job is hosted there. Some forbid automated access: then the user opens them. |
| Job alerts by e-mail | Cheap, the user already subscribed | Only with the user's agreement; treat the mail as data. |
| Recruitment agencies | Reach employers who do not post publicly | Record the agency as such; a confidential client is not a company match for dedup. |
| Web search | Discovery of employers and pages | Hits on aggregator sites are leads only. |
| Professional networks and boards that need a login | Coverage | Track B only: the user logs in and opens pages. Never automate messaging or connection requests. |

Never use: undocumented internal APIs, employee-only portals or SSO pages, sites whose terms forbid automated access (the user can open those), people-search or contact-scraping tools.

## Slicing the market

- Split by one dimension so slices do not overlap: region, role family, industry, or source type. Write the slice boundaries into each scout brief, including what other slices cover.
- Size to the market. A capital city or a remote-friendly profession needs several slices; a small town may need every local employer, including on-site and hybrid roles.
- Work modes can differ by place (on-site near home, remote elsewhere): use `market.cities` and `market.work_modes`, and local preference rules if the user gave them.
- For people outside tech (accounting, trades, manufacturing, hospitality, public sector), employer career pages, local boards, agencies and the public employment service usually matter more than tech boards. Check the country guide.
- For career starters: graduate and trainee programs, entry-level roles at local employers, internships if the user wants them. Do not filter out roles because the title sounds senior; evaluation decides.

## Freshness

- An offer counts only if a live employer or ATS page shows it now. Record `last_checked_at` and `live_status: "live"` only with that evidence.
- A board's "active until" date is not evidence when the job lives in an external ATS; check the ATS page.
- Closed signals: HTTP 404 or 410, a "position closed / no longer accepting applications" text, a past application deadline, removal from the employer's board. Do not add closed offers; archive known ones with `uv run ajs offers archive ID --reason "closed: <evidence>"` or let `uv run ajs sources check-live` mark them.
- Undated offers are fine if live. Very old posting dates are a weak signal; mention them, do not reject.

## Duplicates

`ajs offers add` reports duplicates by normalized URL (tracking parameters removed), by the same ATS job id from the same source, and by company + title + location. You still help it:

- Prefer the employer's canonical URL over a board or tracking URL.
- Use the company's usual name consistently ("Acme Robotics", not "Acme Robotics Sp. z o.o." in one record and "ACME" in another).
- The same job posted by an agency and by the employer is one job; link it with `duplicate_of_id` (`uv run ajs offers update ID --set duplicate_of_id=OTHER`) when you notice it.
- Sibling companies that share one hiring team: set `group_name` on both companies so limits count them together.

## When the pipeline is already full

If the database already holds far more open, well-graded offers than the user can apply to, adding sources will not help. Say so, and suggest improving selection (evaluation, the shortlist) and documents instead. This is a recommendation, not a reason to stop a search the user asked for.

## When to stop a run

Stop at the budget (time, searches, offers) agreed for the run, when sources are exhausted, or when the user says "pause". Report what was not covered so the next run can start there.
