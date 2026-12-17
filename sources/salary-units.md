# Salary units

A salary is recorded only as stated: amount, currency, period (hour, day, month, year) and, when the posting says so, the basis (gross or net). The period and the basis are never inferred. A wrong unit turns a good offer into a "too low" one, or the reverse, and every later comparison inherits the error (methodology R7).

## Rules

- **Period:** take it from the posting or from the source's documented field. If it is not stated, record the amounts, leave `salary_period` empty and write "salary unit unknown" in `notes`.
- **Basis:** "gross"/"brutto"/"before tax" or "net"/"netto" only when stated. Contractor rates "+ VAT" are a separate matter: VAT is not income; record the rate as stated and the contract type (e.g. `b2b`).
- **Currency:** the three-letter code (EUR, GBP, PLN, USD). Conversion to the candidate's currency uses the exchange rates the user put into `compensation.fx_rates`; the tool never fetches rates.
- **One number per field:** a range is `salary_min` and `salary_max`; "up to X" is only `salary_max`; "from X" only `salary_min`.
- **Units the vocabulary does not have** (per week, per shift, per project, one-time): leave the salary fields empty and copy the text into `notes`.
- **Check a conversion** for the user with `uv run ajs salary normalize --amount A --period P --currency C`. It converts period and currency only (no taxes, no social contributions).

## Per-source notes

| Source | What is reliable |
|---|---|
| Lever (`salaryRange`) | `interval` is explicit (`per-year-salary`, `per-month-salary`, `per-day-wage`, `per-hour-wage`); weekly and one-time intervals are left out |
| Ashby (`compensation`) | Only components of type "Salary" with an explicit interval ("1 YEAR", "1 MONTH", "1 DAY", "1 HOUR"); equity and bonus components are ignored |
| Recruitee (`salary`) | Used only when `period` and `currency` are both given |
| Greenhouse, Workable, SmartRecruiters, Personio | Board listings carry no salary; read it from the posting text |
| Job boards in general | Some boards show a monthly equivalent next to the original hourly or daily rate, in separate fields. Read the field documentation or the posting; do not assume which number is which |
| Posting text | The words around the number decide: "p.a.", "per annum", "/h", "per month", "brutto", "netto + VAT" |

## Conventions differ by country

The country guides describe what is *usual* (for example, annual figures in some markets, monthly in others, hourly or daily rates for contractors). Usual is not stated: when a posting gives a number without a unit, it stays "unit unknown" even if the convention seems obvious, and you mention the likely reading to the user as a guess.
