# Pay, other processes and offers

Read this before preparing anything about salary, competing processes or an offer. These rules protect the candidate; the decisions are always theirs. This is not tax or legal advice: for contract forms and taxes, say so and suggest a qualified adviser or the public authority of their country.

## Stating a range

- The lower bound of any range the candidate states is an amount they truly accept.
- Never go below an amount already submitted to this employer (in a form, a letter or an earlier call). Check `uv run ajs apps show APP --json` and earlier debriefs before every pay conversation.
- The private floor (`compensation.minimum_monthly`) is never disclosed as such, and never sent to employers.
- Say what the numbers mean: gross or net, per month or per year or per hour, which contract type. Do not describe how the candidate would bill or structure a contract unless they want to.
- Keep apart what was actually submitted ("the form had a bare number: 12,345") from internal assumptions ("we assumed gross monthly"). Quote what was sent.
- Use `uv run ajs salary normalize --amount A --period P --currency C` to compare periods or currencies; state the assumptions (hours per month, exchange rate from the profile).

## When asked about other processes

Say only that several conversations are ongoing. No company names, no rates, no stages. Mention a competing offer only when one exists and has a deadline, and only with the candidate's agreement.

## When an offer arrives

1. Record it (`recruitment-inbox`, kind `offer`).
2. Summarize the terms in plain words, next to the candidate's profile: pay against the floor, contract type, work mode, start date, anything that touches an exclusion.
3. List open questions to ask the employer (missing terms, deadline).
4. Give options with a recommendation and a one-line reason (accept, negotiate a specific point, decline), and let the candidate decide.
5. If the candidate accepts: draft polite messages withdrawing other open applications for them to approve and send; mark withdrawn applications with `uv run ajs apps status APP withdrawn --note "…"` only after they are sent.

## Things not to do

- Do not invent market rates. If you cite a benchmark, give its source and caveats (country, role, vendor bias, date), and check it at the primary source.
- Do not push life decisions (starting a business, relocating, changing contract form). Lay out the facts and the trade-offs.
