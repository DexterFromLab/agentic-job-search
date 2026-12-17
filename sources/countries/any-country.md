# Any other country: how to build a source plan

Use this method for a market without its own guide. Spend a few searches, write down what you found, and agree the plan with the user before the first big run.

## 1. Official sources

- The **public employment service** and its job portal (search: "<country> public employment service job search").
- **Public-sector recruitment**: national civil service, health service, municipalities.
- The **labour-law basics** the candidate will meet: common contract types, probation, notice periods. Read official or government sources; note the date.

## 2. Employers

- Build a list of employers that match the candidate's field and place: industry associations, chambers of commerce, regional investment or development agencies, lists of large employers in the region, science and technology parks, company registers.
- For each employer, find the careers page and check whether it links to a supported public job board (`uv run ajs sources detect URL`). Those can be read in one request.
- For a small town, the employer list *is* the search: every local employer, on-site and hybrid roles included.

## 3. Boards, agencies and alerts

- Ask the user which job boards and agencies people in their field use. Search for the main general and sector boards.
- Check each board's terms of use. Where automated access is not allowed or a login is needed, the user searches and pastes links; you never automate it.
- Job alerts by e-mail are cheap and reliable when the user agrees to forward them or to connect their mailbox.

## 4. Conventions to confirm with the user

| Topic | Question |
|---|---|
| CV | Length, photo, personal data (date of birth, nationality) usually included or left out? |
| Salary | Usually stated per month or per year? Gross or net? Common contract types? |
| Language | Which language for CVs and letters; is the local language required for the target roles? |
| Work authorization | What forms ask, and what the candidate's true answer is |
| Timing | Public holidays and hiring seasons that slow replies |

## 5. Record the plan

Write the chosen sources into the profile (`uv run ajs profile set market.sources '[...]'`) and the conventions into `standard_answers` or local rules, so the next session does not repeat the research. If the method produced a guide others could use, propose it as a contribution to this folder.
