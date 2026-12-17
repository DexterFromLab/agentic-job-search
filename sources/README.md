# Sources: where to look for jobs, and how

Guides for the agent (and for people reading along) on choosing job sources for one candidate. They describe source *types* and working methods, not lists of commercial job boards: boards change, and their terms of use change with them. Facts in these guides are general; before relying on any site, check its current terms.

| Guide | Read it when |
|---|---|
| [ats-boards.md](ats-boards.md) | Fetching an employer's open jobs from a public applicant-tracking-system board (`ajs sources`) |
| [liveness.md](liveness.md) | Checking whether known offers are still open (`ajs sources check-live`) |
| [salary-units.md](salary-units.md) | Recording a salary: period, currency, gross or net |
| Countries: [Poland](countries/poland.md), [Germany](countries/germany.md), [United Kingdom](countries/united-kingdom.md), [Ireland](countries/ireland.md), [United States](countries/united-states.md), [any other country](countries/any-country.md) | Planning a search in a market |
| Industries: [software and IT](industries/software-it.md), [finance and accounting](industries/finance-accounting.md), [manufacturing, engineering and trades](industries/manufacturing-engineering-trades.md), [entry-level and graduate](industries/entry-level-graduate.md) | The candidate's field changes where jobs are published |

## Order of preference

1. **The employer's own careers page and its public job board.** This is where a job really lives. Many employers publish through an applicant tracking system with a documented public job-board API; `uv run ajs sources list` shows the supported ones, and `uv run ajs sources fetch KIND --board TOKEN` reads a whole board in one request.
2. **National, regional and sector job boards, aggregators, recruitment agencies, job alerts.** Good for discovering employers and openings. Treat what you find there as a *lead*: confirm the job on the employer's page (or its job board) before adding it as an offer, and prefer the employer's URL over the board's.
3. **Public employment services and public-sector portals.** Official, usually free, often strong for local, non-tech and entry-level jobs.
4. **Professional networks and any site that needs a login.** Only the user uses these, in their own browser, while present. The agent may read what the user pastes. It never logs in, never automates messages or connection requests, and never scrapes people.

## Choosing sources for one candidate

Decide with three questions, then write the result into `market.sources` in the profile (`uv run ajs profile set market.sources '[...]'`) so later sessions reuse it.

| Question | Effect on the source mix |
|---|---|
| **Which country and place?** | Read the country guide. Each market has its own public employment service, typical boards, agency culture, CV norms and salary conventions. For a small town, the list of local employers matters more than any board. |
| **Which field?** | Read the industry guide. Software jobs sit mostly on employer job boards and tech boards; finance on large-company portals and specialist agencies; manufacturing and trades on local employer pages, agencies and the public employment service; graduate jobs in programmes with fixed application windows. |
| **Which level?** | Senior and specialist roles: employer pages, specialist agencies, the user's network (the user acts). Mid-level: boards plus employer pages. Entry level: graduate programmes, internships, apprenticeships, university career services, the public employment service. Do not drop a role only because the title sounds senior; evaluation decides. |

## Rules that apply to every source

- **Respect access rules.** Before relying on a site, read its terms of use and `robots.txt` (`ajs` does not read `robots.txt` itself; its requests are single fetches the user asked for, not crawling). Where automated access is not allowed, or a page needs a login, do not automate it: the user opens the page and pastes the link or the text. Never claim that a site allows scraping.
- **Never work around a refusal.** HTTP 401/403, 429, a bot challenge, a captcha or a login wall means *stop for that site in this run* and report it. No other identity, no other endpoint, no retries beyond what the site invites (methodology rule R1).
- **Pace requests.** At most one request every few seconds to one site, no parallel fetching of one site (`ajs sources` enforces 2 seconds per host).
- **Only documented public APIs.** Undocumented internal endpoints of boards are not used, even when they happen to answer.
- **Leads are not offers.** An aggregator or search-engine hit becomes an offer only after a live employer or job-board page confirms it (see [liveness.md](liveness.md)).
- **Salary units are read, never guessed** (see [salary-units.md](salary-units.md)).
- **Record what you could not cover.** Blocked sources and login-only offers go into the run summary for the user; nothing is skipped silently.
